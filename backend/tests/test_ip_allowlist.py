import os

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

os.environ.setdefault("DATABASE_URL", "sqlite:///:memory:")

from app.core.config import settings
from app.core.ip_access import (
    normalize_ip_entries,
    policy_allows,
    websocket_ip_allowed,
)
from app.core.security import create_access_token
from app.database import Base, get_db
from app.main import app
from app.models.models import TenantSettings
from app.modules.upgrade_models import AuditLog

engine = create_engine(
    "sqlite:///:memory:",
    connect_args={"check_same_thread": False},
    poolclass=StaticPool,
)
TestingSession = sessionmaker(bind=engine, autoflush=False, autocommit=False)

ALLOWED = "203.0.113.10"
BLOCKED = "192.0.2.44"


@pytest.fixture(autouse=True)
def db():
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)
    with TestingSession() as session:
        yield session


@pytest.fixture(autouse=True)
def trust_proxy(monkeypatch):
    # TestClient reports a non-IP peer host, so the forwarded header is the only
    # way to exercise real addresses.
    monkeypatch.setattr(settings, "trust_proxy_headers", True)
    yield
    monkeypatch.setattr(settings, "trust_proxy_headers", False)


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
            "full_name": "IP Admin",
            "school_name": school,
        },
    )
    assert response.status_code == 200, response.text
    return response.json()


def headers(token, tenant_id=None, ip=None):
    data = {"Authorization": f"Bearer {token}"}
    if tenant_id:
        data["X-Tenant-Id"] = tenant_id
    if ip:
        data["X-Forwarded-For"] = ip
    return data


def setup_school(client, suffix):
    school = register(client, f"ip-{suffix}@example.com", f"IP School {suffix}")
    return {
        "school": school,
        "headers": headers(school["access_token"], school["tenant_id"], ALLOWED),
        "tenant_id": school["tenant_id"],
    }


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


def test_defaults_and_admin_only_access(client, db):
    env = setup_school(client, "default")
    teacher = create_user(
        client, env["headers"], "ip-teacher@example.com", "teacher", "IP Teacher"
    )
    teacher_headers = headers(
        create_access_token(teacher["id"]), env["tenant_id"], ALLOWED
    )

    response = client.get("/api/v1/security/ip-allowlist", headers=env["headers"])
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["enabled"] is False
    assert body["entries"] == []
    assert body["available"] is True
    assert body["client_ip"] == ALLOWED
    assert body["client_ip_allowed"] is True
    assert body["trust_proxy_headers"] is True
    assert body["max_entries"] == 100
    assert body["updated_at"] is None

    assert client.get(
        "/api/v1/security/ip-allowlist", headers=teacher_headers
    ).status_code == 403
    assert client.put(
        "/api/v1/security/ip-allowlist",
        headers=teacher_headers,
        json={"enabled": True, "entries": [ALLOWED]},
    ).status_code == 403

    other = setup_school(client, "default-other")
    other_body = client.get(
        "/api/v1/security/ip-allowlist", headers=other["headers"]
    ).json()
    assert other_body["enabled"] is False
    assert other_body["entries"] == []


def test_enable_requires_current_ip_and_valid_entries(client, db):
    env = setup_school(client, "guard")

    missing_self = client.put(
        "/api/v1/security/ip-allowlist",
        headers=env["headers"],
        json={"enabled": True, "entries": ["198.51.100.0/24"]},
    )
    assert missing_self.status_code == 422, missing_self.text
    assert ALLOWED in missing_self.json()["detail"]

    empty = client.put(
        "/api/v1/security/ip-allowlist",
        headers=env["headers"],
        json={"enabled": True, "entries": []},
    )
    assert empty.status_code == 422

    invalid = client.put(
        "/api/v1/security/ip-allowlist",
        headers=env["headers"],
        json={"enabled": True, "entries": [ALLOWED, "not-an-ip"]},
    )
    assert invalid.status_code == 422
    assert "not-an-ip" in invalid.json()["detail"]

    too_many = client.put(
        "/api/v1/security/ip-allowlist",
        headers=env["headers"],
        json={"enabled": False, "entries": [f"10.0.0.{i}" for i in range(101)]},
    )
    assert too_many.status_code == 422

    unknown_ip = client.put(
        "/api/v1/security/ip-allowlist",
        headers=headers(env["school"]["access_token"], env["tenant_id"]),
        json={"enabled": True, "entries": [ALLOWED]},
    )
    assert unknown_ip.status_code == 422
    assert "cannot be determined" in unknown_ip.json()["detail"]


def test_enable_normalises_and_blocks_other_addresses(client, db):
    env = setup_school(client, "enforce")

    enabled = client.put(
        "/api/v1/security/ip-allowlist",
        headers=env["headers"],
        json={
            "enabled": True,
            "entries": [ALLOWED, " 198.51.100.0/24 ", "203.0.113.10", "2001:db8::/32"],
        },
    )
    assert enabled.status_code == 200, enabled.text
    body = enabled.json()
    assert body["enabled"] is True
    assert body["entries"] == [
        "203.0.113.10/32",
        "198.51.100.0/24",
        "2001:db8::/32",
    ]
    assert body["client_ip_allowed"] is True
    assert body["updated_at"] is not None
    assert db.query(AuditLog).filter(
        AuditLog.action == "security.ip_allowlist_updated"
    ).count() == 1

    inside = client.get("/api/v1/settings", headers=env["headers"])
    assert inside.status_code == 200, inside.text

    in_range = headers(env["school"]["access_token"], env["tenant_id"], "198.51.100.77")
    assert client.get("/api/v1/settings", headers=in_range).status_code == 200

    ipv6 = headers(env["school"]["access_token"], env["tenant_id"], "2001:db8::5")
    assert client.get("/api/v1/settings", headers=ipv6).status_code == 200

    outside = headers(env["school"]["access_token"], env["tenant_id"], BLOCKED)
    denied = client.get("/api/v1/settings", headers=outside)
    assert denied.status_code == 403, denied.text
    assert "IP allow-list" in denied.json()["detail"]

    # A blocked caller cannot even read or disable the policy from that address.
    assert client.get(
        "/api/v1/security/ip-allowlist", headers=outside
    ).status_code == 403

    disabled = client.put(
        "/api/v1/security/ip-allowlist",
        headers=env["headers"],
        json={"enabled": False, "entries": body["entries"]},
    )
    assert disabled.status_code == 200, disabled.text
    assert disabled.json()["enabled"] is False
    assert client.get("/api/v1/settings", headers=outside).status_code == 200


def test_policy_is_tenant_scoped(client, db):
    env = setup_school(client, "tenant-a")
    other = setup_school(client, "tenant-b")

    assert client.put(
        "/api/v1/security/ip-allowlist",
        headers=env["headers"],
        json={"enabled": True, "entries": ["203.0.113.0/24"]},
    ).status_code == 200

    outside = headers(other["school"]["access_token"], other["tenant_id"], BLOCKED)
    assert client.get("/api/v1/settings", headers=outside).status_code == 200
    other_policy = client.get(
        "/api/v1/security/ip-allowlist", headers=outside
    ).json()
    assert other_policy["enabled"] is False

    a_outside = headers(env["school"]["access_token"], env["tenant_id"], BLOCKED)
    assert client.get("/api/v1/settings", headers=a_outside).status_code == 403


def test_missing_migration_keeps_tenant_routes_alive(client, db):
    from sqlalchemy import text

    env = setup_school(client, "nomigration")
    db.execute(text("ALTER TABLE tenant_settings DROP COLUMN ip_allowlist_enabled"))
    db.execute(text("ALTER TABLE tenant_settings DROP COLUMN ip_allowlist_json"))
    db.commit()

    # Existing tenant routes must keep working before migration 023 is applied.
    assert client.get("/api/v1/settings", headers=env["headers"]).status_code == 200
    policy = client.get("/api/v1/security/ip-allowlist", headers=env["headers"])
    assert policy.status_code == 200, policy.text
    assert policy.json()["available"] is False
    assert policy.json()["enabled"] is False
    update = client.put(
        "/api/v1/security/ip-allowlist",
        headers=env["headers"],
        json={"enabled": True, "entries": [ALLOWED]},
    )
    assert update.status_code == 503
    assert "migration 023" in update.json()["detail"]


def test_normalization_and_websocket_helper(client, db):
    assert normalize_ip_entries(["203.0.113.9", "203.0.113.9/32"]) == [
        "203.0.113.9/32"
    ]
    with pytest.raises(ValueError):
        normalize_ip_entries(["x" * 65])
    with pytest.raises(ValueError):
        normalize_ip_entries(["300.1.1.1"])

    env = setup_school(client, "websocket")
    row = TenantSettings(tenant_id=env["tenant_id"])
    db.add(row)
    db.flush()
    assert websocket_ip_allowed(db, env["tenant_id"], BLOCKED, None, None) is True
    assert policy_allows(row, BLOCKED) is True

    row.ip_allowlist_enabled = True
    row.ip_allowlist_json = '["203.0.113.0/24"]'
    db.commit()
    assert websocket_ip_allowed(db, env["tenant_id"], ALLOWED, None, None) is True
    assert websocket_ip_allowed(db, env["tenant_id"], BLOCKED, None, None) is False
    # The trusted forwarded address wins over the socket peer behind a proxy.
    assert (
        websocket_ip_allowed(db, env["tenant_id"], BLOCKED, ALLOWED, None)
        is True
    )
    assert policy_allows(row, "2001:db8::1") is False
