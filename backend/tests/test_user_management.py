import os

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

os.environ.setdefault("DATABASE_URL", "sqlite:///:memory:")

from app.core.security import create_access_token
from app.database import Base, get_db
from app.main import app
from app.modules.upgrade_models import AuditLog

engine = create_engine(
    "sqlite:///:memory:",
    connect_args={"check_same_thread": False},
    poolclass=StaticPool,
)
TestingSession = sessionmaker(bind=engine, autoflush=False, autocommit=False)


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
            "full_name": "User Admin",
            "school_name": school,
        },
    )
    assert response.status_code == 200, response.text
    return response.json()


def headers(token, tenant_id=None):
    data = {"Authorization": f"Bearer {token}"}
    if tenant_id:
        data["X-Tenant-Id"] = tenant_id
    return data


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


def setup_school(client, suffix):
    school = register(client, f"users-{suffix}@example.com", f"Users School {suffix}")
    return {
        "school": school,
        "admin_headers": headers(school["access_token"], school["tenant_id"]),
    }


def test_user_lifecycle_update_and_suspension(client, db):
    env = setup_school(client, "lifecycle")
    other = setup_school(client, "lifecycle-other")
    teacher = create_user(
        client, env["admin_headers"], "user-teacher@example.com", "teacher", "Teacher One"
    )

    listed = client.get(
        "/api/v1/users?include_inactive=true", headers=env["admin_headers"]
    )
    assert listed.status_code == 200
    assert {row["email"] for row in listed.json()} == {
        "users-lifecycle@example.com",
        "user-teacher@example.com",
    }

    renamed = client.patch(
        f"/api/v1/users/{teacher['id']}",
        headers=env["admin_headers"],
        json={"full_name": "Teacher Renamed", "role": "accountant"},
    )
    assert renamed.status_code == 200, renamed.text
    assert renamed.json()["full_name"] == "Teacher Renamed"
    assert renamed.json()["role"] == "accountant"

    suspended = client.patch(
        f"/api/v1/users/{teacher['id']}",
        headers=env["admin_headers"],
        json={"status": "suspended"},
    )
    assert suspended.status_code == 200, suspended.text
    assert suspended.json()["status"] == "suspended"
    active_emails = {
        row["email"]
        for row in client.get("/api/v1/users", headers=env["admin_headers"]).json()
    }
    assert active_emails == {"users-lifecycle@example.com"}
    suspended_headers = headers(
        create_access_token(teacher["id"]), env["school"]["tenant_id"]
    )
    assert client.get("/api/v1/auth/me", headers=suspended_headers).status_code == 403

    restored = client.patch(
        f"/api/v1/users/{teacher['id']}",
        headers=env["admin_headers"],
        json={"status": "active"},
    )
    assert restored.status_code == 200
    assert client.get("/api/v1/auth/me", headers=suspended_headers).status_code == 200

    archived = client.patch(
        f"/api/v1/users/{teacher['id']}",
        headers=env["admin_headers"],
        json={"status": "archived"},
    )
    assert archived.status_code == 200
    assert archived.json()["status"] == "archived"

    assert client.patch(
        f"/api/v1/users/{teacher['id']}",
        headers=other["admin_headers"],
        json={"status": "active"},
    ).status_code == 404
    assert db.query(AuditLog).filter(AuditLog.action == "user.updated").count() >= 3


def test_user_management_permissions_and_self_protection(client, db):
    env = setup_school(client, "permissions")
    me = client.get("/api/v1/auth/me", headers=env["admin_headers"]).json()
    admin_id = me["id"]
    teacher = create_user(
        client, env["admin_headers"], "user-perm-teacher@example.com", "teacher", "Teacher One"
    )
    teacher_headers = headers(
        create_access_token(teacher["id"]), env["school"]["tenant_id"]
    )

    assert client.patch(
        f"/api/v1/users/{teacher['id']}",
        headers=teacher_headers,
        json={"full_name": "Nope"},
    ).status_code == 403
    assert client.post(
        "/api/v1/users/import",
        headers=teacher_headers,
        json={"rows": [{
            "email": "nope@example.com",
            "full_name": "Nope",
            "role": "teacher",
            "password": "SecurePassword123!",
        }]},
    ).status_code == 403
    assert client.patch(
        f"/api/v1/users/{admin_id}",
        headers=env["admin_headers"],
        json={"status": "archived"},
    ).status_code == 409
    assert client.patch(
        f"/api/v1/users/{admin_id}",
        headers=env["admin_headers"],
        json={"role": "teacher"},
    ).status_code == 409
    own_name = client.patch(
        f"/api/v1/users/{admin_id}",
        headers=env["admin_headers"],
        json={"full_name": "Renamed Admin"},
    )
    assert own_name.status_code == 200
    assert own_name.json()["full_name"] == "Renamed Admin"
    assert client.patch(
        "/api/v1/users/missing-user",
        headers=env["admin_headers"],
        json={"full_name": "Missing"},
    ).status_code == 404


def test_user_csv_import_reports_rows_and_is_tenant_scoped(client, db):
    env = setup_school(client, "import")
    other = setup_school(client, "import-other")

    response = client.post(
        "/api/v1/users/import",
        headers=env["admin_headers"],
        json={
            "rows": [
                {
                    "email": "import-one@example.com",
                    "full_name": "Import One",
                    "role": "teacher",
                    "password": "SecurePassword123!",
                },
                {
                    "email": "import-two@example.com",
                    "full_name": "Import Two",
                    "role": "parent",
                    "password": "SecurePassword123!",
                },
                {
                    "email": "import-one@example.com",
                    "full_name": "Duplicate Row",
                    "role": "teacher",
                    "password": "SecurePassword123!",
                },
                {
                    "email": "users-import@example.com",
                    "full_name": "Existing Admin",
                    "role": "teacher",
                    "password": "SecurePassword123!",
                },
            ]
        },
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["created"] == 2
    assert body["failed"] == 2
    assert [row["status"] for row in body["results"]] == [
        "created",
        "created",
        "failed",
        "failed",
    ]
    assert "Duplicate email" in body["results"][2]["error"]
    assert "already registered" in body["results"][3]["error"]

    rows = client.get(
        "/api/v1/users?include_inactive=true", headers=env["admin_headers"]
    ).json()
    assert {
        "import-one@example.com",
        "import-two@example.com",
    }.issubset({row["email"] for row in rows})
    roles = {row["email"]: row["role"] for row in rows}
    assert roles["import-one@example.com"] == "teacher"
    assert roles["import-two@example.com"] == "parent"

    other_rows = client.get(
        "/api/v1/users?include_inactive=true", headers=other["admin_headers"]
    ).json()
    assert [row["email"] for row in other_rows] == ["users-import-other@example.com"]
    assert client.post(
        "/api/v1/users/import",
        headers=env["admin_headers"],
        json={"rows": []},
    ).status_code == 422
    assert db.query(AuditLog).filter(AuditLog.action == "users.imported").count() == 1
