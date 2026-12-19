"""Multi-factor authentication (TOTP) models (migration 026).

Kept in a separate module like the SSO/SCIM tables so the slice stays
additive. MFA is an account-level (global user) security setting: a user's
TOTP secret and recovery codes follow the identity across schools, while the
tenant MFA policy (including trusting an IdP's MFA assertion) is tenant
scoped.

Secrets are stored encrypted with the same Fernet helper used for the SSO
client secret. Recovery codes are stored only as SHA-256 digests. Named
challenge rows make the short-lived ``mfa_challenge`` token single-use and
bind it to a purpose (``verify`` or ``enroll``) and tenant.
"""

from datetime import datetime, timezone
import uuid

from sqlalchemy import Boolean, DateTime, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base


def uid() -> str:
    return str(uuid.uuid4())


def now() -> datetime:
    return datetime.now(timezone.utc)


class UserMfaSettings(Base):
    __tablename__ = "user_mfa_settings"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    user_id: Mapped[str] = mapped_column(
        ForeignKey("users.id"), unique=True, index=True, nullable=False
    )
    enabled: Mapped[bool] = mapped_column(Boolean, default=False)
    # Active secret once confirmed, or the pending enrolment secret returned
    # by setup until a valid code confirms it. Both are Fernet ciphertext.
    secret_encrypted: Mapped[str] = mapped_column(Text, default="")
    pending_secret_encrypted: Mapped[str] = mapped_column(Text, default="")
    # Highest RFC 6238 time step accepted for the active secret; prevents
    # replaying the same code within the skew window.
    last_used_step: Mapped[int | None] = mapped_column(Integer, nullable=True)
    confirmed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    updated_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True, default=None, onupdate=now
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class UserMfaRecoveryCode(Base):
    __tablename__ = "user_mfa_recovery_codes"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    user_id: Mapped[str] = mapped_column(
        ForeignKey("users.id"), index=True, nullable=False
    )
    code_hash: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    used_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class MfaChallenge(Base):
    __tablename__ = "mfa_challenges"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id"), index=True)
    tenant_id: Mapped[str] = mapped_column(ForeignKey("tenants.id"), index=True)
    purpose: Mapped[str] = mapped_column(String(20), default="verify")
    token_hash: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class MfaAttemptLockout(Base):
    __tablename__ = "mfa_attempt_lockouts"

    user_id: Mapped[str] = mapped_column(
        ForeignKey("users.id"), primary_key=True
    )
    failed_attempts: Mapped[int] = mapped_column(Integer, default=0)
    locked_until: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    updated_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True, default=None, onupdate=now
    )


class TenantMfaSettings(Base):
    __tablename__ = "tenant_mfa_settings"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    tenant_id: Mapped[str] = mapped_column(
        ForeignKey("tenants.id"), unique=True, index=True, nullable=False
    )
    policy: Mapped[str] = mapped_column(String(20), default="optional")
    trust_idp_mfa: Mapped[bool] = mapped_column(Boolean, default=False)
    updated_by: Mapped[str | None] = mapped_column(
        ForeignKey("users.id"), nullable=True
    )
    updated_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True, default=None, onupdate=now
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
