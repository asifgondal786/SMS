import os
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

os.environ.setdefault("DATABASE_URL", "sqlite:///:memory:")

from app.core.config import settings
from app.database import Base, get_db
from app.main import app
from app.models.models import Conversation, Message, SchoolClass, Student
from app.modules.upgrade_models import (
    AcademicSession,
    AttendanceRecord,
    Complaint,
    Enrollment,
    Homework,
    HomeworkSubmission,
    Invoice,
    Payment,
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
def analytics_defaults(monkeypatch):
    monkeypatch.setattr(settings, "billing_enforcement", False)
    monkeypatch.setattr(settings, "platform_admin_emails", "")
    monkeypatch.setattr(settings, "jwt_secret", "analytics-test-secret-0123456789abcd")


@pytest.fixture
def client(db):
    def override_db():
        yield db

    app.dependency_overrides[get_db] = override_db
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.clear()


def headers(token, tenant_id):
    return {"Authorization": f"Bearer {token}", "X-Tenant-Id": tenant_id}


def register(client, suffix):
    response = client.post(
        "/api/v1/auth/register",
        json={
            "email": f"analytics-{suffix}@example.com",
            "password": "SecurePassword123!",
            "full_name": f"Analytics Admin {suffix}",
            "school_name": f"Analytics School {suffix}",
        },
    )
    assert response.status_code == 200, response.text
    payload = response.json()
    me = client.get(
        "/api/v1/auth/me",
        headers=headers(payload["access_token"], payload["tenant_id"]),
    )
    assert me.status_code == 200, me.text
    return {
        "tenant_id": payload["tenant_id"],
        "admin_headers": headers(payload["access_token"], payload["tenant_id"]),
        "admin_id": me.json()["id"],
    }


def add_teacher(client, school, suffix="teacher"):
    created = client.post(
        "/api/v1/users",
        headers=school["admin_headers"],
        json={
            "email": f"analytics-{suffix}@example.com",
            "password": "SecurePassword123!",
            "full_name": "Analytics Teacher",
            "role": "teacher",
        },
    )
    assert created.status_code == 200, created.text
    login = client.post(
        "/api/v1/auth/login",
        data={
            "username": f"analytics-{suffix}@example.com",
            "password": "SecurePassword123!",
        },
    )
    assert login.status_code == 200, login.text
    return headers(login.json()["access_token"], school["tenant_id"])


def seed_records(db, tenant_id, admin_id):
    today = datetime.now(timezone.utc).date()
    now = datetime.now(timezone.utc)
    code_prefix = tenant_id[:8]
    classroom = SchoolClass(tenant_id=tenant_id, name="Grade 1", section="A")
    db.add(classroom)
    db.flush()
    active_student = Student(
        tenant_id=tenant_id,
        class_id=classroom.id,
        admission_number="A-1",
        full_name="Ali",
        status="active",
    )
    archived_student = Student(
        tenant_id=tenant_id,
        admission_number="A-2",
        full_name="Sara",
        status="inactive",
    )
    db.add_all([active_student, archived_student])
    db.flush()
    db.add_all(
        [
            AttendanceRecord(
                tenant_id=tenant_id,
                student_id=active_student.id,
                class_id=classroom.id,
                attendance_date=today.isoformat(),
                status="present",
                marked_by=admin_id,
            ),
            AttendanceRecord(
                tenant_id=tenant_id,
                student_id=active_student.id,
                class_id=classroom.id,
                attendance_date=(today - timedelta(days=10)).isoformat(),
                status="absent",
                marked_by=admin_id,
            ),
        ]
    )
    pkr_invoice = Invoice(
        tenant_id=tenant_id,
        student_id=active_student.id,
        title="Tuition",
        amount=1000,
        currency="PKR",
        due_date=today.isoformat(),
        created_by=admin_id,
    )
    usd_invoice = Invoice(
        tenant_id=tenant_id,
        student_id=active_student.id,
        title="Transport",
        amount=500,
        currency="USD",
        due_date=today.isoformat(),
        created_by=admin_id,
    )
    db.add_all([pkr_invoice, usd_invoice])
    db.flush()
    db.add(
        Payment(
            tenant_id=tenant_id,
            invoice_id=pkr_invoice.id,
            student_id=active_student.id,
            amount=400,
            currency="PKR",
            receipt_number="R-1",
            received_by=admin_id,
        )
    )
    db.add_all(
        [
            Complaint(
                tenant_id=tenant_id,
                tracking_code=f"T-1-{code_prefix}",
                submitted_by=admin_id,
                category="facility",
                title="Leaking roof",
                description="Water in the corridor",
                status="submitted",
                created_at=now - timedelta(hours=72),
            ),
            Complaint(
                tenant_id=tenant_id,
                tracking_code=f"T-2-{code_prefix}",
                submitted_by=admin_id,
                category="transport",
                title="Late bus",
                description="Bus arrived late",
                status="resolved",
                created_at=now - timedelta(days=2),
                updated_at=now,
            ),
        ]
    )
    homework = Homework(
        tenant_id=tenant_id,
        class_id=classroom.id,
        title="Essay",
        due_date=today.isoformat(),
        created_by=admin_id,
        created_at=now,
    )
    db.add(homework)
    db.flush()
    db.add(
        HomeworkSubmission(
            tenant_id=tenant_id,
            homework_id=homework.id,
            student_id=active_student.id,
            submitted_at=now,
            grade="A",
            graded_at=now,
            graded_by=admin_id,
        )
    )
    conversation = Conversation(tenant_id=tenant_id, title="Staff", created_by=admin_id)
    db.add(conversation)
    db.flush()
    db.add(
        Message(
            tenant_id=tenant_id,
            conversation_id=conversation.id,
            sender_id=admin_id,
            content="Hello",
            created_at=now,
        )
    )
    session = AcademicSession(
        tenant_id=tenant_id,
        name="2026",
        start_date="2026-01-01",
        end_date="2026-12-31",
        status="active",
    )
    db.add(session)
    db.flush()
    db.add(
        Enrollment(
            tenant_id=tenant_id,
            student_id=active_student.id,
            class_id=classroom.id,
            academic_session_id=session.id,
            status="active",
        )
    )
    db.commit()
    return {
        "classroom": classroom,
        "student": active_student,
        "pkr_invoice": pkr_invoice,
        "usd_invoice": usd_invoice,
    }


def test_analytics_requires_authentication(client):
    response = client.get("/api/v1/analytics/overview")
    assert response.status_code == 401


def test_analytics_denies_teacher(client):
    school = register(client, "teacher-school")
    teacher_headers = add_teacher(client, school)
    response = client.get("/api/v1/analytics/overview", headers=teacher_headers)
    assert response.status_code == 403


def test_analytics_returns_real_aggregates(client, db):
    school = register(client, "overview")
    seed_records(db, school["tenant_id"], school["admin_id"])
    response = client.get(
        "/api/v1/analytics/overview?days=30", headers=school["admin_headers"]
    )
    assert response.status_code == 200, response.text
    payload = response.json()

    today = datetime.now(timezone.utc).date()
    assert payload["range"]["days"] == 30
    assert payload["range"]["until"] == today.isoformat()
    assert payload["range"]["since"] == (today - timedelta(days=29)).isoformat()

    assert payload["students"]["active"] == 1
    assert payload["students"]["new"] == 2
    assert payload["students"]["by_class"][0]["count"] == 1
    assert payload["students"]["by_class"][0]["class_label"] == "Grade 1 · A"

    attendance = payload["attendance"]
    assert attendance["recorded"] == 2
    assert attendance["present"] == 1
    assert attendance["absent"] == 1
    assert attendance["late"] == 0
    assert attendance["rate"] == 50.0
    assert len(attendance["series"]) == 30
    assert attendance["series"][-1]["date"] == today.isoformat()
    assert attendance["series"][-1]["recorded"] == 1

    currencies = {row["currency"]: row for row in payload["fees"]["by_currency"]}
    assert currencies["PKR"]["invoiced"] == 1000
    assert currencies["PKR"]["collected"] == 400
    assert currencies["PKR"]["outstanding"] == 600
    assert currencies["USD"]["invoiced"] == 500
    assert currencies["USD"]["collected"] == 0
    assert currencies["USD"]["outstanding"] == 500

    complaints = payload["complaints"]
    assert complaints["open"] == 1
    assert complaints["overdue"] == 1
    assert complaints["created"] == 2
    assert complaints["resolved"] == 1
    assert complaints["sla_hours"] == 48

    assert payload["homework"] == {"assigned": 1, "submissions": 1, "graded": 1}
    assert payload["messages"]["count"] == 1
    assert payload["enrollments"]["active"] == 1
    assert payload["enrollments"]["by_class"][0]["class_label"] == "Grade 1 · A"


def test_analytics_range_filters_events(client, db):
    school = register(client, "range")
    seed_records(db, school["tenant_id"], school["admin_id"])
    response = client.get(
        "/api/v1/analytics/overview?days=1", headers=school["admin_headers"]
    )
    assert response.status_code == 200, response.text
    payload = response.json()
    assert payload["range"]["days"] == 1
    assert payload["attendance"]["recorded"] == 1
    assert payload["attendance"]["present"] == 1
    assert len(payload["attendance"]["series"]) == 1
    assert payload["complaints"]["created"] == 0
    assert payload["students"]["active"] == 1


def test_analytics_are_tenant_isolated(client, db):
    first = register(client, "tenant-one")
    seed_records(db, first["tenant_id"], first["admin_id"])
    second = register(client, "tenant-two")
    second_records = seed_records(db, second["tenant_id"], second["admin_id"])
    db.add(
        Complaint(
            tenant_id=second["tenant_id"],
            tracking_code="T-SECOND",
            submitted_by=second["admin_id"],
            category="other",
            title="Only for tenant two",
            description="Should not leak",
            status="submitted",
        )
    )
    db.commit()

    response = client.get(
        "/api/v1/analytics/overview?days=30", headers=first["admin_headers"]
    )
    assert response.status_code == 200, response.text
    payload = response.json()
    assert payload["students"]["active"] == 1
    assert payload["complaints"]["open"] == 1
    assert payload["complaints"]["created"] == 2
    assert payload["fees"]["by_currency"][0]["invoiced"] == 1000

    other = client.get(
        "/api/v1/analytics/overview?days=30", headers=second["admin_headers"]
    )
    assert other.status_code == 200, other.text
    assert other.json()["complaints"]["open"] == 2
    assert second_records["classroom"].tenant_id == second["tenant_id"]


def test_analytics_days_validation(client):
    school = register(client, "validation")
    for value in ("0", "366", "-5", "abc"):
        response = client.get(
            f"/api/v1/analytics/overview?days={value}",
            headers=school["admin_headers"],
        )
        assert response.status_code == 422, value
    edge = client.get(
        "/api/v1/analytics/overview?days=365", headers=school["admin_headers"]
    )
    assert edge.status_code == 200, edge.text
    assert edge.json()["range"]["days"] == 365


def test_metrics_require_authentication(client):
    assert client.get("/api/v1/system/metrics").status_code == 401


def test_metrics_deny_teacher_and_allow_school_admin(client):
    school = register(client, "metrics")
    teacher_headers = add_teacher(client, school, suffix="metrics-teacher")
    denied = client.get("/api/v1/system/metrics", headers=teacher_headers)
    assert denied.status_code == 403

    client.get("/api/v1/analytics/overview?days=30", headers=school["admin_headers"])
    response = client.get("/api/v1/system/metrics", headers=school["admin_headers"])
    assert response.status_code == 200, response.text
    payload = response.json()
    assert payload["service"] == "unified-school-api"
    assert payload["uptime_seconds"] >= 0
    assert payload["requests"]["total"] >= 1
    assert payload["requests"]["in_flight"] == 0
    assert payload["latency_ms"]["samples"] >= 1
    for key in ("p50", "p95", "p99"):
        assert isinstance(payload["latency_ms"][key], (int, float))
    labels = {row["route"] for row in payload["routes"]}
    assert "GET /api/v1/analytics/overview" in labels
    assert all("?" not in label for label in labels)
    assert "analytics-test-secret-0123456789abcd" not in response.text
    assert "Bearer" not in response.text
    assert school["tenant_id"] not in response.text


def test_metrics_use_route_templates(client):
    school = register(client, "templates")
    client.get(
        f"/api/v1/faces/{school['tenant_id']}/unknown",
        headers=school["admin_headers"],
    )
    client.get("/api/v1/not-a-real-route", headers=school["admin_headers"])
    response = client.get("/api/v1/system/metrics", headers=school["admin_headers"])
    assert response.status_code == 200, response.text
    labels = {row["route"] for row in response.json()["routes"]}
    assert "GET unmatched" in labels
    assert all(school["tenant_id"] not in label for label in labels)
