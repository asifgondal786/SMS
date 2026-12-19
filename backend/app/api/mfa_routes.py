"""Multi-factor authentication (TOTP) routes.

Account MFA is additive to the existing password/JWT flow:

- ``POST /auth/login`` returns a short-lived ``mfa_challenge`` token instead of
  an access token when the account has MFA enabled, or when the school policy
  requires MFA for the member's role but the account is not enrolled yet.
- ``POST /auth/mfa/verify`` redeems a ``verify`` challenge for a normal access
  token. ``POST /auth/mfa/setup`` and ``POST /auth/mfa/enable`` accept either a
  normal access token (voluntary enrolment) or a single-use ``enroll``
  challenge issued by login/SSO (forced enrolment).
- The challenge token can never be used as an access token: the access-token
  decoder rejects any ``typ`` other than ``access``.

School administrators manage the tenant policy under ``/security/mfa`` and can
reset a member's MFA under ``/users/{user_id}/mfa/reset``. Platform
administrators can reset any account under ``/platform/users/{user_id}/mfa/reset``.
"""

from datetime import datetime, timezone

from fastapi import APIRouter, Depends, Header, HTTPException, Request
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.core.authorization import require_permission
from app.core.config import settings
from app.core.ip_access import enforce_tenant_ip_allowlist
from app.core.mfa import (
    MFA_REQUIRED_ROLES,
    MFA_UNAVAILABLE_DETAIL,
    audit_mfa,
    check_lockout,
    consume_mfa_challenge,
    count_enrolled_users,
    enrollment_required,
    generate_totp_secret,
    issue_mfa_challenge_for_user,
    load_mfa_challenge,
    load_mfa_settings,
    load_policy,
    load_tenant_mfa_settings,
    mfa_schema_ready,
    otpauth_uri,
    record_attempt_failure,
    record_attempt_success,
    remaining_recovery_codes,
    replace_recovery_codes,
    trust_idp_mfa,
    use_recovery_code,
    verify_totp,
)
from app.core.platform import is_platform_admin
from app.core.rate_limit import auth_rate_limit
from app.core.security import (
    create_access_token,
    decode_access_token,
    verify_password,
)
from app.core.sso import decrypt_secret, encrypt_secret
from app.database import get_db
from app.dependencies import current_context, current_user
from app.models.mfa_models import (
    MfaAttemptLockout,
    MfaChallenge,
    TenantMfaSettings,
    UserMfaRecoveryCode,
    UserMfaSettings,
)
from app.models.models import Membership, User
from app.schemas import (
    MfaEnableRequest,
    MfaPasswordCodeRequest,
    MfaPolicyUpdate,
    MfaVerifyRequest,
)

router = APIRouter(prefix="/api/v1")


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _lockout_headers(locked_until: datetime) -> dict[str, str]:
    seconds = int((locked_until - _now()).total_seconds())
    return {"Retry-After": str(max(1, seconds))}


def _require_schema(db: Session) -> None:
    if not mfa_schema_ready(db):
        raise HTTPException(503, MFA_UNAVAILABLE_DETAIL)


def _bearer_token(request: Request) -> str:
    header = request.headers.get("authorization") or ""
    scheme, _, value = header.partition(" ")
    if scheme.lower() != "bearer" or not value.strip():
        raise HTTPException(
            401,
            "Not authenticated",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return value.strip()


def _active_membership(
    db: Session, user_id: str, tenant_id: str | None
) -> Membership | None:
    query = db.query(Membership).filter(
        Membership.user_id == user_id,
        Membership.status == "active",
    )
    if tenant_id:
        query = query.filter(Membership.tenant_id == tenant_id)
    return query.first()


def _principal(
    request: Request,
    db: Session,
    x_tenant_id: str | None,
) -> dict:
    """Resolve an access token or a single-use forced-enrolment challenge."""

    token = _bearer_token(request)
    payload = decode_access_token(token)
    if payload:
        user = db.query(User).filter(
            User.id == payload["sub"], User.is_active == True  # noqa: E712
        ).first()
        if not user or int(payload.get("ver") or 0) != int(
            user.token_version or 0
        ):
            raise HTTPException(401, "Invalid or expired token")
        membership = _active_membership(db, user.id, x_tenant_id)
        if membership is None:
            raise HTTPException(403, "No active school membership")
        enforce_tenant_ip_allowlist(db, membership.tenant_id, request)
        return {
            "user": user,
            "membership": membership,
            "tenant_id": membership.tenant_id,
            "kind": "access",
            "challenge": None,
        }

    loaded = load_mfa_challenge(db, token)
    if loaded is None:
        raise HTTPException(401, "Invalid or expired token")
    challenge, claims = loaded
    if challenge.purpose != "enroll":
        raise HTTPException(401, "Invalid or expired token")
    user = db.query(User).filter(
        User.id == claims["sub"], User.is_active == True  # noqa: E712
    ).first()
    if not user or int(claims.get("ver") or 0) != int(user.token_version or 0):
        raise HTTPException(401, "Invalid or expired MFA challenge")
    membership = _active_membership(db, user.id, claims["tid"])
    if membership is None:
        raise HTTPException(403, "No active school membership")
    enforce_tenant_ip_allowlist(db, membership.tenant_id, request)
    return {
        "user": user,
        "membership": membership,
        "tenant_id": membership.tenant_id,
        "kind": "enroll",
        "challenge": challenge,
    }


def mfa_principal(
    request: Request,
    db: Session = Depends(get_db),
    x_tenant_id: str | None = Header(default=None, alias="X-Tenant-Id"),
) -> dict:
    return _principal(request, db, x_tenant_id)


def _audit_failure(
    db: Session,
    tenant_id: str,
    user_id: str,
    action: str,
    reason: str,
) -> None:
    audit_mfa(
        db,
        tenant_id=tenant_id,
        actor_id=user_id,
        action=action,
        resource_id=user_id,
        metadata={"reason": reason},
    )
    db.commit()


def _code_failure(
    db: Session,
    tenant_id: str,
    user_id: str,
    action: str,
    detail: str = "Invalid verification code",
) -> None:
    record_attempt_failure(db, user_id)
    audit_mfa(
        db,
        tenant_id=tenant_id,
        actor_id=user_id,
        action=action,
        resource_id=user_id,
        metadata={"reason": "code"},
    )
    db.commit()
    # The attempt that reaches the threshold still reads as an invalid code;
    # subsequent attempts are rejected before verification by check_lockout.
    raise HTTPException(401, detail)


def _second_factor(db: Session, user: User, code: str) -> str | None:
    """Consume a TOTP or recovery code; return the method used."""

    row, ready = load_mfa_settings(db, user.id)
    if not ready or row is None or not row.enabled:
        return None
    secret = decrypt_secret(row.secret_encrypted or "")
    if not secret:
        return None
    matched = verify_totp(
        secret, code, last_used_step=row.last_used_step
    )
    if matched is not None:
        row.last_used_step = matched
        row.updated_at = _now()
        return "totp"
    if use_recovery_code(db, user.id, code):
        return "recovery_code"
    return None


def _reset_user_mfa(
    db: Session,
    user: User,
    tenant_id: str,
    actor_id: str,
    source: str,
) -> None:
    row, ready = load_mfa_settings(db, user.id)
    if ready and row is not None:
        row.enabled = False
        row.secret_encrypted = ""
        row.pending_secret_encrypted = ""
        row.last_used_step = None
        row.confirmed_at = None
        row.updated_at = _now()
    db.query(UserMfaRecoveryCode).filter_by(user_id=user.id).delete(
        synchronize_session="fetch"
    )
    db.query(MfaChallenge).filter_by(user_id=user.id).delete(
        synchronize_session="fetch"
    )
    db.query(MfaAttemptLockout).filter_by(user_id=user.id).delete(
        synchronize_session="fetch"
    )
    user.token_version = int(user.token_version or 0) + 1
    audit_mfa(
        db,
        tenant_id=tenant_id,
        actor_id=actor_id,
        action="mfa.reset_by_admin",
        resource_id=user.id,
        metadata={"reset_by": source},
    )


@router.get("/auth/mfa/status")
def mfa_status(
    ctx=Depends(current_context),
    db: Session = Depends(get_db),
):
    """Read the caller's MFA state, including pre-migration compatibility."""

    if not mfa_schema_ready(db):
        return {
            "available": False,
            "enabled": False,
            "enrollment_required": False,
            "policy": "optional",
            "recovery_codes_remaining": 0,
            "required_roles": list(MFA_REQUIRED_ROLES),
            "trust_idp_mfa": False,
        }
    user = ctx["user"]
    row, _ = load_mfa_settings(db, user.id)
    policy, _ = load_policy(db, ctx["tenant_id"])
    required, _ = enrollment_required(
        db, ctx["tenant_id"], ctx["membership"].role, user.id
    )
    enabled = bool(row is not None and row.enabled)
    return {
        "available": True,
        "enabled": enabled,
        "enrollment_required": required,
        "policy": policy,
        "recovery_codes_remaining": (
            remaining_recovery_codes(db, user.id) if enabled else 0
        ),
        "required_roles": list(MFA_REQUIRED_ROLES),
        "trust_idp_mfa": trust_idp_mfa(db, ctx["tenant_id"]),
    }


@router.post(
    "/auth/mfa/setup",
    dependencies=[Depends(auth_rate_limit("mfa_setup"))],
)
def mfa_setup(
    principal=Depends(mfa_principal),
    db: Session = Depends(get_db),
):
    """Create a pending TOTP secret and return its one-time enrolment data."""

    _require_schema(db)
    user = principal["user"]
    row, ready = load_mfa_settings(db, user.id)
    if not ready:
        raise HTTPException(503, MFA_UNAVAILABLE_DETAIL)
    if row is not None and row.enabled:
        raise HTTPException(409, "MFA is already enabled for this account")
    secret = generate_totp_secret()
    if row is None:
        row = UserMfaSettings(user_id=user.id)
        db.add(row)
    row.pending_secret_encrypted = encrypt_secret(secret)
    row.updated_at = _now()
    audit_mfa(
        db,
        tenant_id=principal["tenant_id"],
        actor_id=user.id,
        action="mfa.setup_started",
        resource_id=user.id,
        metadata={"method": principal["kind"]},
    )
    db.commit()
    return {
        "available": True,
        "secret": secret,
        "otpauth_uri": otpauth_uri(secret, user.email),
        "issuer": settings.mfa_issuer,
        "account": user.email,
        "digits": max(6, min(10, int(settings.mfa_totp_digits))),
        "period": max(1, int(settings.mfa_totp_period_seconds)),
        "expires_in": max(30, int(settings.mfa_challenge_ttl_seconds)),
    }


@router.post(
    "/auth/mfa/enable",
    dependencies=[Depends(auth_rate_limit("mfa_enable"))],
)
def mfa_enable(
    payload: MfaEnableRequest,
    principal=Depends(mfa_principal),
    db: Session = Depends(get_db),
):
    """Confirm the pending secret and return single-use recovery codes."""

    _require_schema(db)
    user = principal["user"]
    check_lockout(db, user.id)
    row, ready = load_mfa_settings(db, user.id)
    if not ready:
        raise HTTPException(503, MFA_UNAVAILABLE_DETAIL)
    if row is not None and row.enabled:
        raise HTTPException(409, "MFA is already enabled for this account")
    if row is None or not row.pending_secret_encrypted:
        raise HTTPException(409, "Start MFA setup before enabling it")

    if principal["kind"] == "access":
        if not payload.password:
            raise HTTPException(
                401, "Current password is required to enable MFA"
            )
        if not verify_password(payload.password, user.password_hash):
            _audit_failure(
                db,
                principal["tenant_id"],
                user.id,
                "mfa.enrollment_failed",
                "password",
            )
            raise HTTPException(401, "Current password is incorrect")

    secret = decrypt_secret(row.pending_secret_encrypted)
    matched = (
        verify_totp(secret, payload.code) if secret else None
    )
    if matched is None:
        _code_failure(
            db,
            principal["tenant_id"],
            user.id,
            "mfa.enrollment_failed",
        )

    row.secret_encrypted = row.pending_secret_encrypted
    row.pending_secret_encrypted = ""
    row.enabled = True
    row.last_used_step = matched
    row.confirmed_at = _now()
    row.updated_at = _now()
    codes = replace_recovery_codes(db, user.id)
    user.token_version = int(user.token_version or 0) + 1
    if principal["challenge"] is not None:
        consume_mfa_challenge(principal["challenge"])
    audit_mfa(
        db,
        tenant_id=principal["tenant_id"],
        actor_id=user.id,
        action="mfa.enrolled",
        resource_id=user.id,
        metadata={"method": principal["kind"]},
    )
    db.commit()
    return {
        "enabled": True,
        "recovery_codes": codes,
        "recovery_codes_remaining": len(codes),
        "access_token": create_access_token(user.id, user.token_version),
        "token_type": "bearer",
        "tenant_id": principal["tenant_id"],
    }


@router.post(
    "/auth/mfa/verify",
    dependencies=[Depends(auth_rate_limit("mfa_verify"))],
)
def mfa_verify(
    payload: MfaVerifyRequest,
    db: Session = Depends(get_db),
):
    """Redeem a two-step login challenge for a normal access token."""

    loaded = load_mfa_challenge(db, payload.mfa_challenge)
    if loaded is None:
        raise HTTPException(401, "Invalid or expired MFA challenge")
    challenge, claims = loaded
    if challenge.purpose != "verify":
        raise HTTPException(401, "Invalid or expired MFA challenge")
    user = db.query(User).filter(
        User.id == claims["sub"], User.is_active == True  # noqa: E712
    ).first()
    if not user or int(claims.get("ver") or 0) != int(user.token_version or 0):
        raise HTTPException(401, "Invalid or expired MFA challenge")
    membership = _active_membership(db, user.id, claims["tid"])
    if membership is None:
        raise HTTPException(403, "No active school membership")
    check_lockout(db, user.id)
    row, ready = load_mfa_settings(db, user.id)
    if not ready:
        raise HTTPException(503, MFA_UNAVAILABLE_DETAIL)
    if row is None or not row.enabled:
        raise HTTPException(401, "MFA is not enabled for this account")

    method = _second_factor(db, user, payload.code)
    if method is None:
        _code_failure(
            db,
            challenge.tenant_id,
            user.id,
            "mfa.verify_failed",
        )

    consume_mfa_challenge(challenge)
    record_attempt_success(db, user.id)
    audit_mfa(
        db,
        tenant_id=challenge.tenant_id,
        actor_id=user.id,
        action="mfa.verified",
        resource_id=user.id,
        metadata={"method": method},
    )
    if method == "recovery_code":
        audit_mfa(
            db,
            tenant_id=challenge.tenant_id,
            actor_id=user.id,
            action="mfa.recovery_code_used",
            resource_id=user.id,
            metadata={"remaining": remaining_recovery_codes(db, user.id)},
        )
    db.commit()
    return {
        "access_token": create_access_token(user.id, user.token_version),
        "token_type": "bearer",
        "tenant_id": challenge.tenant_id,
    }


@router.post(
    "/auth/mfa/disable",
    dependencies=[Depends(auth_rate_limit("mfa_disable"))],
)
def mfa_disable(
    payload: MfaPasswordCodeRequest,
    ctx=Depends(current_context),
    db: Session = Depends(get_db),
):
    """Disable MFA after re-checking the password and a current code."""

    _require_schema(db)
    user = ctx["user"]
    check_lockout(db, user.id)
    row, ready = load_mfa_settings(db, user.id)
    if not ready:
        raise HTTPException(503, MFA_UNAVAILABLE_DETAIL)
    if row is None or not row.enabled:
        raise HTTPException(409, "MFA is not enabled for this account")
    if not verify_password(payload.password, user.password_hash):
        _audit_failure(
            db, ctx["tenant_id"], user.id, "mfa.disable_failed", "password"
        )
        raise HTTPException(401, "Current password is incorrect")
    method = _second_factor(db, user, payload.code)
    if method is None:
        _code_failure(
            db, ctx["tenant_id"], user.id, "mfa.disable_failed"
        )

    row.enabled = False
    row.secret_encrypted = ""
    row.pending_secret_encrypted = ""
    row.last_used_step = None
    row.confirmed_at = None
    row.updated_at = _now()
    db.query(UserMfaRecoveryCode).filter_by(user_id=user.id).delete(
        synchronize_session="fetch"
    )
    db.query(MfaChallenge).filter_by(user_id=user.id).delete(
        synchronize_session="fetch"
    )
    db.query(MfaAttemptLockout).filter_by(user_id=user.id).delete(
        synchronize_session="fetch"
    )
    user.token_version = int(user.token_version or 0) + 1
    audit_mfa(
        db,
        tenant_id=ctx["tenant_id"],
        actor_id=user.id,
        action="mfa.disabled",
        resource_id=user.id,
        metadata={"method": method},
    )
    db.commit()
    return {
        "enabled": False,
        "access_token": create_access_token(user.id, user.token_version),
        "token_type": "bearer",
        "tenant_id": ctx["tenant_id"],
    }


@router.post(
    "/auth/mfa/recovery-codes/regenerate",
    dependencies=[Depends(auth_rate_limit("mfa_regenerate"))],
)
def mfa_regenerate_recovery_codes(
    payload: MfaPasswordCodeRequest,
    ctx=Depends(current_context),
    db: Session = Depends(get_db),
):
    """Replace all recovery codes and return the new list once."""

    _require_schema(db)
    user = ctx["user"]
    check_lockout(db, user.id)
    row, ready = load_mfa_settings(db, user.id)
    if not ready:
        raise HTTPException(503, MFA_UNAVAILABLE_DETAIL)
    if row is None or not row.enabled:
        raise HTTPException(409, "MFA is not enabled for this account")
    if not verify_password(payload.password, user.password_hash):
        _audit_failure(
            db,
            ctx["tenant_id"],
            user.id,
            "mfa.regenerate_failed",
            "password",
        )
        raise HTTPException(401, "Current password is incorrect")
    method = _second_factor(db, user, payload.code)
    if method is None:
        _code_failure(
            db, ctx["tenant_id"], user.id, "mfa.regenerate_failed"
        )
    codes = replace_recovery_codes(db, user.id)
    audit_mfa(
        db,
        tenant_id=ctx["tenant_id"],
        actor_id=user.id,
        action="mfa.recovery_codes_regenerated",
        resource_id=user.id,
        metadata={"method": method, "count": len(codes)},
    )
    db.commit()
    return {
        "recovery_codes": codes,
        "recovery_codes_remaining": len(codes),
    }


def _tenant_mfa_data(db: Session, tenant_id: str) -> dict:
    row, ready = load_tenant_mfa_settings(db, tenant_id)
    if not ready:
        return {
            "available": False,
            "policy": "optional",
            "trust_idp_mfa": False,
            "required_roles": list(MFA_REQUIRED_ROLES),
            "enrolled_users": 0,
            "updated_by": None,
            "updated_at": None,
        }
    return {
        "available": True,
        "policy": "required" if row is not None and row.policy == "required" else "optional",
        "trust_idp_mfa": bool(row.trust_idp_mfa) if row is not None else False,
        "required_roles": list(MFA_REQUIRED_ROLES),
        "enrolled_users": count_enrolled_users(db, [tenant_id]),
        "updated_by": row.updated_by if row is not None else None,
        "updated_at": (
            row.updated_at.isoformat()
            if row is not None and row.updated_at
            else None
        ),
    }


@router.get("/security/mfa")
def get_mfa_policy(
    ctx=Depends(current_context),
    db: Session = Depends(get_db),
):
    """Read the school MFA policy. Administrators only."""

    require_permission(db, ctx, "school.settings.update")
    return _tenant_mfa_data(db, ctx["tenant_id"])


@router.put("/security/mfa")
def update_mfa_policy(
    payload: MfaPolicyUpdate,
    ctx=Depends(current_context),
    db: Session = Depends(get_db),
):
    """Update the school MFA policy and IdP-MFA trust setting."""

    require_permission(db, ctx, "school.settings.update")
    row, ready = load_tenant_mfa_settings(db, ctx["tenant_id"])
    if not ready:
        raise HTTPException(503, MFA_UNAVAILABLE_DETAIL)
    if row is None:
        row = TenantMfaSettings(tenant_id=ctx["tenant_id"])
        db.add(row)
        db.flush()
    changes: dict = {}
    if (row.policy or "optional") != payload.policy:
        row.policy = payload.policy
        changes["policy"] = payload.policy
    if bool(row.trust_idp_mfa) != payload.trust_idp_mfa:
        row.trust_idp_mfa = payload.trust_idp_mfa
        changes["trust_idp_mfa"] = payload.trust_idp_mfa
    if changes:
        row.updated_by = ctx["user"].id
        row.updated_at = _now()
        audit_mfa(
            db,
            tenant_id=ctx["tenant_id"],
            actor_id=ctx["user"].id,
            action="security.mfa_policy_updated",
            resource_id=row.id,
            metadata=changes,
        )
    db.commit()
    return _tenant_mfa_data(db, ctx["tenant_id"])


@router.post(
    "/users/{user_id}/mfa/reset",
    dependencies=[Depends(auth_rate_limit("mfa_reset"))],
)
def reset_member_mfa(
    user_id: str,
    ctx=Depends(current_context),
    db: Session = Depends(get_db),
):
    """Reset another member's MFA so they must enrol again."""

    if ctx["membership"].role != "school_admin":
        raise HTTPException(
            403, "Only school administrators can reset MFA"
        )
    if user_id == ctx["user"].id:
        raise HTTPException(
            403, "Another school administrator must reset your MFA"
        )
    _require_schema(db)
    membership = db.query(Membership).filter(
        Membership.tenant_id == ctx["tenant_id"],
        Membership.user_id == user_id,
    ).first()
    user = (
        db.query(User).filter(
            User.id == user_id, User.is_active == True  # noqa: E712
        ).first()
        if membership
        else None
    )
    if user is None:
        raise HTTPException(404, "User not found in this school")
    _reset_user_mfa(
        db,
        user,
        ctx["tenant_id"],
        ctx["user"].id,
        "school_admin",
    )
    db.commit()
    return {"user_id": user.id, "enabled": False, "reset": True}


@router.post(
    "/platform/users/{user_id}/mfa/reset",
    dependencies=[Depends(auth_rate_limit("mfa_reset"))],
)
def reset_platform_user_mfa(
    user_id: str,
    actor: User = Depends(current_user),
    db: Session = Depends(get_db),
):
    """Platform-admin reset for an account that lost its MFA device."""

    if not is_platform_admin(actor):
        raise HTTPException(403, "Platform administrator access required")
    if user_id == actor.id:
        raise HTTPException(
            403, "Another administrator must reset your MFA"
        )
    _require_schema(db)
    user = db.query(User).filter(
        User.id == user_id, User.is_active == True  # noqa: E712
    ).first()
    if user is None:
        raise HTTPException(404, "User not found")
    target_membership = db.query(Membership).filter(
        Membership.user_id == user.id,
        Membership.status == "active",
    ).first()
    actor_membership = db.query(Membership).filter(
        Membership.user_id == actor.id,
        Membership.status == "active",
    ).first()
    audit_tenant = (
        target_membership.tenant_id
        if target_membership is not None
        else actor_membership.tenant_id if actor_membership is not None else None
    )
    if audit_tenant is None:
        raise HTTPException(
            409, "Cannot audit a reset for an account without a school membership"
        )
    _reset_user_mfa(
        db,
        user,
        audit_tenant,
        actor.id,
        "platform_admin",
    )
    db.commit()
    return {"user_id": user.id, "enabled": False, "reset": True}
