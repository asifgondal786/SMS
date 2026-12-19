import json
import os
import time
from urllib.parse import parse_qs, urlparse

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

os.environ.setdefault("DATABASE_URL", "sqlite:///:memory:")

from app.core.config import settings
from app.core.mfa import (
    MFA_ENROLLMENT_REQUIRED_DETAIL,
    decrypt_secret,
    totp_code,
)
from app.core.security import create_access_token
from app.database import Base, get_db
from app.main import app
from app.models.mfa_models import (
    MfaAttemptLockout,
    MfaChallenge,
    TenantMfaSettings,
    UserMfaRecoveryCode,
    UserMfaSettings,
)
from app.models.models import Membership, Tenant
from app.modules.upgrade_models import AuditLog

engine = create_engine(
    "sqlite:///:memory:",
    connect_args={"check_same_thread": False},
    poolclass=StaticPool,
)
TestingSession = sessionmaker(bind=engine, autoflush=False, autocommit=False)

PASSWORD = "SecurePassword123!"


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


def headers(token, tenant_id=None):
    data = {"Authorization": f"Bearer {token}"}
    if tenant_id:
        data["X-Tenant-Id"] = tenant_id
    return data


def register(client, email, school):
    response = client.post(
        "/api/v1/auth/register",
        json={
            "email": email,
            "password": PASSWORD,
            "full_name": "MFA Admin",
            "school_name": school,
        },
    )
    assert response.status_code == 200, response.text
    return response.json()


def create_user(client, admin_headers, email, role, full_name="MFA User"):
    response = client.post(
        "/api/v1/users",
        headers=admin_headers,
        json={
            "email": email,
            "password": PASSWORD,
            "full_name": full_name,
            "role": role,
        },
    )
    assert response.status_code == 200, response.text
    return response.json()


def login(client, email, password=PASSWORD):
    return client.post(
        "/api/v1/auth/login",
        data={"username": email, "password": password},
    )


def current_step():
    return int(time.time() // max(1, settings.mfa_totp_period_seconds))


def next_totp(secret):
    return totp_code(secret, current_step() + 1)


def start_enrolment(client, token, tenant_id):
    response = client.post(
        "/api/v1/auth/mfa/setup",
        headers=headers(token, tenant_id),
    )
    assert response.status_code == 200, response.text
    return response.json()


def enrol_with_access_token(client, db, token, tenant_id):
    setup = start_enrolment(client, token, tenant_id)
    enabled = client.post(
        "/api/v1/auth/mfa/enable",
        headers=headers(token, tenant_id),
        json={"password": PASSWORD, "code": totp_code(setup["secret"])},
    )
    assert enabled.status_code == 200, enabled.text
    return setup, enabled.json()


def test_enrolment_two_step_login_replay_and_recovery_codes(client, db):
    school = register(client, "mfa-admin@example.com", "MFA School")
    tenant_id = school["tenant_id"]
    admin_headers = headers(school["access_token"], tenant_id)

    setup = start_enrolment(client, school["access_token"], tenant_id)
    assert setup["otpauth_uri"].startswith("otpauth://totp/")
    user_id = client.get("/api/v1/auth/me", headers=admin_headers).json()["id"]
    row = db.query(UserMfaSettings).filter_by(user_id=user_id).one()
    assert row.pending_secret_encrypted
    assert setup["secret"] not in row.pending_secret_encrypted
    assert decrypt_secret(row.pending_secret_encrypted) == setup["secret"]

    missing_password = client.post(
        "/api/v1/auth/mfa/enable",
        headers=admin_headers,
        json={"code": totp_code(setup["secret"])},
    )
    assert missing_password.status_code == 401

    wrong_password = client.post(
        "/api/v1/auth/mfa/enable",
        headers=admin_headers,
        json={"password": "WrongPassword123!", "code": totp_code(setup["secret"])},
    )
    assert wrong_password.status_code == 401
    assert db.query(AuditLog).filter(
        AuditLog.action == "mfa.enrollment_failed"
    ).count() == 1

    enabled = client.post(
        "/api/v1/auth/mfa/enable",
        headers=admin_headers,
        json={"password": PASSWORD, "code": totp_code(setup["secret"])},
    )
    assert enabled.status_code == 200, enabled.text
    body = enabled.json()
    codes = body["recovery_codes"]
    assert len(codes) == settings.mfa_recovery_code_count
    assert len(set(codes)) == len(codes)
    assert body["access_token"]
    assert db.query(UserMfaRecoveryCode).filter_by(
        user_id=row.user_id
    ).count() == len(codes)
    assert all(
        code not in "".join(
            item.code_hash for item in db.query(UserMfaRecoveryCode).all()
        )
        for code in codes
    )
    assert client.get("/api/v1/auth/me", headers=admin_headers).status_code == 401

    login_response = login(client, "mfa-admin@example.com")
    assert login_response.status_code == 200, login_response.text
    login_body = login_response.json()
    assert login_body["mfa_required"] is True
    assert "access_token" not in login_body
    challenge = login_body["mfa_challenge"]

    # A challenge token is never accepted as an access token.
    assert client.get(
        "/api/v1/auth/me", headers=headers(challenge, tenant_id)
    ).status_code == 401

    verified = client.post(
        "/api/v1/auth/mfa/verify",
        json={"mfa_challenge": challenge, "code": next_totp(setup["secret"])},
    )
    assert verified.status_code == 200, verified.text
    access_token = verified.json()["access_token"]
    me = client.get("/api/v1/auth/me", headers=headers(access_token, tenant_id))
    assert me.status_code == 200, me.text
    assert me.json()["mfa_enabled"] is True

    # The challenge is single use.
    assert client.post(
        "/api/v1/auth/mfa/verify",
        json={"mfa_challenge": challenge, "code": next_totp(setup["secret"])},
    ).status_code == 401

    # The same time-step code cannot be replayed on a fresh challenge.
    replay_login = login(client, "mfa-admin@example.com").json()
    replay = client.post(
        "/api/v1/auth/mfa/verify",
        json={
            "mfa_challenge": replay_login["mfa_challenge"],
            "code": next_totp(setup["secret"]),
        },
    )
    assert replay.status_code == 401

    # A recovery code works once and cannot be reused.
    recovery_login = login(client, "mfa-admin@example.com").json()
    used = client.post(
        "/api/v1/auth/mfa/verify",
        json={
            "mfa_challenge": recovery_login["mfa_challenge"],
            "code": codes[0],
        },
    )
    assert used.status_code == 200, used.text
    reused_login = login(client, "mfa-admin@example.com").json()
    reused = client.post(
        "/api/v1/auth/mfa/verify",
        json={
            "mfa_challenge": reused_login["mfa_challenge"],
            "code": codes[0],
        },
    )
    assert reused.status_code == 401

    audit_text = json.dumps(
        [
            {"action": row.action, "metadata": row.metadata_json}
            for row in db.query(AuditLog).filter(
                AuditLog.action.like("mfa.%")
            ).all()
        ]
    )
    assert setup["secret"] not in audit_text
    assert codes[0] not in audit_text
    assert db.query(AuditLog).filter(
        AuditLog.action == "mfa.recovery_code_used"
    ).count() == 1


def test_code_attempt_lockout(client, db):
    school = register(client, "lockout-admin@example.com", "Lockout School")
    tenant_id = school["tenant_id"]
    admin_headers = headers(school["access_token"], tenant_id)
    setup, _ = enrol_with_access_token(
        client, db, school["access_token"], tenant_id
    )
    login_body = login(client, "lockout-admin@example.com").json()
    challenge = login_body["mfa_challenge"]
    bad = "000000" if totp_code(setup["secret"]) != "000000" else "000001"
    for _ in range(settings.mfa_max_failed_attempts):
        response = client.post(
            "/api/v1/auth/mfa/verify",
            json={"mfa_challenge": challenge, "code": bad},
        )
        assert response.status_code == 401, response.text
    locked = client.post(
        "/api/v1/auth/mfa/verify",
        json={"mfa_challenge": challenge, "code": next_totp(setup["secret"])},
    )
    assert locked.status_code == 429
    assert locked.headers.get("Retry-After")
    assert db.query(AuditLog).filter(
        AuditLog.action == "mfa.verify_failed"
    ).count() == settings.mfa_max_failed_attempts
    user_id = db.query(UserMfaSettings).one().user_id
    lock = db.query(MfaAttemptLockout).filter_by(user_id=user_id).one()
    assert lock.locked_until is not None


def test_required_policy_forced_enrolment_and_admin_reset(
    client, db, monkeypatch
):
    school = register(client, "policy-admin@example.com", "Policy School")
    tenant_id = school["tenant_id"]
    _, admin_enabled = enrol_with_access_token(
        client, db, school["access_token"], tenant_id
    )
    admin_headers = headers(admin_enabled["access_token"], tenant_id)
    principal = create_user(
        client, admin_headers, "policy-principal@example.com", "accountant"
    )
    principal_login = login(client, "policy-principal@example.com").json()
    principal_token = principal_login["access_token"]
    principal_headers = headers(principal_token, tenant_id)
    assert client.get("/api/v1/auth/me", headers=principal_headers).status_code == 200

    policy = client.put(
        "/api/v1/security/mfa",
        headers=admin_headers,
        json={"policy": "required", "trust_idp_mfa": False},
    )
    assert policy.status_code == 200, policy.text
    assert policy.json()["available"] is True
    assert policy.json()["policy"] == "required"
    assert policy.json()["enrolled_users"] == 1

    # An existing access token is now limited to MFA/account endpoints.
    blocked = client.get("/api/v1/students", headers=principal_headers)
    assert blocked.status_code == 403
    assert blocked.json()["detail"] == MFA_ENROLLMENT_REQUIRED_DETAIL
    assert client.get(
        "/api/v1/auth/mfa/status", headers=principal_headers
    ).status_code == 200
    assert client.get(
        "/api/v1/auth/me", headers=principal_headers
    ).status_code == 200

    forced = login(client, "policy-principal@example.com").json()
    assert forced["mfa_enrollment_required"] is True
    assert "access_token" not in forced
    challenge = forced["mfa_challenge"]
    assert client.get(
        "/api/v1/auth/me", headers=headers(challenge, tenant_id)
    ).status_code == 401

    setup = client.post(
        "/api/v1/auth/mfa/setup", headers=headers(challenge, tenant_id)
    )
    assert setup.status_code == 200, setup.text
    enabled = client.post(
        "/api/v1/auth/mfa/enable",
        headers=headers(challenge, tenant_id),
        json={"code": totp_code(setup.json()["secret"])},
    )
    assert enabled.status_code == 200, enabled.text
    principal_access = enabled.json()["access_token"]
    me = client.get(
        "/api/v1/auth/me", headers=headers(principal_access, tenant_id)
    ).json()
    assert me["mfa_enabled"] is True
    assert me["mfa_enrollment_required"] is False
    assert client.get(
        "/api/v1/students", headers=headers(principal_access, tenant_id)
    ).status_code == 200

    # The challenge cannot be reused after successful enrolment.
    assert client.post(
        "/api/v1/auth/mfa/setup", headers=headers(challenge, tenant_id)
    ).status_code == 401

    # A school administrator can reset another member's MFA.
    reset = client.post(
        f"/api/v1/users/{principal['id']}/mfa/reset",
        headers=admin_headers,
    )
    assert reset.status_code == 200, reset.text
    assert reset.json()["enabled"] is False
    assert client.get(
        "/api/v1/auth/me", headers=headers(principal_access, tenant_id)
    ).status_code == 401
    assert client.post(
        f"/api/v1/users/{principal['id']}/mfa/reset",
        headers=headers(principal_access, tenant_id),
    ).status_code == 401
    assert db.query(AuditLog).filter(
        AuditLog.action == "mfa.reset_by_admin"
    ).count() == 1

    # Self reset is refused.
    admin_id = client.get("/api/v1/auth/me", headers=admin_headers).json()["id"]
    assert client.post(
        f"/api/v1/users/{admin_id}/mfa/reset", headers=admin_headers
    ).status_code == 403

    # A teacher cannot reset another member.
    teacher = create_user(
        client, admin_headers, "policy-teacher@example.com", "teacher"
    )
    teacher_login = login(client, "policy-teacher@example.com").json()
    teacher_headers = headers(teacher_login["access_token"], tenant_id)
    assert client.post(
        f"/api/v1/users/{principal['id']}/mfa/reset",
        headers=teacher_headers,
    ).status_code == 403

    # Another tenant cannot reset this member.
    other = register(client, "other-policy-admin@example.com", "Other Policy")
    other_headers = headers(other["access_token"], other["tenant_id"])
    assert client.post(
        f"/api/v1/users/{principal['id']}/mfa/reset",
        headers=other_headers,
    ).status_code == 404

    # A platform administrator can reset any account.
    monkeypatch.setattr(
        settings, "platform_admin_emails", "policy-admin@example.com"
    )
    platform_reset = client.post(
        f"/api/v1/platform/users/{principal['id']}/mfa/reset",
        headers=admin_headers,
    )
    assert platform_reset.status_code == 200, platform_reset.text
    assert db.query(AuditLog).filter(
        AuditLog.action == "mfa.reset_by_admin",
        AuditLog.actor_id == admin_id,
    ).count() >= 1


def test_regenerate_and_disable_require_password_and_code(client, db):
    school = register(client, "manage-admin@example.com", "Manage School")
    tenant_id = school["tenant_id"]
    admin_headers = headers(school["access_token"], tenant_id)
    setup, enabled = enrol_with_access_token(
        client, db, school["access_token"], tenant_id
    )
    codes = enabled["recovery_codes"]
    token = enabled["access_token"]

    wrong = client.post(
        "/api/v1/auth/mfa/recovery-codes/regenerate",
        headers=headers(token, tenant_id),
        json={"password": "WrongPassword123!", "code": codes[0]},
    )
    assert wrong.status_code == 401
    assert len(db.query(UserMfaRecoveryCode).all()) == len(codes)

    regenerated = client.post(
        "/api/v1/auth/mfa/recovery-codes/regenerate",
        headers=headers(token, tenant_id),
        json={"password": PASSWORD, "code": codes[0]},
    )
    assert regenerated.status_code == 200, regenerated.text
    new_codes = regenerated.json()["recovery_codes"]
    assert len(new_codes) == settings.mfa_recovery_code_count
    assert set(new_codes).isdisjoint(codes)
    # Old codes no longer work once regenerated.
    old_login = login(client, "manage-admin@example.com").json()
    assert client.post(
        "/api/v1/auth/mfa/verify",
        json={"mfa_challenge": old_login["mfa_challenge"], "code": codes[1]},
    ).status_code == 401

    disabled = client.post(
        "/api/v1/auth/mfa/disable",
        headers=headers(token, tenant_id),
        json={"password": PASSWORD, "code": new_codes[0]},
    )
    assert disabled.status_code == 200, disabled.text
    new_token = disabled.json()["access_token"]
    assert new_token
    assert client.get(
        "/api/v1/auth/me", headers=headers(token, tenant_id)
    ).status_code == 401
    status = client.get(
        "/api/v1/auth/mfa/status", headers=headers(new_token, tenant_id)
    )
    assert status.status_code == 200
    assert status.json()["enabled"] is False
    assert status.json()["recovery_codes_remaining"] == 0
    assert db.query(UserMfaRecoveryCode).filter_by(user_id=setup_user_id(db)).count() == 0
    assert db.query(UserMfaSettings).one().secret_encrypted == ""
    assert db.query(UserMfaSettings).one().enabled is False

    direct = login(client, "manage-admin@example.com")
    assert direct.status_code == 200, direct.text
    assert direct.json()["access_token"]
    assert not direct.json().get("mfa_required")


def setup_user_id(db):
    return db.query(UserMfaSettings).one().user_id


def test_sso_applies_local_mfa_unless_tenant_trusts_idp(client, db):
    school = register(client, "sso-mfa-admin@example.com", "SSO MFA School")
    tenant_id = school["tenant_id"]
    tenant = db.query(Tenant).filter_by(id=tenant_id).one()
    admin_headers = headers(school["access_token"], tenant_id)
    setup, enabled = enrol_with_access_token(
        client, db, school["access_token"], tenant_id
    )
    admin_headers = headers(enabled["access_token"], tenant_id)
    recovery_code = enabled["recovery_codes"][0]

    sso_config = client.put(
        "/api/v1/security/sso",
        headers=admin_headers,
        json={
            "enabled": True,
            "provider_label": "Mock IdP",
            "issuer": "mock://local",
            "client_id": "mock-client",
            "client_secret": "",
            "scopes": "openid email profile",
            "allowed_domains": ["example.com"],
            "default_role": "teacher",
            "jit_provisioning": True,
        },
    )
    assert sso_config.status_code == 200, sso_config.text

    def exchange_via_mock():
        start = client.post(
            f"/api/v1/auth/sso/{tenant.slug}/start",
            json={"login_hint": "sso-mfa-admin@example.com"},
        )
        assert start.status_code == 200, start.text
        parsed = urlparse(start.json()["authorization_url"])
        callback = client.get(
            f"{parsed.path}?{parsed.query}", follow_redirects=False
        )
        assert callback.status_code == 302, callback.text
        location = callback.headers["location"]
        assert "sso_code=" in location, location
        code = parse_qs(urlparse(location).query)["sso_code"][0]
        return client.post("/api/v1/auth/sso/exchange", json={"code": code})

    # Local MFA is required after SSO exchange when the IdP's MFA is not trusted.
    gated = exchange_via_mock()
    assert gated.status_code == 200, gated.text
    assert gated.json()["mfa_required"] is True
    assert "access_token" not in gated.json()
    verified = client.post(
        "/api/v1/auth/mfa/verify",
        json={
            "mfa_challenge": gated.json()["mfa_challenge"],
            "code": recovery_code,
        },
    )
    assert verified.status_code == 200, verified.text
    assert verified.json()["access_token"]

    # When the tenant explicitly trusts IdP MFA, SSO exchange returns directly.
    trusted = client.put(
        "/api/v1/security/mfa",
        headers=admin_headers,
        json={"policy": "optional", "trust_idp_mfa": True},
    )
    assert trusted.status_code == 200, trusted.text
    direct = exchange_via_mock()
    assert direct.status_code == 200, direct.text
    assert direct.json()["access_token"]
    assert not direct.json().get("mfa_required")
    assert db.query(AuditLog).filter(
        AuditLog.action == "auth.sso_idp_mfa_trusted"
    ).count() >= 1

    # A required role that has not enrolled is forced to enrol via SSO too.
    assert client.put(
        "/api/v1/security/mfa",
        headers=admin_headers,
        json={"policy": "required", "trust_idp_mfa": False},
    ).status_code == 200
    principal = create_user(
        client, admin_headers, "sso-principal@example.com", "accountant"
    )
    start = client.post(
        f"/api/v1/auth/sso/{tenant.slug}/start",
        json={"login_hint": "sso-principal@example.com"},
    )
    parsed = urlparse(start.json()["authorization_url"])
    callback = client.get(f"{parsed.path}?{parsed.query}", follow_redirects=False)
    code = parse_qs(urlparse(callback.headers["location"]).query)["sso_code"][0]
    forced = client.post("/api/v1/auth/sso/exchange", json={"code": code})
    assert forced.status_code == 200, forced.text
    assert forced.json()["mfa_enrollment_required"] is True
    assert "access_token" not in forced.json()


def test_pre_migration_compatibility(client, db):
    school = register(client, "legacy-admin@example.com", "Legacy School")
    tenant_id = school["tenant_id"]
    admin_headers = headers(school["access_token"], tenant_id)
    user_id = client.get("/api/v1/auth/me", headers=admin_headers).json()["id"]
    assert db.query(UserMfaSettings).filter_by(user_id=user_id).count() == 0

    for table in (
        UserMfaRecoveryCode.__table__,
        MfaChallenge.__table__,
        MfaAttemptLockout.__table__,
        TenantMfaSettings.__table__,
        UserMfaSettings.__table__,
    ):
        db.execute(text(f"DROP TABLE IF EXISTS {table.name}"))
    db.commit()

    legacy_login = login(client, "legacy-admin@example.com")
    assert legacy_login.status_code == 200, legacy_login.text
    assert legacy_login.json()["access_token"]
    legacy_headers = headers(legacy_login.json()["access_token"], tenant_id)

    status = client.get("/api/v1/auth/mfa/status", headers=legacy_headers)
    assert status.status_code == 200
    assert status.json()["available"] is False
    assert status.json()["enabled"] is False

    policy = client.get("/api/v1/security/mfa", headers=legacy_headers)
    assert policy.status_code == 200
    assert policy.json()["available"] is False

    update = client.put(
        "/api/v1/security/mfa",
        headers=legacy_headers,
        json={"policy": "required", "trust_idp_mfa": False},
    )
    assert update.status_code == 503
    assert "migration 026" in update.json()["detail"]

    setup = client.post("/api/v1/auth/mfa/setup", headers=legacy_headers)
    assert setup.status_code == 503
    assert "migration 026" in setup.json()["detail"]

    me = client.get("/api/v1/auth/me", headers=legacy_headers)
    assert me.status_code == 200
    assert me.json()["mfa_available"] is False
    assert me.json()["mfa_enabled"] is False

    assert client.get("/api/v1/auth/mfa/status").status_code == 401


def test_mfa_status_requires_authentication(client):
    assert client.get("/api/v1/auth/mfa/status").status_code == 401
    assert client.get("/api/v1/security/mfa").status_code == 401
    assert client.put(
        "/api/v1/security/mfa",
        json={"policy": "required", "trust_idp_mfa": False},
    ).status_code == 401
