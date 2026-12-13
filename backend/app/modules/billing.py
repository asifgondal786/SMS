"""SaaS plans, entitlement limits and provider-independent billing helpers.

Plans are global; a tenant has at most one current subscription row and every
change is appended to ``billing_events``. With no payment provider configured
(``BILLING_PROVIDER=disabled``) checkout reports unavailable instead of faking a
payment; ``mock`` is deterministic for tests and local QA only.

Plan limits are enforced only when ``BILLING_ENFORCEMENT`` is enabled. A tenant
without a subscription falls back to the seeded free plan, so behaviour stays
predictable for existing installations.
"""

import secrets
from datetime import datetime, timezone

from fastapi import HTTPException
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.core.config import settings
from app.models.models import Membership, Student, Tenant
from app.modules.upgrade_models import (
    BillingEvent,
    SubscriptionPlan,
    TenantSubscription,
)

STAFF_ROLES = (
    "school_admin",
    "principal",
    "teacher",
    "accountant",
    "receptionist",
)
SUBSCRIPTION_STATUSES = ("trial", "active", "past_due", "cancelled")
PLAN_INTERVALS = ("month", "year", "none")

DEFAULT_PLANS = (
    {
        "code": "free",
        "name": "Free",
        "description": "Starter limits for small schools.",
        "price_cents": 0,
        "currency": "USD",
        "interval": "none",
        "max_students": 100,
        "max_staff": 15,
        "features": ["dashboard", "attendance", "announcements"],
        "sort_order": 0,
    },
    {
        "code": "starter",
        "name": "Starter",
        "description": "Growing schools with finance and assistant access.",
        "price_cents": 4900,
        "currency": "USD",
        "interval": "month",
        "max_students": 500,
        "max_staff": 60,
        "features": [
            "dashboard",
            "attendance",
            "announcements",
            "finance",
            "assistant",
        ],
        "sort_order": 1,
    },
    {
        "code": "growth",
        "name": "Growth",
        "description": "Large schools that need higher limits.",
        "price_cents": 9900,
        "currency": "USD",
        "interval": "month",
        "max_students": 2000,
        "max_staff": 250,
        "features": [
            "dashboard",
            "attendance",
            "announcements",
            "finance",
            "assistant",
            "analytics",
        ],
        "sort_order": 2,
    },
)


def provider_status() -> dict:
    name = (settings.billing_provider or "disabled").strip().lower()
    supported = name in ("disabled", "none", "off", "mock")
    configured = name == "mock"
    return {
        "provider": "mock" if configured else "disabled",
        "configured": configured,
        "checkout_enabled": configured,
        "renewals_automated": False,
        "adapter_supported": supported,
    }


def ensure_default_plans(db: Session) -> None:
    existing = {
        row.code
        for row in db.query(SubscriptionPlan.code).all()
    }
    created = False
    for item in DEFAULT_PLANS:
        if item["code"] in existing:
            continue
        db.add(SubscriptionPlan(**item))
        created = True
    if created:
        db.commit()


def plan_data(plan: SubscriptionPlan) -> dict:
    return {
        "id": plan.id,
        "code": plan.code,
        "name": plan.name,
        "description": plan.description,
        "price_cents": plan.price_cents,
        "currency": plan.currency,
        "interval": plan.interval,
        "max_students": plan.max_students,
        "max_staff": plan.max_staff,
        "features": plan.features or [],
        "is_active": plan.is_active,
        "sort_order": plan.sort_order,
    }


def subscription_data(
    subscription: TenantSubscription | None, plan: SubscriptionPlan | None
) -> dict | None:
    if not subscription:
        return None
    return {
        "id": subscription.id,
        "plan_id": subscription.plan_id,
        "plan_code": plan.code if plan else "",
        "status": subscription.status,
        "provider": subscription.provider,
        "external_ref": subscription.external_ref,
        "current_period_start": (
            subscription.current_period_start.isoformat()
            if subscription.current_period_start
            else None
        ),
        "current_period_end": (
            subscription.current_period_end.isoformat()
            if subscription.current_period_end
            else None
        ),
        "trial_ends_at": (
            subscription.trial_ends_at.isoformat()
            if subscription.trial_ends_at
            else None
        ),
        "cancel_at_period_end": bool(subscription.cancel_at_period_end),
        "updated_at": (
            subscription.updated_at.isoformat()
            if subscription.updated_at
            else None
        ),
    }


def current_plan(
    db: Session, tenant_id: str
) -> tuple[TenantSubscription | None, SubscriptionPlan | None]:
    """Resolve the effective plan for a tenant.

    Trial/active/past-due subscriptions keep their plan; cancelled
    subscriptions fall back to the free plan, as does a tenant without any
    subscription row.
    """

    ensure_default_plans(db)
    subscription = (
        db.query(TenantSubscription)
        .filter(TenantSubscription.tenant_id == tenant_id)
        .first()
    )
    plan = None
    if subscription and subscription.status in ("trial", "active", "past_due"):
        plan = (
            db.query(SubscriptionPlan)
            .filter(SubscriptionPlan.id == subscription.plan_id)
            .first()
        )
    if plan is None:
        plan = (
            db.query(SubscriptionPlan)
            .filter(SubscriptionPlan.code == "free")
            .first()
        )
    return subscription, plan


def tenant_usage(db: Session, tenant_id: str) -> dict:
    students = (
        db.query(func.count(Student.id))
        .filter(Student.tenant_id == tenant_id, Student.status == "active")
        .scalar()
        or 0
    )
    staff = (
        db.query(func.count(Membership.id))
        .filter(
            Membership.tenant_id == tenant_id,
            Membership.status == "active",
            Membership.role.in_(STAFF_ROLES),
        )
        .scalar()
        or 0
    )
    return {"students": int(students), "staff": int(staff)}


def _remaining(limit: int | None, used: int) -> int | None:
    if limit is None:
        return None
    return max(limit - used, 0)


def billing_summary(db: Session, tenant_id: str) -> dict:
    subscription, plan = current_plan(db, tenant_id)
    usage = tenant_usage(db, tenant_id)
    return {
        "plan": plan_data(plan) if plan else None,
        "subscription": subscription_data(subscription, plan),
        "usage": usage,
        "limits": {
            "max_students": plan.max_students if plan else None,
            "max_staff": plan.max_staff if plan else None,
        },
        "remaining": {
            "students": _remaining(plan.max_students if plan else None, usage["students"]),
            "staff": _remaining(plan.max_staff if plan else None, usage["staff"]),
        },
        "enforcement": (
            "enforced" if settings.billing_enforcement else "not_enforced"
        ),
        "provider": provider_status(),
    }


def plan_limit_error(db: Session, tenant_id: str, kind: str) -> str | None:
    """Return a user-facing limit error, or ``None`` when the action is allowed."""

    if not settings.billing_enforcement:
        return None
    subscription, plan = current_plan(db, tenant_id)
    if not plan:
        return None
    limit = plan.max_students if kind == "students" else plan.max_staff
    if limit is None:
        return None
    usage = tenant_usage(db, tenant_id)
    used = usage["students"] if kind == "students" else usage["staff"]
    if used < limit:
        return None
    label = "student" if kind == "students" else "staff"
    return (
        f"{label.capitalize()} limit reached for the {plan.name} plan "
        f"({used}/{limit}). Upgrade the plan to add more {label} records."
    )


def enforce_plan_limit(db: Session, tenant_id: str, kind: str) -> None:
    message = plan_limit_error(db, tenant_id, kind)
    if message:
        raise HTTPException(402, message)


def plan_by_code(db: Session, code: str) -> SubscriptionPlan | None:
    return db.query(SubscriptionPlan).filter(SubscriptionPlan.code == code).first()


def record_event(
    db: Session,
    tenant_id: str,
    event_type: str,
    *,
    subscription_id: str | None = None,
    provider: str = "",
    payload: dict | None = None,
) -> BillingEvent:
    row = BillingEvent(
        tenant_id=tenant_id,
        subscription_id=subscription_id,
        event_type=event_type,
        provider=provider,
        payload=payload or {},
    )
    db.add(row)
    return row


def next_invoice_number() -> str:
    stamp = datetime.now(timezone.utc).strftime("%Y%m")
    return f"INV-{stamp}-{secrets.token_hex(3).upper()}"


def invoice_data(row) -> dict:
    return {
        "id": row.id,
        "tenant_id": row.tenant_id,
        "subscription_id": row.subscription_id,
        "number": row.number,
        "amount_cents": row.amount_cents,
        "currency": row.currency,
        "status": row.status,
        "period_start": row.period_start.isoformat() if row.period_start else None,
        "period_end": row.period_end.isoformat() if row.period_end else None,
        "due_date": row.due_date.isoformat() if row.due_date else None,
        "paid_at": row.paid_at.isoformat() if row.paid_at else None,
        "created_at": row.created_at.isoformat() if row.created_at else None,
        "updated_at": row.updated_at.isoformat() if row.updated_at else None,
    }


def tenant_or_404(db: Session, tenant_id: str) -> Tenant:
    row = db.query(Tenant).filter(Tenant.id == tenant_id).first()
    if not row:
        raise HTTPException(404, "Tenant not found")
    return row
