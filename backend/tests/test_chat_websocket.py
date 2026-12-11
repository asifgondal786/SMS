import os
from urllib.parse import quote

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool
from starlette.websockets import WebSocketDisconnect

os.environ.setdefault("DATABASE_URL", "sqlite:///:memory:")

from app.core.security import create_access_token
from app.database import Base, get_db
from app.main import app
from app.models.models import User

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
            "email": f"ws-{suffix}@example.com",
            "password": "SecurePassword123!",
            "full_name": f"WS Admin {suffix}",
            "school_name": f"WS School {suffix}",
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


def setup_school(client, suffix="main"):
    school = register(client, suffix)
    return {
        "school": school,
        "admin_headers": headers(school["access_token"], school["tenant_id"]),
    }


def create_conversation(client, admin_headers, title="Realtime room"):
    response = client.post(
        "/api/v1/chat/conversations",
        headers=admin_headers,
        json={"title": title, "kind": "group"},
    )
    assert response.status_code == 200, response.text
    return response.json()


def add_member(client, admin_headers, conversation_id, user_id):
    response = client.post(
        f"/api/v1/chat/conversations/{conversation_id}/members",
        headers=admin_headers,
        json={"user_id": user_id},
    )
    assert response.status_code == 200, response.text
    return response.json()


def ws_url(conversation_id, token, tenant_id):
    return (
        f"/api/v1/chat/conversations/{conversation_id}/ws"
        f"?token={quote(token, safe='')}&tenant_id={quote(tenant_id, safe='')}"
    )


def expect_close(websocket, code):
    with pytest.raises(WebSocketDisconnect) as excinfo:
        websocket.receive_json()
    assert excinfo.value.code == code


def test_members_exchange_realtime_messages_and_rest_posts_broadcast(client):
    env = setup_school(client, "realtime")
    tenant_id = env["school"]["tenant_id"]
    teacher = create_user(
        client, env["admin_headers"], "ws-teacher@example.com", "teacher", "WS Teacher"
    )
    teacher_token = create_access_token(teacher["id"])
    teacher_headers = headers(teacher_token, tenant_id)
    conversation = create_conversation(client, env["admin_headers"])
    add_member(client, env["admin_headers"], conversation["id"], teacher["id"])

    with client.websocket_connect(
        ws_url(conversation["id"], env["school"]["access_token"], tenant_id)
    ) as admin_ws:
        assert admin_ws.receive_json()["type"] == "ready"
        with client.websocket_connect(
            ws_url(conversation["id"], teacher_token, tenant_id)
        ) as teacher_ws:
            assert teacher_ws.receive_json()["type"] == "ready"

            teacher_ws.send_json({"content": "Realtime hello"})
            admin_frame = admin_ws.receive_json()
            teacher_frame = teacher_ws.receive_json()
            assert admin_frame["type"] == "message"
            assert admin_frame["message"]["content"] == "Realtime hello"
            assert admin_frame["message"]["sender_id"] == teacher["id"]
            assert teacher_frame["message"]["id"] == admin_frame["message"]["id"]

    with client.websocket_connect(
        ws_url(conversation["id"], env["school"]["access_token"], tenant_id)
    ) as admin_ws:
        assert admin_ws.receive_json()["type"] == "ready"
        response = client.post(
            f"/api/v1/chat/conversations/{conversation['id']}/messages",
            headers=teacher_headers,
            json={"content": "Posted over REST"},
        )
        assert response.status_code == 200, response.text
        frame = admin_ws.receive_json()
        assert frame["type"] == "message"
        assert frame["message"]["id"] == response.json()["id"]
        assert frame["message"]["content"] == "Posted over REST"

    messages = client.get(
        f"/api/v1/chat/conversations/{conversation['id']}/messages",
        headers=env["admin_headers"],
    ).json()
    assert [row["content"] for row in messages] == [
        "Realtime hello",
        "Posted over REST",
    ]


def test_invalid_token_non_member_tenant_mismatch_and_origin_are_rejected(client):
    env = setup_school(client, "guards")
    other = setup_school(client, "guards-other")
    tenant_id = env["school"]["tenant_id"]
    parent = create_user(
        client, env["admin_headers"], "ws-parent@example.com", "parent", "WS Parent"
    )
    parent_token = create_access_token(parent["id"])
    conversation = create_conversation(client, env["admin_headers"])

    with client.websocket_connect(
        ws_url(conversation["id"], "not-a-real-token", tenant_id)
    ) as websocket:
        expect_close(websocket, 4401)

    with client.websocket_connect(
        ws_url(conversation["id"], parent_token, tenant_id)
    ) as websocket:
        expect_close(websocket, 4403)

    with client.websocket_connect(
        ws_url(conversation["id"], parent_token, other["school"]["tenant_id"])
    ) as websocket:
        expect_close(websocket, 4403)

    with client.websocket_connect(
        ws_url(conversation["id"], env["school"]["access_token"], tenant_id),
        headers={"origin": "https://evil.example"},
    ) as websocket:
        expect_close(websocket, 4403)


def test_revoked_token_is_rejected_after_token_version_bump(client, db):
    env = setup_school(client, "revoked")
    tenant_id = env["school"]["tenant_id"]
    conversation = create_conversation(client, env["admin_headers"])
    admin = db.query(User).filter(User.email == "ws-revoked@example.com").one()
    stale_token = create_access_token(admin.id, admin.token_version)
    admin.token_version = int(admin.token_version or 0) + 1
    db.commit()

    with client.websocket_connect(
        ws_url(conversation["id"], stale_token, tenant_id)
    ) as websocket:
        expect_close(websocket, 4401)


def test_removed_member_is_closed_before_delivery_and_on_send(client):
    env = setup_school(client, "removed")
    tenant_id = env["school"]["tenant_id"]
    teacher = create_user(
        client, env["admin_headers"], "ws-removed-teacher@example.com", "teacher", "Removed Teacher"
    )
    teacher_token = create_access_token(teacher["id"])
    conversation = create_conversation(client, env["admin_headers"])
    add_member(client, env["admin_headers"], conversation["id"], teacher["id"])

    with client.websocket_connect(
        ws_url(conversation["id"], env["school"]["access_token"], tenant_id)
    ) as admin_ws, client.websocket_connect(
        ws_url(conversation["id"], teacher_token, tenant_id)
    ) as teacher_ws:
        assert admin_ws.receive_json()["type"] == "ready"
        assert teacher_ws.receive_json()["type"] == "ready"

        removed = client.delete(
            f"/api/v1/chat/conversations/{conversation['id']}/members/{teacher['id']}",
            headers=env["admin_headers"],
        )
        assert removed.status_code == 200, removed.text

        admin_ws.send_json({"content": "After removal"})
        assert admin_ws.receive_json()["message"]["content"] == "After removal"
        expect_close(teacher_ws, 4403)

    with client.websocket_connect(
        ws_url(conversation["id"], teacher_token, tenant_id)
    ) as teacher_ws:
        expect_close(teacher_ws, 4403)

    messages = client.get(
        f"/api/v1/chat/conversations/{conversation['id']}/messages",
        headers=env["admin_headers"],
    ).json()
    assert [row["content"] for row in messages] == ["After removal"]
