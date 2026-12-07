import os
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

TEST_DB = Path(__file__).with_name("test_guardian_links.db")
TEST_DB.unlink(missing_ok=True)
os.environ.setdefault("DATABASE_URL", "sqlite:///:memory:")

from app.core.security import create_access_token
from app.database import Base, get_db
from app.main import app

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
            "full_name": "Guardian Admin",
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


def create_student(client, admin_headers, admission_number, full_name):
    response = client.post(
        "/api/v1/students",
        headers=admin_headers,
        json={"admission_number": admission_number, "full_name": full_name},
    )
    assert response.status_code == 200, response.text
    return response.json()


def setup_school(client, suffix):
    school = register(client, f"guardian-{suffix}@example.com", f"Guardian School {suffix}")
    admin_headers = headers(school["access_token"], school["tenant_id"])
    teacher = create_user(
        client, admin_headers, f"guardian-teacher-{suffix}@example.com", "teacher", "Guardian Teacher"
    )
    parent = create_user(
        client, admin_headers, f"guardian-parent-{suffix}@example.com", "parent", "Guardian Parent"
    )
    other_parent = create_user(
        client,
        admin_headers,
        f"guardian-parent2-{suffix}@example.com",
        "parent",
        "Unlinked Parent",
    )
    student_user = create_user(
        client, admin_headers, f"guardian-student-{suffix}@example.com", "student", "Guardian Student"
    )
    classroom = client.post(
        "/api/v1/classes", headers=admin_headers, json={"name": "Grade 4", "section": "B"}
    )
    assert classroom.status_code == 200, classroom.text
    student = create_student(client, admin_headers, f"GDN-{suffix.upper()}-001", "Guardian Child")
    return {
        "school": school,
        "admin_headers": admin_headers,
        "teacher_headers": headers(create_access_token(teacher["id"]), school["tenant_id"]),
        "parent_headers": headers(create_access_token(parent["id"]), school["tenant_id"]),
        "other_parent_headers": headers(
            create_access_token(other_parent["id"]), school["tenant_id"]
        ),
        "student_headers": headers(
            create_access_token(student_user["id"]), school["tenant_id"]
        ),
        "parent": parent,
        "other_parent": other_parent,
        "student": student,
    }


def link_parent(client, admin_headers, parent_id, student_id, relationship="guardian"):
    return client.post(
        "/api/v1/parent-links",
        headers=admin_headers,
        json={
            "parent_user_id": parent_id,
            "student_id": student_id,
            "relationship_label": relationship,
        },
    )


def test_guardian_link_lifecycle_roles_and_tenant_isolation(client, db):
    env = setup_school(client, "lifecycle")
    other = setup_school(client, "other")

    parent_users = client.get(
        "/api/v1/users?role=parent", headers=env["admin_headers"]
    )
    assert parent_users.status_code == 200, parent_users.text
    assert {row["email"] for row in parent_users.json()} == {
        f"guardian-parent-lifecycle@example.com",
        "guardian-parent2-lifecycle@example.com",
    }
    assert all(row["role"] == "parent" for row in parent_users.json())
    assert client.get("/api/v1/users", headers=env["teacher_headers"]).status_code == 403
    assert client.get("/api/v1/users", headers=env["parent_headers"]).status_code == 403

    assert link_parent(
        client, env["parent_headers"], env["parent"]["id"], env["student"]["id"]
    ).status_code == 403

    created = link_parent(
        client, env["admin_headers"], env["parent"]["id"], env["student"]["id"]
    )
    assert created.status_code == 200, created.text
    link_id = created.json()["id"]
    assert created.json()["verification_status"] == "pending"
    assert link_parent(
        client, env["admin_headers"], env["parent"]["id"], env["student"]["id"]
    ).status_code == 409

    approved = client.post(
        f"/api/v1/parent-links/{link_id}/approve", headers=env["admin_headers"]
    )
    assert approved.status_code == 200
    assert approved.json()["verification_status"] == "verified"

    revoked = client.post(
        f"/api/v1/parent-links/{link_id}/revoke", headers=env["admin_headers"]
    )
    assert revoked.status_code == 200
    assert revoked.json()["verification_status"] == "revoked"
    assert client.post(
        f"/api/v1/parent-links/{link_id}/revoke", headers=env["admin_headers"]
    ).status_code == 409

    reactivated = link_parent(
        client, env["admin_headers"], env["parent"]["id"], env["student"]["id"]
    )
    assert reactivated.status_code == 200, reactivated.text
    assert reactivated.json()["id"] == link_id
    assert reactivated.json()["verification_status"] == "pending"

    rejected = client.post(
        f"/api/v1/parent-links/{link_id}/reject", headers=env["admin_headers"]
    )
    assert rejected.status_code == 200
    assert rejected.json()["verification_status"] == "rejected"
    assert client.post(
        f"/api/v1/parent-links/{link_id}/approve", headers=env["admin_headers"]
    ).status_code == 200
    assert client.post(
        f"/api/v1/parent-links/{link_id}/reject", headers=env["admin_headers"]
    ).status_code == 409

    staff_rows = client.get("/api/v1/parent-links", headers=env["teacher_headers"])
    assert staff_rows.status_code == 200
    assert len(staff_rows.json()) == 1
    row = staff_rows.json()[0]
    assert row["parent_email"] == "guardian-parent-lifecycle@example.com"
    assert row["student_admission_number"] == "GDN-LIFECYCLE-001"
    assert row["verification_status"] == "verified"

    parent_rows = client.get("/api/v1/parent-links", headers=env["parent_headers"])
    assert parent_rows.status_code == 200
    assert [row["student_id"] for row in parent_rows.json()] == [env["student"]["id"]]
    assert client.get(
        "/api/v1/parent-links", headers=env["other_parent_headers"]
    ).json() == []
    assert client.get(
        "/api/v1/parent-links", headers=env["student_headers"]
    ).status_code == 403

    assert client.post(
        f"/api/v1/parent-links/{link_id}/revoke", headers=other["admin_headers"]
    ).status_code == 404
    assert client.get(
        "/api/v1/parent-links", headers=other["admin_headers"]
    ).json() == []


def test_parent_portal_access_follows_link_verification(client, db):
    env = setup_school(client, "portal")
    student_id = env["student"]["id"]

    created = link_parent(
        client, env["admin_headers"], env["parent"]["id"], student_id
    )
    assert created.status_code == 200, created.text
    link_id = created.json()["id"]

    pending_roster = client.get("/api/v1/students", headers=env["parent_headers"])
    assert pending_roster.status_code == 200
    assert pending_roster.json() == []

    client.post(f"/api/v1/parent-links/{link_id}/approve", headers=env["admin_headers"])
    roster = client.get("/api/v1/students", headers=env["parent_headers"])
    assert roster.status_code == 200
    assert [row["id"] for row in roster.json()] == [student_id]
    assert client.get(
        f"/api/v1/students/{student_id}/invoices", headers=env["parent_headers"]
    ).status_code == 200

    client.post(f"/api/v1/parent-links/{link_id}/revoke", headers=env["admin_headers"])
    revoked_roster = client.get("/api/v1/students", headers=env["parent_headers"])
    assert revoked_roster.status_code == 200
    assert revoked_roster.json() == []
    assert client.get(
        f"/api/v1/students/{student_id}/invoices", headers=env["parent_headers"]
    ).status_code in (403, 404)
