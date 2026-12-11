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


def register(client, suffix):
    response = client.post(
        "/api/v1/auth/register",
        json={
            "email": f"chat-{suffix}@example.com",
            "password": "SecurePassword123!",
            "full_name": f"Chat Admin {suffix}",
            "school_name": f"Chat School {suffix}",
        },
    )
    assert response.status_code == 200, response.text
    return response.json()


def headers(token, tenant_id):
    return {"Authorization": f"Bearer {token}", "X-Tenant-Id": tenant_id}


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
    school = register(client, suffix)
    return {
        "school": school,
        "admin_headers": headers(school["access_token"], school["tenant_id"]),
    }


def create_conversation(client, admin_headers, title="Staff room"):
    response = client.post(
        "/api/v1/chat/conversations",
        headers=admin_headers,
        json={"title": title, "kind": "group"},
    )
    assert response.status_code == 200, response.text
    return response.json()


def test_removed_member_loses_access_and_readd_restores(client):
    env = setup_school(client, "lifecycle")
    teacher = create_user(
        client,
        env["admin_headers"],
        "chat-teacher@example.com",
        "teacher",
        "Chat Teacher",
    )
    teacher_headers = headers(
        create_access_token(teacher["id"]), env["school"]["tenant_id"]
    )
    conversation = create_conversation(client, env["admin_headers"])

    added = client.post(
        f"/api/v1/chat/conversations/{conversation['id']}/members",
        headers=env["admin_headers"],
        json={"user_id": teacher["id"]},
    )
    assert added.status_code == 200, added.text

    duplicate = client.post(
        f"/api/v1/chat/conversations/{conversation['id']}/members",
        headers=env["admin_headers"],
        json={"user_id": teacher["id"]},
    )
    assert duplicate.status_code == 409

    members = client.get(
        f"/api/v1/chat/conversations/{conversation['id']}/members",
        headers=teacher_headers,
    )
    assert members.status_code == 200, members.text
    assert len(members.json()) == 2
    assert any(row["is_creator"] for row in members.json())

    sent = client.post(
        f"/api/v1/chat/conversations/{conversation['id']}/messages",
        headers=teacher_headers,
        json={"content": "Hello before removal"},
    )
    assert sent.status_code == 200, sent.text
    assert client.get(
        "/api/v1/chat/conversations", headers=teacher_headers
    ).json()

    removed = client.delete(
        f"/api/v1/chat/conversations/{conversation['id']}/members/{teacher['id']}",
        headers=env["admin_headers"],
    )
    assert removed.status_code == 200, removed.text
    assert removed.json()["status"] == "removed"

    assert client.get(
        "/api/v1/chat/conversations", headers=teacher_headers
    ).json() == []
    assert client.get(
        f"/api/v1/chat/conversations/{conversation['id']}/messages",
        headers=teacher_headers,
    ).status_code == 403
    assert client.post(
        f"/api/v1/chat/conversations/{conversation['id']}/messages",
        headers=teacher_headers,
        json={"content": "Should fail"},
    ).status_code == 403
    assert client.get(
        f"/api/v1/chat/conversations/{conversation['id']}/members",
        headers=teacher_headers,
    ).status_code == 403

    readded = client.post(
        f"/api/v1/chat/conversations/{conversation['id']}/members",
        headers=env["admin_headers"],
        json={"user_id": teacher["id"]},
    )
    assert readded.status_code == 200, readded.text
    assert client.get(
        f"/api/v1/chat/conversations/{conversation['id']}/messages",
        headers=teacher_headers,
    ).status_code == 200

    logs = client.get(
        "/api/v1/audit-logs?action=chat.member_removed",
        headers=env["admin_headers"],
    )
    assert logs.status_code == 200, logs.text
    assert logs.json()["total"] == 1
    logs = client.get(
        "/api/v1/audit-logs?action=chat.member_added",
        headers=env["admin_headers"],
    )
    assert logs.json()["total"] == 2


def test_membership_changes_require_creator_or_admin_and_are_tenant_scoped(client):
    env = setup_school(client, "permissions")
    other = setup_school(client, "other")
    teacher = create_user(
        client,
        env["admin_headers"],
        "chat-perm-teacher@example.com",
        "teacher",
        "Perm Teacher",
    )
    parent = create_user(
        client,
        env["admin_headers"],
        "chat-perm-parent@example.com",
        "parent",
        "Perm Parent",
    )
    teacher_headers = headers(
        create_access_token(teacher["id"]), env["school"]["tenant_id"]
    )
    conversation = create_conversation(client, env["admin_headers"])
    client.post(
        f"/api/v1/chat/conversations/{conversation['id']}/members",
        headers=env["admin_headers"],
        json={"user_id": teacher["id"]},
    )

    assert client.post(
        f"/api/v1/chat/conversations/{conversation['id']}/members",
        headers=teacher_headers,
        json={"user_id": parent["id"]},
    ).status_code == 403
    assert client.delete(
        f"/api/v1/chat/conversations/{conversation['id']}/members/{teacher['id']}",
        headers=teacher_headers,
    ).status_code == 403

    creator_id = client.get(
        "/api/v1/auth/me", headers=env["admin_headers"]
    ).json()["id"]
    assert client.delete(
        f"/api/v1/chat/conversations/{conversation['id']}/members/{creator_id}",
        headers=env["admin_headers"],
    ).status_code == 403

    assert client.get(
        f"/api/v1/chat/conversations/{conversation['id']}/messages",
        headers=other["admin_headers"],
    ).status_code == 403
    assert client.delete(
        f"/api/v1/chat/conversations/{conversation['id']}/members/{teacher['id']}",
        headers=other["admin_headers"],
    ).status_code == 404
