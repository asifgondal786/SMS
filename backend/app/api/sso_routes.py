"""Tenant OIDC single sign-on routes.

Admin configuration lives under ``/api/v1/security/sso`` (permission
``school.settings.update``). The public sign-in flow is:

- ``GET  /api/v1/auth/sso/{tenant_slug}``        — public availability info
- ``POST /api/v1/auth/sso/{tenant_slug}/start``  — begin sign-in
- ``GET  /api/v1/auth/sso/callback``             — identity provider redirect
- ``POST /api/v1/auth/sso/exchange``             — single-use code → JWT
"""

import logging
import secrets
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import RedirectResponse
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.core.authorization import (
    require_permission,
    seed_school_roles,
)
from app.core.config import settings
from app.core.mfa import (
    enrollment_required,
    issue_mfa_challenge_for_user,
    mfa_enabled,
    trust_idp_mfa,
)
from app.core.rate_limit import auth_rate_limit
from app.core.security import create_access_token, hash_password
from app.core.sso import (
    ALLOWED_DEFAULT_ROLES,
    SSOError,
    build_authorization_url,
    claims_email,
    decrypt_secret,
    domain_allowed,
    dump_domains,
    email_domain,
    encrypt_secret,
    exchange_authorization_code,
    generate_pkce,
    get_discovery,
    hash_token,
    is_mock_issuer,
    load_sso_config,
    mock_provider_allowed,
    normalize_domains,
    normalize_issuer,
    normalize_scopes,
    redirect_with,
    stored_domains,
    verify_id_token,
)
from app.database import get_db
from app.dependencies import current_context
from app.models.models import Membership, Tenant, User
from app.models.sso_models import (
    SsoExchangeCode,
    SsoLoginState,
    TenantSsoConfig,
)
from app.modules.upgrade_models import AuditLog, Role, UserRole
from app.schemas import (
    SsoConfigUpdate,
    SsoExchangeRequest,
    SsoStartRequest,
)

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/v1")


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _expired(value: datetime | None, reference: datetime | None = None) -> bool:
    if value is None:
        return True
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return value <= (reference or _now())


def _api_base(request: Request) -> str:
    configured = settings.sso_callback_base_url.strip().rstrip("/")
    if configured:
        return configured
    return str(request.base_url).rstrip("/")


def _callback_url(request: Request) -> str:
    return f"{_api_base(request)}/api/v1/auth/sso/callback"


def _frontend_base() -> str:
    configured = settings.sso_frontend_url.strip().rstrip("/")
    if configured:
        return configured
    origins = [item.strip() for item in settings.cors_origins.split(",") if item.strip()]
    return origins[0].rstrip("/") if origins else ""


def _frontend_redirect(**params: str) -> RedirectResponse:
    target = redirect_with(f"{_frontend_base()}/", **params)
    return RedirectResponse(target, status_code=302)


def _audit(
    db: Session,
    tenant_id: str,
    actor_id: str | None,
    action: str,
    resource_type: str,
    resource_id: str | None,
    metadata: dict | None = None,
) -> None:
    db.add(
        AuditLog(
            tenant_id=tenant_id,
            actor_id=actor_id,
            action=action,
            resource_type=resource_type,
            resource_id=resource_id,
            metadata_json=metadata or {},
        )
    )


def _sso_data(
    row: TenantSsoConfig | None, ready: bool, request: Request
) -> dict:
    return {
        "available": ready,
        "enabled": bool(row.enabled) if row is not None else False,
        "provider_label": row.provider_label if row is not None else "",
        "issuer": row.issuer if row is not None else "",
        "client_id": row.client_id if row is not None else "",
        "has_client_secret": bool(row.client_secret_encrypted)
        if row is not None
        else False,
        "scopes": row.scopes if row is not None else "openid email profile",
        "allowed_domains": stored_domains(row),
        "default_role": row.default_role if row is not None else "student",
        "jit_provisioning": bool(row.jit_provisioning) if row is not None else False,
        "callback_url": _callback_url(request),
        "mock_provider_allowed": mock_provider_allowed(),
        "allowed_roles": list(ALLOWED_DEFAULT_ROLES),
        "updated_by": row.updated_by if row is not None else None,
        "updated_at": (
            row.updated_at.isoformat()
            if row is not None and row.updated_at
            else None
        ),
    }


def _find_tenant_by_slug(db: Session, slug: str) -> Tenant | None:
    value = (slug or "").strip().lower()
    if not value:
        return None
    return db.query(Tenant).filter(func.lower(Tenant.slug) == value).first()


@router.get("/security/sso")
def get_sso_config(
    request: Request,
    ctx=Depends(current_context),
    db: Session = Depends(get_db),
):
    """Read the school SSO configuration. Administrators only."""

    require_permission(db, ctx, "school.settings.update")
    row, ready = load_sso_config(db, ctx["tenant_id"])
    return _sso_data(row, ready, request)


@router.put("/security/sso")
def update_sso_config(
    payload: SsoConfigUpdate,
    request: Request,
    ctx=Depends(current_context),
    db: Session = Depends(get_db),
):
    """Create or replace the school SSO configuration."""

    require_permission(db, ctx, "school.settings.update")
    row, ready = load_sso_config(db, ctx["tenant_id"])
    if not ready:
        raise HTTPException(
            503,
            "Single sign-on is unavailable until database migration 024 is applied",
        )
    try:
        issuer = normalize_issuer(payload.issuer)
        domains = normalize_domains(payload.allowed_domains)
        scopes = normalize_scopes(payload.scopes)
    except ValueError as error:
        raise HTTPException(422, str(error)) from None

    if payload.enabled:
        if not issuer:
            raise HTTPException(422, "An issuer is required to enable single sign-on")
        if not payload.client_id.strip():
            raise HTTPException(422, "A client ID is required to enable single sign-on")
        if not domains:
            raise HTTPException(
                422,
                "At least one allowed email domain is required to enable "
                "single sign-on",
            )

    secret_provided = payload.client_secret is not None
    new_secret_encrypted = row.client_secret_encrypted if row is not None else ""
    if secret_provided:
        raw_secret = (payload.client_secret or "").strip()
        new_secret_encrypted = encrypt_secret(raw_secret) if raw_secret else ""
    if payload.enabled and not is_mock_issuer(issuer) and not new_secret_encrypted:
        raise HTTPException(
            422,
            "A client secret is required to enable single sign-on",
        )

    if row is None:
        row = TenantSsoConfig(tenant_id=ctx["tenant_id"])
        db.add(row)
        db.flush()
    changes: dict = {}
    if bool(row.enabled) != payload.enabled:
        row.enabled = payload.enabled
        changes["enabled"] = payload.enabled
    if (row.provider_label or "") != payload.provider_label.strip():
        row.provider_label = payload.provider_label.strip()
        changes["provider_label"] = row.provider_label
    if (row.issuer or "") != issuer:
        row.issuer = issuer
        changes["issuer"] = issuer
    client_id = payload.client_id.strip()
    if (row.client_id or "") != client_id:
        row.client_id = client_id
        changes["client_id"] = client_id
    if (row.scopes or "") != scopes:
        row.scopes = scopes
        changes["scopes"] = scopes
    domains_json = dump_domains(domains)
    if (row.allowed_domains_json or "") != domains_json:
        row.allowed_domains_json = domains_json
        changes["allowed_domains"] = len(domains)
    if (row.default_role or "") != payload.default_role:
        row.default_role = payload.default_role
        changes["default_role"] = payload.default_role
    if bool(row.jit_provisioning) != payload.jit_provisioning:
        row.jit_provisioning = payload.jit_provisioning
        changes["jit_provisioning"] = payload.jit_provisioning
    if (row.client_secret_encrypted or "") != new_secret_encrypted:
        row.client_secret_encrypted = new_secret_encrypted
        changes["client_secret_changed"] = bool(new_secret_encrypted)
    if changes:
        row.updated_by = ctx["user"].id
        row.updated_at = _now()
        _audit(
            db,
            ctx["tenant_id"],
            ctx["user"].id,
            "security.sso_updated",
            "sso_config",
            row.id,
            changes,
        )
    db.commit()
    db.refresh(row)
    return _sso_data(row, True, request)


@router.post(
    "/auth/sso/{tenant_slug}/start",
    dependencies=[Depends(auth_rate_limit("sso_start"))],
)
def sso_start(
    tenant_slug: str,
    payload: SsoStartRequest,
    request: Request,
    db: Session = Depends(get_db),
):
    """Create a single-use login state and return the provider URL."""

    tenant = _find_tenant_by_slug(db, tenant_slug)
    if tenant is None:
        raise HTTPException(404, "School not found")
    if tenant.status != "active":
        raise HTTPException(403, "This school is not active")
    row, ready = load_sso_config(db, tenant.id)
    if not ready:
        raise HTTPException(
            503,
            "Single sign-on is unavailable until database migration 024 is applied",
        )
    if row is None or not row.enabled:
        raise HTTPException(404, "Single sign-on is not enabled for this school")
    domains = stored_domains(row)
    if not row.issuer or not row.client_id or not domains:
        raise HTTPException(
            503, "Single sign-on is not fully configured for this school"
        )
    callback_url = _callback_url(request)
    state = secrets.token_urlsafe(32)
    nonce = secrets.token_urlsafe(32)
    verifier, challenge = generate_pkce()
    mock_email = ""
    if is_mock_issuer(row.issuer):
        if not mock_provider_allowed():
            raise HTTPException(503, "The mock SSO provider is disabled")
        mock_email = (payload.login_hint or "").strip().lower()
        authorization_url = redirect_with(
            callback_url, code="mock-code", state=state
        )
    else:
        try:
            discovery = get_discovery(row.issuer)
        except SSOError as error:
            raise HTTPException(502, error.message) from None
        authorization_url = build_authorization_url(
            row,
            discovery,
            state=state,
            nonce=nonce,
            code_challenge=challenge,
            redirect_uri=callback_url,
        )
    db.add(
        SsoLoginState(
            tenant_id=tenant.id,
            state_hash=hash_token(state),
            nonce=nonce,
            code_verifier_encrypted=encrypt_secret(verifier),
            redirect_uri=callback_url,
            mock_email=mock_email or None,
            expires_at=_now()
            + timedelta(minutes=max(1, settings.sso_state_ttl_minutes)),
        )
    )
    db.commit()
    return {
        "authorization_url": authorization_url,
        "expires_in": max(1, settings.sso_state_ttl_minutes) * 60,
    }


def _resolve_sso_user(
    db: Session,
    tenant: Tenant,
    config_row: TenantSsoConfig,
    claims: dict,
    email: str,
) -> tuple[User, bool]:
    user = db.query(User).filter(func.lower(User.email) == email).first()
    provisioned = False
    if user is not None and not user.is_active:
        raise SSOError("user_inactive", "This account is inactive")
    if user is None:
        if not config_row.jit_provisioning:
            raise SSOError(
                "not_provisioned",
                "No account exists for this email; contact your school administrator",
            )
        full_name = claims.get("name") or claims.get("preferred_username")
        if not isinstance(full_name, str) or not full_name.strip():
            full_name = email.split("@", 1)[0]
        user = User(
            email=email,
            full_name=full_name.strip()[:180],
            password_hash=hash_password(secrets.token_urlsafe(32)),
            email_verified=True,
        )
        db.add(user)
        db.flush()
        provisioned = True
    membership = db.query(Membership).filter_by(
        tenant_id=tenant.id, user_id=user.id
    ).first()
    if membership is not None:
        if membership.status != "active":
            raise SSOError(
                "membership_inactive",
                "This school membership is not active",
            )
    else:
        if not config_row.jit_provisioning:
            raise SSOError(
                "not_provisioned",
                "No school membership exists for this account",
            )
        seed_school_roles(db, tenant.id)
        role_name = (
            config_row.default_role
            if config_row.default_role in ALLOWED_DEFAULT_ROLES
            else "student"
        )
        db.add(
            Membership(
                tenant_id=tenant.id,
                user_id=user.id,
                role=role_name,
                status="active",
            )
        )
        db.flush()
        role = db.query(Role).filter_by(
            tenant_id=tenant.id, name=role_name
        ).first()
        if role is not None:
            db.add(
                UserRole(
                    tenant_id=tenant.id,
                    user_id=user.id,
                    role_id=role.id,
                )
            )
        provisioned = True
    if not user.email_verified:
        user.email_verified = True
    return user, provisioned


@router.get("/auth/sso/callback")
def sso_callback(
    request: Request,
    code: str | None = None,
    state: str | None = None,
    error: str | None = None,
    db: Session = Depends(get_db),
):
    """Handle the identity provider redirect and issue an exchange code."""

    if error:
        return _frontend_redirect(sso_error="provider_error")
    if not code or not state:
        return _frontend_redirect(sso_error="invalid_request")
    login_state = db.query(SsoLoginState).filter(
        SsoLoginState.state_hash == hash_token(state)
    ).first()
    reference = _now()
    if (
        login_state is None
        or login_state.used_at is not None
        or _expired(login_state.expires_at, reference)
    ):
        return _frontend_redirect(sso_error="invalid_state")
    # Consume the state before any external call so a failed attempt cannot be
    # replayed with the same state value.
    login_state.used_at = reference
    db.commit()

    tenant = db.query(Tenant).filter_by(id=login_state.tenant_id).first()
    if tenant is None or tenant.status != "active":
        return _frontend_redirect(sso_error="school_unavailable")
    config_row, ready = load_sso_config(db, tenant.id)
    if not ready or config_row is None or not config_row.enabled:
        return _frontend_redirect(sso_error="sso_disabled")

    try:
        if is_mock_issuer(config_row.issuer):
            if not mock_provider_allowed():
                raise SSOError("sso_disabled", "The mock SSO provider is disabled")
            email = (login_state.mock_email or "").strip().lower()
            if not email or "@" not in email:
                raise SSOError(
                    "missing_email",
                    "The identity provider did not share an email address",
                )
            claims = {
                "email": email,
                "email_verified": True,
                "name": email.split("@", 1)[0],
                "sub": email,
            }
        else:
            discovery = get_discovery(config_row.issuer)
            verifier = decrypt_secret(login_state.code_verifier_encrypted)
            if not verifier:
                raise SSOError("invalid_state", "The sign-in request is invalid")
            tokens = exchange_authorization_code(
                config_row,
                discovery,
                code=code,
                code_verifier=verifier,
                redirect_uri=login_state.redirect_uri,
            )
            claims = verify_id_token(
                config_row, discovery, tokens["id_token"], login_state.nonce
            )
            email = claims_email(claims)
        if not domain_allowed(email, stored_domains(config_row)):
            raise SSOError(
                "domain_not_allowed",
                "This email domain is not allowed for school single sign-on",
            )
        user, provisioned = _resolve_sso_user(
            db, tenant, config_row, claims, email
        )
    except SSOError as error_value:
        logger.info("SSO sign-in rejected (%s)", error_value.code)
        return _frontend_redirect(sso_error=error_value.code)
    except Exception:  # noqa: BLE001 - never expose provider details
        logger.exception("Unexpected SSO sign-in failure")
        db.rollback()
        return _frontend_redirect(sso_error="sso_error")

    raw_code = secrets.token_urlsafe(32)
    db.add(
        SsoExchangeCode(
            tenant_id=tenant.id,
            user_id=user.id,
            code_hash=hash_token(raw_code),
            expires_at=_now()
            + timedelta(seconds=max(30, settings.sso_exchange_ttl_seconds)),
        )
    )
    provider = (
        "mock"
        if is_mock_issuer(config_row.issuer)
        else (config_row.provider_label or "oidc")
    )
    _audit(
        db,
        tenant.id,
        user.id,
        "auth.sso_login",
        "user",
        user.id,
        {
            "provider": provider,
            "jit_provisioned": provisioned,
            "email_domain": email_domain(email),
        },
    )
    if provisioned:
        _audit(
            db,
            tenant.id,
            user.id,
            "auth.sso_jit_provisioned",
            "user",
            user.id,
            {"default_role": config_row.default_role},
        )
    db.commit()
    return _frontend_redirect(sso_code=raw_code)


@router.get("/auth/sso/{tenant_slug}")
def sso_public_info(tenant_slug: str, db: Session = Depends(get_db)):
    """Public availability info for the sign-in screen.

    Registered after ``/auth/sso/callback`` so the literal callback path is not
    captured by the slug parameter.
    """

    tenant = _find_tenant_by_slug(db, tenant_slug)
    if tenant is None:
        raise HTTPException(404, "School not found")
    row, ready = load_sso_config(db, tenant.id)
    return {
        "available": ready,
        "enabled": bool(row.enabled) if row is not None else False,
        "provider_label": row.provider_label if row is not None else "",
    }


@router.post(
    "/auth/sso/exchange",
    dependencies=[Depends(auth_rate_limit("sso_exchange"))],
)
def sso_exchange(
    payload: SsoExchangeRequest,
    db: Session = Depends(get_db),
):
    """Exchange a single-use SSO code for the normal API access token."""

    raw_code = payload.code.strip()
    row = db.query(SsoExchangeCode).filter(
        SsoExchangeCode.code_hash == hash_token(raw_code)
    ).first()
    reference = _now()
    if row is None or row.used_at is not None or _expired(row.expires_at, reference):
        raise HTTPException(400, "Invalid or expired single sign-on code")
    row.used_at = reference
    user = db.query(User).filter(
        User.id == row.user_id, User.is_active == True  # noqa: E712
    ).first()
    membership = db.query(Membership).filter_by(
        tenant_id=row.tenant_id, user_id=row.user_id, status="active"
    ).first()
    if user is None or membership is None:
        db.commit()
        raise HTTPException(403, "No active school membership")
    # Local MFA applies to SSO sign-in unless the school explicitly trusts the
    # identity provider's own MFA. The exchange code is consumed in every path.
    trusted_idp_mfa = trust_idp_mfa(db, membership.tenant_id)
    local_mfa = mfa_enabled(db, user.id)
    required, _ = enrollment_required(
        db, membership.tenant_id, membership.role, user.id
    )
    if not trusted_idp_mfa and local_mfa:
        challenge, ttl = issue_mfa_challenge_for_user(
            db, user, membership.tenant_id, "verify"
        )
        db.commit()
        return {
            "mfa_required": True,
            "mfa_challenge": challenge,
            "expires_in": ttl,
            "token_type": "mfa_challenge",
            "tenant_id": membership.tenant_id,
        }
    if not trusted_idp_mfa and required:
        challenge, ttl = issue_mfa_challenge_for_user(
            db, user, membership.tenant_id, "enroll"
        )
        db.commit()
        return {
            "mfa_enrollment_required": True,
            "mfa_challenge": challenge,
            "expires_in": ttl,
            "token_type": "mfa_challenge",
            "tenant_id": membership.tenant_id,
        }
    if trusted_idp_mfa and (local_mfa or required):
        _audit(
            db,
            membership.tenant_id,
            user.id,
            "auth.sso_idp_mfa_trusted",
            "user",
            user.id,
            {
                "local_mfa_enabled": local_mfa,
                "policy_required": required,
            },
        )
    db.commit()
    return {
        "access_token": create_access_token(user.id, user.token_version),
        "token_type": "bearer",
        "tenant_id": membership.tenant_id,
    }
