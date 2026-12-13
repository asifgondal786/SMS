import os
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

os.environ.setdefault("DATABASE_URL", "sqlite:///:memory:")

from app.core.config import settings
from app.core.security import create_access_token
from app.database import Base, get_db
from app.main import app
from app.modules.upgrade_models import (
    BillingEvent,
    BillingInvoice,
    SubscriptionPlan,
    TenantSubscription,
)

engine = create_engine(
    "sqlite:///:memory:",
    connect_args={"check_same_thread": False},
    poolclass=StaticPool,
)
TestingSession = sessionmaker(bind=engine, autoflush=False, autocommit=False)


@pytest.fixture(autouse=True)
def db():
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)
    with TestingSession() as session:
        yield session


@pytest.fixture(autouse=True)
def billing_defaults(monkeypatch):
    monkeypatch.setattr(settings, "billing_enforcement", True)
    monkeypatch.setattr(settings, "billing_provider", "disabled")
    monkeypatch.setattr(settings, "platform_admin_emails", "")


@pytest.fixture
def client(db):
    def override_db():
        yield db

    app.dependency_overrides[get_db] = override_db
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.clear()


def register(client, suffix):
    response = client.post(
        "/api/v1/auth/register",
        json={
            "email": f"billing-{suffix}@example.com",
            "password": "SecurePassword123!",
            "full_name": f"Billing Admin {suffix}",
            "school_name": f"Billing School {suffix}",
        },
    )
    assert response.status_code == 200, response.text
    return response.json()


def headers(token, tenant_id):
    return {"Authorization": f"Bearer {token}", "X-Tenant-Id": tenant_id}


def seed_school(client, suffix):
    school = register(client, suffix)
    tenant_id = school["tenant_id"]
    admin_headers = headers(school["access_token"], tenant_id)
    me = client.get("/api/v1/auth/me", headers=admin_headers).json()
    return {
        "school": school,
        "tenant_id": tenant_id,
        "admin_headers": admin_headers,
        "admin_id": me["id"],
        "admin_email": me["email"],
    }


def make_platform_admin(monkeypatch, email):
    monkeypatch.setattr(settings, "platform_admin_emails", email)


def create_plan(client, user_headers, code, **overrides):
    payload = {
        "code": code,
        "name": code.title(),
        "description": "Test plan",
        "price_cents": 1000,
        "currency": "USD",
        "interval": "month",
        "max_students": 10,
        "max_staff": 10,
        "features": [],
        "is_active": True,
        "sort_order": 9,
    }
    payload.update(overrides)
    response = client.post(
        "/api/v1/platform/plans", headers=user_headers, json=payload
    )
    assert response.status_code == 200, response.text
    return response.json()


def assign_subscription(client, user_headers, tenant_id, plan_code, **overrides):
    payload = {
        "plan_code": plan_code,
        "status": "active",
        "cancel_at_period_end": False,
    }
    payload.update(overrides)
    response = client.post(
        f"/api/v1/platform/tenants/{tenant_id}/subscription",
        headers=user_headers,
        json=payload,
    )
    assert response.status_code == 200, response.text
    return response.json()


def test_default_free_plan_and_catalogue(client, db):
    env = seed_school(client, "default")
    summary = client.get(
        "/api/v1/billing/plan", headers=env["admin_headers"]
    )
    assert summary.status_code == 200, summary.text
    body = summary.json()
    assert body["plan"]["code"] == "free"
    assert body["subscription"] is None
    assert body["enforcement"] == "enforced"
    assert body["limits"]["max_students"] == 100
    assert body["limits"]["max_staff"] == 15
    assert body["usage"]["staff"] == 1
    assert body["usage"]["students"] == 0
    assert body["provider"]["checkout_enabled"] is False

    plans = client.get(
        "/api/v1/billing/plans", headers=env["admin_headers"]
    )
    assert plans.status_code == 200
    codes = [item["code"] for item in plans.json()["items"]]
    assert codes == ["free", "starter", "growth"]


def test_billing_requires_billing_role(client):
    env = seed_school(client, "role")
    teacher = client.post(
        "/api/v1/users",
        headers=env["admin_headers"],
        json={
            "email": "billing-teacher@example.com",
            "password": "SecurePassword123!",
            "full_name": "Billing Teacher",
            "role": "teacher",
        },
    )
    assert teacher.status_code == 200, teacher.text
    teacher_headers = headers(
        create_access_token(teacher.json()["id"]), env["tenant_id"]
    )
    denied = client.get("/api/v1/billing/plan", headers=teacher_headers)
    assert denied.status_code == 403, denied.text


def test_platform_routes_require_platform_admin(client, monkeypatch):
    env = seed_school(client, "platform-denied")
    denied = client.get("/api/v1/platform/tenants", headers=env["admin_headers"])
    assert denied.status_code == 403, denied.text

    make_platform_admin(monkeypatch, env["admin_email"])
    allowed = client.get(
        "/api/v1/platform/tenants", headers=env["admin_headers"]
    )
    assert allowed.status_code == 200, allowed.text
    assert allowed.json()["total"] == 1
    item = allowed.json()["items"][0]
    assert item["id"] == env["tenant_id"]
    assert item["plan"]["code"] == "free"


def test_platform_assigns_plan_and_tenant_sees_it(client, monkeypatch, db):
    env = seed_school(client, "assign")
    make_platform_admin(monkeypatch, env["admin_email"])
    result = assign_subscription(
        client,
        env["admin_headers"],
        env["tenant_id"],
        "starter",
        current_period_end=(datetime.now(timezone.utc) + timedelta(days=30)).isoformat(),
    )
    assert result["subscription"]["plan_code"] == "starter"
    assert result["subscription"]["status"] == "active"
    assert result["summary"]["plan"]["code"] == "starter"

    tenant_view = client.get(
        "/api/v1/billing/plan", headers=env["admin_headers"]
    ).json()
    assert tenant_view["plan"]["code"] == "starter"
    assert tenant_view["subscription"]["status"] == "active"
    assert (
        db.query(TenantSubscription)
        .filter(TenantSubscription.tenant_id == env["tenant_id"])
        .count()
        == 1
    )
    assert (
        db.query(BillingEvent)
        .filter(BillingEvent.event_type == "subscription.created")
        .count()
        == 1
    )


def test_student_limit_is_enforced(client, monkeypatch):
    env = seed_school(client, "student-limit")
    make_platform_admin(monkeypatch, env["admin_email"])
    create_plan(client, env["admin_headers"], "tiny-students", max_students=1, max_staff=50)
    assign_subscription(
        client, env["admin_headers"], env["tenant_id"], "tiny-students"
    )

    first = client.post(
        "/api/v1/students",
        headers=env["admin_headers"],
        json={"admission_number": "S-1", "full_name": "First Student"},
    )
    assert first.status_code == 200, first.text
    second = client.post(
        "/api/v1/students",
        headers=env["admin_headers"],
        json={"admission_number": "S-2", "full_name": "Second Student"},
    )
    assert second.status_code == 402, second.text
    assert "limit reached" in second.json()["detail"]


def test_staff_limit_is_enforced(client, monkeypatch):
    env = seed_school(client, "staff-limit")
    make_platform_admin(monkeypatch, env["admin_email"])
    create_plan(client, env["admin_headers"], "tiny-staff", max_students=50, max_staff=1)
    assign_subscription(
        client, env["admin_headers"], env["tenant_id"], "tiny-staff"
    )
    blocked = client.post(
        "/api/v1/users",
        headers=env["admin_headers"],
        json={
            "email": "billing-extra-teacher@example.com",
            "password": "SecurePassword123!",
            "full_name": "Extra Teacher",
            "role": "teacher",
        },
    )
    assert blocked.status_code == 402, blocked.text
    assert "limit reached" in blocked.json()["detail"]


def test_enforcement_can_be_disabled(client, monkeypatch):
    env = seed_school(client, "off")
    make_platform_admin(monkeypatch, env["admin_email"])
    create_plan(client, env["admin_headers"], "tiny-off", max_students=0, max_staff=1)
    assign_subscription(
        client, env["admin_headers"], env["tenant_id"], "tiny-off"
    )
    monkeypatch.setattr(settings, "billing_enforcement", False)
    created = client.post(
        "/api/v1/students",
        headers=env["admin_headers"],
        json={"admission_number": "S-OK", "full_name": "Allowed Student"},
    )
    assert created.status_code == 200, created.text
    summary = client.get(
        "/api/v1/billing/plan", headers=env["admin_headers"]
    ).json()
    assert summary["enforcement"] == "not_enforced"


def test_manual_invoice_lifecycle_and_tenant_scope(client, monkeypatch, db):
    env = seed_school(client, "invoice")
    other = seed_school(client, "invoice-other")
    make_platform_admin(monkeypatch, env["admin_email"])
    created = client.post(
        "/api/v1/platform/invoices",
        headers=env["admin_headers"],
        json={"tenant_id": env["tenant_id"], "amount_cents": 4900, "currency": "USD"},
    )
    assert created.status_code == 200, created.text
    invoice = created.json()
    assert invoice["status"] == "open"
    assert invoice["number"].startswith("INV-")

    tenant_list = client.get(
        "/api/v1/billing/invoices", headers=env["admin_headers"]
    ).json()
    assert [row["id"] for row in tenant_list["items"]] == [invoice["id"]]
    other_list = client.get(
        "/api/v1/billing/invoices", headers=other["admin_headers"]
    ).json()
    assert other_list["items"] == []

    paid = client.post(
        f"/api/v1/platform/invoices/{invoice['id']}/mark-paid",
        headers=env["admin_headers"],
    )
    assert paid.status_code == 200, paid.text
    assert paid.json()["status"] == "paid"
    void_after_paid = client.post(
        f"/api/v1/platform/invoices/{invoice['id']}/void",
        headers=env["admin_headers"],
    )
    assert void_after_paid.status_code == 409, void_after_paid.text

    tenant_paid = client.get(
        "/api/v1/billing/invoices?status=paid", headers=env["admin_headers"]
    ).json()
    assert [row["id"] for row in tenant_paid["items"]] == [invoice["id"]]
    assert db.query(BillingInvoice).count() == 1


def test_checkout_disabled_then_mock(client, monkeypatch):
    env = seed_school(client, "checkout")
    disabled = client.post(
        "/api/v1/billing/checkout",
        headers=env["admin_headers"],
        json={"plan_code": "starter"},
    )
    assert disabled.status_code == 503, disabled.text

    monkeypatch.setattr(settings, "billing_provider", "mock")
    mock = client.post(
        "/api/v1/billing/checkout",
        headers=env["admin_headers"],
        json={"plan_code": "starter"},
    )
    assert mock.status_code == 200, mock.text
    body = mock.json()
    assert body["status"] == "mock"
    assert body["checkout_url"].startswith("https://billing.local/mock-checkout/")
    assert "not changed automatically" in body["message"]

    view = client.get("/api/v1/billing/plan", headers=env["admin_headers"]).json()
    assert view["plan"]["code"] == "free"
    assert view["subscription"] is None


def test_platform_tenant_list_reports_usage(client, monkeypatch):
    env = seed_school(client, "usage")
    make_platform_admin(monkeypatch, env["admin_email"])
    client.post(
        "/api/v1/students",
        headers=env["admin_headers"],
        json={"admission_number": "U-1", "full_name": "Usage One"},
    )
    client.post(
        "/api/v1/students",
        headers=env["admin_headers"],
        json={"admission_number": "U-2", "full_name": "Usage Two"},
    )
    listing = client.get(
        "/api/v1/platform/tenants", headers=env["admin_headers"]
    ).json()
    item = listing["items"][0]
    assert item["usage"]["students"] == 2
    assert item["usage"]["staff"] == 1
    assert item["remaining"]["students"] == 98


def test_saas_tenant_cannot_change_own_plan(client, monkeypatch):
    env = seed_school(client, "no-self-upgrade")
    denied = client.post(
        f"/api/v1/platform/tenants/{env['tenant_id']}/subscription",
        headers=env["admin_headers"],
        json={"plan_code": "starter", "status": "active"},
    )
    assert denied.status_code == 403, denied.text
    assert (
        client.get("/api/v1/billing/plan", headers=env["admin_headers"])
        .json()["plan"]["code"]
        == "free"
    )
