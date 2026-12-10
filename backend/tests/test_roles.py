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
            "full_name": "Role Admin",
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
    school = register(client, f"roles-{suffix}@example.com", f"Roles School {suffix}")
    return {
        "school": school,
        "admin_headers": headers(school["access_token"], school["tenant_id"]),
    }


def test_custom_roles_matrix_assignment_and_audit(client, db):
    env = setup_school(client, "main")
    other = setup_school(client, "other")
    receptionist = create_user(
        client, env["admin_headers"], "roles-desk@example.com",
        "receptionist", "Roles Desk",
    )
    other_user = create_user(
        client, other["admin_headers"], "roles-other-user@example.com",
        "teacher", "Other Teacher",
    )
    desk_headers = headers(
        create_access_token(receptionist["id"]), env["school"]["tenant_id"]
    )
    teacher = create_user(
        client, env["admin_headers"], "roles-teacher@example.com",
        "teacher", "Roles Teacher",
    )
    teacher_headers = headers(
        create_access_token(teacher["id"]), env["school"]["tenant_id"]
    )

    assert client.get("/api/v1/roles", headers=teacher_headers).status_code == 403
    listed = client.get("/api/v1/roles", headers=env["admin_headers"])
    assert listed.status_code == 200, listed.text
    body = listed.json()
    names = {item["name"] for item in body["items"]}
    assert {"school_admin", "teacher", "parent", "student"}.issubset(names)
    assert "school.settings.update" in body["permission_codes"]
    admin_role = next(item for item in body["items"] if item["name"] == "school_admin")
    assert set(admin_role["permissions"]) == set(body["permission_codes"])

    assert client.patch(
        "/api/v1/settings",
        headers=desk_headers,
        json={"default_language": "en"},
    ).status_code == 403

    created = client.post(
        "/api/v1/roles",
        headers=env["admin_headers"],
        json={"name": "Settings Desk", "permissions": ["school.settings.update"]},
    )
    assert created.status_code == 200, created.text
    role = created.json()
    assert role["name"] == "settings_desk"
    assert role["is_system"] is False
    assert role["permissions"] == ["school.settings.update"]
    assert role["user_count"] == 0
    assert client.post(
        "/api/v1/roles",
        headers=env["admin_headers"],
        json={"name": "settings_desk", "permissions": []},
    ).status_code == 409
    assert client.post(
        "/api/v1/roles",
        headers=env["admin_headers"],
        json={"name": "bad_role", "permissions": ["students.delete"]},
    ).status_code == 422
    assert client.post(
        "/api/v1/roles",
        headers=env["admin_headers"],
        json={"name": "!", "permissions": []},
    ).status_code == 422

    assert client.post(
        f"/api/v1/users/{receptionist['id']}/roles",
        headers=env["admin_headers"],
        json={"role_id": role["id"]},
    ).status_code == 200
    assignments = client.get(
        f"/api/v1/users/{receptionist['id']}/roles",
        headers=env["admin_headers"],
    )
    assert assignments.status_code == 200
    assert {item["name"] for item in assignments.json()["items"]} == {
        "receptionist",
        "settings_desk",
    }
    assert client.post(
        f"/api/v1/users/{receptionist['id']}/roles",
        headers=env["admin_headers"],
        json={"role_id": role["id"]},
    ).status_code == 409
    assert client.post(
        f"/api/v1/users/{receptionist['id']}/roles",
        headers=env["admin_headers"],
        json={"role_id": admin_role["id"]},
    ).status_code == 422
    admin_id = client.get(
        "/api/v1/auth/me", headers=env["admin_headers"]
    ).json()["id"]
    assert client.post(
        f"/api/v1/users/{admin_id}/roles",
        headers=env["admin_headers"],
        json={"role_id": role["id"]},
    ).status_code == 422
    assert client.post(
        f"/api/v1/users/{other_user['id']}/roles",
        headers=env["admin_headers"],
        json={"role_id": role["id"]},
    ).status_code == 404

    delegated = client.patch(
        "/api/v1/settings",
        headers=desk_headers,
        json={"default_language": "en"},
    )
    assert delegated.status_code == 200, delegated.text

    renamed = client.patch(
        f"/api/v1/roles/{role['id']}",
        headers=env["admin_headers"],
        json={"name": "attendance_desk", "permissions": ["attendance.mark"]},
    )
    assert renamed.status_code == 200, renamed.text
    assert renamed.json()["name"] == "attendance_desk"
    assert renamed.json()["permissions"] == ["attendance.mark"]
    assert client.patch(
        "/api/v1/settings",
        headers=desk_headers,
        json={"default_language": "ur"},
    ).status_code == 403

    assert client.patch(
        f"/api/v1/roles/{admin_role['id']}",
        headers=env["admin_headers"],
        json={"permissions": []},
    ).status_code == 403
    teacher_role = next(item for item in body["items"] if item["name"] == "teacher")
    assert client.patch(
        f"/api/v1/roles/{teacher_role['id']}",
        headers=env["admin_headers"],
        json={"name": "renamed_teacher"},
    ).status_code == 403
    assert client.patch(
        f"/api/v1/roles/{role['id']}",
        headers=other["admin_headers"],
        json={"permissions": []},
    ).status_code == 404
    assert client.delete(
        f"/api/v1/roles/{role['id']}", headers=env["admin_headers"]
    ).status_code == 409
    assert client.delete(
        f"/api/v1/users/{receptionist['id']}/roles/{role['id']}",
        headers=env["admin_headers"],
    ).status_code == 200
    assert [
        item["name"] for item in client.get(
            f"/api/v1/users/{receptionist['id']}/roles",
            headers=env["admin_headers"],
        ).json()["items"]
    ] == ["receptionist"]
    assert client.delete(
        f"/api/v1/roles/{role['id']}", headers=env["admin_headers"]
    ).status_code == 200
    assert client.patch(
        "/api/v1/settings",
        headers=desk_headers,
        json={"default_language": "en"},
    ).status_code == 403
    assert client.delete(
        f"/api/v1/roles/{teacher_role['id']}", headers=env["admin_headers"]
    ).status_code == 403
    assert {
        action: db.query(AuditLog).filter(AuditLog.action == action).count()
        for action in (
            "role.created",
            "role.updated",
            "role.assigned",
            "role.unassigned",
            "role.deleted",
        )
    } == {
        "role.created": 1,
        "role.updated": 1,
        "role.assigned": 1,
        "role.unassigned": 1,
        "role.deleted": 1,
    }
