import os
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

os.environ.setdefault("DATABASE_URL", "sqlite:///:memory:")

from app.core.security import create_access_token
from app.database import Base, get_db
from app.main import app
from app.models.models import SchoolClass, Student
from app.modules.upgrade_models import (
    Announcement,
    AttendanceRecord,
    Complaint,
    Exam,
    Homework,
    Invoice,
    MeetingBooking,
    MeetingSlot,
    Notification,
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
            "email": f"dash-{suffix}@example.com",
            "password": "SecurePassword123!",
            "full_name": f"Dashboard Admin {suffix}",
            "school_name": f"Dashboard School {suffix}",
        },
    )
    assert response.status_code == 200, response.text
    return response.json()


def headers(token, tenant_id):
    return {"Authorization": f"Bearer {token}", "X-Tenant-Id": tenant_id}


def create_user(client, admin_headers, email, role, full_name):
    response = client.post(
        "/api/v1/users",
        headers=admin_headers,
        json={
            "email": email,
            "password": "SecurePassword123!",
            "full_name": full_name,
            "role": role,
        },
    )
    assert response.status_code == 200, response.text
    return response.json()


def create_class(client, admin_headers, name, section="A"):
    response = client.post(
        "/api/v1/classes",
        headers=admin_headers,
        json={"name": name, "section": section},
    )
    assert response.status_code == 200, response.text
    return response.json()


def create_student(
    client, admin_headers, admission_number, full_name, class_id=None, user_id=None
):
    payload = {"admission_number": admission_number, "full_name": full_name}
    if class_id:
        payload["class_id"] = class_id
    if user_id:
        payload["user_id"] = user_id
    response = client.post("/api/v1/students", headers=admin_headers, json=payload)
    assert response.status_code == 200, response.text
    return response.json()


def link_parent(client, admin_headers, parent_id, student_id):
    response = client.post(
        "/api/v1/parent-links",
        headers=admin_headers,
        json={
            "parent_user_id": parent_id,
            "student_id": student_id,
            "relationship_label": "guardian",
        },
    )
    assert response.status_code == 200, response.text
    approved = client.post(
        f"/api/v1/parent-links/{response.json()['id']}/approve",
        headers=admin_headers,
    )
    assert approved.status_code == 200, approved.text


def assign_teacher(client, admin_headers, teacher_id, class_id):
    response = client.post(
        "/api/v1/teacher-assignments",
        headers=admin_headers,
        json={"teacher_user_id": teacher_id, "class_id": class_id},
    )
    assert response.status_code == 200, response.text
    return response.json()


def card_map(payload):
    return {card["key"]: card for card in payload["cards"]}


def panel_map(payload):
    return {panel["key"]: panel for panel in payload["panels"]}


def seed_school(client, db, suffix):
    school = register(client, suffix)
    tenant_id = school["tenant_id"]
    admin_headers = headers(school["access_token"], tenant_id)
    admin_id = client.get("/api/v1/auth/me", headers=admin_headers).json()["id"]
    class_a = create_class(client, admin_headers, f"Class A {suffix}")
    class_b = create_class(client, admin_headers, f"Class B {suffix}")
    teacher = create_user(
        client,
        admin_headers,
        f"dash-teacher-{suffix}@example.com",
        "teacher",
        "Dashboard Teacher",
    )
    assign_teacher(client, admin_headers, teacher["id"], class_a["id"])
    parent = create_user(
        client,
        admin_headers,
        f"dash-parent-{suffix}@example.com",
        "parent",
        "Dashboard Parent",
    )
    student_user = create_user(
        client,
        admin_headers,
        f"dash-student-{suffix}@example.com",
        "student",
        "Dashboard Student",
    )
    first = create_student(
        client, admin_headers, f"DA-{suffix}-1", "First Child", class_a["id"]
    )
    second = create_student(
        client, admin_headers, f"DA-{suffix}-2", "Second Child", class_b["id"]
    )
    own = create_student(
        client,
        admin_headers,
        f"DA-{suffix}-3",
        "Own Student",
        class_b["id"],
        user_id=student_user["id"],
    )
    link_parent(client, admin_headers, parent["id"], first["id"])

    today = datetime.now(timezone.utc).date().isoformat()
    yesterday = (datetime.now(timezone.utc).date() - timedelta(days=1)).isoformat()
    for student, status in ((first, "present"), (second, "late"), (own, "absent")):
        db.add(
            AttendanceRecord(
                tenant_id=tenant_id,
                student_id=student["id"],
                class_id=student["class_id"],
                attendance_date=today,
                status=status,
                marked_by=admin_id,
            )
        )
    db.add(
        Invoice(
            tenant_id=tenant_id,
            student_id=first["id"],
            title="Tuition",
            amount=1000,
            currency="PKR",
            due_date=yesterday,
            status="unpaid",
            created_by=admin_id,
        )
    )
    db.add(
        Invoice(
            tenant_id=tenant_id,
            student_id=second["id"],
            title="Tuition",
            amount=500,
            currency="PKR",
            due_date=yesterday,
            status="unpaid",
            created_by=admin_id,
        )
    )
    db.add(
        Complaint(
            tenant_id=tenant_id,
            tracking_code=f"TRACK-{suffix}",
            submitted_by=parent["id"],
            category="academic",
            title="Open complaint",
            description="Needs attention",
            priority="high",
            status="assigned",
            confidential=True,
            assigned_to=teacher["id"],
        )
    )
    db.add(
        Notification(
            tenant_id=tenant_id,
            user_id=parent["id"],
            category="general",
            title="Unread notice",
            dedupe_key=f"dash-{suffix}-notice",
        )
    )
    db.add(
        Announcement(
            tenant_id=tenant_id,
            class_id=None,
            title="School announcement",
            body="Published update",
            audience="school",
            priority="normal",
            status="published",
            created_by=admin_id,
            published_at=datetime.now(timezone.utc),
        )
    )
    tomorrow = datetime.now(timezone.utc) + timedelta(days=1)
    slot = MeetingSlot(
        tenant_id=tenant_id,
        teacher_id=teacher["id"],
        starts_at=tomorrow,
        ends_at=tomorrow + timedelta(minutes=30),
        status="available",
    )
    db.add(slot)
    db.flush()
    db.add(
        MeetingBooking(
            tenant_id=tenant_id,
            slot_id=slot.id,
            parent_id=parent["id"],
            student_id=first["id"],
            status="requested",
        )
    )
    db.add(
        Homework(
            tenant_id=tenant_id,
            class_id=class_b["id"],
            title="Reading task",
            description="Read chapter 1",
            due_date=(datetime.now(timezone.utc).date() + timedelta(days=2)).isoformat(),
            status="assigned",
            created_by=admin_id,
        )
    )
    db.add(
        Exam(
            tenant_id=tenant_id,
            class_id=class_b["id"],
            title="Science test",
            exam_date=(datetime.now(timezone.utc).date() + timedelta(days=3)).isoformat(),
            total_marks=50,
            status="scheduled",
            created_by=admin_id,
        )
    )
    db.commit()
    return {
        "school": school,
        "tenant_id": tenant_id,
        "admin_headers": admin_headers,
        "class_a": class_a,
        "class_b": class_b,
        "teacher": teacher,
        "teacher_headers": headers(create_access_token(teacher["id"]), tenant_id),
        "parent": parent,
        "parent_headers": headers(create_access_token(parent["id"]), tenant_id),
        "student_headers": headers(create_access_token(student_user["id"]), tenant_id),
        "first": first,
        "second": second,
        "own": own,
    }


def test_admin_dashboard_reports_real_school_metrics(client, db):
    env = seed_school(client, db, "admin")
    response = client.get("/api/v1/dashboard", headers=env["admin_headers"])
    assert response.status_code == 200, response.text
    payload = response.json()
    assert payload["role"] == "school_admin"
    cards = card_map(payload)
    assert cards["students_total"]["value"] == 3
    assert cards["teachers_total"]["value"] == 1
    assert cards["attendance_rate"]["value"] == 66.7
    assert cards["attendance_rate"]["marked"] == 3
    assert cards["attendance_rate"]["expected"] == 3
    assert cards["fees_collected"]["value"] == 0
    assert cards["fees_collected"]["invoiced"] == 1500
    assert cards["fees_collected"]["outstanding"] == 1500
    assert cards["open_complaints"]["value"] == 1
    panels = panel_map(payload)
    assert panels["students"]["link"] == "Students"
    assert len(panels["students"]["items"]) == 3
    assert panels["complaints"]["items"][0]["primary"] == "Open complaint"
    assert panels["meetings"]["items"][0]["primary"] == "First Child"
    assert panels["announcements"]["items"][0]["primary"] == "School announcement"


def test_teacher_dashboard_is_scoped_to_assigned_classes(client, db):
    env = seed_school(client, db, "teacher")
    response = client.get("/api/v1/dashboard", headers=env["teacher_headers"])
    assert response.status_code == 200, response.text
    payload = response.json()
    cards = card_map(payload)
    assert cards["assigned_classes"]["value"] == 1
    assert cards["students_total"]["value"] == 1
    assert cards["attendance_rate"]["value"] == 100.0
    assert cards["attendance_rate"]["marked"] == 1
    assert cards["open_complaints"]["value"] == 1
    panels = panel_map(payload)
    assert [item["primary"] for item in panels["classes"]["items"]] == [
        f"{env['class_a']['name']} · {env['class_a']['section']}"
    ]


def test_parent_dashboard_shows_only_linked_children(client, db):
    env = seed_school(client, db, "parent")
    response = client.get("/api/v1/dashboard", headers=env["parent_headers"])
    assert response.status_code == 200, response.text
    payload = response.json()
    cards = card_map(payload)
    assert cards["children_total"]["value"] == 1
    assert cards["fees_outstanding"]["value"] == 1000
    assert cards["unread_notifications"]["value"] == 1
    panels = panel_map(payload)
    assert [item["primary"] for item in panels["children"]["items"]] == ["First Child"]
    assert len(panels["meetings"]["items"]) == 1


def test_student_dashboard_uses_own_records(client, db):
    env = seed_school(client, db, "student")
    response = client.get("/api/v1/dashboard", headers=env["student_headers"])
    assert response.status_code == 200, response.text
    payload = response.json()
    cards = card_map(payload)
    assert cards["attendance_rate"]["value"] == 0.0
    assert cards["attendance_rate"]["marked"] == 1
    assert cards["homework_due"]["value"] == 1
    assert cards["upcoming_exams"]["value"] == 1
    panels = panel_map(payload)
    assert [item["primary"] for item in panels["homework"]["items"]] == ["Reading task"]
    assert [item["primary"] for item in panels["exams"]["items"]] == ["Science test"]


def test_accountant_dashboard_is_finance_focused(client, db):
    env = seed_school(client, db, "accountant")
    accountant = create_user(
        client,
        env["admin_headers"],
        "dash-finance-accountant@example.com",
        "accountant",
        "Dashboard Accountant",
    )
    accountant_headers = headers(
        create_access_token(accountant["id"]), env["tenant_id"]
    )
    response = client.get("/api/v1/dashboard", headers=accountant_headers)
    assert response.status_code == 200, response.text
    payload = response.json()
    cards = card_map(payload)
    assert cards["invoices_total"]["value"] == 2
    assert cards["overdue_invoices"]["value"] == 2
    assert cards["fees_outstanding"]["value"] == 1500
    assert "open_complaints" not in cards
    panels = panel_map(payload)
    assert "invoices" in panels
    assert "complaints" not in panels


def test_dashboard_requires_auth_and_tenant_scope(client, db):
    env = seed_school(client, db, "scope")
    other = register(client, "other")
    other_headers = headers(other["access_token"], other["tenant_id"])

    assert client.get("/api/v1/dashboard").status_code == 401
    other_payload = client.get(
        "/api/v1/dashboard", headers=other_headers
    ).json()
    assert card_map(other_payload)["students_total"]["value"] == 0
    denied = client.get(
        "/api/v1/dashboard",
        headers={
            "Authorization": env["admin_headers"]["Authorization"],
            "X-Tenant-Id": other["tenant_id"],
        },
    )
    assert denied.status_code == 403
