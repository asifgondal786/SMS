from datetime import datetime, timezone

from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.modules.upgrade_models import (
    DelegatedPermission,
    Permission,
    Role,
    RolePermission,
    UserRole,
)


PERMISSIONS = (
    "students.read",
    "students.create",
    "parents.create",
    "parents.deactivate",
    "groups.create",
    "groups.manage_members",
    "complaints.read_assigned",
    "complaints.assign",
    "complaints.resolve",
    "attendance.mark",
    "meetings.manage_slots",
    "school.settings.update",
)


def ensure_system_permissions(db: Session) -> None:
    existing = {
        row.code
        for row in db.query(Permission).filter(Permission.code.in_(PERMISSIONS)).all()
    }
    db.add_all(
        Permission(code=code, description=f"Unified School permission: {code}")
        for code in PERMISSIONS
        if code not in existing
    )
    db.flush()


def ensure_role(
    db: Session,
    tenant_id: str,
    name: str,
    permission_codes: tuple[str, ...],
) -> Role:
    role = db.query(Role).filter_by(tenant_id=tenant_id, name=name).first()
    if not role:
        role = Role(tenant_id=tenant_id, name=name, is_system=True)
        db.add(role)
        db.flush()
    for code in permission_codes:
        permission = db.query(Permission).filter_by(code=code).first()
        if permission and not db.query(RolePermission).filter_by(
            role_id=role.id, permission_id=permission.id
        ).first():
            db.add(RolePermission(role_id=role.id, permission_id=permission.id))
    db.flush()
    return role


def seed_school_roles(db: Session, tenant_id: str) -> None:
    ensure_system_permissions(db)
    admin = ensure_role(db, tenant_id, "school_admin", PERMISSIONS)
    ensure_role(
        db,
        tenant_id,
        "teacher",
        ("students.read", "groups.manage_members", "complaints.read_assigned",
         "attendance.mark", "meetings.manage_slots"),
    )
    ensure_role(db, tenant_id, "parent", ())
    ensure_role(db, tenant_id, "student", ())
    ensure_role(db, tenant_id, "accountant", ())
    ensure_role(db, tenant_id, "receptionist", ())
    return admin


def effective_permissions(db: Session, ctx: dict) -> set[str]:
    tenant_id = ctx["tenant_id"]
    user_id = ctx["user"].id
    role_ids = [
        row.role_id
        for row in db.query(UserRole).filter_by(
            tenant_id=tenant_id, user_id=user_id
        ).all()
    ]
    legacy_role = ctx["membership"].role
    if legacy_role:
        role = db.query(Role).filter_by(
            tenant_id=tenant_id, name=legacy_role
        ).first()
        if role:
            role_ids.append(role.id)
    role_ids = list(dict.fromkeys(role_ids))

    permissions: set[str] = set()
    if role_ids:
        permission_ids = [
            row.permission_id
            for row in db.query(RolePermission).filter(
                RolePermission.role_id.in_(role_ids)
            ).all()
        ]
        if permission_ids:
            permissions.update(
                row.code
                for row in db.query(Permission).filter(
                    Permission.id.in_(permission_ids)
                ).all()
            )

    now = datetime.now(timezone.utc)
    for delegation in db.query(DelegatedPermission).filter(
        DelegatedPermission.tenant_id == tenant_id,
        DelegatedPermission.grantee_id == user_id,
        DelegatedPermission.revoked_at.is_(None),
    ).all():
        expires_at = delegation.expires_at
        if expires_at is not None:
            if expires_at.tzinfo is None:
                expires_at = expires_at.replace(tzinfo=timezone.utc)
            active = expires_at > now
        else:
            active = True
        if active:
            permissions.add(delegation.permission_code)
    return permissions


def require_permission(db: Session, ctx: dict, permission: str) -> None:
    if ctx["membership"].status != "active" or not ctx["user"].is_active:
        raise HTTPException(status_code=403, detail="Inactive user or membership")
    if permission not in effective_permissions(db, ctx):
        raise HTTPException(status_code=403, detail="Insufficient permissions")
