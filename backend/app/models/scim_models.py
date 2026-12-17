"""Tenant SCIM 2.0 provisioning configuration (migration 025).

Kept in a separate module like the SSO tables so the slice stays additive. The
table stores only a hash of the per-tenant bearer token plus a short non-secret
prefix for identification; the plaintext token is returned once when it is
generated or rotated.
"""

from datetime import datetime, timezone
import uuid

from sqlalchemy import Boolean, DateTime, ForeignKey, String
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base


def uid() -> str:
    return str(uuid.uuid4())


def now() -> datetime:
    return datetime.now(timezone.utc)


class TenantScimConfig(Base):
    __tablename__ = "tenant_scim_configs"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    tenant_id: Mapped[str] = mapped_column(
        ForeignKey("tenants.id"), unique=True, index=True, nullable=False
    )
    enabled: Mapped[bool] = mapped_column(Boolean, default=False)
    # SHA-256 hex digest of the bearer token. NULL when no token is configured.
    token_hash: Mapped[str | None] = mapped_column(
        String(64), nullable=True, default=None
    )
    token_prefix: Mapped[str] = mapped_column(String(24), default="")
    created_by: Mapped[str | None] = mapped_column(
        ForeignKey("users.id"), nullable=True
    )
    token_created_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True, default=None
    )
    updated_by: Mapped[str | None] = mapped_column(
        ForeignKey("users.id"), nullable=True
    )
    updated_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True, default=None, onupdate=now
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
