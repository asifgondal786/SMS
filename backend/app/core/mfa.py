"""TOTP multi-factor authentication helpers and schema-compatibility loaders.

MFA is additive (migration ``026``): a deployment still on revision ``025``
keeps serving every existing route. MFA reads report ``available: false`` and
MFA writes return ``503`` naming migration ``026`` until it is applied.
"""

import base64
import hashlib
import hmac
import logging
import secrets
import struct
import time
from datetime import datetime, timedelta, timezone
from urllib.parse import quote, urlencode
from uuid import uuid4

from fastapi import HTTPException
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.security import create_mfa_challenge_token, decode_mfa_challenge_token
from app.core.sso import decrypt_secret, encrypt_secret
from app.models.mfa_models import (
    MfaAttemptLockout,
    MfaChallenge,
    TenantMfaSettings,
    UserMfaRecoveryCode,
    UserMfaSettings,
)
from app.modules.upgrade_models import AuditLog

logger = logging.getLogger(__name__)

MFA_REQUIRED_ROLES = ("school_admin", "principal", "accountant")
MFA_UNAVAILABLE_DETAIL = (
    "Multi-factor authentication is unavailable until database migration 026 "
    "is applied"
)
MFA_ENROLLMENT_REQUIRED_DETAIL = (
    "Multi-factor authentication enrolment is required by your school before "
    "you can continue"
)
_RECOVERY_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
_schema_warning_logged = False


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _aware(value: datetime | None) -> datetime | None:
    if value is None:
        return None
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value


def _log_missing_schema() -> None:
    global _schema_warning_logged
    if not _schema_warning_logged:
        _schema_warning_logged = True
        logger.warning(
            "MFA tables are missing; apply migration 026 to enable MFA",
            exc_info=True,
        )


def mfa_schema_ready(db: Session) -> bool:
    try:
        db.execute(text("SELECT 1 FROM user_mfa_settings WHERE 1 = 0"))
        return True
    except SQLAlchemyError:
        db.rollback()
        _log_missing_schema()
        return False


def availability(db: Session, table_model) -> bool:
    """Check one MFA table exists without leaving a failed transaction."""

    name = table_model.__tablename__
    try:
        db.execute(text(f"SELECT 1 FROM {name} WHERE 1 = 0"))
        return True
    except SQLAlchemyError:
        db.rollback()
        _log_missing_schema()
        return False


def load_mfa_settings(
    db: Session, user_id: str
) -> tuple[UserMfaSettings | None, bool]:
    try:
        row = db.query(UserMfaSettings).filter_by(user_id=user_id).first()
    except SQLAlchemyError:
        db.rollback()
        _log_missing_schema()
        return None, False
    return row, True


def load_tenant_mfa_settings(
    db: Session, tenant_id: str
) -> tuple[TenantMfaSettings | None, bool]:
    try:
        row = db.query(TenantMfaSettings).filter_by(tenant_id=tenant_id).first()
    except SQLAlchemyError:
        db.rollback()
        _log_missing_schema()
        return None, False
    return row, True


def load_policy(db: Session, tenant_id: str) -> tuple[str, bool]:
    """Return ``(policy, ready)``; a missing schema means optional policy."""

    row, ready = load_tenant_mfa_settings(db, tenant_id)
    if not ready or row is None:
        return "optional", ready
    return ("required" if row.policy == "required" else "optional"), ready


def trust_idp_mfa(db: Session, tenant_id: str) -> bool:
    row, ready = load_tenant_mfa_settings(db, tenant_id)
    if not ready or row is None:
        return False
    return bool(row.trust_idp_mfa)


def role_requires_mfa(policy: str, role: str | None) -> bool:
    return policy == "required" and (role or "") in MFA_REQUIRED_ROLES


def enrollment_required(
    db: Session, tenant_id: str, role: str | None, user_id: str
) -> tuple[bool, bool]:
    """Return ``(required, mfa_enabled)`` for a membership role."""

    policy, ready = load_policy(db, tenant_id)
    if not ready:
        return False, False
    row, ready = load_mfa_settings(db, user_id)
    if not ready:
        return False, False
    enabled = bool(row is not None and row.enabled)
    return role_requires_mfa(policy, role) and not enabled, enabled


def mfa_enabled(db: Session, user_id: str) -> bool:
    row, ready = load_mfa_settings(db, user_id)
    return bool(ready and row is not None and row.enabled)


def count_enrolled_users(db: Session, tenant_ids: list[str]) -> int:
    try:
        from app.models.models import Membership

        return (
            db.query(Membership.user_id)
            .join(UserMfaSettings, UserMfaSettings.user_id == Membership.user_id)
            .filter(
                Membership.tenant_id.in_(tenant_ids),
                Membership.status == "active",
                UserMfaSettings.enabled == True,  # noqa: E712
            )
            .distinct()
            .count()
        )
    except SQLAlchemyError:
        db.rollback()
        return 0


# ---------------------------------------------------------------------------
# TOTP (RFC 6238)
# ---------------------------------------------------------------------------


def generate_totp_secret() -> str:
    return base64.b32encode(secrets.token_bytes(20)).decode("ascii").rstrip("=")


def _secret_bytes(secret: str) -> bytes:
    normalized = (secret or "").strip().replace(" ", "").upper()
    padding = "=" * (-len(normalized) % 8)
    return base64.b32decode(normalized + padding, casefold=True)


def totp_code(secret: str, step: int | None = None) -> str:
    period = max(1, int(settings.mfa_totp_period_seconds))
    digits = max(6, min(10, int(settings.mfa_totp_digits)))
    counter = int(time.time() // period) if step is None else int(step)
    digest = hmac.new(
        _secret_bytes(secret), struct.pack(">Q", counter), hashlib.sha1
    ).digest()
    offset = digest[-1] & 0x0F
    binary = struct.unpack(">I", digest[offset : offset + 4])[0] & 0x7FFFFFFF
    return f"{binary % (10 ** digits):0{digits}d}"


def verify_totp(
    secret: str,
    code: str,
    *,
    last_used_step: int | None = None,
    now_ts: float | None = None,
) -> int | None:
    """Return the matched time step, or ``None`` when the code is invalid.

    Codes outside the configured small clock-skew window are rejected, and a
    time step already accepted (``<= last_used_step``) is rejected even if the
    code is still inside the window, giving per-step replay protection.
    """

    period = max(1, int(settings.mfa_totp_period_seconds))
    digits = max(6, min(10, int(settings.mfa_totp_digits)))
    candidate = (code or "").strip()
    if len(candidate) != digits or not candidate.isdigit():
        return None
    current = int((time.time() if now_ts is None else now_ts) // period)
    skew = max(0, min(5, int(settings.mfa_skew_steps)))
    matched = None
    for step in range(current - skew, current + skew + 1):
        try:
            expected = totp_code(secret, step)
        except (ValueError, TypeError):
            return None
        if hmac.compare_digest(candidate, expected):
            matched = step
    if matched is None:
        return None
    if last_used_step is not None and matched <= int(last_used_step):
        return None
    return matched


def otpauth_uri(secret: str, account_email: str) -> str:
    issuer = (settings.mfa_issuer or "Unified School").strip()
    label = quote(f"{issuer}:{account_email.strip().lower()}", safe="")
    params = urlencode(
        {
            "secret": secret,
            "issuer": issuer,
            "algorithm": "SHA1",
            "digits": max(6, min(10, int(settings.mfa_totp_digits))),
            "period": max(1, int(settings.mfa_totp_period_seconds)),
        }
    )
    return f"otpauth://totp/{label}?{params}"


# ---------------------------------------------------------------------------
# Recovery codes
# ---------------------------------------------------------------------------


def normalize_recovery_code(value: str) -> str:
    return "".join(
        char for char in (value or "").upper() if char.isalnum()
    )


def hash_recovery_code(value: str) -> str:
    return hashlib.sha256(
        normalize_recovery_code(value).encode("utf-8")
    ).hexdigest()


def generate_recovery_code() -> str:
    raw = "".join(secrets.choice(_RECOVERY_ALPHABET) for _ in range(10))
    return f"{raw[:5]}-{raw[5:]}"


def replace_recovery_codes(db: Session, user_id: str) -> list[str]:
    count = max(1, min(20, int(settings.mfa_recovery_code_count)))
    db.query(UserMfaRecoveryCode).filter_by(user_id=user_id).delete(
        synchronize_session="fetch"
    )
    codes: list[str] = []
    seen: set[str] = set()
    while len(codes) < count:
        code = generate_recovery_code()
        digest = hash_recovery_code(code)
        if digest in seen:
            continue
        seen.add(digest)
        codes.append(code)
        db.add(
            UserMfaRecoveryCode(user_id=user_id, code_hash=digest)
        )
    return codes


def use_recovery_code(db: Session, user_id: str, raw_code: str) -> bool:
    normalized = normalize_recovery_code(raw_code)
    if len(normalized) != 10:
        return False
    row = db.query(UserMfaRecoveryCode).filter(
        UserMfaRecoveryCode.user_id == user_id,
        UserMfaRecoveryCode.code_hash == hash_recovery_code(raw_code),
        UserMfaRecoveryCode.used_at.is_(None),
    ).first()
    if row is None:
        return False
    row.used_at = _now()
    return True


def remaining_recovery_codes(db: Session, user_id: str) -> int:
    try:
        return db.query(UserMfaRecoveryCode).filter(
            UserMfaRecoveryCode.user_id == user_id,
            UserMfaRecoveryCode.used_at.is_(None),
        ).count()
    except SQLAlchemyError:
        db.rollback()
        return 0


# ---------------------------------------------------------------------------
# Attempt lockout
# ---------------------------------------------------------------------------


def check_lockout(db: Session, user_id: str) -> None:
    try:
        row = db.query(MfaAttemptLockout).filter_by(user_id=user_id).first()
    except SQLAlchemyError:
        db.rollback()
        _log_missing_schema()
        raise HTTPException(503, MFA_UNAVAILABLE_DETAIL) from None
    if row is None or row.locked_until is None:
        return
    locked_until = _aware(row.locked_until)
    now_value = _now()
    if locked_until and locked_until > now_value:
        retry_after = max(1, int((locked_until - now_value).total_seconds()))
        raise HTTPException(
            429,
            "Too many invalid verification codes. Try again later.",
            headers={"Retry-After": str(retry_after)},
        )


def record_attempt_failure(db: Session, user_id: str) -> datetime | None:
    """Record a failed code attempt and return the lockout expiry, if any."""

    row = db.query(MfaAttemptLockout).filter_by(user_id=user_id).first()
    if row is None:
        row = MfaAttemptLockout(user_id=user_id, failed_attempts=0)
        db.add(row)
    row.failed_attempts = int(row.failed_attempts or 0) + 1
    max_attempts = max(1, int(settings.mfa_max_failed_attempts))
    locked_until = None
    if row.failed_attempts >= max_attempts:
        row.failed_attempts = 0
        locked_until = _now() + timedelta(
            minutes=max(1, int(settings.mfa_lockout_minutes))
        )
        row.locked_until = locked_until
    row.updated_at = _now()
    return locked_until


def record_attempt_success(db: Session, user_id: str) -> None:
    row = db.query(MfaAttemptLockout).filter_by(user_id=user_id).first()
    if row is not None:
        row.failed_attempts = 0
        row.locked_until = None
        row.updated_at = _now()


# ---------------------------------------------------------------------------
# Challenge tokens (single-use, short-lived, never access tokens)
# ---------------------------------------------------------------------------


def issue_mfa_challenge_for_user(
    db: Session, user, tenant_id: str, purpose: str
) -> tuple[str, int]:
    ttl = max(30, int(settings.mfa_challenge_ttl_seconds))
    jti = str(uuid4())
    token = create_mfa_challenge_token(
        user.id,
        user.token_version,
        jti=jti,
        tenant_id=tenant_id,
        purpose=purpose,
    )
    db.add(
        MfaChallenge(
            id=jti,
            user_id=user.id,
            tenant_id=tenant_id,
            purpose=purpose,
            token_hash=hashlib.sha256(token.encode()).hexdigest(),
            expires_at=_now() + timedelta(seconds=ttl),
        )
    )
    return token, ttl


def load_mfa_challenge(db: Session, raw_token: str) -> tuple[MfaChallenge, dict] | None:
    payload = decode_mfa_challenge_token(raw_token or "")
    if payload is None:
        return None
    try:
        row = db.query(MfaChallenge).filter_by(id=payload["jti"]).first()
    except SQLAlchemyError:
        db.rollback()
        _log_missing_schema()
        raise HTTPException(503, MFA_UNAVAILABLE_DETAIL) from None
    if row is None or row.used_at is not None:
        return None
    if row.user_id != payload["sub"] or row.tenant_id != payload["tid"]:
        return None
    if row.purpose != payload["pur"]:
        return None
    token_hash = hashlib.sha256((raw_token or "").encode()).hexdigest()
    if not hmac.compare_digest(row.token_hash, token_hash):
        return None
    expires_at = _aware(row.expires_at)
    if expires_at is None or expires_at <= _now():
        return None
    return row, payload


def consume_mfa_challenge(row: MfaChallenge) -> None:
    row.used_at = _now()


# ---------------------------------------------------------------------------
# Audit
# ---------------------------------------------------------------------------


def audit_mfa(
    db: Session,
    *,
    tenant_id: str,
    actor_id: str | None,
    action: str,
    resource_id: str | None,
    metadata: dict | None = None,
) -> None:
    """Append an MFA audit row. Callers never pass secrets, codes or tokens."""

    db.add(
        AuditLog(
            tenant_id=tenant_id,
            actor_id=actor_id,
            action=action,
            resource_type="user",
            resource_id=resource_id,
            metadata_json=metadata or {},
        )
    )


def verify_password_or_401(user, password: str, verify_password_fn) -> None:
    if not user or not verify_password_fn(password or "", user.password_hash):
        raise HTTPException(401, "Current password is incorrect")
