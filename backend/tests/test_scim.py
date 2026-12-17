"""Tenant SCIM 2.0 provisioning tests.

Covers the administrator token lifecycle (one-time plaintext, hashed storage,
rotation, revocation, audit and permissions), SCIM bearer authentication and
error schema, Users/Groups mapping, filtering, pagination, PATCH/PUT/DELETE
rules, guardian links, IP allow-list enforcement and the pre-migration
compatibility path.
"""

import os

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

os.environ.setdefault("DATABASE_URL", "sqlite:///:memory:")

from app.api import scim_routes
from app.core.config import settings
from app.core.scim import (
    GUARDIAN_EXTENSION,
    ROLE_EXTENSION,
    SCHEMA_ERROR,
    SCHEMA_GROUP,
    SCHEMA_LIST,
    SCHEMA_PATCH,
    SCHEMA_SERVICE_PROVIDER,
    SCHEMA_USER,
)
from app.core.security import create_access_token
from app.database import Base, get_db
from app.main import app
from app.models.models import Membership, Student, Tenant, User
from app.models.scim_models import TenantScimConfig
from app.modules.upgrade_models import (
    AuditLog,
    ParentStudentLink,
    Role,
    UserRole,
)

engine = create_engine(
    "sqlite:///:memory:",
    connect_args={"check_same_thread": False},
    poolclass=StaticPool,
)
TestingSession = sessionmaker(bind=engine, autoflush=False, autocommit=False)

ALLOWED = "203.0.113.10"
OTHER_IP = "198.51.100.7"
SCIM_JSON = "application/scim+json"


@pytest.fixture(autouse=True)
def db():
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)
    with TestingSession() as session:
        yield session


@pytest.fixture
def client(db):
    def override_db():
        yield db

    app.dependency_overrides[get_db] = override_db
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.clear()


def register(client, email, school):
    response = client.post(
        "/api/v1/auth/register",
        json={
            "email": email,
            "password": "SecurePassword123!",
            "full_name": "SCIM Admin",
            "school_name": school,
        },
    )
    assert response.status_code == 200, response.text
    return response.json()


def auth(token, tenant_id=None):
    data = {"Authorization": f"Bearer {token}"}
    if tenant_id:
        data["X-Tenant-Id"] = tenant_id
    return data


def setup_school(client, db, suffix):
    school = register(
        client, f"scim-{suffix}@example.com", f"SCIM School {suffix}"
    )
    tenant = db.query(Tenant).filter_by(id=school["tenant_id"]).first()
    return {
        "school": school,
        "tenant": tenant,
        "headers": auth(school["access_token"], school["tenant_id"]),
        "tenant_id": school["tenant_id"],
    }


def create_user(client, admin_headers, email, role, full_name):
    response = client.post(
        "/api/v1/users",
        headers=admin_headers,
        json={
            "email": email,
            "password": "SecurePassword123!",
            "full_name": full_name,
            "role": role,
        },
    )
    assert response.status_code == 200, response.text
    return response.json()


def issue_token(client, env):
    response = client.post(
        "/api/v1/security/scim/token", headers=env["headers"]
    )
    assert response.status_code == 200, response.text
    return response.json()["token"]


def scim_headers(token, **extra):
    data = {
        "Authorization": f"Bearer {token}",
        "Content-Type": SCIM_JSON,
        "Accept": SCIM_JSON,
    }
    data.update(extra)
    return data


def assert_scim_error(response, status, scim_type=None):
    assert response.status_code == status, response.text
    assert response.headers["content-type"].startswith(SCIM_JSON)
    body = response.json()
    assert body["schemas"] == [SCHEMA_ERROR]
    assert body["status"] == str(status)
    assert body["detail"]
    if scim_type:
        assert body.get("scimType") == scim_type
    return body


def test_admin_token_lifecycle_and_permissions(client, db):
    env = setup_school(client, db, "admin")
    teacher = create_user(
        client, env["headers"], "scim-teacher@example.com", "teacher", "Teacher"
    )
    teacher_headers = auth(create_access_token(teacher["id"]), env["tenant_id"])

    config = client.get("/api/v1/security/scim", headers=env["headers"])
    assert config.status_code == 200, config.text
    body = config.json()
    assert body["available"] is True
    assert body["enabled"] is False
    assert body["has_token"] is False
    assert body["token_prefix"] == ""
    assert body["scim_base_url"].endswith("/scim/v2")

    assert client.get(
        "/api/v1/security/scim", headers=teacher_headers
    ).status_code == 403
    assert client.post(
        "/api/v1/security/scim/token", headers=teacher_headers
    ).status_code == 403
    assert client.delete(
        "/api/v1/security/scim/token", headers=teacher_headers
    ).status_code == 403

    # No token configured yet: SCIM rejects the request with the error schema.
    assert_scim_error(
        client.get("/scim/v2/Users", headers=scim_headers("scim_unknown")),
        401,
    )

    generated = client.post(
        "/api/v1/security/scim/token", headers=env["headers"]
    )
    assert generated.status_code == 200, generated.text
    issued = generated.json()
    token = issued["token"]
    assert token.startswith("scim_")
    assert issued["token_prefix"] == token[:12]
    assert issued["enabled"] is True
    assert issued["has_token"] is True
    assert issued["token_created_at"]

    # Only the SHA-256 digest and a non-secret prefix are stored.
    row = db.query(TenantScimConfig).filter_by(tenant_id=env["tenant_id"]).one()
    assert row.token_hash and row.token_hash != token
    assert len(row.token_hash) == 64
    assert token not in row.token_hash
    assert row.token_prefix == token[:12]
    assert row.enabled is True
    audits = db.query(AuditLog).filter_by(
        tenant_id=env["tenant_id"], action="security.scim_token_rotated"
    ).all()
    assert len(audits) == 1
    assert token not in str(audits[0].metadata_json)
    assert audits[0].metadata_json["rotated"] is False

    # The token is returned once; later reads never include it.
    reread = client.get("/api/v1/security/scim", headers=env["headers"]).json()
    assert "token" not in reread
    assert reread["has_token"] is True
    assert reread["token_prefix"] == token[:12]

    # Rotating invalidates the previous token.
    rotated = client.post(
        "/api/v1/security/scim/token", headers=env["headers"]
    )
    assert rotated.status_code == 200
    new_token = rotated.json()["token"]
    assert new_token != token
    assert rotated.json()["token_prefix"] == new_token[:12]
    assert_scim_error(
        client.get("/scim/v2/Users", headers=scim_headers(token)), 401
    )
    assert client.get(
        "/scim/v2/Users", headers=scim_headers(new_token)
    ).status_code == 200
    audits = db.query(AuditLog).filter_by(
        tenant_id=env["tenant_id"], action="security.scim_token_rotated"
    ).all()
    assert len(audits) == 2
    assert any(item.metadata_json.get("rotated") for item in audits)

    # Another tenant is unaffected and its config is isolated.
    other = setup_school(client, db, "admin-other")
    other_config = client.get(
        "/api/v1/security/scim", headers=other["headers"]
    ).json()
    assert other_config["enabled"] is False
    assert other_config["has_token"] is False

    revoked = client.delete("/api/v1/security/scim/token", headers=env["headers"])
    assert revoked.status_code == 200, revoked.text
    assert revoked.json()["enabled"] is False
    assert revoked.json()["has_token"] is False
    assert revoked.json()["token_prefix"] == ""
    assert_scim_error(
        client.get("/scim/v2/Users", headers=scim_headers(new_token)), 401
    )
    assert client.delete(
        "/api/v1/security/scim/token", headers=env["headers"]
    ).status_code == 404
    assert db.query(AuditLog).filter_by(
        tenant_id=env["tenant_id"], action="security.scim_token_revoked"
    ).count() == 1


def test_scim_auth_service_provider_and_tenant_isolation(client, db):
    env = setup_school(client, db, "auth")
    other = setup_school(client, db, "auth-other")
    token = issue_token(client, env)
    other_token = issue_token(client, other)

    assert_scim_error(client.get("/scim/v2/Users"), 401)
    assert_scim_error(
        client.get(
            "/scim/v2/Users", headers={"Authorization": "Basic abc"}
        ),
        401,
    )
    assert_scim_error(
        client.get("/scim/v2/Users", headers=scim_headers("scim_bad")), 401
    )
    assert_scim_error(
        client.get(
            "/scim/v2/ServiceProviderConfig", headers=scim_headers("scim_bad")
        ),
        401,
    )

    config = client.get(
        "/scim/v2/ServiceProviderConfig", headers=scim_headers(token)
    )
    assert config.status_code == 200, config.text
    assert config.headers["content-type"].startswith(SCIM_JSON)
    body = config.json()
    assert body["schemas"] == [SCHEMA_SERVICE_PROVIDER]
    assert body["patch"]["supported"] is True
    assert body["filter"]["supported"] is True
    assert body["bulk"]["supported"] is False
    assert body["authenticationSchemes"][0]["type"] == "oauthbearertoken"
    assert body["meta"]["resourceType"] == "ServiceProviderConfig"

    created = client.post(
        "/scim/v2/Users",
        headers=scim_headers(token),
        json={
            "schemas": [SCHEMA_USER],
            "userName": "alice@example.com",
            "displayName": "Alice",
        },
    )
    assert created.status_code == 201, created.text
    assert created.headers["content-type"].startswith(SCIM_JSON)
    user_id = created.json()["id"]

    # The other tenant's token cannot see or modify this user (its list only
    # contains its own registered administrator).
    listed = client.get(
        "/scim/v2/Users", headers=scim_headers(other_token)
    ).json()
    assert all(item["id"] != user_id for item in listed["Resources"])
    assert listed["totalResults"] == 1
    assert_scim_error(
        client.get(
            f"/scim/v2/Users/{user_id}", headers=scim_headers(other_token)
        ),
        404,
    )
    assert_scim_error(
        client.delete(
            f"/scim/v2/Users/{user_id}", headers=scim_headers(other_token)
        ),
        404,
    )


def test_scim_users_create_filter_and_paginate(client, db):
    env = setup_school(client, db, "users")
    token = issue_token(client, env)
    headers = scim_headers(token)

    first = client.post(
        "/scim/v2/Users",
        headers=headers,
        json={
            "schemas": [SCHEMA_USER, ROLE_EXTENSION],
            "userName": "Alice.Teacher@Example.com",
            "name": {"givenName": "Alice", "familyName": "Teacher"},
            "emails": [
                {"value": "secondary@example.com", "primary": False},
                {"value": "alice@example.com", "primary": True},
            ],
            ROLE_EXTENSION: {"role": "teacher"},
            "active": True,
        },
    )
    assert first.status_code == 201, first.text
    alice = first.json()
    assert alice["schemas"][0] == SCHEMA_USER
    assert ROLE_EXTENSION in alice["schemas"]
    assert alice["userName"] == "alice.teacher@example.com"
    assert alice["name"]["formatted"] == "Alice Teacher"
    assert alice["displayName"] == "Alice Teacher"
    assert alice["active"] is True
    assert alice["roles"][0]["value"] == "teacher"
    assert alice[ROLE_EXTENSION]["role"] == "teacher"
    assert alice["meta"]["resourceType"] == "User"
    assert first.headers["location"].endswith(f"/Users/{alice['id']}")

    membership = db.query(Membership).filter_by(
        tenant_id=env["tenant_id"], user_id=alice["id"]
    ).one()
    assert membership.role == "teacher"
    assert membership.status == "active"
    role_names = [
        row[0]
        for row in db.query(Role.name)
        .join(UserRole, UserRole.role_id == Role.id)
        .filter(
            UserRole.tenant_id == env["tenant_id"],
            UserRole.user_id == alice["id"],
        )
        .all()
    ]
    assert role_names == ["teacher"]

    # roles[0] is accepted as the primary role; default is student.
    bob = client.post(
        "/scim/v2/Users",
        headers=headers,
        json={
            "userName": "bob@example.com",
            "displayName": "Bob Parent",
            "roles": [{"value": "parent", "primary": True}],
        },
    )
    assert bob.status_code == 201, bob.text
    assert bob.json()[ROLE_EXTENSION]["role"] == "parent"
    assert GUARDIAN_EXTENSION in bob.json()["schemas"]
    assert bob.json()[GUARDIAN_EXTENSION]["students"] == []

    carol = client.post(
        "/scim/v2/Users",
        headers=headers,
        json={"userName": "carol@example.com", "displayName": "Carol Student"},
    )
    assert carol.status_code == 201, carol.text
    assert carol.json()[ROLE_EXTENSION]["role"] == "student"

    inactive = client.post(
        "/scim/v2/Users",
        headers=headers,
        json={
            "userName": "dave@example.com",
            "displayName": "Dave Inactive",
            "active": False,
        },
    )
    assert inactive.status_code == 201, inactive.text
    assert inactive.json()["active"] is False
    assert db.query(Membership).filter_by(
        tenant_id=env["tenant_id"], user_id=inactive.json()["id"]
    ).one().status == "inactive"

    # Validation failures.
    assert_scim_error(
        client.post(
            "/scim/v2/Users",
            headers=headers,
            json={
                "userName": "boss@example.com",
                "roles": [{"value": "school_admin"}],
            },
        ),
        400,
        "invalidValue",
    )
    assert_scim_error(
        client.post(
            "/scim/v2/Users",
            headers=headers,
            json={
                "userName": "boss2@example.com",
                ROLE_EXTENSION: {"role": "school_admin"},
            },
        ),
        400,
        "invalidValue",
    )
    assert_scim_error(
        client.post(
            "/scim/v2/Users",
            headers=headers,
            json={"userName": "not-an-email"},
        ),
        400,
        "invalidValue",
    )
    assert_scim_error(
        client.post(
            "/scim/v2/Users",
            headers=headers,
            json={"displayName": "No Email"},
        ),
        400,
        "invalidValue",
    )
    assert_scim_error(
        client.post(
            "/scim/v2/Users",
            headers=headers,
            json={"userName": "ALICE.TEACHER@example.com"},
        ),
        409,
        "uniqueness",
    )

    # The school admin cannot be changed into another role through SCIM, and
    # no SCIM user can be assigned school_admin.
    admin_user = db.query(User).filter_by(
        email="scim-users@example.com"
    ).one()
    assert_scim_error(
        client.patch(
            f"/scim/v2/Users/{admin_user.id}",
            headers=headers,
            json={
                "schemas": [SCHEMA_PATCH],
                "Operations": [
                    {
                        "op": "replace",
                        "path": ROLE_EXTENSION,
                        "value": {"role": "teacher"},
                    }
                ],
            },
        ),
        403,
    )

    # Filters.
    def user_names(filter_expression):
        response = client.get(
            "/scim/v2/Users",
            params={"filter": filter_expression},
            headers=headers,
        )
        assert response.status_code == 200, response.text
        assert response.headers["content-type"].startswith(SCIM_JSON)
        body = response.json()
        assert body["schemas"] == [SCHEMA_LIST]
        assert body["totalResults"] == len(body["Resources"])
        return [item["userName"] for item in body["Resources"]]

    assert user_names('userName eq "ALICE.TEACHER@example.com"') == [
        "alice.teacher@example.com"
    ]
    assert user_names('emails.value co "CAROL"') == ["carol@example.com"]
    assert user_names('displayName sw "Bob"') == ["bob@example.com"]
    assert user_names("active eq true") == [
        "alice.teacher@example.com",
        "bob@example.com",
        "carol@example.com",
        "scim-users@example.com",
    ]
    assert user_names("active eq false") == ["dave@example.com"]
    assert user_names("active ne true") == ["dave@example.com"]
    assert user_names(f'id eq "{alice["id"]}"') == [
        "alice.teacher@example.com"
    ]
    assert user_names("userName pr") == [
        "alice.teacher@example.com",
        "bob@example.com",
        "carol@example.com",
        "dave@example.com",
        "scim-users@example.com",
    ]
    assert_scim_error(
        client.get(
            "/scim/v2/Users",
            params={"filter": 'unknown eq "x"'},
            headers=headers,
        ),
        400,
        "invalidFilter",
    )
    assert_scim_error(
        client.get(
            "/scim/v2/Users",
            params={"filter": 'userName eq "a@example.com" and active eq true'},
            headers=headers,
        ),
        400,
        "invalidFilter",
    )
    assert_scim_error(
        client.get(
            "/scim/v2/Users", params={"startIndex": 0}, headers=headers
        ),
        400,
        "invalidValue",
    )
    assert_scim_error(
        client.get("/scim/v2/Users", params={"count": -1}, headers=headers),
        400,
        "invalidValue",
    )
    assert_scim_error(
        client.get("/scim/v2/Users", params={"count": "abc"}, headers=headers),
        400,
        "invalidValue",
    )

    # Pagination.
    page = client.get(
        "/scim/v2/Users",
        params={"startIndex": 2, "count": 2},
        headers=headers,
    ).json()
    assert page["totalResults"] == 5
    assert page["startIndex"] == 2
    assert page["itemsPerPage"] == 2
    assert [item["userName"] for item in page["Resources"]] == [
        "bob@example.com",
        "carol@example.com",
    ]
    beyond = client.get(
        "/scim/v2/Users",
        params={"startIndex": 10, "count": 2},
        headers=headers,
    ).json()
    assert beyond["totalResults"] == 5
    assert beyond["Resources"] == []
    assert beyond["itemsPerPage"] == 0

    # Every creation is audited without any token value.
    audits = db.query(AuditLog).filter_by(
        tenant_id=env["tenant_id"], action="scim.user_created"
    ).all()
    assert len(audits) == 4
    assert all(item.actor_id is None for item in audits)
    assert all(item.metadata_json["via"] == "scim" for item in audits)
    assert token not in str([item.metadata_json for item in audits])

    # Plan limits are enforced for staff roles.
    env_limit = setup_school(client, db, "users-limit")
    limit_token = issue_token(client, env_limit)
    original = scim_routes.plan_limit_error
    scim_routes.plan_limit_error = lambda _db, _tenant, _kind: "Staff limit reached"
    try:
        limited = client.post(
            "/scim/v2/Users",
            headers=scim_headers(limit_token),
            json={"userName": "limited@example.com", "roles": [{"value": "teacher"}]},
        )
    finally:
        scim_routes.plan_limit_error = original
    assert_scim_error(limited, 402)


def test_scim_users_patch_put_deactivate_and_delete(client, db):
    env = setup_school(client, db, "mutate")
    token = issue_token(client, env)
    headers = scim_headers(token)

    created = client.post(
        "/scim/v2/Users",
        headers=headers,
        json={
            "userName": "mutable@example.com",
            "displayName": "Mutable User",
            "roles": [{"value": "teacher"}],
        },
    ).json()
    user_id = created["id"]
    other = client.post(
        "/scim/v2/Users",
        headers=headers,
        json={
            "userName": "taken@example.com",
            "displayName": "Taken Email",
        },
    ).json()

    # Deactivate via PATCH.
    patched = client.patch(
        f"/scim/v2/Users/{user_id}",
        headers=headers,
        json={
            "schemas": [SCHEMA_PATCH],
            "Operations": [{"op": "replace", "path": "active", "value": False}],
        },
    )
    assert patched.status_code == 200, patched.text
    assert patched.json()["active"] is False
    membership = db.query(Membership).filter_by(
        tenant_id=env["tenant_id"], user_id=user_id
    ).one()
    assert membership.status == "inactive"
    assert db.query(AuditLog).filter_by(
        tenant_id=env["tenant_id"],
        action="scim.user_deactivated",
        resource_id=user_id,
    ).count() == 1

    # Reactivate.
    reactivated = client.patch(
        f"/scim/v2/Users/{user_id}",
        headers=headers,
        json={
            "schemas": [SCHEMA_PATCH],
            "Operations": [{"op": "replace", "path": "active", "value": True}],
        },
    )
    assert reactivated.status_code == 200, reactivated.text
    assert reactivated.json()["active"] is True
    assert db.query(AuditLog).filter_by(
        tenant_id=env["tenant_id"],
        action="scim.user_reactivated",
        resource_id=user_id,
    ).count() == 1

    # Name, email and role changes.
    updated = client.patch(
        f"/scim/v2/Users/{user_id}",
        headers=headers,
        json={
            "schemas": [SCHEMA_PATCH],
            "Operations": [
                {"op": "replace", "path": "name.formatted", "value": "Renamed User"},
                {
                    "op": "replace",
                    "path": "userName",
                    "value": "renamed@example.com",
                },
                {
                    "op": "replace",
                    "path": "roles",
                    "value": [{"value": "accountant"}],
                },
            ],
        },
    )
    assert updated.status_code == 200, updated.text
    body = updated.json()
    assert body["displayName"] == "Renamed User"
    assert body["userName"] == "renamed@example.com"
    assert body[ROLE_EXTENSION]["role"] == "accountant"
    membership = db.query(Membership).filter_by(
        tenant_id=env["tenant_id"], user_id=user_id
    ).one()
    assert membership.role == "accountant"
    role_names = [
        row[0]
        for row in db.query(Role.name)
        .join(UserRole, UserRole.role_id == Role.id)
        .filter(
            UserRole.tenant_id == env["tenant_id"],
            UserRole.user_id == user_id,
        )
        .all()
    ]
    assert role_names == ["accountant"]

    # Extension-based role change and no-path PATCH object.
    ext = client.patch(
        f"/scim/v2/Users/{user_id}",
        headers=headers,
        json={
            "schemas": [SCHEMA_PATCH],
            "Operations": [
                {
                    "op": "replace",
                    "value": {ROLE_EXTENSION: {"role": "receptionist"}},
                }
            ],
        },
    )
    assert ext.status_code == 200, ext.text
    assert ext.json()[ROLE_EXTENSION]["role"] == "receptionist"

    # Invalid PATCH requests.
    assert_scim_error(
        client.patch(
            f"/scim/v2/Users/{user_id}",
            headers=headers,
            json={"Operations": [{"op": "replace", "path": "active", "value": False}]},
        ),
        400,
        "invalidSyntax",
    )
    assert_scim_error(
        client.patch(
            f"/scim/v2/Users/{user_id}",
            headers=headers,
            json={"schemas": [SCHEMA_PATCH], "Operations": []},
        ),
        400,
        "invalidSyntax",
    )
    assert_scim_error(
        client.patch(
            f"/scim/v2/Users/{user_id}",
            headers=headers,
            json={
                "schemas": [SCHEMA_PATCH],
                "Operations": [{"op": "bogus", "path": "active", "value": False}],
            },
        ),
        400,
        "invalidSyntax",
    )
    assert_scim_error(
        client.patch(
            f"/scim/v2/Users/{user_id}",
            headers=headers,
            json={
                "schemas": [SCHEMA_PATCH],
                "Operations": [
                    {"op": "replace", "path": "nickName", "value": "x"}
                ],
            },
        ),
        400,
        "invalidPath",
    )
    assert_scim_error(
        client.patch(
            f"/scim/v2/Users/{user_id}",
            headers=headers,
            json={
                "schemas": [SCHEMA_PATCH],
                "Operations": [
                    {"op": "remove", "path": "active"}
                ],
            },
        ),
        400,
        "invalidPath",
    )
    assert_scim_error(
        client.patch(
            f"/scim/v2/Users/{user_id}",
            headers=headers,
            json={
                "schemas": [SCHEMA_PATCH],
                "Operations": [
                    {"op": "replace", "path": "userName", "value": "taken@example.com"}
                ],
            },
        ),
        409,
        "uniqueness",
    )
    assert_scim_error(
        client.patch(
            f"/scim/v2/Users/{user_id}",
            headers=headers,
            json={
                "schemas": [SCHEMA_PATCH],
                "Operations": [
                    {"op": "replace", "path": "active", "value": "maybe"}
                ],
            },
        ),
        400,
        "invalidValue",
    )

    # PUT replaces provided attributes.
    replaced = client.put(
        f"/scim/v2/Users/{user_id}",
        headers=headers,
        json={
            "schemas": [SCHEMA_USER],
            "userName": "put.user@example.com",
            "name": {"formatted": "Put User"},
            "active": True,
            ROLE_EXTENSION: {"role": "teacher"},
        },
    )
    assert replaced.status_code == 200, replaced.text
    assert replaced.json()["userName"] == "put.user@example.com"
    assert replaced.json()["displayName"] == "Put User"
    assert replaced.json()[ROLE_EXTENSION]["role"] == "teacher"
    assert_scim_error(
        client.put(
            "/scim/v2/Users/does-not-exist",
            headers=headers,
            json={"userName": "x@example.com"},
        ),
        404,
    )
    assert_scim_error(
        client.get("/scim/v2/Users/does-not-exist", headers=headers), 404
    )
    assert_scim_error(
        client.put(
            f"/scim/v2/Users/{other['id']}",
            headers=headers,
            json={
                "userName": "taken2@example.com",
                "roles": [{"value": "school_admin"}],
            },
        ),
        400,
        "invalidValue",
    )

    # DELETE deactivates and never hard-deletes the user or history.
    deleted = client.delete(f"/scim/v2/Users/{user_id}", headers=headers)
    assert deleted.status_code == 204
    assert deleted.content == b""
    assert db.query(User).filter_by(id=user_id).first() is not None
    assert db.query(Membership).filter_by(
        tenant_id=env["tenant_id"], user_id=user_id
    ).one().status == "inactive"
    fetched = client.get(f"/scim/v2/Users/{user_id}", headers=headers).json()
    assert fetched["active"] is False
    # Idempotent repeat and unknown user.
    assert client.delete(
        f"/scim/v2/Users/{user_id}", headers=headers
    ).status_code == 204
    assert_scim_error(
        client.delete("/scim/v2/Users/unknown", headers=headers), 404
    )
    assert db.query(AuditLog).filter_by(
        tenant_id=env["tenant_id"],
        action="scim.user_deactivated",
        resource_id=user_id,
    ).count() == 2


def test_scim_guardian_links(client, db):
    env = setup_school(client, db, "guardian")
    other = setup_school(client, db, "guardian-other")
    token = issue_token(client, env)
    headers = scim_headers(token)

    student_a = Student(
        tenant_id=env["tenant_id"],
        admission_number="ADM-001",
        full_name="Student A",
    )
    student_b = Student(
        tenant_id=env["tenant_id"],
        admission_number="ADM-002",
        full_name="Student B",
    )
    foreign_student = Student(
        tenant_id=other["tenant_id"],
        admission_number="ADM-999",
        full_name="Foreign Student",
    )
    db.add_all([student_a, student_b, foreign_student])
    db.commit()

    parent = client.post(
        "/scim/v2/Users",
        headers=headers,
        json={
            "userName": "parent@example.com",
            "displayName": "Parent One",
            "roles": [{"value": "parent"}],
            GUARDIAN_EXTENSION: {"students": ["ADM-001", student_b.id]},
        },
    )
    assert parent.status_code == 201, parent.text
    parent_id = parent.json()["id"]
    assert parent.json()[GUARDIAN_EXTENSION]["students"] == sorted(
        [student_a.id, student_b.id]
    )
    links = db.query(ParentStudentLink).filter_by(
        tenant_id=env["tenant_id"], parent_user_id=parent_id
    ).all()
    assert len(links) == 2
    assert all(link.verification_status == "verified" for link in links)
    assert db.query(AuditLog).filter_by(
        tenant_id=env["tenant_id"], action="scim.guardian_links_updated"
    ).count() == 1

    # Replacing the list revokes removed links without deleting the rows.
    updated = client.patch(
        f"/scim/v2/Users/{parent_id}",
        headers=headers,
        json={
            "schemas": [SCHEMA_PATCH],
            "Operations": [
                {
                    "op": "replace",
                    "path": GUARDIAN_EXTENSION,
                    "value": {"students": ["ADM-002"]},
                }
            ],
        },
    )
    assert updated.status_code == 200, updated.text
    assert updated.json()[GUARDIAN_EXTENSION]["students"] == [student_b.id]
    links = {
        link.student_id: link
        for link in db.query(ParentStudentLink)
        .filter_by(tenant_id=env["tenant_id"], parent_user_id=parent_id)
        .all()
    }
    assert len(links) == 2
    assert links[student_a.id].verification_status == "revoked"
    assert links[student_b.id].verification_status == "verified"

    # Removing the extension revokes all remaining links.
    cleared = client.patch(
        f"/scim/v2/Users/{parent_id}",
        headers=headers,
        json={
            "schemas": [SCHEMA_PATCH],
            "Operations": [
                {"op": "remove", "path": GUARDIAN_EXTENSION}
            ],
        },
    )
    assert cleared.status_code == 200, cleared.text
    assert cleared.json()[GUARDIAN_EXTENSION]["students"] == []
    assert db.query(ParentStudentLink).filter_by(
        tenant_id=env["tenant_id"], parent_user_id=parent_id
    ).filter(ParentStudentLink.verification_status != "revoked").count() == 0

    # Validation rules.
    assert_scim_error(
        client.post(
            "/scim/v2/Users",
            headers=headers,
            json={
                "userName": "parent-unknown@example.com",
                "roles": [{"value": "parent"}],
                GUARDIAN_EXTENSION: {"students": ["NOPE"]},
            },
        ),
        400,
        "invalidValue",
    )
    assert_scim_error(
        client.post(
            "/scim/v2/Users",
            headers=headers,
            json={
                "userName": "parent-foreign@example.com",
                "roles": [{"value": "parent"}],
                GUARDIAN_EXTENSION: {"students": ["ADM-999"]},
            },
        ),
        400,
        "invalidValue",
    )
    assert_scim_error(
        client.post(
            "/scim/v2/Users",
            headers=headers,
            json={
                "userName": "teacher-guardian@example.com",
                "roles": [{"value": "teacher"}],
                GUARDIAN_EXTENSION: {"students": ["ADM-001"]},
            },
        ),
        400,
        "invalidValue",
    )
    teacher = client.post(
        "/scim/v2/Users",
        headers=headers,
        json={
            "userName": "teacher-no-guardian@example.com",
            "roles": [{"value": "teacher"}],
        },
    ).json()
    assert_scim_error(
        client.patch(
            f"/scim/v2/Users/{teacher['id']}",
            headers=headers,
            json={
                "schemas": [SCHEMA_PATCH],
                "Operations": [
                    {
                        "op": "replace",
                        "path": GUARDIAN_EXTENSION,
                        "value": {"students": ["ADM-001"]},
                    }
                ],
            },
        ),
        400,
        "invalidValue",
    )

    # Changing a parent to another role keeps the user valid; the guardian
    # extension is then hidden.
    changed = client.patch(
        f"/scim/v2/Users/{parent_id}",
        headers=headers,
        json={
            "schemas": [SCHEMA_PATCH],
            "Operations": [
                {"op": "replace", "path": "roles", "value": [{"value": "teacher"}]}
            ],
        },
    )
    assert changed.status_code == 200, changed.text
    assert GUARDIAN_EXTENSION not in changed.json()


def test_scim_groups_map_to_roles(client, db):
    env = setup_school(client, db, "groups")
    other = setup_school(client, db, "groups-other")
    token = issue_token(client, env)
    other_token = issue_token(client, other)
    headers = scim_headers(token)

    teacher = client.post(
        "/scim/v2/Users",
        headers=headers,
        json={
            "userName": "group-teacher@example.com",
            "displayName": "Group Teacher",
            "roles": [{"value": "teacher"}],
        },
    ).json()
    second = client.post(
        "/scim/v2/Users",
        headers=headers,
        json={
            "userName": "group-second@example.com",
            "displayName": "Group Second",
            "roles": [{"value": "teacher"}],
        },
    ).json()

    created = client.post(
        "/scim/v2/Groups",
        headers=headers,
        json={
            "schemas": [SCHEMA_GROUP],
            "displayName": "Math Teachers",
            "members": [{"value": teacher["id"]}],
        },
    )
    assert created.status_code == 201, created.text
    assert created.headers["content-type"].startswith(SCIM_JSON)
    assert created.headers["location"].endswith(f"/Groups/{created.json()['id']}")
    group = created.json()
    assert group["schemas"] == [SCHEMA_GROUP]
    assert group["displayName"] == "math_teachers"
    assert [member["value"] for member in group["members"]] == [teacher["id"]]
    assert group["members"][0]["$ref"].endswith(f"/Users/{teacher['id']}")
    assert group["meta"]["resourceType"] == "Group"
    group_id = group["id"]

    role = db.query(Role).filter_by(
        id=group_id, tenant_id=env["tenant_id"]
    ).one()
    assert role.name == "math_teachers"
    assert role.is_system is False
    assert db.query(UserRole).filter_by(
        tenant_id=env["tenant_id"], role_id=group_id
    ).count() == 1
    assert db.query(AuditLog).filter_by(
        tenant_id=env["tenant_id"], action="scim.group_created"
    ).count() == 1

    # Duplicate displayName (normalised) and invalid values.
    assert_scim_error(
        client.post(
            "/scim/v2/Groups",
            headers=headers,
            json={"displayName": "MATH teachers"},
        ),
        409,
        "uniqueness",
    )
    assert_scim_error(
        client.post(
            "/scim/v2/Groups", headers=headers, json={"displayName": " "}
        ),
        400,
        "invalidValue",
    )
    assert_scim_error(
        client.post(
            "/scim/v2/Groups",
            headers=headers,
            json={"displayName": "x"},
        ),
        400,
        "invalidValue",
    )
    assert_scim_error(
        client.post(
            "/scim/v2/Groups",
            headers=headers,
            json={
                "displayName": "bad_members",
                "members": [{"value": "missing-user"}],
            },
        ),
        400,
        "invalidValue",
    )

    # GET and filter/pagination.
    fetched = client.get(f"/scim/v2/Groups/{group_id}", headers=headers)
    assert fetched.status_code == 200
    assert fetched.json()["displayName"] == "math_teachers"
    filtered = client.get(
        "/scim/v2/Groups",
        params={"filter": 'displayName eq "math_teachers"'},
        headers=headers,
    ).json()
    assert filtered["schemas"] == [SCHEMA_LIST]
    assert filtered["totalResults"] == 1
    assert filtered["Resources"][0]["id"] == group_id
    contains = client.get(
        "/scim/v2/Groups",
        params={"filter": 'displayName co "math"'},
        headers=headers,
    )
    assert contains.status_code == 200, contains.text
    assert contains.json()["totalResults"] == 1
    assert_scim_error(
        client.get(
            "/scim/v2/Groups",
            params={"filter": 'displayName eq "math_teachers" and id pr'},
            headers=headers,
        ),
        400,
        "invalidFilter",
    )
    page = client.get(
        "/scim/v2/Groups",
        params={"startIndex": 1, "count": 1},
        headers=headers,
    ).json()
    assert page["itemsPerPage"] == 1
    assert page["totalResults"] >= 1

    # Cross-tenant access is hidden.
    assert_scim_error(
        client.get(f"/scim/v2/Groups/{group_id}", headers=scim_headers(other_token)),
        404,
    )

    # Add and remove members via PATCH, including member path filter syntax.
    added = client.patch(
        f"/scim/v2/Groups/{group_id}",
        headers=headers,
        json={
            "schemas": [SCHEMA_PATCH],
            "Operations": [
                {
                    "op": "add",
                    "path": "members",
                    "value": [{"value": second["id"]}],
                }
            ],
        },
    )
    assert added.status_code == 200, added.text
    assert {m["value"] for m in added.json()["members"]} == {
        teacher["id"],
        second["id"],
    }
    removed = client.patch(
        f"/scim/v2/Groups/{group_id}",
        headers=headers,
        json={
            "schemas": [SCHEMA_PATCH],
            "Operations": [
                {
                    "op": "remove",
                    "path": f'members[value eq "{teacher["id"]}"]',
                }
            ],
        },
    )
    assert removed.status_code == 200, removed.text
    assert [m["value"] for m in removed.json()["members"]] == [second["id"]]

    # Replace members through PATCH and PUT.
    replaced = client.put(
        f"/scim/v2/Groups/{group_id}",
        headers=headers,
        json={
            "schemas": [SCHEMA_GROUP],
            "displayName": "Physics Teachers",
            "members": [{"value": teacher["id"]}],
        },
    )
    assert replaced.status_code == 200, replaced.text
    assert replaced.json()["displayName"] == "physics_teachers"
    assert [m["value"] for m in replaced.json()["members"]] == [teacher["id"]]
    assert db.query(AuditLog).filter_by(
        tenant_id=env["tenant_id"], action="scim.group_updated"
    ).count() >= 3

    # Remove all members then delete the custom group.
    emptied = client.patch(
        f"/scim/v2/Groups/{group_id}",
        headers=headers,
        json={
            "schemas": [SCHEMA_PATCH],
            "Operations": [
                {"op": "remove", "path": "members", "value": None}
            ],
        },
    )
    assert emptied.status_code == 200, emptied.text
    assert emptied.json()["members"] == []
    deleted = client.delete(f"/scim/v2/Groups/{group_id}", headers=headers)
    assert deleted.status_code == 204
    assert db.query(Role).filter_by(id=group_id).first() is None
    assert db.query(AuditLog).filter_by(
        tenant_id=env["tenant_id"], action="scim.group_deleted"
    ).count() == 1
    assert_scim_error(
        client.delete(f"/scim/v2/Groups/{group_id}", headers=headers), 404
    )

    # A group with members cannot be deleted.
    with_members = client.post(
        "/scim/v2/Groups",
        headers=headers,
        json={
            "displayName": "Busy Group",
            "members": [{"value": teacher["id"]}],
        },
    ).json()
    assert_scim_error(
        client.delete(
            f"/scim/v2/Groups/{with_members['id']}", headers=headers
        ),
        409,
    )

    # System roles: cannot be renamed or deleted; school_admin is read-only.
    system_role = (
        db.query(Role)
        .filter_by(tenant_id=env["tenant_id"], name="teacher", is_system=True)
        .one()
    )
    assert_scim_error(
        client.patch(
            f"/scim/v2/Groups/{system_role.id}",
            headers=headers,
            json={
                "schemas": [SCHEMA_PATCH],
                "Operations": [
                    {"op": "replace", "path": "displayName", "value": "educators"}
                ],
            },
        ),
        403,
    )
    assert_scim_error(
        client.delete(f"/scim/v2/Groups/{system_role.id}", headers=headers), 403
    )
    school_admin_role = (
        db.query(Role)
        .filter_by(tenant_id=env["tenant_id"], name="school_admin")
        .one()
    )
    assert_scim_error(
        client.patch(
            f"/scim/v2/Groups/{school_admin_role.id}",
            headers=headers,
            json={
                "schemas": [SCHEMA_PATCH],
                "Operations": [
                    {
                        "op": "add",
                        "path": "members",
                        "value": [{"value": teacher["id"]}],
                    }
                ],
            },
        ),
        403,
    )
    assert_scim_error(
        client.put(
            f"/scim/v2/Groups/{school_admin_role.id}",
            headers=headers,
            json={"displayName": "school_admin", "members": []},
        ),
        403,
    )

    # Unsupported group attributes and invalid operations.
    assert_scim_error(
        client.patch(
            f"/scim/v2/Groups/{with_members['id']}",
            headers=headers,
            json={
                "schemas": [SCHEMA_PATCH],
                "Operations": [
                    {"op": "replace", "path": "externalId", "value": "x"}
                ],
            },
        ),
        400,
        "invalidPath",
    )
    assert_scim_error(
        client.patch(
            f"/scim/v2/Groups/{with_members['id']}",
            headers=headers,
            json={"Operations": [{"op": "replace", "path": "displayName", "value": "x"}]},
        ),
        400,
        "invalidSyntax",
    )


def test_scim_ip_allowlist_enforced(client, db, monkeypatch):
    monkeypatch.setattr(settings, "trust_proxy_headers", True)
    env = setup_school(client, db, "ip")
    token = issue_token(client, env)

    # The allow-list must be enabled from an allowed address.
    enabled = client.put(
        "/api/v1/security/ip-allowlist",
        headers={**env["headers"], "X-Forwarded-For": ALLOWED},
        json={"enabled": True, "entries": [ALLOWED]},
    )
    assert enabled.status_code == 200, enabled.text

    allowed = client.get(
        "/scim/v2/Users",
        headers=scim_headers(token, **{"X-Forwarded-For": ALLOWED}),
    )
    assert allowed.status_code == 200, allowed.text

    blocked = client.get(
        "/scim/v2/Users",
        headers=scim_headers(token, **{"X-Forwarded-For": OTHER_IP}),
    )
    body = assert_scim_error(blocked, 403)
    assert "allow" in body["detail"].lower() or "address" in body["detail"].lower()

    # The other tenant (allow-list off) is not affected.
    other = setup_school(client, db, "ip-other")
    other_token = issue_token(client, other)
    assert client.get(
        "/scim/v2/Users",
        headers=scim_headers(other_token, **{"X-Forwarded-For": OTHER_IP}),
    ).status_code == 200


def test_scim_missing_migration_keeps_routes_alive(client, db):
    env = setup_school(client, db, "nomigration")
    db.execute(text("DROP TABLE tenant_scim_configs"))
    db.commit()

    assert client.get("/api/v1/settings", headers=env["headers"]).status_code == 200
    config = client.get("/api/v1/security/scim", headers=env["headers"])
    assert config.status_code == 200, config.text
    assert config.json()["available"] is False
    assert config.json()["enabled"] is False
    assert config.json()["has_token"] is False

    issue = client.post("/api/v1/security/scim/token", headers=env["headers"])
    assert issue.status_code == 503
    assert "migration 025" in issue.json()["detail"]
    revoke = client.delete("/api/v1/security/scim/token", headers=env["headers"])
    assert revoke.status_code == 503
    assert "migration 025" in revoke.json()["detail"]

    scim = client.get("/scim/v2/Users", headers=scim_headers("scim_anything"))
    body = assert_scim_error(scim, 503)
    assert "migration 025" in body["detail"]
