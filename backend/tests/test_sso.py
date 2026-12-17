import base64
import json
from datetime import datetime, timedelta, timezone
from urllib.parse import parse_qs, urlparse

import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi.testclient import TestClient
from jose import jwt
from sqlalchemy import create_engine, text
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

import os

os.environ.setdefault("DATABASE_URL", "sqlite:///:memory:")

from app.api import sso_routes
from app.core import sso as sso_core
from app.core.config import settings
from app.core.security import create_access_token
from app.database import Base, get_db
from app.main import app
from app.models.models import Membership, Tenant
from app.models.sso_models import SsoLoginState, TenantSsoConfig
from app.modules.upgrade_models import AuditLog, Role, UserRole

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
    sso_core._discovery_cache.clear()
    sso_core._jwks_cache.clear()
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
            "full_name": "SSO Admin",
            "school_name": school,
        },
    )
    assert response.status_code == 200, response.text
    return response.json()


def auth(token, tenant_id=None):
    data = {"Authorization": f"Bearer {token}"}
    if tenant_id:
        data["X-Tenant-Id"] = tenant_id
    return data


def setup_school(client, db, suffix):
    school = register(client, f"sso-{suffix}@example.com", f"SSO School {suffix}")
    tenant = db.query(Tenant).filter_by(id=school["tenant_id"]).first()
    return {
        "school": school,
        "tenant": tenant,
        "headers": auth(school["access_token"], school["tenant_id"]),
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


def enable_mock(client, env, **overrides):
    payload = {
        "enabled": True,
        "provider_label": "Mock IdP",
        "issuer": "mock://local",
        "client_id": "mock-client",
        "client_secret": "",
        "scopes": "openid email profile",
        "allowed_domains": ["example.com"],
        "default_role": "teacher",
        "jit_provisioning": True,
    }
    payload.update(overrides)
    return client.put(
        "/api/v1/security/sso", headers=env["headers"], json=payload
    )


def start_mock(client, slug, email):
    response = client.post(
        f"/api/v1/auth/sso/{slug}/start", json={"login_hint": email}
    )
    assert response.status_code == 200, response.text
    return response.json()["authorization_url"]


def follow_callback(client, authorization_url):
    parsed = urlparse(authorization_url)
    response = client.get(
        f"{parsed.path}?{parsed.query}", follow_redirects=False
    )
    assert response.status_code == 302, response.text
    return response.headers["location"]


def test_config_defaults_permissions_and_validation(client, db):
    env = setup_school(client, db, "config")
    teacher = create_user(
        client, env["headers"], "sso-teacher@example.com", "teacher", "Teacher"
    )
    teacher_headers = auth(create_user_token(teacher), env["tenant_id"])

    response = client.get("/api/v1/security/sso", headers=env["headers"])
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["available"] is True
    assert body["enabled"] is False
    assert body["has_client_secret"] is False
    assert body["default_role"] == "student"
    assert body["allowed_roles"] == [
        "student",
        "teacher",
        "parent",
        "accountant",
        "receptionist",
    ]
    assert "client_secret" not in body
    assert body["callback_url"].endswith("/api/v1/auth/sso/callback")
    assert body["mock_provider_allowed"] is True

    assert client.get(
        "/api/v1/security/sso", headers=teacher_headers
    ).status_code == 403
    assert client.put(
        "/api/v1/security/sso", headers=teacher_headers, json={}
    ).status_code == 403

    # Enabling requires issuer, client ID, domain and secret for a real issuer.
    assert enable_mock(
        client, env, issuer="https://idp.example.com", client_secret=""
    ).status_code == 422
    assert enable_mock(
        client, env, allowed_domains=[]
    ).status_code == 422
    assert enable_mock(
        client, env, allowed_domains=["not a domain"]
    ).status_code == 422
    assert enable_mock(
        client, env, default_role="school_admin"
    ).status_code == 422

    saved = enable_mock(
        client,
        env,
        issuer="https://idp.example.com",
        client_secret="top-secret-value",
        allowed_domains=["Example.com", "example.com", "staff.example.com"],
        provider_label="Example IdP",
    )
    assert saved.status_code == 200, saved.text
    data = saved.json()
    assert data["enabled"] is True
    assert data["has_client_secret"] is True
    assert data["allowed_domains"] == ["example.com", "staff.example.com"]
    assert "top-secret-value" not in saved.text
    row = db.query(TenantSsoConfig).filter_by(tenant_id=env["tenant_id"]).one()
    assert "top-secret-value" not in row.client_secret_encrypted
    assert sso_core.decrypt_secret(row.client_secret_encrypted) == "top-secret-value"

    # Omitting client_secret keeps the stored value; empty string clears it.
    kept = client.put(
        "/api/v1/security/sso",
        headers=env["headers"],
        json={
            "enabled": False,
            "provider_label": "Example IdP",
            "issuer": "https://idp.example.com",
            "client_id": "client-1",
            "allowed_domains": ["example.com"],
            "default_role": "student",
            "jit_provisioning": False,
        },
    )
    assert kept.status_code == 200, kept.text
    assert kept.json()["has_client_secret"] is True
    cleared = client.put(
        "/api/v1/security/sso",
        headers=env["headers"],
        json={
            "enabled": False,
            "issuer": "https://idp.example.com",
            "client_id": "client-1",
            "client_secret": "",
            "allowed_domains": ["example.com"],
        },
    )
    assert cleared.status_code == 200
    assert cleared.json()["has_client_secret"] is False
    assert db.query(AuditLog).filter(
        AuditLog.action == "security.sso_updated"
    ).count() >= 2

    other = setup_school(client, db, "config-other")
    other_body = client.get("/api/v1/security/sso", headers=other["headers"]).json()
    assert other_body["enabled"] is False
    assert other_body["issuer"] == ""


def create_user_token(user):
    return create_access_token(user["id"])


def test_mock_provider_end_to_end_and_replay_protection(client, db):
    env = setup_school(client, db, "mock")
    saved = enable_mock(client, env)
    assert saved.status_code == 200, saved.text
    slug = env["tenant"].slug

    info = client.get(f"/api/v1/auth/sso/{slug}")
    assert info.status_code == 200
    assert info.json() == {
        "available": True,
        "enabled": True,
        "provider_label": "Mock IdP",
    }
    assert client.get("/api/v1/auth/sso/unknown-school").status_code == 404

    authorization_url = start_mock(client, slug, "new.teacher@example.com")
    assert authorization_url.startswith("http://testserver/api/v1/auth/sso/callback")
    location = follow_callback(client, authorization_url)
    assert location.startswith("http://localhost:5173/?sso_code="), location
    exchange_code = parse_qs(urlparse(location).query)["sso_code"][0]

    # The callback state is single use.
    replay = follow_callback(client, authorization_url)
    assert "sso_error=invalid_state" in replay

    exchanged = client.post(
        "/api/v1/auth/sso/exchange", json={"code": exchange_code}
    )
    assert exchanged.status_code == 200, exchanged.text
    token = exchanged.json()["access_token"]
    assert exchanged.json()["tenant_id"] == env["tenant_id"]
    me = client.get("/api/v1/auth/me", headers=auth(token, env["tenant_id"]))
    assert me.status_code == 200, me.text
    profile = me.json()
    assert profile["email"] == "new.teacher@example.com"
    assert profile["role"] == "teacher"
    assert profile["tenant_id"] == env["tenant_id"]

    # The exchange code is single use.
    assert client.post(
        "/api/v1/auth/sso/exchange", json={"code": exchange_code}
    ).status_code == 400

    membership = db.query(Membership).filter_by(
        tenant_id=env["tenant_id"], user_id=profile["id"]
    ).one()
    assert membership.role == "teacher"
    assert db.query(UserRole).filter_by(
        tenant_id=env["tenant_id"], user_id=profile["id"]
    ).count() == 1
    assert db.query(AuditLog).filter(
        AuditLog.tenant_id == env["tenant_id"], AuditLog.action == "auth.sso_login"
    ).count() == 1
    assert db.query(AuditLog).filter(
        AuditLog.tenant_id == env["tenant_id"],
        AuditLog.action == "auth.sso_jit_provisioned",
    ).count() == 1


def test_domain_jit_and_disabled_rules(client, db):
    env = setup_school(client, db, "rules")
    slug = env["tenant"].slug
    assert enable_mock(client, env).status_code == 200

    # Unknown domain is rejected even with JIT enabled.
    location = follow_callback(
        client, start_mock(client, slug, "someone@other-domain.org")
    )
    assert "sso_error=domain_not_allowed" in location

    # JIT disabled: unknown user is rejected.
    assert enable_mock(client, env, jit_provisioning=False).status_code == 200
    location = follow_callback(
        client, start_mock(client, slug, "new.student@example.com")
    )
    assert "sso_error=not_provisioned" in location

    # Existing school member can sign in with JIT disabled.
    existing = create_user(
        client, env["headers"], "member@example.com", "parent", "Existing Parent"
    )
    location = follow_callback(
        client, start_mock(client, slug, "member@example.com")
    )
    exchange_code = parse_qs(urlparse(location).query)["sso_code"][0]
    exchanged = client.post(
        "/api/v1/auth/sso/exchange", json={"code": exchange_code}
    )
    assert exchanged.status_code == 200, exchanged.text
    me = client.get(
        "/api/v1/auth/me", headers=auth(exchanged.json()["access_token"])
    ).json()
    assert me["id"] == existing["id"]
    assert me["role"] == "parent"

    # Existing user from another school without a membership here is rejected
    # when JIT is off.
    other = setup_school(client, db, "rules-other")
    location = follow_callback(
        client, start_mock(client, slug, "sso-rules-other@example.com")
    )
    assert "sso_error=not_provisioned" in location

    # Disabled SSO refuses to start.
    assert enable_mock(client, env, enabled=False).status_code == 200
    assert client.get(f"/api/v1/auth/sso/{slug}").json()["enabled"] is False
    assert client.post(
        f"/api/v1/auth/sso/{slug}/start", json={"login_hint": "x@example.com"}
    ).status_code == 404

    # Inactive membership is never silently reactivated.
    assert enable_mock(client, env).status_code == 200
    membership = db.query(Membership).filter_by(
        tenant_id=env["tenant_id"], user_id=existing["id"]
    ).one()
    membership.status = "inactive"
    db.commit()
    location = follow_callback(
        client, start_mock(client, slug, "member@example.com")
    )
    assert "sso_error=membership_inactive" in location


def _rsa_keypair():
    private_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    pem = private_key.private_bytes(
        serialization.Encoding.PEM,
        serialization.PrivateFormat.PKCS8,
        serialization.NoEncryption(),
    ).decode("ascii")
    numbers = private_key.public_key().public_numbers()

    def encode_int(value):
        raw = value.to_bytes((value.bit_length() + 7) // 8, "big")
        return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")

    jwk = {
        "kty": "RSA",
        "kid": "test-key",
        "use": "sig",
        "alg": "RS256",
        "n": encode_int(numbers.n),
        "e": encode_int(numbers.e),
    }
    return pem, jwk


def test_real_oidc_token_validation(client, db, monkeypatch):
    pem, jwk = _rsa_keypair()
    issuer = "https://idp.example.com"
    discovery = {
        "issuer": issuer,
        "authorization_endpoint": f"{issuer}/authorize",
        "token_endpoint": f"{issuer}/token",
        "jwks_uri": f"{issuer}/jwks",
    }
    monkeypatch.setattr(sso_routes, "get_discovery", lambda value: discovery)
    monkeypatch.setattr(
        sso_core, "get_jwks", lambda uri: {"keys": [jwk]}
    )

    env = setup_school(client, db, "oidc")
    slug = env["tenant"].slug
    saved = enable_mock(
        client,
        env,
        issuer=issuer,
        client_id="school-client",
        client_secret="oidc-secret",
        allowed_domains=["example.com"],
        jit_provisioning=True,
        default_role="student",
    )
    assert saved.status_code == 200, saved.text
    assert saved.json()["issuer"] == issuer

    def run_flow(claims_overrides, token_overrides=None, exchange_code="auth-code"):
        response = client.post(
            f"/api/v1/auth/sso/{slug}/start",
            json={"login_hint": "ignored@example.com"},
        )
        assert response.status_code == 200, response.text
        authorization_url = response.json()["authorization_url"]
        parsed = urlparse(authorization_url)
        query = parse_qs(parsed.query)
        assert parsed.netloc == "idp.example.com"
        assert query["response_type"] == ["code"]
        assert query["client_id"] == ["school-client"]
        assert query["code_challenge_method"] == ["S256"]
        assert query["code_challenge"][0]
        nonce = query["nonce"][0]
        state = query["state"][0]
        now = datetime.now(timezone.utc)
        claims = {
            "iss": issuer,
            "aud": "school-client",
            "sub": "idp-user-1",
            "email": "sso.student@example.com",
            "email_verified": True,
            "name": "SSO Student",
            "nonce": nonce,
            "iat": now,
            "exp": now + timedelta(minutes=5),
        }
        claims.update(claims_overrides)
        if claims_overrides.get("nonce") is None and "nonce" in claims_overrides:
            claims.pop("nonce")
        token = jwt.encode(
            claims, pem, algorithm="RS256", headers={"kid": "test-key"}
        )
        if token_overrides:
            token = token_overrides(token)
        captured = {}

        def fake_exchange(config_row, discovery_value, **kwargs):
            captured.update(kwargs)
            return {"id_token": token}

        monkeypatch.setattr(
            sso_routes, "exchange_authorization_code", fake_exchange
        )
        callback = client.get(
            f"/api/v1/auth/sso/callback?code={exchange_code}&state={state}",
            follow_redirects=False,
        )
        assert callback.status_code == 302, callback.text
        assert captured["code"] == exchange_code
        assert captured["redirect_uri"].endswith("/api/v1/auth/sso/callback")
        return callback.headers["location"]

    # Valid token creates the user and issues an exchange code.
    location = run_flow({})
    assert "sso_code=" in location, location
    code = parse_qs(urlparse(location).query)["sso_code"][0]
    exchanged = client.post("/api/v1/auth/sso/exchange", json={"code": code})
    assert exchanged.status_code == 200, exchanged.text
    me = client.get(
        "/api/v1/auth/me", headers=auth(exchanged.json()["access_token"])
    ).json()
    assert me["email"] == "sso.student@example.com"
    assert me["role"] == "student"

    # Wrong nonce, expired token, wrong audience, wrong issuer and bad
    # signature are all rejected without creating users.
    assert "sso_error=invalid_nonce" in run_flow({"nonce": "different-nonce"})
    assert "sso_error=invalid_id_token" in run_flow(
        {"exp": datetime.now(timezone.utc) - timedelta(minutes=5)}
    )
    assert "sso_error=invalid_id_token" in run_flow({"aud": "another-client"})
    assert "sso_error=invalid_id_token" in run_flow({"iss": "https://evil.example"})
    assert "sso_error=invalid_id_token" in run_flow(
        {}, token_overrides=lambda value: value[:-4] + "AAAA"
    )
    def unsigned_token(_value):
        def b64(data):
            raw = json.dumps(data).encode("utf-8")
            return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")

        now = datetime.now(timezone.utc)
        return (
            b64({"alg": "none", "typ": "JWT"})
            + "."
            + b64(
                {
                    "iss": issuer,
                    "aud": "school-client",
                    "sub": "x",
                    "email": "x@example.com",
                    "exp": int((now + timedelta(minutes=5)).timestamp()),
                }
            )
            + "."
        )

    assert "sso_error=invalid_id_token" in run_flow(
        {"alg": "none"}, token_overrides=unsigned_token
    )
    assert "sso_error=email_unverified" in run_flow({"email_verified": False})
    assert "sso_error=missing_email" in run_flow({"email": ""})
    assert "sso_error=domain_not_allowed" in run_flow(
        {"email": "someone@other-domain.org"}
    )
    assert db.query(AuditLog).filter(
        AuditLog.tenant_id == env["tenant_id"], AuditLog.action == "auth.sso_login"
    ).count() == 1

    # Expired and mismatched states are rejected before any provider call.
    expired = client.get(
        "/api/v1/auth/sso/callback?code=auth-code&state=missing",
        follow_redirects=False,
    )
    assert "sso_error=invalid_state" in expired.headers["location"]
    provider_error = client.get(
        "/api/v1/auth/sso/callback?error=access_denied&state=x",
        follow_redirects=False,
    )
    assert "sso_error=provider_error" in provider_error.headers["location"]


def test_production_disables_mock_and_expired_state(client, db, monkeypatch):
    env = setup_school(client, db, "production")
    monkeypatch.setattr(settings, "app_env", "production")
    response = enable_mock(client, env)
    assert response.status_code == 422
    assert "mock" in response.json()["detail"].lower()
    assert "sso://" not in response.text
    http_issuer = enable_mock(
        client, env, issuer="http://idp.example.com", client_secret="s"
    )
    assert http_issuer.status_code == 422
    assert "https" in http_issuer.json()["detail"].lower()

    # A stored mock config is inert in production.
    monkeypatch.setattr(settings, "app_env", "development")
    assert enable_mock(client, env).status_code == 200
    monkeypatch.setattr(settings, "app_env", "production")
    slug = env["tenant"].slug
    assert client.post(
        f"/api/v1/auth/sso/{slug}/start", json={"login_hint": "a@example.com"}
    ).status_code == 503

    monkeypatch.setattr(settings, "app_env", "development")
    authorization_url = start_mock(client, slug, "a@example.com")
    row = db.query(SsoLoginState).first()
    row.expires_at = datetime.now(timezone.utc) - timedelta(minutes=1)
    db.commit()
    location = follow_callback(client, authorization_url)
    assert "sso_error=invalid_state" in location


def test_missing_migration_keeps_routes_alive(client, db):
    env = setup_school(client, db, "nomigration")
    db.execute(text("DROP TABLE sso_exchange_codes"))
    db.execute(text("DROP TABLE sso_login_states"))
    db.execute(text("DROP TABLE tenant_sso_configs"))
    db.commit()

    assert client.get("/api/v1/settings", headers=env["headers"]).status_code == 200
    config = client.get("/api/v1/security/sso", headers=env["headers"])
    assert config.status_code == 200, config.text
    assert config.json()["available"] is False
    assert config.json()["enabled"] is False
    update = client.put(
        "/api/v1/security/sso",
        headers=env["headers"],
        json={"enabled": False, "issuer": "", "client_id": "", "allowed_domains": []},
    )
    assert update.status_code == 503
    assert "migration 024" in update.json()["detail"]

    info = client.get(f"/api/v1/auth/sso/{env['tenant'].slug}")
    assert info.status_code == 200
    assert info.json()["available"] is False
    start = client.post(
        f"/api/v1/auth/sso/{env['tenant'].slug}/start",
        json={"login_hint": "a@example.com"},
    )
    assert start.status_code == 503
    assert "migration 024" in start.json()["detail"]
