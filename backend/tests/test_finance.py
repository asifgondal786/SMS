import os
from datetime import date, timedelta
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.pool import StaticPool
from sqlalchemy.orm import sessionmaker

TEST_DB = Path(__file__).with_name("test_finance.db")
TEST_DB.unlink(missing_ok=True)
os.environ.setdefault("DATABASE_URL", "sqlite:///:memory:")

from app.core.security import create_access_token
from app.database import Base, get_db
from app.main import app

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


@pytest.fixture
def client(db):
    def override_db():
        yield db

    app.dependency_overrides[get_db] = override_db
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.clear()


def register(client, email, school):
    response = client.post("/api/v1/auth/register", json={
        "email": email,
        "password": "SecurePassword123!",
        "full_name": "Finance Admin",
        "school_name": school,
    })
    assert response.status_code == 200, response.text
    return response.json()


def headers(token, tenant_id=None):
    data = {"Authorization": f"Bearer {token}"}
    if tenant_id:
        data["X-Tenant-Id"] = tenant_id
    return data


def create_user(client, admin_headers, email, role, full_name=None):
    response = client.post("/api/v1/users", headers=admin_headers, json={
        "email": email,
        "password": "SecurePassword123!",
        "full_name": full_name or f"Finance {role.title()}",
        "role": role,
    })
    assert response.status_code == 200, response.text
    return response.json()


def create_class(client, admin_headers, name="Finance Class", section="A"):
    response = client.post("/api/v1/classes", headers=admin_headers, json={
        "name": name,
        "section": section,
    })
    assert response.status_code == 200, response.text
    return response.json()


def create_student(client, admin_headers, admission_number, full_name, class_id=None,
                   user_id=None):
    payload = {
        "admission_number": admission_number,
        "full_name": full_name,
    }
    if class_id:
        payload["class_id"] = class_id
    if user_id:
        payload["user_id"] = user_id
    response = client.post("/api/v1/students", headers=admin_headers, json=payload)
    assert response.status_code == 200, response.text
    return response.json()


def link_parent(client, admin_headers, parent_id, student_id):
    link = client.post("/api/v1/parent-links", headers=admin_headers, json={
        "parent_user_id": parent_id,
        "student_id": student_id,
        "relationship_label": "guardian",
    })
    assert link.status_code == 200, link.text
    approved = client.post(
        f"/api/v1/parent-links/{link.json()['id']}/approve",
        headers=admin_headers,
    )
    assert approved.status_code == 200, approved.text
    return approved.json()


def setup_school(client, suffix):
    school = register(client, f"fin-{suffix}@example.com", f"Finance School {suffix}")
    admin_headers = headers(school["access_token"], school["tenant_id"])
    school_class = create_class(client, admin_headers)
    teacher = create_user(
        client, admin_headers, f"fin-teacher-{suffix}@example.com", "teacher"
    )
    accountant = create_user(
        client, admin_headers, f"fin-accountant-{suffix}@example.com", "accountant"
    )
    parent_one = create_user(
        client, admin_headers, f"fin-parent1-{suffix}@example.com", "parent"
    )
    parent_two = create_user(
        client, admin_headers, f"fin-parent2-{suffix}@example.com", "parent"
    )
    student_user = create_user(
        client, admin_headers, f"fin-student-{suffix}@example.com", "student"
    )
    first = create_student(
        client, admin_headers, f"FIN-{suffix.upper()}-001", "Finance Student One",
        school_class["id"],
    )
    second = create_student(
        client, admin_headers, f"FIN-{suffix.upper()}-002", "Finance Student Two",
        school_class["id"], user_id=student_user["id"],
    )
    link_parent(client, admin_headers, parent_one["id"], first["id"])
    link_parent(client, admin_headers, parent_two["id"], second["id"])
    return {
        "school": school,
        "admin_headers": admin_headers,
        "teacher": teacher,
        "accountant": accountant,
        "parent_one": parent_one,
        "parent_two": parent_two,
        "student_user": student_user,
        "class": school_class,
        "first": first,
        "second": second,
        "teacher_headers": headers(create_access_token(teacher["id"]), school["tenant_id"]),
        "accountant_headers": headers(
            create_access_token(accountant["id"]), school["tenant_id"]
        ),
        "parent_one_headers": headers(
            create_access_token(parent_one["id"]), school["tenant_id"]
        ),
        "parent_two_headers": headers(
            create_access_token(parent_two["id"]), school["tenant_id"]
        ),
        "student_headers": headers(
            create_access_token(student_user["id"]), school["tenant_id"]
        ),
    }


def create_structure(client, headers_value, class_id, title="Monthly tuition",
                     amount=1000, frequency="monthly"):
    response = client.post("/api/v1/fee-structures", headers=headers_value, json={
        "title": title,
        "amount": amount,
        "class_id": class_id,
        "currency": "PKR",
        "frequency": frequency,
    })
    assert response.status_code == 200, response.text
    return response.json()


def generate(client, headers_value, structure_id, period="2026-12", due=None):
    return client.post(
        f"/api/v1/fee-structures/{structure_id}/invoices",
        headers=headers_value,
        json={
            "period_label": period,
            "due_date": due or (date.today() + timedelta(days=10)).isoformat(),
        },
    )


def test_fee_structure_roles_and_archiving(client, db):
    env = setup_school(client, "roles")
    other = setup_school(client, "roles-other")

    payload = {"title": "Admission fee", "amount": 500}
    assert client.post(
        "/api/v1/fee-structures", headers=env["parent_one_headers"], json=payload
    ).status_code == 403
    assert client.post(
        "/api/v1/fee-structures", headers=env["teacher_headers"], json=payload
    ).status_code == 403

    structure = create_structure(
        client, env["accountant_headers"], env["class"]["id"], "Admission fee", 500,
        "one_time",
    )
    assert structure["class_label"] == "Finance Class · A"
    duplicate = client.post(
        "/api/v1/fee-structures", headers=env["admin_headers"], json={
            "title": "Admission fee",
            "amount": 600,
            "class_id": env["class"]["id"],
        },
    )
    assert duplicate.status_code == 409

    cross_class = client.post(
        "/api/v1/fee-structures", headers=env["admin_headers"], json={
            "title": "Other tenant fee",
            "amount": 100,
            "class_id": other["class"]["id"],
        },
    )
    assert cross_class.status_code == 404

    archived = client.post(
        f"/api/v1/fee-structures/{structure['id']}/archive",
        headers=env["admin_headers"],
    )
    assert archived.status_code == 200, archived.text
    assert archived.json()["status"] == "archived"
    assert client.get(
        "/api/v1/fee-structures", headers=env["accountant_headers"]
    ).json() == []
    archived_rows = client.get(
        "/api/v1/fee-structures?include_archived=true",
        headers=env["accountant_headers"],
    ).json()
    assert [row["id"] for row in archived_rows] == [structure["id"]]
    assert client.get(
        "/api/v1/fee-structures", headers=other["admin_headers"]
    ).json() == []
    assert client.post(
        f"/api/v1/fee-structures/{structure['id']}/archive",
        headers=env["admin_headers"],
    ).status_code == 409


def test_bulk_invoice_generation_is_idempotent_and_scoped(client, db):
    env = setup_school(client, "bulk")
    structure = create_structure(client, env["admin_headers"], env["class"]["id"])

    first_run = generate(client, env["admin_headers"], structure["id"])
    assert first_run.status_code == 200, first_run.text
    assert first_run.json()["created"] == 2
    assert first_run.json()["skipped"] == 0
    assert all(row["status"] == "unpaid" for row in first_run.json()["invoices"])

    second_run = generate(client, env["admin_headers"], structure["id"])
    assert second_run.status_code == 200, second_run.text
    assert second_run.json()["created"] == 0
    assert second_run.json()["skipped"] == 2

    staff_rows = client.get("/api/v1/invoices", headers=env["accountant_headers"]).json()
    assert len(staff_rows) == 2
    assert {row["student_name"] for row in staff_rows} == {
        "Finance Student One", "Finance Student Two"
    }
    assert all(row["class_label"] == "Finance Class · A" for row in staff_rows)

    parent_view = client.get(
        f"/api/v1/students/{env['first']['id']}/invoices",
        headers=env["parent_one_headers"],
    )
    assert parent_view.status_code == 200, parent_view.text
    assert parent_view.json()["student"]["id"] == env["first"]["id"]
    assert len(parent_view.json()["invoices"]) == 1
    assert parent_view.json()["summary"]["outstanding"] == 1000

    assert client.get(
        f"/api/v1/students/{env['second']['id']}/invoices",
        headers=env["parent_one_headers"],
    ).status_code == 403
    assert client.get(
        f"/api/v1/students/{env['first']['id']}/invoices",
        headers=env["student_headers"],
    ).status_code == 403
    own_view = client.get(
        f"/api/v1/students/{env['second']['id']}/invoices",
        headers=env["student_headers"],
    )
    assert own_view.status_code == 200
    assert len(own_view.json()["invoices"]) == 1

    notifications = client.get(
        "/api/v1/notifications", headers=env["parent_one_headers"]
    ).json()["notifications"]
    finance_rows = [row for row in notifications if row["category"] == "finance"]
    assert len(finance_rows) == 1
    assert finance_rows[0]["resource_type"] == "invoice"

    assert client.get("/api/v1/invoices", headers=env["teacher_headers"]).status_code == 403
    assert client.get("/api/v1/invoices").status_code == 401


def test_payment_ledger_partial_full_and_void(client, db):
    env = setup_school(client, "payments")
    structure = create_structure(client, env["admin_headers"], env["class"]["id"])
    generate(client, env["admin_headers"], structure["id"])
    invoice = client.get(
        f"/api/v1/invoices?student_id={env['first']['id']}",
        headers=env["admin_headers"],
    ).json()[0]

    partial = client.post(
        f"/api/v1/invoices/{invoice['id']}/payments",
        headers=env["accountant_headers"],
        json={"amount": 400, "method": "cash", "reference": "C-1"},
    )
    assert partial.status_code == 200, partial.text
    assert partial.json()["status"] == "partial"
    assert partial.json()["amount_paid"] == 400
    assert partial.json()["balance"] == 600
    receipt = partial.json()["payment"]["receipt_number"]
    assert receipt.startswith("RCPT-")

    overpay = client.post(
        f"/api/v1/invoices/{invoice['id']}/payments",
        headers=env["admin_headers"],
        json={"amount": 601},
    )
    assert overpay.status_code == 422

    full = client.post(
        f"/api/v1/invoices/{invoice['id']}/payments",
        headers=env["admin_headers"],
        json={"amount": 600, "method": "bank", "reference": "TXN-9"},
    )
    assert full.status_code == 200, full.text
    assert full.json()["status"] == "paid"
    assert full.json()["balance"] == 0
    assert len(full.json()["payments"]) == 2

    assert client.post(
        f"/api/v1/invoices/{invoice['id']}/payments",
        headers=env["admin_headers"],
        json={"amount": 1},
    ).status_code == 409

    parent_detail = client.get(
        f"/api/v1/invoices/{invoice['id']}", headers=env["parent_one_headers"]
    )
    assert parent_detail.status_code == 200
    assert len(parent_detail.json()["payments"]) == 2

    summary = client.get(
        "/api/v1/finance/summary", headers=env["admin_headers"]
    ).json()
    assert summary["invoiced"] == 2000
    assert summary["collected"] == 1000
    assert summary["outstanding"] == 1000
    assert summary["paid_count"] == 1
    assert summary["unpaid_count"] == 1
    assert client.post(
        f"/api/v1/invoices/{invoice['id']}/void", headers=env["admin_headers"]
    ).status_code == 409

    second_invoice = client.get(
        f"/api/v1/invoices?student_id={env['second']['id']}",
        headers=env["admin_headers"],
    ).json()[0]
    voided = client.post(
        f"/api/v1/invoices/{second_invoice['id']}/void",
        headers=env["admin_headers"],
    )
    assert voided.status_code == 200, voided.text
    assert voided.json()["status"] == "void"
    assert client.get(
        f"/api/v1/students/{env['second']['id']}/invoices",
        headers=env["parent_two_headers"],
    ).json()["invoices"] == []
    summary = client.get(
        "/api/v1/finance/summary", headers=env["admin_headers"]
    ).json()
    assert summary["invoice_count"] == 1
    assert summary["void_count"] == 0


def test_finance_summary_overdue_and_tenant_isolation(client, db):
    env = setup_school(client, "summary")
    other = setup_school(client, "summary-other")
    past = (date.today() - timedelta(days=5)).isoformat()
    future = (date.today() + timedelta(days=5)).isoformat()

    overdue_invoice = client.post("/api/v1/invoices", headers=env["admin_headers"], json={
        "student_id": env["first"]["id"],
        "title": "Late transport fee",
        "amount": 500,
        "due_date": past,
    })
    assert overdue_invoice.status_code == 200, overdue_invoice.text
    future_invoice = client.post("/api/v1/invoices", headers=env["admin_headers"], json={
        "student_id": env["second"]["id"],
        "title": "Next month tuition",
        "amount": 900,
        "due_date": future,
    })
    assert future_invoice.status_code == 200, future_invoice.text

    overdue_rows = client.get(
        "/api/v1/invoices?status=overdue", headers=env["admin_headers"]
    ).json()
    assert [row["id"] for row in overdue_rows] == [overdue_invoice.json()["id"]]
    assert overdue_rows[0]["is_overdue"] is True

    summary = client.get(
        "/api/v1/finance/summary", headers=env["admin_headers"]
    ).json()
    assert summary["overdue_count"] == 1
    assert summary["overdue_amount"] == 500
    assert summary["outstanding"] == 1400

    class_summary = client.get(
        f"/api/v1/finance/summary?class_id={env['class']['id']}",
        headers=env["accountant_headers"],
    ).json()
    assert class_summary["invoice_count"] == 2
    assert client.get(
        f"/api/v1/finance/summary?class_id={other['class']['id']}",
        headers=env["admin_headers"],
    ).status_code == 404

    assert client.get(
        f"/api/v1/invoices/{overdue_invoice.json()['id']}",
        headers=other["admin_headers"],
    ).status_code == 404
    assert client.post(
        f"/api/v1/invoices/{overdue_invoice.json()['id']}/payments",
        headers=other["admin_headers"],
        json={"amount": 100},
    ).status_code == 404
    assert client.get("/api/v1/finance/summary").status_code == 401
    assert client.get("/api/v1/invoices").status_code == 401
    assert client.get("/api/v1/fee-structures").status_code == 401
