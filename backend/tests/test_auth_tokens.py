import os
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

os.environ.setdefault("DATABASE_URL", "sqlite:///:memory:")

from app.core.config import settings
from app.database import Base, get_db
from app.main import app
from app.models.models import AuthToken, User
from app.modules.notification_delivery import MockDeliveryProvider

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
    MockDeliveryProvider.sent.clear()
    with TestingSession() as session:
        yield session


@pytest.fixture
def client(db, monkeypatch):
    monkeypatch.setattr(settings, "app_env", "development")
    monkeypatch.setattr(settings, "notification_provider", "mock")
    monkeypatch.setattr(settings, "notification_channels", "email")

    def override_db():
        yield db

    app.dependency_overrides[get_db] = override_db
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.clear()


def register(client):
    response = client.post(
        "/api/v1/auth/register",
        json={
            "email": "reset-admin@example.com",
            "password": "SecurePassword123!",
            "full_name": "Reset Admin",
            "school_name": "Reset School",
        },
    )
    assert response.status_code == 200, response.text
    return response.json()


def auth_headers(token):
    return {"Authorization": f"Bearer {token}"}


def test_email_verification_flow(client, db):
    registered = register(client)
    headers = auth_headers(registered["access_token"])

    profile = client.get("/api/v1/auth/me", headers=headers)
    assert profile.status_code == 200, profile.text
    assert profile.json()["email_verified"] is False

    requested = client.post(
        "/api/v1/auth/email-verification/request",
        json={"email": "reset-admin@example.com"},
    )
    assert requested.status_code == 200, requested.text
    body = requested.json()
    assert body["status"] == "accepted"
    assert body["delivery"] == "email"
    token = body["dev_token"]
    assert token
    assert any(
        message["subject"] == "Verify your Unified School email"
        for message in MockDeliveryProvider.sent
    )

    confirmed = client.post(
        "/api/v1/auth/email-verification/confirm", json={"token": token}
    )
    assert confirmed.status_code == 200, confirmed.text
    assert confirmed.json()["status"] == "verified"
    profile = client.get("/api/v1/auth/me", headers=headers)
    assert profile.json()["email_verified"] is True

    reused = client.post(
        "/api/v1/auth/email-verification/confirm", json={"token": token}
    )
    assert reused.status_code == 400

    logs = client.get(
        "/api/v1/audit-logs?action=auth.email_verified", headers=headers
    )
    assert logs.status_code == 200, logs.text
    assert logs.json()["total"] == 1


def test_password_reset_revokes_sessions_and_rejects_reuse(client, db):
    registered = register(client)
    old_token = registered["access_token"]
    old_headers = auth_headers(old_token)
    assert client.get("/api/v1/auth/me", headers=old_headers).status_code == 200

    requested = client.post(
        "/api/v1/auth/password-reset/request",
        json={"email": "reset-admin@example.com"},
    )
    assert requested.status_code == 200, requested.text
    body = requested.json()
    token = body["dev_token"]
    assert token
    assert any(
        message["subject"] == "Reset your Unified School password"
        for message in MockDeliveryProvider.sent
    )

    invalid = client.post(
        "/api/v1/auth/password-reset/confirm",
        json={"token": "not-a-real-token", "new_password": "AnotherPass123!"},
    )
    assert invalid.status_code == 400

    weak = client.post(
        "/api/v1/auth/password-reset/confirm",
        json={"token": token, "new_password": "onlyletters"},
    )
    assert weak.status_code == 422

    confirmed = client.post(
        "/api/v1/auth/password-reset/confirm",
        json={"token": token, "new_password": "AnotherPass123!"},
    )
    assert confirmed.status_code == 200, confirmed.text
    assert confirmed.json()["status"] == "reset"

    assert client.get("/api/v1/auth/me", headers=old_headers).status_code == 401

    old_login = client.post(
        "/api/v1/auth/login",
        data={"username": "reset-admin@example.com", "password": "SecurePassword123!"},
    )
    assert old_login.status_code == 401
    new_login = client.post(
        "/api/v1/auth/login",
        data={"username": "reset-admin@example.com", "password": "AnotherPass123!"},
    )
    assert new_login.status_code == 200, new_login.text
    assert client.get(
        "/api/v1/auth/me", headers=auth_headers(new_login.json()["access_token"])
    ).status_code == 200

    reused = client.post(
        "/api/v1/auth/password-reset/confirm",
        json={"token": token, "new_password": "ThirdPassword123!"},
    )
    assert reused.status_code == 400

    logs = client.get(
        "/api/v1/audit-logs?action=auth.password_reset", headers=old_headers
    )
    # The old session was revoked by the reset; a fresh login can read the audit.
    assert logs.status_code == 401
    logs = client.get(
        "/api/v1/audit-logs?action=auth.password_reset",
        headers=auth_headers(new_login.json()["access_token"]),
    )
    assert logs.status_code == 200, logs.text
    assert logs.json()["total"] == 1


def test_requests_for_unknown_or_expired_accounts_stay_generic(client, db):
    unknown = client.post(
        "/api/v1/auth/password-reset/request",
        json={"email": "nobody@example.com"},
    )
    assert unknown.status_code == 200
    assert unknown.json()["status"] == "accepted"
    assert "dev_token" not in unknown.json()

    registered = register(client)
    user = db.query(User).filter(User.email == "reset-admin@example.com").first()
    expired = AuthToken(
        user_id=user.id,
        purpose="password_reset",
        token_hash="a" * 64,
        expires_at=datetime.now(timezone.utc) - timedelta(minutes=1),
    )
    db.add(expired)
    db.commit()
    assert registered["access_token"]
    assert (
        db.query(AuthToken)
        .filter(AuthToken.purpose == "password_reset")
        .count()
        == 1
    )
