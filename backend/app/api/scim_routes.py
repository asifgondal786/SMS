"""Tenant SCIM 2.0 provisioning routes.

Administrators manage a single per-tenant bearer token under
``/api/v1/security/scim`` (permission ``school.settings.update``). The token is
returned once when generated or rotated and stored only as a SHA-256 digest.
SCIM clients call ``/scim/v2`` with ``Authorization: Bearer <token>``:

- ``GET/POST /scim/v2/Users`` and ``GET/PUT/PATCH/DELETE /scim/v2/Users/{id}``
- ``GET/POST /scim/v2/Groups`` and ``GET/PUT/PATCH/DELETE /scim/v2/Groups/{id}``
- ``GET /scim/v2/ServiceProviderConfig``

Users map to school memberships (primary role from the role extension or
``roles[0]``, default ``student``; never ``school_admin``) and optionally create
verified guardian links for parents. Groups map to school roles and their
``user_roles`` assignments. Deactivation (``active: false`` or ``DELETE``) sets
the membership status to ``inactive`` and never hard-deletes users or history.
All writes are audited with the token prefix (never the token).
"""

import hmac
import logging
import re
import secrets
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from sqlalchemy import and_, func, not_, or_
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.orm import Session

from app.core.authorization import ensure_role, require_permission
from app.core.config import settings
from app.core.ip_access import enforce_tenant_ip_allowlist
from app.core.security import hash_password
from app.core.scim import (
    ALLOWED_ROLES,
    DEFAULT_COUNT,
    GUARDIAN_EXTENSION,
    MAX_COUNT,
    ROLE_EXTENSION,
    SCHEMA_GROUP,
    SCHEMA_PATCH,
    SCHEMA_SERVICE_PROVIDER,
    SCHEMA_USER,
    ScimError,
    ScimJSONResponse,
    find_scim_config_by_token,
    generate_scim_token,
    hash_scim_token,
    load_scim_config,
    normalize_email,
    now,
    parse_bool,
    parse_pagination,
    parse_scim_filter,
    scim_list_response,
)
from app.database import get_db
from app.dependencies import current_context
from app.models.models import Membership, Student, Tenant, User
from app.models.scim_models import TenantScimConfig
from app.modules.billing import STAFF_ROLES, plan_limit_error
from app.modules.upgrade_models import (
    AuditLog,
    ParentStudentLink,
    Role,
    RolePermission,
    UserRole,
)

logger = logging.getLogger(__name__)

admin_router = APIRouter(prefix="/api/v1")
scim_router = APIRouter(
    prefix="/scim/v2", default_response_class=ScimJSONResponse
)

USER_FILTER_ATTRS = (
    "userName",
    "emails.value",
    "displayName",
    "name.formatted",
    "active",
    "id",
)
GROUP_FILTER_ATTRS = ("displayName", "id")

_MEMBER_FILTER_RE = re.compile(
    r'^members\[\s*value\s+eq\s+"([^"]+)"\s*\]$', re.IGNORECASE
)


def _api_base(request: Request) -> str:
    configured = settings.scim_base_url.strip().rstrip("/")
    if configured:
        return configured
    return str(request.base_url).rstrip("/")


def _scim_base(request: Request) -> str:
    return f"{_api_base(request)}/scim/v2"


def _iso(value: datetime | None) -> str | None:
    return value.isoformat() if value is not None else None


def _admin_audit(
    db: Session,
    ctx: dict,
    action: str,
    resource_id: str | None,
    metadata: dict | None = None,
) -> None:
    db.add(
        AuditLog(
            tenant_id=ctx["tenant_id"],
            actor_id=ctx["user"].id,
            action=action,
            resource_type="scim_config",
            resource_id=resource_id,
            metadata_json=metadata or {},
        )
    )


def _policy_data(
    row: TenantScimConfig | None, ready: bool, request: Request
) -> dict:
    has_token = bool(row is not None and row.token_hash)
    return {
        "available": ready,
        "enabled": bool(row is not None and row.enabled and row.token_hash),
        "has_token": has_token,
        "token_prefix": row.token_prefix if row is not None else "",
        "token_created_at": (
            _iso(row.token_created_at) if row is not None else None
        ),
        "scim_base_url": _scim_base(request),
        "updated_by": row.updated_by if row is not None else None,
        "updated_at": _iso(row.updated_at) if row is not None else None,
    }


@admin_router.get("/security/scim")
def get_scim_config(
    request: Request,
    ctx=Depends(current_context),
    db: Session = Depends(get_db),
):
    require_permission(db, ctx, "school.settings.update")
    row, ready = load_scim_config(db, ctx["tenant_id"])
    return _policy_data(row, ready, request)


@admin_router.post("/security/scim/token")
def rotate_scim_token(
    request: Request,
    ctx=Depends(current_context),
    db: Session = Depends(get_db),
):
    require_permission(db, ctx, "school.settings.update")
    row, ready = load_scim_config(db, ctx["tenant_id"])
    if not ready:
        raise HTTPException(
            503,
            "SCIM provisioning is unavailable until database migration 025 "
            "is applied",
        )
    raw_token, token_hash, token_prefix = generate_scim_token()
    rotated = bool(row is not None and row.token_hash)
    if row is None:
        row = TenantScimConfig(
            tenant_id=ctx["tenant_id"], created_by=ctx["user"].id
        )
        db.add(row)
        db.flush()
    row.enabled = True
    row.token_hash = token_hash
    row.token_prefix = token_prefix
    row.token_created_at = now()
    row.updated_by = ctx["user"].id
    row.updated_at = now()
    _admin_audit(
        db,
        ctx,
        "security.scim_token_rotated",
        row.id,
        {"token_prefix": token_prefix, "rotated": rotated},
    )
    db.commit()
    db.refresh(row)
    data = _policy_data(row, True, request)
    data["token"] = raw_token
    return data


@admin_router.delete("/security/scim/token")
def revoke_scim_token(
    request: Request,
    ctx=Depends(current_context),
    db: Session = Depends(get_db),
):
    require_permission(db, ctx, "school.settings.update")
    row, ready = load_scim_config(db, ctx["tenant_id"])
    if not ready:
        raise HTTPException(
            503,
            "SCIM provisioning is unavailable until database migration 025 "
            "is applied",
        )
    if row is None or not row.token_hash:
        raise HTTPException(404, "No SCIM token is configured")
    previous_prefix = row.token_prefix
    row.enabled = False
    row.token_hash = None
    row.token_prefix = ""
    row.token_created_at = None
    row.updated_by = ctx["user"].id
    row.updated_at = now()
    _admin_audit(
        db,
        ctx,
        "security.scim_token_revoked",
        row.id,
        {"token_prefix": previous_prefix},
    )
    db.commit()
    db.refresh(row)
    return _policy_data(row, True, request)


# ---------------------------------------------------------------------------
# SCIM authentication and shared helpers
# ---------------------------------------------------------------------------


def scim_auth(
    request: Request, db: Session = Depends(get_db)
) -> dict:
    authorization = request.headers.get("authorization", "")
    token = (
        authorization[7:].strip()
        if authorization.lower().startswith("bearer ")
        else ""
    )
    if not token:
        raise ScimError(401, "A SCIM bearer token is required")
    token_hash = hash_scim_token(token)
    row, ready = find_scim_config_by_token(db, token_hash)
    if not ready:
        raise ScimError(
            503,
            "SCIM provisioning is unavailable until database migration 025 "
            "is applied",
        )
    if (
        row is None
        or not row.enabled
        or not row.token_hash
        or not hmac.compare_digest(row.token_hash, token_hash)
    ):
        raise ScimError(401, "Invalid SCIM bearer token")
    tenant = db.query(Tenant).filter_by(id=row.tenant_id).first()
    if tenant is None or tenant.status != "active":
        raise ScimError(403, "This school is not active")
    try:
        enforce_tenant_ip_allowlist(db, tenant.id, request)
    except HTTPException as error:
        raise ScimError(error.status_code, str(error.detail)) from None
    return {"tenant": tenant, "config": row}


def _scim_audit(
    db: Session,
    ctx: dict,
    action: str,
    resource_type: str,
    resource_id: str | None,
    metadata: dict | None = None,
) -> None:
    payload = {
        "via": "scim",
        "token_prefix": ctx["config"].token_prefix or "",
    }
    if metadata:
        payload.update(metadata)
    db.add(
        AuditLog(
            tenant_id=ctx["tenant"].id,
            actor_id=None,
            action=action,
            resource_type=resource_type,
            resource_id=resource_id,
            metadata_json=payload,
        )
    )


def _validate_full_name(value: object) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ScimError(400, "A non-empty name is required", "invalidValue")
    text = value.strip()
    if len(text) > 180:
        raise ScimError(
            400, "Name must be at most 180 characters", "invalidValue"
        )
    return text


def _payload_email(payload: dict, *, required: bool = True) -> str | None:
    value = payload.get("userName")
    if not isinstance(value, str) or not value.strip():
        value = None
    if value is None:
        emails = payload.get("emails")
        if isinstance(emails, list):
            entries = [item for item in emails if isinstance(item, dict)]
            primary = next(
                (item for item in entries if item.get("primary") is True),
                None,
            )
            candidate = primary or (entries[0] if entries else None)
            if candidate is not None:
                value = candidate.get("value")
    if value is None or (isinstance(value, str) and not value.strip()):
        if required:
            raise ScimError(400, "userName is required", "invalidValue")
        return None
    return normalize_email(value)


def _payload_full_name(payload: dict) -> str | None:
    name = payload.get("name")
    if isinstance(name, dict):
        formatted = name.get("formatted")
        if isinstance(formatted, str) and formatted.strip():
            return _validate_full_name(formatted)
        parts = [
            part.strip()
            for part in (name.get("givenName"), name.get("familyName"))
            if isinstance(part, str) and part.strip()
        ]
        if parts:
            return _validate_full_name(" ".join(parts))
    elif isinstance(name, str) and name.strip():
        return _validate_full_name(name)
    display = payload.get("displayName")
    if isinstance(display, str) and display.strip():
        return _validate_full_name(display)
    return None


def _parse_role_value(value: object) -> str:
    if isinstance(value, dict):
        value = value.get("value")
    if isinstance(value, list) and value:
        first = value[0]
        value = first.get("value") if isinstance(first, dict) else first
    if not isinstance(value, str) or not value.strip():
        raise ScimError(400, "A role value is required", "invalidValue")
    role = value.strip().lower()
    if role not in ALLOWED_ROLES:
        raise ScimError(
            400,
            "The requested role is not allowed for SCIM provisioning",
            "invalidValue",
        )
    return role


def _requested_role(payload: dict) -> str | None:
    extension = payload.get(ROLE_EXTENSION)
    if isinstance(extension, dict):
        candidate = extension.get("role")
        if isinstance(candidate, str) and candidate.strip():
            return _parse_role_value(candidate)
    if "roles" in payload:
        roles = payload.get("roles")
        if isinstance(roles, list) and roles:
            return _parse_role_value(roles)
        if roles is None:
            return None
        raise ScimError(
            400, "roles must be a non-empty list", "invalidValue"
        )
    return None


def _parse_guardian_tokens(payload: dict) -> list[str] | None:
    if GUARDIAN_EXTENSION not in payload:
        return None
    extension = payload.get(GUARDIAN_EXTENSION)
    if not isinstance(extension, dict):
        raise ScimError(
            400,
            "The guardian extension must be an object",
            "invalidValue",
        )
    return _parse_student_tokens(extension.get("students", []))


def _parse_student_tokens(value: object) -> list[str]:
    if value is None:
        return []
    if not isinstance(value, list):
        raise ScimError(
            400,
            "Guardian students must be a list of student ids or admission "
            "numbers",
            "invalidValue",
        )
    tokens: list[str] = []
    for item in value:
        if isinstance(item, dict):
            item = item.get("value")
        if not isinstance(item, str) or not item.strip():
            raise ScimError(
                400, "Student references must be non-empty strings", "invalidValue"
            )
        token = item.strip()
        if token not in tokens:
            tokens.append(token)
    return tokens


def _resolve_students(
    db: Session, tenant_id: str, tokens: list[str]
) -> list[Student]:
    students: list[Student] = []
    for token in tokens:
        student = (
            db.query(Student)
            .filter(
                Student.tenant_id == tenant_id,
                or_(
                    Student.id == token,
                    Student.admission_number == token,
                ),
            )
            .first()
        )
        if student is None:
            raise ScimError(
                400, f"Unknown student: {token}", "invalidValue"
            )
        if student not in students:
            students.append(student)
    return students


def _sync_guardian_links(
    db: Session,
    tenant_id: str,
    user: User,
    students: list[Student],
) -> bool:
    existing = (
        db.query(ParentStudentLink)
        .filter_by(tenant_id=tenant_id, parent_user_id=user.id)
        .all()
    )
    by_student = {link.student_id: link for link in existing}
    wanted = {student.id for student in students}
    changed = False
    for student in students:
        link = by_student.get(student.id)
        if link is None:
            db.add(
                ParentStudentLink(
                    tenant_id=tenant_id,
                    parent_user_id=user.id,
                    student_id=student.id,
                    relationship_label="guardian",
                    verification_status="verified",
                )
            )
            changed = True
        elif link.verification_status != "verified":
            link.verification_status = "verified"
            changed = True
    for link in existing:
        if link.student_id not in wanted and link.verification_status != "revoked":
            link.verification_status = "revoked"
            changed = True
    return changed


def _roles_for_users(
    db: Session, tenant_id: str, user_ids: list[str]
) -> dict[str, list[str]]:
    result: dict[str, list[str]] = {}
    if not user_ids:
        return result
    rows = (
        db.query(UserRole.user_id, Role.name)
        .join(Role, Role.id == UserRole.role_id)
        .filter(
            UserRole.tenant_id == tenant_id,
            UserRole.user_id.in_(user_ids),
        )
        .order_by(Role.name.asc())
        .all()
    )
    for user_id, name in rows:
        result.setdefault(user_id, []).append(name)
    return result


def _guardian_students_for_users(
    db: Session, tenant_id: str, user_ids: list[str]
) -> dict[str, list[str]]:
    result: dict[str, list[str]] = {}
    if not user_ids:
        return result
    rows = (
        db.query(
            ParentStudentLink.parent_user_id,
            ParentStudentLink.student_id,
        )
        .filter(
            ParentStudentLink.tenant_id == tenant_id,
            ParentStudentLink.parent_user_id.in_(user_ids),
            ParentStudentLink.verification_status != "revoked",
        )
        .order_by(ParentStudentLink.student_id.asc())
        .all()
    )
    for user_id, student_id in rows:
        result.setdefault(user_id, []).append(student_id)
    return result


def _serialize_user(
    user: User,
    membership: Membership,
    base_url: str,
    *,
    extra_roles: list[str] | None = None,
    guardian_students: list[str] | None = None,
) -> dict:
    role_names = [membership.role]
    for name in extra_roles or []:
        if name not in role_names:
            role_names.append(name)
    schemas = [SCHEMA_USER, ROLE_EXTENSION]
    if membership.role == "parent":
        schemas.append(GUARDIAN_EXTENSION)
    data = {
        "schemas": schemas,
        "id": user.id,
        "userName": user.email,
        "name": {"formatted": user.full_name},
        "displayName": user.full_name,
        "emails": [{"value": user.email, "type": "work", "primary": True}],
        "active": bool(user.is_active and membership.status == "active"),
        "roles": [
            {
                "value": name,
                "display": name,
                "primary": name == membership.role,
            }
            for name in role_names
        ],
        ROLE_EXTENSION: {"role": membership.role},
        "meta": {
            "resourceType": "User",
            "created": _iso(user.created_at),
            "location": f"{base_url}/Users/{user.id}",
        },
    }
    if membership.role == "parent":
        data[GUARDIAN_EXTENSION] = {
            "students": list(guardian_students or [])
        }
    return data


def _serialize_user_single(
    db: Session, ctx: dict, user: User, membership: Membership, request: Request
) -> dict:
    tenant_id = ctx["tenant"].id
    roles = _roles_for_users(db, tenant_id, [user.id]).get(user.id, [])
    guardians = (
        _guardian_students_for_users(db, tenant_id, [user.id]).get(user.id, [])
        if membership.role == "parent"
        else []
    )
    return _serialize_user(
        user,
        membership,
        _scim_base(request),
        extra_roles=roles,
        guardian_students=guardians,
    )


def _tenant_user(
    db: Session, tenant_id: str, user_id: str
) -> tuple[User, Membership] | None:
    row = (
        db.query(User, Membership)
        .join(
            Membership,
            and_(
                Membership.user_id == User.id,
                Membership.tenant_id == tenant_id,
            ),
        )
        .filter(User.id == user_id)
        .first()
    )
    if row is None:
        return None
    return row[0], row[1]


def _string_condition(column, operator: str, value: str):
    lowered = value.lower()
    if operator == "pr":
        return and_(column.isnot(None), column != "")
    if operator == "eq":
        return func.lower(column) == lowered
    if operator == "ne":
        return func.lower(column) != lowered
    escaped = (
        lowered.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    )
    if operator == "co":
        return func.lower(column).like(f"%{escaped}%", escape="\\")
    if operator == "sw":
        return func.lower(column).like(f"{escaped}%", escape="\\")
    if operator == "ew":
        return func.lower(column).like(f"%{escaped}", escape="\\")
    raise ScimError(
        400, f"Operator '{operator}' is not supported", "invalidFilter"
    )


def _user_condition(attribute: str, operator: str, value: str | None):
    if attribute in ("userName", "emails.value"):
        if operator == "pr":
            return _string_condition(User.email, operator, "")
        return _string_condition(User.email, operator, value or "")
    if attribute in ("displayName", "name.formatted"):
        if operator == "pr":
            return _string_condition(User.full_name, operator, "")
        return _string_condition(User.full_name, operator, value or "")
    if attribute == "id":
        if operator in ("eq", "ne"):
            condition = User.id == (value or "")
            return condition if operator == "eq" else User.id != (value or "")
        raise ScimError(
            400, "Only eq/ne filters are supported for id", "invalidFilter"
        )
    if attribute == "active":
        if operator not in ("eq", "ne"):
            raise ScimError(
                400,
                "Only eq/ne filters are supported for active",
                "invalidFilter",
            )
        wanted = parse_bool(value or "", "filter active")
        active_true = and_(
            User.is_active == True,  # noqa: E712
            Membership.status == "active",
        )
        condition = active_true if wanted else not_(active_true)
        if operator == "ne":
            condition = not_(condition)
        return condition
    raise ScimError(
        400, f"Filtering by '{attribute}' is not supported", "invalidFilter"
    )


def _user_changes_from_payload(payload: dict) -> dict:
    if not isinstance(payload, dict):
        raise ScimError(400, "The request body must be an object", "invalidSyntax")
    changes: dict = {}
    if "userName" in payload or "emails" in payload:
        changes["email"] = _payload_email(payload, required=True)
    if "name" in payload or "displayName" in payload:
        name = _payload_full_name(payload)
        if name is not None:
            changes["full_name"] = name
    if "active" in payload:
        changes["active"] = parse_bool(payload.get("active"))
    role = _requested_role(payload)
    if role is not None:
        changes["role"] = role
    guardian = _parse_guardian_tokens(payload)
    if guardian is not None:
        changes["guardian_tokens"] = guardian
    return changes


def _apply_user_attribute(
    changes: dict, operator: str, raw_path: str, value: object
) -> None:
    path = raw_path.strip()
    lowered = path.lower()
    if lowered in ("id", "meta", "schemas"):
        return
    if lowered == "active":
        if operator == "remove":
            raise ScimError(
                400,
                "Removing 'active' is not supported; set it to false",
                "invalidPath",
            )
        changes["active"] = parse_bool(value)
        return
    if lowered in ("name.formatted", "displayname"):
        if operator == "remove":
            raise ScimError(400, "A name is required", "invalidValue")
        changes["full_name"] = _validate_full_name(value)
        return
    if lowered == "name":
        if operator == "remove":
            raise ScimError(400, "A name is required", "invalidValue")
        if isinstance(value, dict):
            name = _payload_full_name({"name": value})
        else:
            name = _validate_full_name(value)
        if name is None:
            raise ScimError(400, "A name is required", "invalidValue")
        changes["full_name"] = name
        return
    if lowered == "username":
        if operator == "remove":
            raise ScimError(400, "userName is required", "invalidValue")
        changes["email"] = normalize_email(value)
        return
    if lowered == "emails":
        if operator == "remove":
            raise ScimError(400, "An email address is required", "invalidValue")
        changes["email"] = _payload_email({"emails": value}, required=True)
        return
    if lowered == "roles":
        if operator == "remove":
            raise ScimError(
                400, "A primary role is required", "invalidValue"
            )
        changes["role"] = _parse_role_value(value)
        return
    if lowered in (
        ROLE_EXTENSION.lower(),
        f"{ROLE_EXTENSION}:role".lower(),
    ):
        if operator == "remove":
            raise ScimError(
                400, "A primary role is required", "invalidValue"
            )
        if lowered == ROLE_EXTENSION.lower() and isinstance(value, dict):
            if "role" not in value:
                raise ScimError(400, "A role value is required", "invalidValue")
            value = value.get("role")
        changes["role"] = _parse_role_value(value)
        return
    if lowered in (
        GUARDIAN_EXTENSION.lower(),
        f"{GUARDIAN_EXTENSION}:students".lower(),
    ):
        if operator == "remove":
            changes["guardian_tokens"] = []
            return
        if lowered == GUARDIAN_EXTENSION.lower():
            if not isinstance(value, dict):
                raise ScimError(
                    400, "The guardian extension must be an object", "invalidValue"
                )
            tokens = _parse_student_tokens(value.get("students", []))
        else:
            tokens = _parse_student_tokens(value)
        changes["guardian_tokens"] = tokens
        return
    raise ScimError(
        400, f"Unsupported attribute: {path}", "invalidPath"
    )


def _user_changes_from_patch(payload: dict) -> dict:
    if not isinstance(payload, dict):
        raise ScimError(400, "The request body must be an object", "invalidSyntax")
    schemas = payload.get("schemas")
    if not (isinstance(schemas, list) and SCHEMA_PATCH in schemas):
        raise ScimError(
            400,
            "PATCH requests must include the PatchOp schema",
            "invalidSyntax",
        )
    operations = payload.get("Operations")
    if not isinstance(operations, list) or not operations:
        raise ScimError(
            400, "Operations must be a non-empty list", "invalidSyntax"
        )
    changes: dict = {}
    for operation in operations:
        if not isinstance(operation, dict):
            raise ScimError(
                400, "Each PATCH operation must be an object", "invalidSyntax"
            )
        op = str(operation.get("op") or "").strip().lower()
        if op not in ("add", "replace", "remove"):
            raise ScimError(
                400, f"Unsupported PATCH op: {op or '(missing)'}", "invalidSyntax"
            )
        path = operation.get("path")
        value = operation.get("value")
        if path is None:
            if not isinstance(value, dict):
                raise ScimError(
                    400,
                    "A PATCH operation needs a path or an object value",
                    "invalidSyntax",
                )
            for key, item in value.items():
                _apply_user_attribute(changes, op, str(key), item)
        else:
            _apply_user_attribute(changes, op, str(path), value)
    return changes


def _apply_user_changes(
    db: Session,
    ctx: dict,
    user: User,
    membership: Membership,
    changes: dict,
) -> dict:
    tenant_id = ctx["tenant"].id
    changed: dict = {}
    if changes.get("email") and changes["email"] != user.email:
        new_email = changes["email"]
        existing = (
            db.query(User)
            .filter(
                func.lower(User.email) == new_email,
                User.id != user.id,
            )
            .first()
        )
        if existing is not None:
            raise ScimError(
                409, "A user with this email already exists", "uniqueness"
            )
        user.email = new_email
        changed["email"] = True
    if (
        changes.get("full_name")
        and changes["full_name"] != user.full_name
    ):
        user.full_name = changes["full_name"]
        changed["full_name"] = True
    role_target = changes.get("role")
    if role_target and role_target != membership.role:
        if membership.role == "school_admin":
            raise ScimError(
                403,
                "The school administrator role cannot be changed through SCIM",
            )
        role = ensure_role(db, tenant_id, role_target, ())
        db.query(UserRole).filter_by(
            tenant_id=tenant_id, user_id=user.id
        ).delete()
        db.add(
            UserRole(
                tenant_id=tenant_id, user_id=user.id, role_id=role.id
            )
        )
        membership.role = role_target
        changed["role"] = role_target
    if "active" in changes:
        wanted = changes["active"]
        if wanted:
            if not user.is_active:
                raise ScimError(
                    409, "This account is disabled at the platform level"
                )
            if membership.status != "active":
                membership.status = "active"
                changed["active"] = True
        elif membership.status != "inactive":
            membership.status = "inactive"
            changed["active"] = False
    if changes.get("guardian_tokens") is not None:
        if membership.role != "parent":
            raise ScimError(
                400,
                "Guardian links are only supported for parent users",
                "invalidValue",
            )
        students = _resolve_students(
            db, tenant_id, changes["guardian_tokens"]
        )
        if _sync_guardian_links(db, tenant_id, user, students):
            changed["guardian_links"] = len(students)
            _scim_audit(
                db,
                ctx,
                "scim.guardian_links_updated",
                "user",
                user.id,
                {"students": len(students)},
            )
    if changed:
        if changed.get("active") is False:
            action = "scim.user_deactivated"
        elif changed.get("active") is True:
            action = "scim.user_reactivated"
        else:
            action = "scim.user_updated"
        metadata = {"fields": sorted(changed.keys())}
        if "role" in changed:
            metadata["role"] = changed["role"]
        _scim_audit(db, ctx, action, "user", user.id, metadata)
    db.commit()
    db.refresh(user)
    db.refresh(membership)
    return changed


@scim_router.get("/ServiceProviderConfig")
def service_provider_config(
    request: Request,
    ctx=Depends(scim_auth),
    db: Session = Depends(get_db),
):
    return {
        "schemas": [SCHEMA_SERVICE_PROVIDER],
        "patch": {"supported": True},
        "bulk": {
            "supported": False,
            "maxOperations": 0,
            "maxPayloadSize": 0,
        },
        "filter": {"supported": True, "maxResults": MAX_COUNT},
        "changePassword": {"supported": False},
        "sort": {"supported": False},
        "etag": {"supported": False},
        "authenticationSchemes": [
            {
                "type": "oauthbearertoken",
                "name": "Bearer token",
                "description": "Per-tenant SCIM bearer token",
            }
        ],
        "meta": {
            "resourceType": "ServiceProviderConfig",
            "location": f"{_scim_base(request)}/ServiceProviderConfig",
        },
    }


@scim_router.get("/Users")
def list_scim_users(
    request: Request,
    filter_: str | None = Query(default=None, alias="filter"),
    start_index_raw: str | None = Query(default=None, alias="startIndex"),
    count_raw: str | None = Query(default=None, alias="count"),
    ctx=Depends(scim_auth),
    db: Session = Depends(get_db),
):
    tenant_id = ctx["tenant"].id
    start_index, count = parse_pagination(start_index_raw, count_raw)
    parsed = parse_scim_filter(filter_, USER_FILTER_ATTRS)
    query = db.query(User, Membership).join(
        Membership,
        and_(
            Membership.user_id == User.id,
            Membership.tenant_id == tenant_id,
        ),
    )
    if parsed is not None:
        query = query.filter(_user_condition(*parsed))
    total = query.count()
    rows = (
        query.order_by(func.lower(User.email).asc(), User.id.asc())
        .offset(start_index - 1)
        .limit(count)
        .all()
    )
    user_ids = [user.id for user, _ in rows]
    roles_map = _roles_for_users(db, tenant_id, user_ids)
    guardians_map = _guardian_students_for_users(db, tenant_id, user_ids)
    base = _scim_base(request)
    resources = [
        _serialize_user(
            user,
            membership,
            base,
            extra_roles=roles_map.get(user.id, []),
            guardian_students=guardians_map.get(user.id, []),
        )
        for user, membership in rows
    ]
    return scim_list_response(
        resources,
        total=total,
        start_index=start_index,
        count=count,
    )


@scim_router.post("/Users")
def create_scim_user(
    payload: dict,
    request: Request,
    ctx=Depends(scim_auth),
    db: Session = Depends(get_db),
):
    tenant_id = ctx["tenant"].id
    if not isinstance(payload, dict):
        raise ScimError(400, "The request body must be an object", "invalidSyntax")
    email = _payload_email(payload, required=True)
    role_name = _requested_role(payload) or "student"
    full_name = _payload_full_name(payload) or email.split("@", 1)[0]
    active = parse_bool(payload.get("active", True))
    guardian_tokens = _parse_guardian_tokens(payload)
    if guardian_tokens is not None and role_name != "parent":
        raise ScimError(
            400,
            "Guardian links are only supported for parent users",
            "invalidValue",
        )
    if role_name in STAFF_ROLES:
        reason = plan_limit_error(db, tenant_id, "staff")
        if reason:
            raise ScimError(402, reason)
    existing_user = (
        db.query(User).filter(func.lower(User.email) == email).first()
    )
    if existing_user is not None:
        existing_membership = (
            db.query(Membership)
            .filter_by(tenant_id=tenant_id, user_id=existing_user.id)
            .first()
        )
        if existing_membership is not None:
            raise ScimError(
                409,
                "A user with this email already exists in this school",
                "uniqueness",
            )
        if not existing_user.is_active:
            raise ScimError(
                409, "This account is disabled at the platform level"
            )
        user = existing_user
        membership = Membership(
            tenant_id=tenant_id,
            user_id=user.id,
            role=role_name,
            status="active" if active else "inactive",
        )
        role = ensure_role(db, tenant_id, role_name, ())
        db.add(membership)
        db.add(
            UserRole(
                tenant_id=tenant_id, user_id=user.id, role_id=role.id
            )
        )
        db.flush()
    else:
        role = ensure_role(db, tenant_id, role_name, ())
        user = User(
            email=email,
            full_name=full_name,
            password_hash=hash_password(secrets.token_urlsafe(32)),
            email_verified=False,
        )
        db.add(user)
        db.flush()
        membership = Membership(
            tenant_id=tenant_id,
            user_id=user.id,
            role=role_name,
            status="active" if active else "inactive",
        )
        db.add(membership)
        db.add(
            UserRole(
                tenant_id=tenant_id, user_id=user.id, role_id=role.id
            )
        )
        db.flush()
    if guardian_tokens is not None:
        students = _resolve_students(db, tenant_id, guardian_tokens)
        if _sync_guardian_links(db, tenant_id, user, students):
            _scim_audit(
                db,
                ctx,
                "scim.guardian_links_updated",
                "user",
                user.id,
                {"students": len(students)},
            )
    _scim_audit(
        db,
        ctx,
        "scim.user_created",
        "user",
        user.id,
        {"role": role_name, "active": active},
    )
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise ScimError(
            409, "A user with this email already exists", "uniqueness"
        ) from None
    db.refresh(user)
    db.refresh(membership)
    data = _serialize_user_single(db, ctx, user, membership, request)
    return ScimJSONResponse(
        content=data,
        status_code=201,
        headers={"Location": f"{_scim_base(request)}/Users/{user.id}"},
    )


@scim_router.get("/Users/{user_id}")
def get_scim_user(
    user_id: str,
    request: Request,
    ctx=Depends(scim_auth),
    db: Session = Depends(get_db),
):
    row = _tenant_user(db, ctx["tenant"].id, user_id)
    if row is None:
        raise ScimError(404, "User not found")
    user, membership = row
    return _serialize_user_single(db, ctx, user, membership, request)


@scim_router.put("/Users/{user_id}")
def replace_scim_user(
    user_id: str,
    payload: dict,
    request: Request,
    ctx=Depends(scim_auth),
    db: Session = Depends(get_db),
):
    row = _tenant_user(db, ctx["tenant"].id, user_id)
    if row is None:
        raise ScimError(404, "User not found")
    user, membership = row
    changes = _user_changes_from_payload(payload)
    _apply_user_changes(db, ctx, user, membership, changes)
    return _serialize_user_single(db, ctx, user, membership, request)


@scim_router.patch("/Users/{user_id}")
def patch_scim_user(
    user_id: str,
    payload: dict,
    request: Request,
    ctx=Depends(scim_auth),
    db: Session = Depends(get_db),
):
    row = _tenant_user(db, ctx["tenant"].id, user_id)
    if row is None:
        raise ScimError(404, "User not found")
    user, membership = row
    changes = _user_changes_from_patch(payload)
    _apply_user_changes(db, ctx, user, membership, changes)
    return _serialize_user_single(db, ctx, user, membership, request)


@scim_router.delete("/Users/{user_id}")
def delete_scim_user(
    user_id: str,
    ctx=Depends(scim_auth),
    db: Session = Depends(get_db),
):
    row = _tenant_user(db, ctx["tenant"].id, user_id)
    if row is None:
        raise ScimError(404, "User not found")
    _user, membership = row
    if membership.status != "inactive":
        membership.status = "inactive"
        _scim_audit(
            db,
            ctx,
            "scim.user_deactivated",
            "user",
            user_id,
            {"fields": ["active"]},
        )
        db.commit()
    return Response(status_code=204)


# ---------------------------------------------------------------------------
# Groups (mapped to school roles and their user_roles assignments)
# ---------------------------------------------------------------------------


def _normalize_group_name(value: object) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ScimError(400, "displayName is required", "invalidValue")
    name = re.sub(r"[^a-z0-9_-]+", "_", value.strip().lower()).strip("_")
    if len(name) < 2 or len(name) > 80:
        raise ScimError(
            400,
            "Group displayName must produce a 2-80 character role name using "
            "letters, digits, _ or -",
            "invalidValue",
        )
    return name


def _parse_member_ids(value: object) -> list[str]:
    if value is None:
        return []
    if not isinstance(value, list):
        raise ScimError(
            400, "members must be a list of member objects", "invalidValue"
        )
    ids: list[str] = []
    for item in value:
        if isinstance(item, dict):
            item = item.get("value")
        if not isinstance(item, str) or not item.strip():
            raise ScimError(
                400, "Member references need a non-empty value", "invalidValue"
            )
        member_id = item.strip()
        if member_id not in ids:
            ids.append(member_id)
    return ids


def _resolve_group_members(
    db: Session, tenant_id: str, member_ids: list[str]
) -> list[User]:
    users: list[User] = []
    for member_id in member_ids:
        row = (
            db.query(User, Membership)
            .join(
                Membership,
                and_(
                    Membership.user_id == User.id,
                    Membership.tenant_id == tenant_id,
                ),
            )
            .filter(
                User.id == member_id,
                Membership.status == "active",
                User.is_active == True,  # noqa: E712
            )
            .first()
        )
        if row is None:
            raise ScimError(
                400,
                f"Unknown or inactive user: {member_id}",
                "invalidValue",
            )
        users.append(row[0])
    return users


def _group_member_ids(db: Session, tenant_id: str, role_id: str) -> set[str]:
    rows = (
        db.query(UserRole.user_id)
        .filter(
            UserRole.tenant_id == tenant_id, UserRole.role_id == role_id
        )
        .all()
    )
    return {row[0] for row in rows}


def _serialize_group(
    db: Session, tenant_id: str, role: Role, base_url: str
) -> dict:
    members = (
        db.query(User)
        .join(UserRole, UserRole.user_id == User.id)
        .filter(
            UserRole.tenant_id == tenant_id,
            UserRole.role_id == role.id,
        )
        .order_by(func.lower(User.email).asc())
        .all()
    )
    return {
        "schemas": [SCHEMA_GROUP],
        "id": role.id,
        "displayName": role.name,
        "members": [
            {
                "value": user.id,
                "display": user.full_name,
                "$ref": f"{base_url}/Users/{user.id}",
            }
            for user in members
        ],
        "meta": {
            "resourceType": "Group",
            "created": _iso(role.created_at),
            "location": f"{base_url}/Groups/{role.id}",
        },
    }


def _group_condition(attribute: str, operator: str, value: str | None):
    if attribute == "displayName":
        if operator == "pr":
            return _string_condition(Role.name, operator, "")
        return _string_condition(Role.name, operator, value or "")
    if attribute == "id":
        if operator in ("eq", "ne"):
            condition = Role.id == (value or "")
            return condition if operator == "eq" else Role.id != (value or "")
        raise ScimError(
            400, "Only eq/ne filters are supported for id", "invalidFilter"
        )
    raise ScimError(
        400, f"Filtering by '{attribute}' is not supported", "invalidFilter"
    )


def _tenant_role(
    db: Session, tenant_id: str, role_id: str
) -> Role | None:
    return (
        db.query(Role)
        .filter(Role.id == role_id, Role.tenant_id == tenant_id)
        .first()
    )


def _apply_group_member_change(
    db: Session,
    ctx: dict,
    role: Role,
    *,
    operator: str,
    member_ids: list[str],
) -> dict:
    tenant_id = ctx["tenant"].id
    if role.name == "school_admin":
        raise ScimError(
            403,
            "The school administrator group cannot be modified through SCIM",
        )
    current = _group_member_ids(db, tenant_id, role.id)
    if operator == "remove":
        targets = current if not member_ids else set(member_ids) & current
        for member_id in sorted(targets):
            db.query(UserRole).filter_by(
                tenant_id=tenant_id,
                role_id=role.id,
                user_id=member_id,
            ).delete()
        return {"removed": len(targets)}
    wanted_ids = _parse_member_ids(
        [{"value": item} for item in member_ids]
    )
    users = _resolve_group_members(db, tenant_id, wanted_ids)
    wanted = {user.id for user in users}
    added = 0
    removed = 0
    if operator == "replace":
        for member_id in sorted(current - wanted):
            db.query(UserRole).filter_by(
                tenant_id=tenant_id,
                role_id=role.id,
                user_id=member_id,
            ).delete()
            removed += 1
    for user in users:
        if user.id in current:
            continue
        db.add(
            UserRole(
                tenant_id=tenant_id, user_id=user.id, role_id=role.id
            )
        )
        added += 1
    return {"added": added, "removed": removed}


def _apply_group_attribute(
    db: Session,
    ctx: dict,
    role: Role,
    operator: str,
    raw_path: str,
    value: object,
) -> tuple[bool, dict]:
    path = raw_path.strip()
    lowered = path.lower()
    if lowered in ("id", "meta", "schemas"):
        return False, {}
    if lowered == "displayname":
        if operator == "remove":
            raise ScimError(400, "displayName is required", "invalidValue")
        if role.is_system:
            raise ScimError(
                403, "System roles cannot be renamed through SCIM"
            )
        new_name = _normalize_group_name(value)
        if new_name == role.name:
            return False, {}
        conflict = (
            db.query(Role)
            .filter(
                Role.tenant_id == role.tenant_id,
                Role.name == new_name,
                Role.id != role.id,
            )
            .first()
        )
        if conflict is not None:
            raise ScimError(
                409, "A group with that displayName already exists", "uniqueness"
            )
        role.name = new_name
        return True, {"displayName": True}
    member_match = _MEMBER_FILTER_RE.match(path)
    if lowered == "members" or member_match:
        if member_match:
            member_ids = [member_match.group(1)]
            if operator == "remove":
                value = None
        else:
            member_ids = []
        if operator == "remove":
            if member_match:
                ids = member_ids
            elif value is None:
                ids = []
            else:
                ids = _parse_member_ids(value)
            summary = _apply_group_member_change(
                db, ctx, role, operator="remove", member_ids=ids
            )
            return bool(summary.get("removed")), {"members": True, **summary}
        ids = _parse_member_ids(value)
        summary = _apply_group_member_change(
            db, ctx, role, operator=operator, member_ids=ids
        )
        changed = bool(summary.get("added") or summary.get("removed"))
        return changed, {"members": True, **summary}
    raise ScimError(400, f"Unsupported attribute: {path}", "invalidPath")


def _group_payload_attributes(
    db: Session, ctx: dict, role: Role, payload: dict, *, is_patch: bool
) -> tuple[bool, dict]:
    if not isinstance(payload, dict):
        raise ScimError(400, "The request body must be an object", "invalidSyntax")
    changed = False
    metadata: dict = {}
    if is_patch:
        schemas = payload.get("schemas")
        if not (isinstance(schemas, list) and SCHEMA_PATCH in schemas):
            raise ScimError(
                400,
                "PATCH requests must include the PatchOp schema",
                "invalidSyntax",
            )
        operations = payload.get("Operations")
        if not isinstance(operations, list) or not operations:
            raise ScimError(
                400, "Operations must be a non-empty list", "invalidSyntax"
            )
        for operation in operations:
            if not isinstance(operation, dict):
                raise ScimError(
                    400, "Each PATCH operation must be an object", "invalidSyntax"
                )
            op = str(operation.get("op") or "").strip().lower()
            if op not in ("add", "replace", "remove"):
                raise ScimError(
                    400,
                    f"Unsupported PATCH op: {op or '(missing)'}",
                    "invalidSyntax",
                )
            path = operation.get("path")
            value = operation.get("value")
            if path is None:
                if not isinstance(value, dict):
                    raise ScimError(
                        400,
                        "A PATCH operation needs a path or an object value",
                        "invalidSyntax",
                    )
                for key, item in value.items():
                    item_changed, item_meta = _apply_group_attribute(
                        db, ctx, role, op, str(key), item
                    )
                    changed = changed or item_changed
                    metadata.update(item_meta)
            else:
                item_changed, item_meta = _apply_group_attribute(
                    db, ctx, role, op, str(path), value
                )
                changed = changed or item_changed
                metadata.update(item_meta)
        return changed, metadata
    if "displayName" in payload:
        item_changed, item_meta = _apply_group_attribute(
            db, ctx, role, "replace", "displayName", payload.get("displayName")
        )
        changed = changed or item_changed
        metadata.update(item_meta)
    if "members" in payload:
        item_changed, item_meta = _apply_group_attribute(
            db, ctx, role, "replace", "members", payload.get("members")
        )
        changed = changed or item_changed
        metadata.update(item_meta)
    return changed, metadata


@scim_router.get("/Groups")
def list_scim_groups(
    request: Request,
    filter_: str | None = Query(default=None, alias="filter"),
    start_index_raw: str | None = Query(default=None, alias="startIndex"),
    count_raw: str | None = Query(default=None, alias="count"),
    ctx=Depends(scim_auth),
    db: Session = Depends(get_db),
):
    tenant_id = ctx["tenant"].id
    start_index, count = parse_pagination(start_index_raw, count_raw)
    parsed = parse_scim_filter(filter_, GROUP_FILTER_ATTRS)
    query = db.query(Role).filter(Role.tenant_id == tenant_id)
    if parsed is not None:
        query = query.filter(_group_condition(*parsed))
    total = query.count()
    roles = (
        query.order_by(func.lower(Role.name).asc(), Role.id.asc())
        .offset(start_index - 1)
        .limit(count)
        .all()
    )
    base = _scim_base(request)
    resources = [_serialize_group(db, tenant_id, role, base) for role in roles]
    return scim_list_response(
        resources,
        total=total,
        start_index=start_index,
        count=count,
    )


@scim_router.post("/Groups")
def create_scim_group(
    payload: dict,
    request: Request,
    ctx=Depends(scim_auth),
    db: Session = Depends(get_db),
):
    tenant_id = ctx["tenant"].id
    if not isinstance(payload, dict):
        raise ScimError(400, "The request body must be an object", "invalidSyntax")
    name = _normalize_group_name(payload.get("displayName"))
    if (
        db.query(Role)
        .filter(Role.tenant_id == tenant_id, Role.name == name)
        .first()
    ):
        raise ScimError(
            409, "A group with that displayName already exists", "uniqueness"
        )
    role = Role(tenant_id=tenant_id, name=name, is_system=False)
    db.add(role)
    db.flush()
    metadata: dict = {"name": role.name}
    if "members" in payload:
        member_ids = _parse_member_ids(payload.get("members"))
        if member_ids:
            users = _resolve_group_members(db, tenant_id, member_ids)
            for user in users:
                db.add(
                    UserRole(
                        tenant_id=tenant_id,
                        user_id=user.id,
                        role_id=role.id,
                    )
                )
            metadata["members"] = len(users)
    _scim_audit(db, ctx, "scim.group_created", "role", role.id, metadata)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise ScimError(
            409, "A group with that displayName already exists", "uniqueness"
        ) from None
    db.refresh(role)
    data = _serialize_group(db, tenant_id, role, _scim_base(request))
    return ScimJSONResponse(
        content=data,
        status_code=201,
        headers={"Location": f"{_scim_base(request)}/Groups/{role.id}"},
    )


@scim_router.get("/Groups/{group_id}")
def get_scim_group(
    group_id: str,
    request: Request,
    ctx=Depends(scim_auth),
    db: Session = Depends(get_db),
):
    role = _tenant_role(db, ctx["tenant"].id, group_id)
    if role is None:
        raise ScimError(404, "Group not found")
    return _serialize_group(
        db, ctx["tenant"].id, role, _scim_base(request)
    )


@scim_router.put("/Groups/{group_id}")
def replace_scim_group(
    group_id: str,
    payload: dict,
    request: Request,
    ctx=Depends(scim_auth),
    db: Session = Depends(get_db),
):
    role = _tenant_role(db, ctx["tenant"].id, group_id)
    if role is None:
        raise ScimError(404, "Group not found")
    changed, metadata = _group_payload_attributes(
        db, ctx, role, payload, is_patch=False
    )
    if changed:
        _scim_audit(db, ctx, "scim.group_updated", "role", role.id, metadata)
    db.commit()
    db.refresh(role)
    return _serialize_group(
        db, ctx["tenant"].id, role, _scim_base(request)
    )


@scim_router.patch("/Groups/{group_id}")
def patch_scim_group(
    group_id: str,
    payload: dict,
    request: Request,
    ctx=Depends(scim_auth),
    db: Session = Depends(get_db),
):
    role = _tenant_role(db, ctx["tenant"].id, group_id)
    if role is None:
        raise ScimError(404, "Group not found")
    changed, metadata = _group_payload_attributes(
        db, ctx, role, payload, is_patch=True
    )
    if changed:
        _scim_audit(db, ctx, "scim.group_updated", "role", role.id, metadata)
    db.commit()
    db.refresh(role)
    return _serialize_group(
        db, ctx["tenant"].id, role, _scim_base(request)
    )


@scim_router.delete("/Groups/{group_id}")
def delete_scim_group(
    group_id: str,
    ctx=Depends(scim_auth),
    db: Session = Depends(get_db),
):
    tenant_id = ctx["tenant"].id
    role = _tenant_role(db, tenant_id, group_id)
    if role is None:
        raise ScimError(404, "Group not found")
    if role.is_system:
        raise ScimError(403, "System roles cannot be deleted through SCIM")
    assigned = (
        db.query(UserRole)
        .filter(
            UserRole.tenant_id == tenant_id, UserRole.role_id == role.id
        )
        .count()
    )
    if assigned:
        raise ScimError(
            409, "Remove all group members before deleting this group"
        )
    db.query(RolePermission).filter_by(role_id=role.id).delete()
    db.delete(role)
    _scim_audit(
        db, ctx, "scim.group_deleted", "role", group_id, {"name": role.name}
    )
    db.commit()
    return Response(status_code=204)
