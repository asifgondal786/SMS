"""Tenant IP allow-list parsing, resolution and enforcement.

The allow-list is a school-owned access rule. It is disabled by default: the
stored row is created empty and existing deployments keep working. When enabled,
every authenticated tenant request (HTTP and chat WebSocket handshake) is checked
against the configured addresses.

Only the direct socket peer is trusted by default. Behind a reverse proxy or a
platform edge, set ``TRUST_PROXY_HEADERS=true`` so the first valid address from
``X-Forwarded-For`` (falling back to ``X-Real-IP``) is used; do not enable it when
clients can reach the app directly, because those headers are spoofable.
"""

import ipaddress
import json
import logging

from fastapi import HTTPException, Request
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session, undefer

from app.core.config import settings
from app.models.models import TenantSettings

logger = logging.getLogger(__name__)

MAX_ENTRIES = 100
MAX_ENTRY_LENGTH = 64
_schema_warning_logged = False


def normalize_ip_entries(values: list[str]) -> list[str]:
    """Validate and canonicalise IP addresses/CIDR ranges.

    Raises ``ValueError`` with an administrator-readable message. Duplicates are
    removed while keeping the original order.
    """

    normalized: list[str] = []
    seen: set[str] = set()
    for raw in values:
        text = (raw or "").strip()
        if not text:
            continue
        if len(text) > MAX_ENTRY_LENGTH:
            raise ValueError(
                f"IP entries must be at most {MAX_ENTRY_LENGTH} characters"
            )
        try:
            network = ipaddress.ip_network(text, strict=False)
        except ValueError:
            raise ValueError(
                f"'{text}' is not a valid IP address or CIDR range"
            ) from None
        value = str(network)
        if value not in seen:
            seen.add(value)
            normalized.append(value)
    if len(normalized) > MAX_ENTRIES:
        raise ValueError(
            f"The IP allow-list supports at most {MAX_ENTRIES} entries"
        )
    return normalized


def stored_ip_entries(row: TenantSettings | None) -> list[str]:
    """Read the stored entry list, tolerating legacy or broken JSON."""

    if row is None or not row.ip_allowlist_json:
        return []
    try:
        data = json.loads(row.ip_allowlist_json)
    except (TypeError, ValueError):
        return []
    if not isinstance(data, list):
        return []
    return [str(item) for item in data if isinstance(item, str)]


def dump_ip_entries(entries: list[str]) -> str:
    return json.dumps(entries, separators=(",", ":"))


def _parse_single_ip(value: str | None) -> str | None:
    text = (value or "").strip()
    if not text:
        return None
    try:
        return str(ipaddress.ip_address(text))
    except ValueError:
        return None


def resolve_client_ip(
    peer_host: str | None,
    forwarded_for: str | None = None,
    real_ip: str | None = None,
    *,
    trust_proxy: bool | None = None,
) -> str | None:
    """Return the effective client IP, or ``None`` when it cannot be resolved."""

    trust = settings.trust_proxy_headers if trust_proxy is None else trust_proxy
    if trust:
        for candidate in (forwarded_for or "").split(","):
            parsed = _parse_single_ip(candidate)
            if parsed:
                return parsed
        parsed = _parse_single_ip(real_ip)
        if parsed:
            return parsed
    return _parse_single_ip(peer_host)


def request_client_ip(request: Request) -> str | None:
    peer = request.client.host if request.client else None
    return resolve_client_ip(
        peer,
        request.headers.get("x-forwarded-for"),
        request.headers.get("x-real-ip"),
    )


def ip_matches(ip: str | None, entries: list[str]) -> bool:
    if not ip:
        return False
    try:
        address = ipaddress.ip_address(ip)
    except ValueError:
        return False
    for entry in entries:
        try:
            if address in ipaddress.ip_network(entry, strict=False):
                return True
        except ValueError:
            continue
    return False


def policy_allows(row: TenantSettings | None, ip: str | None) -> bool:
    if row is None or not row.ip_allowlist_enabled:
        return True
    return ip_matches(ip, stored_ip_entries(row))


def enforce_ip_allowlist(row: TenantSettings | None, request: Request) -> None:
    if row is None or not row.ip_allowlist_enabled:
        return
    if not policy_allows(row, request_client_ip(request)):
        raise HTTPException(
            status_code=403,
            detail=(
                "Access is restricted by the school IP allow-list. "
                "Contact your school administrator."
            ),
        )


def load_policy_row(
    db: Session, tenant_id: str
) -> tuple[TenantSettings | None, bool]:
    """Load the tenant settings row and report whether the columns exist.

    A deployment that has not applied migration ``023`` yet must keep serving
    tenant requests; the rule is disabled by default, so a missing schema is
    treated as "no policy" while the endpoints report ``available: false``.
    """

    global _schema_warning_logged
    try:
        row = (
            db.query(TenantSettings)
            .options(
                undefer(TenantSettings.ip_allowlist_enabled),
                undefer(TenantSettings.ip_allowlist_json),
            )
            .filter_by(tenant_id=tenant_id)
            .first()
        )
    except SQLAlchemyError:
        db.rollback()
        if not _schema_warning_logged:
            _schema_warning_logged = True
            logger.warning(
                "tenant_settings IP allow-list columns are missing; "
                "apply migration 023 to enable the feature",
                exc_info=True,
            )
        return None, False
    return row, True


def enforce_tenant_ip_allowlist(
    db: Session, tenant_id: str, request: Request
) -> None:
    row, ready = load_policy_row(db, tenant_id)
    if not ready:
        return
    enforce_ip_allowlist(row, request)


def websocket_ip_allowed(
    db: Session,
    tenant_id: str,
    peer_host: str | None,
    forwarded_for: str | None,
    real_ip: str | None,
) -> bool:
    row, ready = load_policy_row(db, tenant_id)
    if not ready:
        return True
    if row is None or not row.ip_allowlist_enabled:
        return True
    return policy_allows(
        row, resolve_client_ip(peer_host, forwarded_for, real_ip)
    )
