from fastapi import Depends, HTTPException, Header, Request
from fastapi.security import OAuth2PasswordBearer
from sqlalchemy.orm import Session
from app.database import get_db
from app.core.security import decode_access_token
from app.core.ip_access import enforce_tenant_ip_allowlist
from app.core.mfa import (
    MFA_ENROLLMENT_REQUIRED_DETAIL,
    enrollment_required,
)
from app.models.models import User, Membership

oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/api/v1/auth/login")


def _resolve_user(token: str, db: Session) -> User:
    payload = decode_access_token(token)
    if not payload:
        raise HTTPException(status_code=401, detail="Invalid or expired token")
    user_id = payload["sub"]
    user = db.query(User).filter(User.id == user_id, User.is_active == True).first()
    if not user:
        raise HTTPException(status_code=401, detail="User not found or inactive")
    if int(payload.get("ver") or 0) != int(user.token_version or 0):
        raise HTTPException(status_code=401, detail="Session has been revoked")
    return user


def current_user(
    token: str = Depends(oauth2_scheme),
    db: Session = Depends(get_db),
) -> User:
    """Authenticated user without requiring an active tenant membership.

    Cross-tenant control-plane routes use this; tenant routes keep using
    ``current_context`` so they can never accidentally operate without a
    selected school.
    """

    return _resolve_user(token, db)


def current_context(
    request: Request,
    token: str = Depends(oauth2_scheme),
    db: Session = Depends(get_db),
    x_tenant_id: str | None = Header(default=None, alias="X-Tenant-Id"),
):
    user = _resolve_user(token, db)
    membership_query = db.query(Membership).filter(
        Membership.user_id == user.id, Membership.status == "active"
    )
    if x_tenant_id:
        membership_query = membership_query.filter(Membership.tenant_id == x_tenant_id)
    membership = membership_query.first()
    if not membership:
        raise HTTPException(status_code=403, detail="No active school membership")
    # School IP allow-list: enforced only after the tenant is known, so sign-in
    # itself stays reachable (and rate-limited) from any address.
    enforce_tenant_ip_allowlist(db, membership.tenant_id, request)
    # Required-role MFA policy: unenrolled users are forced into enrolment,
    # but only MFA/account endpoints stay reachable so they can never be
    # permanently locked out.
    path = request.url.path
    if not (
        path.startswith("/api/v1/auth/mfa/")
        or path.startswith("/api/v1/security/mfa")
        or path == "/api/v1/auth/me"
    ):
        required, _ = enrollment_required(
            db, membership.tenant_id, membership.role, user.id
        )
        if required:
            raise HTTPException(403, MFA_ENROLLMENT_REQUIRED_DETAIL)
    return {"user": user, "membership": membership, "tenant_id": membership.tenant_id}
