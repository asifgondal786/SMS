import os
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

os.environ.setdefault("DATABASE_URL", "sqlite:///:memory:")

from app.core.security import create_access_token
from app.database import Base, get_db
from app.main import app
from app.modules.upgrade_models import AuditLog, DelegatedPermission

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
    school = register(client, f"delegation-{suffix}@example.com", f"Delegation School {suffix}")
    return {
        "school": school,
        "admin_headers": headers(school["access_token"], school["tenant_id"]),
    }


def test_delegation_grant_effect_and_revoke(client, db):
    env = setup_school(client, "main")
    other = setup_school(client, "other-school")
    receptionist = create_user(
        client, env["admin_headers"], "delegation-desk@example.com",
        "receptionist", "Front Desk",
    )
    parent = create_user(
        client, env["admin_headers"], "delegation-parent@example.com",
        "parent", "Delegation Parent",
    )
    other_user = create_user(
        client, other["admin_headers"], "delegation-other-user@example.com",
        "teacher", "Other Teacher",
    )
    student = client.post(
        "/api/v1/students",
        headers=env["admin_headers"],
        json={
            "admission_number": "D-001",
            "full_name": "Delegation Student",
            "class_name": "Grade 5",
        },
    )
    assert student.status_code == 200, student.text
    student_id = student.json()["id"]
    desk_headers = headers(
        create_access_token(receptionist["id"]), env["school"]["tenant_id"]
    )
    link_payload = {"student_id": student_id, "parent_user_id": parent["id"]}

    assert client.get("/api/v1/delegations", headers=desk_headers).status_code == 403
    assert client.get(
        "/api/v1/access/permissions", headers=desk_headers
    ).status_code == 403
    assert client.post(
        "/api/v1/parent-links", headers=desk_headers, json=link_payload
    ).status_code == 403

    permissions = client.get(
        "/api/v1/access/permissions", headers=env["admin_headers"]
    )
    assert permissions.status_code == 200
    assert "parents.create" in {row["code"] for row in permissions.json()}

    future = (datetime.now(timezone.utc) + timedelta(days=2)).isoformat()
    granted = client.post(
        "/api/v1/delegations",
        headers=env["admin_headers"],
        json={
            "grantee_id": receptionist["id"],
            "permission_code": "parents.create",
            "scope_type": "school",
            "expires_at": future,
            "reason": "Front desk cover for guardian links",
        },
    )
    assert granted.status_code == 200, granted.text
    body = granted.json()
    assert body["status"] == "active"
    assert body["permission_code"] == "parents.create"
    assert body["reason"] == "Front desk cover for guardian links"
    assert body["grantee"]["email"] == "delegation-desk@example.com"

    mine = client.get("/api/v1/delegations/me", headers=desk_headers)
    assert mine.status_code == 200
    assert mine.json()["permissions"] == ["parents.create"]
    assert len(mine.json()["items"]) == 1

    created_link = client.post(
        "/api/v1/parent-links", headers=desk_headers, json=link_payload
    )
    assert created_link.status_code == 200, created_link.text

    duplicate = client.post(
        "/api/v1/delegations",
        headers=env["admin_headers"],
        json={
            "grantee_id": receptionist["id"],
            "permission_code": "parents.create",
            "reason": "Duplicate delegation",
        },
    )
    assert duplicate.status_code == 409
    assert client.post(
        "/api/v1/delegations",
        headers=env["admin_headers"],
        json={
            "grantee_id": receptionist["id"],
            "permission_code": "students.delete",
            "reason": "Unknown permission",
        },
    ).status_code == 422
    assert client.post(
        "/api/v1/delegations",
        headers=env["admin_headers"],
        json={
            "grantee_id": receptionist["id"],
            "permission_code": "parents.create",
            "expires_at": (
                datetime.now(timezone.utc) - timedelta(days=1)
            ).isoformat(),
            "reason": "Past expiry",
        },
    ).status_code == 422
    assert client.post(
        "/api/v1/delegations",
        headers=env["admin_headers"],
        json={
            "grantee_id": other_user["id"],
            "permission_code": "parents.create",
            "reason": "Cross tenant grantee",
        },
    ).status_code == 404

    listed = client.get("/api/v1/delegations", headers=env["admin_headers"])
    assert listed.status_code == 200
    assert listed.json()["total"] == 1

    revoked = client.post(
        f"/api/v1/delegations/{body['id']}/revoke",
        headers=env["admin_headers"],
    )
    assert revoked.status_code == 200, revoked.text
    assert revoked.json()["status"] == "revoked"
    assert client.post(
        f"/api/v1/delegations/{body['id']}/revoke",
        headers=env["admin_headers"],
    ).status_code == 409
    assert client.get(
        "/api/v1/delegations/me", headers=desk_headers
    ).json()["permissions"] == []
    assert client.post(
        "/api/v1/parent-links", headers=desk_headers, json=link_payload
    ).status_code == 403
    assert db.query(AuditLog).filter(
        AuditLog.action == "delegation.granted"
    ).count() == 1
    assert db.query(AuditLog).filter(
        AuditLog.action == "delegation.revoked"
    ).count() == 1


def test_delegation_expiry_is_enforced(client, db):
    env = setup_school(client, "expiry")
    teacher = create_user(
        client, env["admin_headers"], "delegation-expiry-teacher@example.com",
        "teacher", "Expiry Teacher",
    )
    other = create_user(
        client, env["admin_headers"], "delegation-expiry-other@example.com",
        "teacher", "Other Teacher",
    )
    teacher_headers = headers(
        create_access_token(teacher["id"]), env["school"]["tenant_id"]
    )
    admin_id = client.get(
        "/api/v1/auth/me", headers=env["admin_headers"]
    ).json()["id"]
    now = datetime.now(timezone.utc)
    db.add_all([
        DelegatedPermission(
            tenant_id=env["school"]["tenant_id"],
            grantor_id=admin_id,
            grantee_id=teacher["id"],
            permission_code="attendance.mark",
            scope_type="school",
            expires_at=(now - timedelta(days=1)).replace(tzinfo=None),
            reason="Expired attendance cover",
        ),
        DelegatedPermission(
            tenant_id=env["school"]["tenant_id"],
            grantor_id=admin_id,
            grantee_id=teacher["id"],
            permission_code="meetings.manage_slots",
            scope_type="school",
            expires_at=now + timedelta(days=3),
            reason="Active meeting cover",
        ),
        DelegatedPermission(
            tenant_id=env["school"]["tenant_id"],
            grantor_id=admin_id,
            grantee_id=other["id"],
            permission_code="parents.create",
            scope_type="school",
            expires_at=now + timedelta(days=3),
            reason="Other user delegation",
        ),
    ])
    db.commit()

    mine = client.get("/api/v1/delegations/me", headers=teacher_headers)
    assert mine.status_code == 200, mine.text
    assert mine.json()["permissions"] == ["meetings.manage_slots"]
    statuses = {
        item["permission_code"]: item["status"] for item in mine.json()["items"]
    }
    assert statuses == {
        "attendance.mark": "expired",
        "meetings.manage_slots": "active",
    }
    assert client.get(
        "/api/v1/delegations", headers=teacher_headers
    ).status_code == 403
