"""SCIM 2.0 helpers: bearer tokens, schema guard, filters and errors.

The per-tenant bearer token is generated once, returned in plaintext to the
administrator and stored only as a SHA-256 digest. A short prefix is kept for
identification in the UI and audit metadata; it is not sufficient to
authenticate.
"""

import hashlib
import logging
import re
import secrets
from datetime import datetime, timezone
from typing import Any

from fastapi.responses import JSONResponse
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.models.scim_models import TenantScimConfig

logger = logging.getLogger(__name__)

SCIM_CONTENT_TYPE = "application/scim+json"
TOKEN_PREFIX = "scim_"

SCHEMA_USER = "urn:ietf:params:scim:schemas:core:2.0:User"
SCHEMA_GROUP = "urn:ietf:params:scim:schemas:core:2.0:Group"
SCHEMA_LIST = "urn:ietf:params:scim:api:messages:2.0:ListResponse"
SCHEMA_PATCH = "urn:ietf:params:scim:api:messages:2.0:PatchOp"
SCHEMA_ERROR = "urn:ietf:params:scim:api:messages:2.0:Error"
SCHEMA_SERVICE_PROVIDER = (
    "urn:ietf:params:scim:schemas:core:2.0:ServiceProviderConfig"
)
ROLE_EXTENSION = "urn:unified-school:scim:schemas:extension:role:1.0"
GUARDIAN_EXTENSION = "urn:unified-school:scim:schemas:extension:guardian:1.0"

ALLOWED_ROLES = ("student", "teacher", "parent", "accountant", "receptionist")
MAX_COUNT = 200
DEFAULT_COUNT = 100
MAX_FILTER_LENGTH = 500

_EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
_FILTER_RE = re.compile(
    r'^\s*([A-Za-z][A-Za-z0-9_.:$]*)\s+(eq|ne|co|sw|ew|pr)\s*'
    r'(?:"((?:\\.|[^"])*)"|(\S+))?\s*$',
    re.IGNORECASE,
)

_schema_warning_logged = False


class ScimError(Exception):
    """A SCIM error rendered with the standard Error schema."""

    def __init__(
        self, status_code: int, detail: str, scim_type: str | None = None
    ):
        super().__init__(detail)
        self.status_code = status_code
        self.detail = detail
        self.scim_type = scim_type


class ScimJSONResponse(JSONResponse):
    media_type = SCIM_CONTENT_TYPE


def scim_error_body(
    status_code: int, detail: str, scim_type: str | None = None
) -> dict:
    body: dict[str, Any] = {
        "schemas": [SCHEMA_ERROR],
        "detail": detail,
        "status": str(status_code),
    }
    if scim_type:
        body["scimType"] = scim_type
    return body


def scim_error_response(error: ScimError) -> ScimJSONResponse:
    return ScimJSONResponse(
        status_code=error.status_code,
        content=scim_error_body(
            error.status_code, error.detail, error.scim_type
        ),
    )


def now() -> datetime:
    return datetime.now(timezone.utc)


def hash_scim_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def generate_scim_token() -> tuple[str, str, str]:
    """Return ``(plaintext, sha256_hash, display_prefix)``."""

    raw = TOKEN_PREFIX + secrets.token_urlsafe(32)
    return raw, hash_scim_token(raw), raw[:12]


def load_scim_config(
    db: Session, tenant_id: str
) -> tuple[TenantScimConfig | None, bool]:
    """Load a tenant SCIM row, reporting whether migration 025 is applied."""

    global _schema_warning_logged
    try:
        row = (
            db.query(TenantScimConfig)
            .filter(TenantScimConfig.tenant_id == tenant_id)
            .first()
        )
    except SQLAlchemyError:
        db.rollback()
        if not _schema_warning_logged:
            _schema_warning_logged = True
            logger.warning(
                "SCIM table is missing; apply migration 025 to enable "
                "SCIM provisioning",
                exc_info=True,
            )
        return None, False
    return row, True


def find_scim_config_by_token(
    db: Session, token_hash: str
) -> tuple[TenantScimConfig | None, bool]:
    """Find the tenant config matching a token hash (schema-guarded)."""

    global _schema_warning_logged
    try:
        row = (
            db.query(TenantScimConfig)
            .filter(TenantScimConfig.token_hash == token_hash)
            .first()
        )
    except SQLAlchemyError:
        db.rollback()
        if not _schema_warning_logged:
            _schema_warning_logged = True
            logger.warning(
                "SCIM table is missing; apply migration 025 to enable "
                "SCIM provisioning",
                exc_info=True,
            )
        return None, False
    return row, True


def normalize_email(value: Any) -> str:
    if not isinstance(value, str):
        raise ScimError(400, "An email address is required", "invalidValue")
    email = value.strip().lower()
    if len(email) > 255 or not _EMAIL_RE.match(email):
        raise ScimError(
            400, "The email address is not valid", "invalidValue"
        )
    return email


def parse_bool(value: Any, field: str = "active") -> bool:
    if isinstance(value, bool):
        return value
    if isinstance(value, str):
        lowered = value.strip().lower()
        if lowered in ("true", "1"):
            return True
        if lowered in ("false", "0"):
            return False
    raise ScimError(
        400, f"'{field}' must be true or false", "invalidValue"
    )


def parse_scim_filter(
    raw: str | None, allowed: tuple[str, ...]
) -> tuple[str, str, Any] | None:
    """Parse a single SCIM filter expression.

    Returns ``(attribute, operator, value)`` or ``None`` when the filter is
    empty. Compound filters and unknown attributes are rejected with a SCIM
    ``invalidFilter`` error.
    """

    if raw is None or not raw.strip():
        return None
    if len(raw) > MAX_FILTER_LENGTH:
        raise ScimError(400, "The filter is too long", "invalidFilter")
    match = _FILTER_RE.match(raw)
    if not match:
        raise ScimError(
            400,
            "Only a single simple filter expression is supported",
            "invalidFilter",
        )
    attribute = match.group(1)
    lookup = {item.lower(): item for item in allowed}
    canonical = lookup.get(attribute.lower())
    if canonical is None:
        raise ScimError(
            400, f"Filtering by '{attribute}' is not supported", "invalidFilter"
        )
    operator = match.group(2).lower()
    if match.group(3) is not None:
        value: Any = match.group(3).replace('\\"', '"').replace("\\\\", "\\")
    elif match.group(4) is not None:
        value = match.group(4)
    else:
        value = None
    if operator == "pr":
        return canonical, operator, None
    if value is None:
        raise ScimError(
            400, "The filter value is missing", "invalidFilter"
        )
    return canonical, operator, value


def parse_pagination(
    start_index_raw: str | None, count_raw: str | None
) -> tuple[int, int]:
    try:
        start_index = int(start_index_raw) if start_index_raw not in (None, "") else 1
        count = int(count_raw) if count_raw not in (None, "") else DEFAULT_COUNT
    except (TypeError, ValueError):
        raise ScimError(
            400, "startIndex and count must be integers", "invalidValue"
        ) from None
    if start_index < 1:
        raise ScimError(
            400, "startIndex must be 1 or greater", "invalidValue"
        )
    if count < 0:
        raise ScimError(400, "count must be 0 or greater", "invalidValue")
    return start_index, min(count, MAX_COUNT)


def scim_list_response(
    resources: list[dict],
    *,
    total: int,
    start_index: int,
    count: int,
) -> dict:
    return {
        "schemas": [SCHEMA_LIST],
        "totalResults": total,
        "startIndex": start_index,
        "itemsPerPage": len(resources),
        "Resources": resources,
    }
