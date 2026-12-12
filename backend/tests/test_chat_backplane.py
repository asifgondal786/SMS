import asyncio
import json
import os

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool
from starlette.websockets import WebSocketDisconnect

os.environ.setdefault("DATABASE_URL", "sqlite:///:memory:")

from app.api import routes
from app.core.config import settings
from app.core.security import create_access_token
from app.database import Base, get_db
from app.main import app
from app.modules.chat_backplane import (
    CHANNEL_PREFIX,
    ChatBackplane,
    RedisChatBackplane,
    build_chat_backplane,
    channel_for,
)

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
            "email": f"bp-{suffix}@example.com",
            "password": "SecurePassword123!",
            "full_name": f"BP Admin {suffix}",
            "school_name": f"BP School {suffix}",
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


def create_conversation(client, admin_headers):
    response = client.post(
        "/api/v1/chat/conversations",
        headers=admin_headers,
        json={"title": "Backplane room", "kind": "group"},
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
    from urllib.parse import quote

    return (
        f"/api/v1/chat/conversations/{conversation_id}/ws"
        f"?token={quote(token, safe='')}&tenant_id={quote(tenant_id, safe='')}"
    )


class RecordingBackplane:
    enabled = True

    def __init__(self, deliver=True):
        self.deliver = deliver
        self.published = []
        self.handler = None

    async def start(self, handler):
        self.handler = handler

    async def publish(self, conversation_id, payload):
        self.published.append((conversation_id, payload))
        return self.deliver

    async def stop(self):
        return None


class FakeBroker:
    def __init__(self):
        self.subscribers = []
        self.published = []


class FakePubSub:
    def __init__(self, broker):
        self.broker = broker
        self.pattern = None
        self.queue = asyncio.Queue()

    async def psubscribe(self, pattern):
        self.pattern = pattern
        self.broker.subscribers.append(self)

    async def get_message(self, ignore_subscribe_messages=True, timeout=1.0):
        try:
            return self.queue.get_nowait()
        except asyncio.QueueEmpty:
            await asyncio.sleep(0.01)
            return None

    async def aclose(self):
        if self in self.broker.subscribers:
            self.broker.subscribers.remove(self)


class FakeRedis:
    def __init__(self, broker):
        self.broker = broker

    def pubsub(self):
        return FakePubSub(self.broker)

    async def publish(self, channel, data):
        self.broker.published.append((channel, data))
        delivered = 0
        for subscriber in list(self.broker.subscribers):
            if subscriber.pattern and channel.startswith(CHANNEL_PREFIX):
                subscriber.queue.put_nowait(
                    {"type": "pmessage", "channel": channel, "data": data}
                )
                delivered += 1
        return delivered

    async def aclose(self):
        return None


class BrokenRedis(FakeRedis):
    async def publish(self, channel, data):
        raise ConnectionError("redis down")


def test_disabled_backplane_is_a_noop():
    backplane = ChatBackplane()
    assert backplane.enabled is False
    assert asyncio.run(backplane.publish("conversation", {"type": "message"})) is False


def test_backplane_factory_uses_redis_url(monkeypatch):
    monkeypatch.setattr(settings, "redis_url", "")
    assert build_chat_backplane().enabled is False
    monkeypatch.setattr(settings, "redis_url", "redis://example:6379/0")
    configured = build_chat_backplane()
    assert isinstance(configured, RedisChatBackplane)
    assert configured.enabled is True


def test_redis_backplane_fans_out_to_every_instance():
    broker = FakeBroker()
    received_a = []
    received_b = []

    async def scenario():
        done_a = asyncio.Event()
        done_b = asyncio.Event()
        backplane_a = RedisChatBackplane(
            "redis://fake", client_factory=lambda url: FakeRedis(broker)
        )
        backplane_b = RedisChatBackplane(
            "redis://fake", client_factory=lambda url: FakeRedis(broker)
        )

        async def handler_a(conversation_id, raw):
            received_a.append((conversation_id, json.loads(raw)))
            done_a.set()

        async def handler_b(conversation_id, raw):
            received_b.append((conversation_id, json.loads(raw)))
            done_b.set()

        await backplane_a.start(handler_a)
        await backplane_b.start(handler_b)
        for _ in range(200):
            if len(broker.subscribers) == 2:
                break
            await asyncio.sleep(0.01)
        assert len(broker.subscribers) == 2

        published = await backplane_a.publish(
            "conversation-1", {"type": "message", "message": {"content": "hi"}}
        )
        try:
            assert published is True
            await asyncio.wait_for(done_a.wait(), 2)
            await asyncio.wait_for(done_b.wait(), 2)
        finally:
            await backplane_a.stop()
            await backplane_b.stop()

    asyncio.run(scenario())
    expected = [("conversation-1", {"type": "message", "message": {"content": "hi"}})]
    assert received_a == expected
    assert received_b == expected
    assert broker.published[0][0] == channel_for("conversation-1")


def test_redis_backplane_reports_publish_failure():
    broker = FakeBroker()
    backplane = RedisChatBackplane(
        "redis://fake", client_factory=lambda url: BrokenRedis(broker)
    )
    assert asyncio.run(backplane.publish("conversation", {"type": "message"})) is False


def test_published_message_is_delivered_by_the_backplane_handler(
    client, monkeypatch
):
    fake = RecordingBackplane()
    monkeypatch.setattr(routes, "chat_backplane", fake)
    monkeypatch.setattr(routes, "SessionLocal", TestingSession)

    env = setup_school(client, "handler")
    tenant_id = env["school"]["tenant_id"]
    conversation = create_conversation(client, env["admin_headers"])

    with client.websocket_connect(
        ws_url(conversation["id"], env["school"]["access_token"], tenant_id)
    ) as admin_ws:
        assert admin_ws.receive_json()["type"] == "ready"
        response = client.post(
            f"/api/v1/chat/conversations/{conversation['id']}/messages",
            headers=env["admin_headers"],
            json={"content": "Through the backplane"},
        )
        assert response.status_code == 200, response.text
        assert fake.published, "message should be published to the backplane"
        conversation_id, payload = fake.published[-1]
        assert conversation_id == conversation["id"]
        assert payload["message"]["content"] == "Through the backplane"

        client.portal.call(
            routes._handle_chat_backplane_event,
            conversation_id,
            json.dumps(payload),
        )
        frame = admin_ws.receive_json()
        assert frame["type"] == "message"
        assert frame["message"]["id"] == response.json()["id"]


def test_failed_publish_falls_back_to_local_delivery(client, monkeypatch):
    fake = RecordingBackplane(deliver=False)
    monkeypatch.setattr(routes, "chat_backplane", fake)

    env = setup_school(client, "fallback")
    tenant_id = env["school"]["tenant_id"]
    teacher = create_user(
        client, env["admin_headers"], "bp-teacher@example.com", "teacher", "BP Teacher"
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
        teacher_ws.send_json({"content": "Local fallback"})
        assert admin_ws.receive_json()["message"]["content"] == "Local fallback"
        assert teacher_ws.receive_json()["message"]["content"] == "Local fallback"
    assert fake.published, "publish should be attempted before falling back"


def test_membership_sync_closes_removed_member_on_every_instance(
    client, monkeypatch
):
    fake = RecordingBackplane()
    monkeypatch.setattr(routes, "chat_backplane", fake)
    monkeypatch.setattr(routes, "SessionLocal", TestingSession)

    env = setup_school(client, "sync")
    tenant_id = env["school"]["tenant_id"]
    teacher = create_user(
        client, env["admin_headers"], "bp-sync-teacher@example.com", "teacher", "Sync Teacher"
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

        conversation_id, payload = fake.published[-1]
        assert conversation_id == conversation["id"]
        assert payload["type"] == "membership_sync"

        client.portal.call(
            routes._handle_chat_backplane_event,
            conversation_id,
            json.dumps(payload),
        )
        with pytest.raises(WebSocketDisconnect) as excinfo:
            teacher_ws.receive_json()
        assert excinfo.value.code == 4403

        # The remaining member stays connected and receives new messages.
        posted = client.post(
            f"/api/v1/chat/conversations/{conversation['id']}/messages",
            headers=env["admin_headers"],
            json={"content": "Still here"},
        )
        assert posted.status_code == 200, posted.text
        conversation_id, payload = fake.published[-1]
        assert payload["type"] == "message"
        assert payload["message"]["content"] == "Still here"
        client.portal.call(
            routes._handle_chat_backplane_event,
            conversation_id,
            json.dumps(payload),
        )
        frame = admin_ws.receive_json()
        assert frame["type"] == "message"
        assert frame["message"]["content"] == "Still here"
