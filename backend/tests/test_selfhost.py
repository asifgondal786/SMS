import os

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

os.environ.setdefault("DATABASE_URL", "sqlite:///:memory:")

from app.core.config import settings
from app.core.version import installed_version
from app.database import Base, get_db
from app.main import app
from app.modules.selfhost import (
    UpdateManifestError,
    compare_versions,
    evaluate_update,
    validate_manifest,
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


@pytest.fixture(autouse=True)
def selfhost_defaults(monkeypatch):
    monkeypatch.setattr(settings, "billing_enforcement", False)
    monkeypatch.setattr(settings, "platform_admin_emails", "")
    monkeypatch.setattr(settings, "update_manifest_url", "")
    monkeypatch.setattr(settings, "update_channel_token", "")
    monkeypatch.setattr(settings, "jwt_secret", "selfhost-test-secret-0123456789abcdef")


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
            "email": f"selfhost-{suffix}@example.com",
            "password": "SecurePassword123!",
            "full_name": f"Selfhost Admin {suffix}",
            "school_name": f"Selfhost School {suffix}",
        },
    )
    assert response.status_code == 200, response.text
    return response.json()


def headers(token, tenant_id):
    return {"Authorization": f"Bearer {token}", "X-Tenant-Id": tenant_id}


def seed_school(client, suffix="school"):
    school = register(client, suffix)
    return {
        "tenant_id": school["tenant_id"],
        "admin_headers": headers(school["access_token"], school["tenant_id"]),
    }


def test_version_requires_authentication(client):
    response = client.get("/api/v1/system/version")
    assert response.status_code == 401


def test_version_reports_installed_version(client):
    school = seed_school(client)
    response = client.get("/api/v1/system/version", headers=school["admin_headers"])
    assert response.status_code == 200, response.text
    payload = response.json()
    assert payload["version"] == installed_version()
    assert "migration_revision" in payload
    assert payload["environment"] == settings.app_env
    assert "jwt_secret" not in payload


def test_doctor_requires_system_admin(client):
    school = seed_school(client)
    created = client.post(
        "/api/v1/users",
        headers=school["admin_headers"],
        json={
            "email": "selfhost-teacher@example.com",
            "password": "SecurePassword123!",
            "full_name": "Selfhost Teacher",
            "role": "teacher",
        },
    )
    assert created.status_code == 200, created.text
    login = client.post(
        "/api/v1/auth/login",
        data={
            "username": "selfhost-teacher@example.com",
            "password": "SecurePassword123!",
        },
    )
    assert login.status_code == 200, login.text
    teacher_headers = headers(login.json()["access_token"], school["tenant_id"])

    denied = client.get("/api/v1/system/doctor", headers=teacher_headers)
    assert denied.status_code == 403
    denied_updates = client.get("/api/v1/system/updates", headers=teacher_headers)
    assert denied_updates.status_code == 403

    allowed = client.get("/api/v1/system/doctor", headers=school["admin_headers"])
    assert allowed.status_code == 200, allowed.text
    report = allowed.json()
    assert report["status"] in {"ok", "degraded"}
    names = {check["name"] for check in report["checks"]}
    assert {"database", "migration_revision", "jwt_secret"} <= names
    assert "selfhost-test-secret-0123456789abcdef" not in allowed.text


def test_updates_honest_when_unconfigured(client):
    school = seed_school(client)
    response = client.get("/api/v1/system/updates", headers=school["admin_headers"])
    assert response.status_code == 200, response.text
    payload = response.json()
    assert payload["configured"] is False
    assert "detail" in payload


def test_updates_with_manifest(client, monkeypatch):
    school = seed_school(client)
    monkeypatch.setattr(settings, "update_manifest_url", "https://updates.example.com/stable.json")
    monkeypatch.setattr(settings, "update_channel_token", "secret-token")

    def fake_fetch(url, token="", timeout=None):
        assert url == "https://updates.example.com/stable.json"
        assert token == "secret-token"
        return validate_manifest(
            {
                "channel": "stable",
                "version": "99.0.0",
                "min_supported_version": "0.1.0",
                "notes": ["Maintenance release"],
                "migrations": ["022"],
                "sha256": "a" * 64,
            }
        )

    monkeypatch.setattr("app.api.routes.fetch_update_manifest", fake_fetch)
    response = client.get("/api/v1/system/updates", headers=school["admin_headers"])
    assert response.status_code == 200, response.text
    payload = response.json()
    assert payload["configured"] is True
    assert payload["latest_version"] == "99.0.0"
    assert payload["update_available"] is True
    assert payload["blocked"] is False
    assert payload["migrations"] == ["022"]


def test_manifest_validation_rejects_unsafe_values():
    with pytest.raises(UpdateManifestError):
        validate_manifest({"version": "not-a-version"})
    with pytest.raises(UpdateManifestError):
        validate_manifest({"version": "1.0.0", "migrations": ["../../etc/passwd"]})
    with pytest.raises(UpdateManifestError):
        validate_manifest({"version": "1.0.0", "download_url": "file:///etc/passwd"})
    with pytest.raises(UpdateManifestError):
        validate_manifest({"version": "1.0.0", "sha256": "abc"})


def test_semver_ordering_and_blocked_update():
    assert compare_versions("1.2.3", "1.2.4") == -1
    assert compare_versions("1.2.4", "1.2.4") == 0
    assert compare_versions("1.2.4", "1.2.3") == 1
    assert compare_versions("1.2.3-beta.1", "1.2.3") == -1
    assert compare_versions("1.10.0", "1.9.9") == 1

    manifest = validate_manifest(
        {"version": "3.0.0", "min_supported_version": "2.0.0"}
    )
    result = evaluate_update(manifest, current="1.5.0")
    assert result["update_available"] is True
    assert result["blocked"] is True

    current = evaluate_update(manifest, current="3.0.0")
    assert current["update_available"] is False
