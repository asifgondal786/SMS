import os
from datetime import datetime, timedelta, timezone
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, update
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

os.environ.setdefault("DATABASE_URL", "sqlite:///:memory:")

from app.core.config import settings
from app.core.security import hash_password
from app.database import Base, get_db
from app.main import app
from app.models.models import Membership, Tenant, User
from app.modules.notification_delivery import (
    DeliveryError,
    MockDeliveryProvider,
)
from app.modules.notification_worker import (
    backoff_delay_seconds,
    dispatch_due_deliveries,
)
from app.modules.upgrade_models import Notification, NotificationDelivery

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
            "email": f"retry-{suffix}@example.com",
            "password": "SecurePassword123!",
            "full_name": f"Retry Admin {suffix}",
            "school_name": f"Retry School {suffix}",
        },
    )
    assert response.status_code == 200, response.text
    return response.json()


def headers(token, tenant_id):
    return {"Authorization": f"Bearer {token}", "X-Tenant-Id": tenant_id}


def setup_school(client, suffix):
    school = register(client, suffix)
    request_headers = headers(school["access_token"], school["tenant_id"])
    profile = client.get("/api/v1/auth/me", headers=request_headers).json()
    return {
        "tenant_id": school["tenant_id"],
        "user_id": profile["id"],
        "headers": request_headers,
    }


def setup_school_for_db(db, suffix="direct"):
    token = uuid4().hex[:8]
    tenant = Tenant(name=f"Retry Direct {suffix}", slug=f"retry-direct-{suffix}-{token}")
    db.add(tenant)
    db.flush()
    user = User(
        email=f"retry-direct-{suffix}-{token}@example.com",
        full_name="Retry Direct User",
        password_hash=hash_password("SecurePassword123!"),
    )
    db.add(user)
    db.flush()
    db.add(
        Membership(
            tenant_id=tenant.id,
            user_id=user.id,
            role="school_admin",
            status="active",
        )
    )
    db.commit()
    return {"tenant_id": tenant.id, "user_id": user.id}


def queue_delivery(
    db,
    tenant_id,
    user_id,
    *,
    status="pending",
    attempts=0,
    updated_at=None,
    recipient="retry@example.com",
):
    notification = Notification(
        tenant_id=tenant_id,
        user_id=user_id,
        category="test",
        title="Retryable notice",
        body="Delivery body",
    )
    db.add(notification)
    db.flush()
    delivery = NotificationDelivery(
        tenant_id=tenant_id,
        notification_id=notification.id,
        user_id=user_id,
        channel="email",
        provider="mock",
        recipient=recipient,
        subject=notification.title,
        body=notification.body,
        status=status,
        attempts=attempts,
    )
    if updated_at is not None:
        delivery.created_at = updated_at
        delivery.updated_at = updated_at
    db.add(delivery)
    db.commit()
    return delivery.id


class FailingProvider(MockDeliveryProvider):
    def send(self, *, channel, recipient, subject, body):
        raise DeliveryError("provider offline")


def test_dispatch_sends_once_and_marks_sent(db):
    env = setup_school_for_db(db)
    provider = MockDeliveryProvider(["email"])
    MockDeliveryProvider.sent.clear()
    queue_delivery(db, env["tenant_id"], env["user_id"])

    result = dispatch_due_deliveries(
        db, provider, limit=10, tenant_id=env["tenant_id"]
    )
    assert result["processed"] == 1
    assert result["sent"] == 1
    assert result["failed"] == 0
    assert len(MockDeliveryProvider.sent) == 1
    assert MockDeliveryProvider.sent[0]["subject"] == "Retryable notice"

    again = dispatch_due_deliveries(
        db, provider, limit=10, tenant_id=env["tenant_id"]
    )
    assert again["processed"] == 0
    assert len(MockDeliveryProvider.sent) == 1


def test_failures_back_off_then_retry(db):
    env = setup_school_for_db(db)
    delivery_id = queue_delivery(db, env["tenant_id"], env["user_id"])

    failed = dispatch_due_deliveries(
        db, FailingProvider(["email"]), limit=10, tenant_id=env["tenant_id"]
    )
    assert failed["failed"] == 1
    assert failed["processed"] == 1

    row = db.query(NotificationDelivery).filter_by(id=delivery_id).one()
    assert row.status == "failed"
    assert row.attempts == 1
    assert row.next_attempt_at is not None
    assert "provider offline" in row.last_error

    premature = dispatch_due_deliveries(
        db,
        MockDeliveryProvider(["email"]),
        limit=10,
        tenant_id=env["tenant_id"],
    )
    assert premature["processed"] == 0

    db.execute(
        update(NotificationDelivery)
        .where(NotificationDelivery.id == delivery_id)
        .values(next_attempt_at=datetime.now(timezone.utc) - timedelta(seconds=1))
    )
    db.commit()
    retried = dispatch_due_deliveries(
        db,
        MockDeliveryProvider(["email"]),
        limit=10,
        tenant_id=env["tenant_id"],
    )
    assert retried["sent"] == 1
    row = db.query(NotificationDelivery).filter_by(id=delivery_id).one()
    assert row.status == "sent"
    assert row.attempts == 2
    assert row.next_attempt_at is None


def test_attempt_cap_and_stale_lock_recovery(db):
    env = setup_school_for_db(db)
    capped_id = queue_delivery(
        db,
        env["tenant_id"],
        env["user_id"],
        status="failed",
        attempts=settings.notification_max_attempts,
    )
    stale_id = queue_delivery(
        db,
        env["tenant_id"],
        env["user_id"],
        status="processing",
        attempts=1,
        updated_at=datetime.now(timezone.utc) - timedelta(hours=1),
    )

    result = dispatch_due_deliveries(
        db,
        MockDeliveryProvider(["email"]),
        limit=10,
        tenant_id=env["tenant_id"],
    )
    assert result["recovered"] == 1
    assert result["sent"] == 1
    capped = db.query(NotificationDelivery).filter_by(id=capped_id).one()
    assert capped.status == "failed"
    recovered = db.query(NotificationDelivery).filter_by(id=stale_id).one()
    assert recovered.status == "sent"


def test_backoff_is_exponential_and_capped(monkeypatch):
    monkeypatch.setattr(settings, "notification_retry_base_seconds", 30)
    monkeypatch.setattr(settings, "notification_retry_max_seconds", 100)
    assert backoff_delay_seconds(1) == 30
    assert backoff_delay_seconds(2) == 60
    assert backoff_delay_seconds(3) == 100
    assert backoff_delay_seconds(10) == 100


def test_internal_worker_endpoint_requires_token_and_spans_tenants(
    client, db, monkeypatch
):
    first = setup_school(client, "worker-a")
    second = setup_school(client, "worker-b")
    for env in (first, second):
        queue_delivery(db, env["tenant_id"], env["user_id"])
    monkeypatch.setattr(settings, "notification_provider", "mock")
    monkeypatch.setattr(settings, "notification_channels", "email")
    MockDeliveryProvider.sent.clear()

    path = "/api/v1/internal/notifications/dispatch"
    assert client.post(path).status_code == 404

    monkeypatch.setattr(settings, "notification_worker_token", "worker-secret")
    assert client.post(path).status_code == 401
    assert client.post(path, headers={"X-Internal-Token": "wrong"}).status_code == 401

    response = client.post(
        path, headers={"X-Internal-Token": "worker-secret"}
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["provider"] == "mock"
    assert body["processed"] == 2
    assert body["sent"] == 2
    assert len(MockDeliveryProvider.sent) == 2

    monkeypatch.setattr(settings, "notification_worker_token", "")
    assert client.post(path).status_code == 404
