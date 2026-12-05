import os
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.pool import StaticPool
from sqlalchemy.orm import sessionmaker

TEST_DB = Path(__file__).with_name("test_stage_f.db")
TEST_DB.unlink(missing_ok=True)
os.environ.setdefault("DATABASE_URL", "sqlite:///:memory:")

from app.api.routes import _create_notification
from app.core.security import create_access_token
from app.database import Base, get_db
from app.main import app
from app.modules.upgrade_models import (
    AttendanceCorrection,
    MeetingBooking,
    MeetingSlot,
    Notification,
    StudentTimelineEvent,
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


def register(client, email, school):
    response = client.post("/api/v1/auth/register", json={
        "email": email,
        "password": "SecurePassword123!",
        "full_name": "Stage F Admin",
        "school_name": school,
    })
    assert response.status_code == 200, response.text
    return response.json()


def headers(token, tenant_id):
    return {"Authorization": f"Bearer {token}", "X-Tenant-Id": tenant_id}


def create_user(client, admin_headers, email, role, full_name=None):
    response = client.post("/api/v1/users", headers=admin_headers, json={
        "email": email,
        "password": "SecurePassword123!",
        "full_name": full_name or f"Stage F {role.title()}",
        "role": role,
    })
    assert response.status_code == 200, response.text
    return response.json()


def create_class(client, admin_headers, name="Stage F Class"):
    response = client.post("/api/v1/classes", headers=admin_headers, json={
        "name": name,
        "section": "A",
    })
    assert response.status_code == 200, response.text
    return response.json()


def create_student(client, admin_headers, admission_number, full_name, class_id, user_id=None):
    response = client.post("/api/v1/students", headers=admin_headers, json={
        "admission_number": admission_number,
        "full_name": full_name,
        "class_id": class_id,
        "user_id": user_id,
    })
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


def mark_attendance(client, admin_headers, class_id, student_id, date_value, status):
    response = client.post(f"/api/v1/attendance/classes/{class_id}", headers=admin_headers, json={
        "attendance_date": date_value,
        "records": [{"student_id": student_id, "status": status}],
    })
    assert response.status_code == 200, response.text
    return response.json()["records"][0]


def attendance_record_id(client, admin_headers, class_id, date_value, student_id):
    response = client.get(
        f"/api/v1/attendance/classes/{class_id}",
        headers=admin_headers,
        params={"attendance_date": date_value},
    )
    assert response.status_code == 200, response.text
    row = next(item for item in response.json()["students"] if item["student_id"] == student_id)
    return row["record_id"]


def future_iso(minutes=60):
    return (datetime.now(timezone.utc) + timedelta(minutes=minutes)).isoformat()


def test_attendance_correction_workflow_notifications_and_timeline(client, db):
    school = register(client, "stagef-admin@example.com", "Stage F School")
    admin_headers = headers(school["access_token"], school["tenant_id"])
    school_class = create_class(client, admin_headers)
    teacher = create_user(client, admin_headers, "stagef-teacher@example.com", "teacher")
    parent = create_user(client, admin_headers, "stagef-parent@example.com", "parent")
    student = create_student(
        client, admin_headers, "SF-001", "Stage F Student", school_class["id"]
    )
    link_parent(client, admin_headers, parent["id"], student["id"])
    parent_headers = headers(create_access_token(parent["id"]), school["tenant_id"])
    teacher_headers = headers(create_access_token(teacher["id"]), school["tenant_id"])

    mark_attendance(
        client, admin_headers, school_class["id"], student["id"], "2026-12-01", "absent"
    )
    record_id = attendance_record_id(
        client, admin_headers, school_class["id"], "2026-12-01", student["id"]
    )

    created = client.post("/api/v1/attendance/corrections", headers=parent_headers, json={
        "attendance_record_id": record_id,
        "requested_status": "present",
        "reason": "Student was present but marked absent by mistake.",
    })
    assert created.status_code == 200, created.text
    correction_id = created.json()["id"]

    duplicate = client.post("/api/v1/attendance/corrections", headers=parent_headers, json={
        "attendance_record_id": record_id,
        "requested_status": "present",
        "reason": "Duplicate request",
    })
    assert duplicate.status_code == 409

    parent_list = client.get("/api/v1/attendance/corrections", headers=parent_headers)
    assert parent_list.status_code == 200
    assert [row["id"] for row in parent_list.json()] == [correction_id]
    assert parent_list.json()[0]["current_status"] == "absent"
    assert parent_list.json()[0]["original_status"] == "absent"

    assert client.post(
        f"/api/v1/attendance/corrections/{correction_id}/review",
        headers=teacher_headers,
        json={"decision": "approved"},
    ).status_code == 403
    assert client.post(
        f"/api/v1/attendance/corrections/{correction_id}/review",
        headers=parent_headers,
        json={"decision": "approved"},
    ).status_code == 403

    admin_list = client.get("/api/v1/attendance/corrections", headers=admin_headers)
    assert admin_list.status_code == 200
    assert len(admin_list.json()) == 1
    assert admin_list.json()[0]["student_name"] == "Stage F Student"

    approved = client.post(
        f"/api/v1/attendance/corrections/{correction_id}/review",
        headers=admin_headers,
        json={"decision": "approved", "review_note": "Verified with class teacher."},
    )
    assert approved.status_code == 200, approved.text
    assert approved.json()["status"] == "approved"
    approved_rows = client.get(
        "/api/v1/attendance/corrections", headers=admin_headers
    ).json()
    assert approved_rows[0]["original_status"] == "absent"
    assert approved_rows[0]["current_status"] == "present"

    history = client.get(
        f"/api/v1/attendance/students/{student['id']}", headers=admin_headers
    )
    assert history.status_code == 200
    assert history.json()[0]["status"] == "present"

    assert client.post(
        f"/api/v1/attendance/corrections/{correction_id}/review",
        headers=admin_headers,
        json={"decision": "rejected"},
    ).status_code == 409

    notifications = client.get("/api/v1/notifications", headers=parent_headers)
    assert notifications.status_code == 200
    assert notifications.json()["unread"] >= 1
    correction_notice = next(
        row for row in notifications.json()["notifications"]
        if row["category"] == "attendance_correction"
    )
    assert "approved" in correction_notice["title"].lower()
    read = client.post(
        f"/api/v1/notifications/{correction_notice['id']}/read",
        headers=parent_headers,
    )
    assert read.status_code == 200
    assert read.json()["read"] is True
    assert client.post(
        "/api/v1/notifications/read-all", headers=parent_headers
    ).status_code == 200

    parent_timeline = client.get(
        f"/api/v1/students/{student['id']}/timeline", headers=parent_headers
    )
    assert parent_timeline.status_code == 200
    assert any(
        row["title"] == "Attendance corrected" for row in parent_timeline.json()
    )

    assert client.post(
        f"/api/v1/students/{student['id']}/timeline",
        headers=parent_headers,
        json={"title": "Parent note"},
    ).status_code == 403
    staff_event = client.post(
        f"/api/v1/students/{student['id']}/timeline",
        headers=admin_headers,
        json={
            "event_type": "note",
            "title": "Parent meeting scheduled",
            "description": "Discussed progress.",
            "visibility": "parent_visible",
        },
    )
    assert staff_event.status_code == 200, staff_event.text
    hidden_event = client.post(
        f"/api/v1/students/{student['id']}/timeline",
        headers=admin_headers,
        json={
            "event_type": "note",
            "title": "Internal staff note",
            "visibility": "staff_only",
        },
    )
    assert hidden_event.status_code == 200
    visible_titles = {
        row["title"]
        for row in client.get(
            f"/api/v1/students/{student['id']}/timeline", headers=parent_headers
        ).json()
    }
    assert "Parent meeting scheduled" in visible_titles
    assert "Internal staff note" not in visible_titles

    parent_links = client.get("/api/v1/parent-links", headers=parent_headers)
    assert parent_links.status_code == 200
    assert [row["student_id"] for row in parent_links.json()] == [student["id"]]
    all_links = client.get("/api/v1/parent-links", headers=admin_headers)
    assert all_links.status_code == 200
    assert [row["student_id"] for row in all_links.json()] == [student["id"]]


def test_corrections_are_tenant_scoped(client, db):
    school_a = register(client, "stagef-tenant-a@example.com", "Stage F Tenant A")
    school_b = register(client, "stagef-tenant-b@example.com", "Stage F Tenant B")
    headers_a = headers(school_a["access_token"], school_a["tenant_id"])
    headers_b = headers(school_b["access_token"], school_b["tenant_id"])

    class_a = create_class(client, headers_a, "Tenant A Class")
    class_b = create_class(client, headers_b, "Tenant B Class")
    student_a = create_student(client, headers_a, "TA-001", "Tenant A Student", class_a["id"])
    student_b = create_student(client, headers_b, "TB-001", "Tenant B Student", class_b["id"])
    mark_attendance(client, headers_a, class_a["id"], student_a["id"], "2026-12-01", "absent")
    mark_attendance(client, headers_b, class_b["id"], student_b["id"], "2026-12-01", "absent")
    record_a = attendance_record_id(
        client, headers_a, class_a["id"], "2026-12-01", student_a["id"]
    )
    record_b = attendance_record_id(
        client, headers_b, class_b["id"], "2026-12-01", student_b["id"]
    )

    assert client.post("/api/v1/attendance/corrections", headers=headers_a, json={
        "attendance_record_id": record_b,
        "requested_status": "present",
        "reason": "Cross tenant attempt",
    }).status_code == 404

    correction = client.post("/api/v1/attendance/corrections", headers=headers_a, json={
        "attendance_record_id": record_a,
        "requested_status": "present",
        "reason": "Legitimate correction",
    })
    assert correction.status_code == 200
    correction_id = correction.json()["id"]

    assert client.post(
        f"/api/v1/attendance/corrections/{correction_id}/review",
        headers=headers_b,
        json={"decision": "approved"},
    ).status_code == 404
    assert client.get("/api/v1/attendance/corrections", headers=headers_b).json() == []
    assert client.get("/api/v1/parent-links", headers=headers_b).json() == []


def test_meeting_lifecycle_timeline_upsert_and_notification_idempotency(client, db):
    school = register(client, "stagef-meeting-admin@example.com", "Stage F Meetings")
    admin_headers = headers(school["access_token"], school["tenant_id"])
    school_class = create_class(client, admin_headers)
    teacher = create_user(client, admin_headers, "stagef-meeting-teacher@example.com", "teacher")
    parent = create_user(client, admin_headers, "stagef-meeting-parent@example.com", "parent")
    student = create_student(
        client, admin_headers, "SF-MEET-1", "Meeting Student", school_class["id"]
    )
    link_parent(client, admin_headers, parent["id"], student["id"])
    parent_headers = headers(create_access_token(parent["id"]), school["tenant_id"])
    teacher_headers = headers(create_access_token(teacher["id"]), school["tenant_id"])

    slot = client.post("/api/v1/meeting-slots", headers=teacher_headers, json={
        "starts_at": future_iso(60),
        "ends_at": future_iso(90),
    })
    assert slot.status_code == 200, slot.text
    slot_id = slot.json()["id"]

    available = client.get("/api/v1/meeting-slots", headers=parent_headers)
    assert available.status_code == 200
    assert [row["id"] for row in available.json()] == [slot_id]
    assert available.json()[0]["teacher_name"] == "Stage F Teacher"

    booking = client.post("/api/v1/meeting-bookings", headers=parent_headers, json={
        "slot_id": slot_id,
        "student_id": student["id"],
        "parent_note": "Please discuss progress.",
    })
    assert booking.status_code == 200, booking.text
    booking_id = booking.json()["id"]
    assert client.post("/api/v1/meeting-bookings", headers=parent_headers, json={
        "slot_id": slot_id,
        "student_id": student["id"],
    }).status_code == 409
    assert client.post("/api/v1/meeting-bookings", headers=teacher_headers, json={
        "slot_id": slot_id,
        "student_id": student["id"],
    }).status_code == 403

    teacher_bookings = client.get("/api/v1/meeting-bookings", headers=teacher_headers)
    assert teacher_bookings.status_code == 200
    assert [row["id"] for row in teacher_bookings.json()] == [booking_id]

    assert client.post(
        f"/api/v1/meeting-bookings/{booking_id}/status",
        headers=parent_headers,
        json={"status": "confirmed"},
    ).status_code == 403
    confirmed = client.post(
        f"/api/v1/meeting-bookings/{booking_id}/status",
        headers=teacher_headers,
        json={"status": "confirmed", "teacher_note": "See you then."},
    )
    assert confirmed.status_code == 200, confirmed.text
    assert confirmed.json()["status"] == "confirmed"
    assert db.query(MeetingSlot).filter_by(id=slot_id).one().status == "booked"

    assert client.post(
        f"/api/v1/meeting-bookings/{booking_id}/status",
        headers=teacher_headers,
        json={"status": "confirmed"},
    ).status_code == 409
    completed = client.post(
        f"/api/v1/meeting-bookings/{booking_id}/status",
        headers=teacher_headers,
        json={"status": "completed"},
    )
    assert completed.status_code == 200
    assert completed.json()["status"] == "completed"
    assert db.query(MeetingSlot).filter_by(id=slot_id).one().status == "completed"

    events = db.query(StudentTimelineEvent).filter_by(
        tenant_id=school["tenant_id"],
        student_id=student["id"],
        source_type="meeting_booking",
        source_id=booking_id,
    ).all()
    assert len(events) == 1
    assert events[0].title == "Parent-teacher meeting completed"

    parent_notifications = client.get("/api/v1/notifications", headers=parent_headers)
    assert parent_notifications.status_code == 200
    assert any(
        row["resource_id"] == booking_id
        for row in parent_notifications.json()["notifications"]
    )

    second_slot = client.post("/api/v1/meeting-slots", headers=teacher_headers, json={
        "starts_at": future_iso(120),
        "ends_at": future_iso(150),
    }).json()
    second_booking = client.post("/api/v1/meeting-bookings", headers=parent_headers, json={
        "slot_id": second_slot["id"],
        "student_id": student["id"],
    }).json()
    cancelled = client.post(
        f"/api/v1/meeting-bookings/{second_booking['id']}/status",
        headers=parent_headers,
        json={"status": "cancelled"},
    )
    assert cancelled.status_code == 200
    assert cancelled.json()["status"] == "cancelled"
    assert db.query(MeetingSlot).filter_by(id=second_slot["id"]).one().status == "available"

    third_slot = client.post("/api/v1/meeting-slots", headers=teacher_headers, json={
        "starts_at": future_iso(180),
        "ends_at": future_iso(210),
    }).json()
    third_booking = client.post("/api/v1/meeting-bookings", headers=parent_headers, json={
        "slot_id": third_slot["id"],
        "student_id": student["id"],
    }).json()
    assert client.post(
        f"/api/v1/meeting-bookings/{third_booking['id']}/status",
        headers=teacher_headers,
        json={"status": "confirmed"},
    ).status_code == 200
    no_show = client.post(
        f"/api/v1/meeting-bookings/{third_booking['id']}/status",
        headers=teacher_headers,
        json={"status": "no_show"},
    )
    assert no_show.status_code == 200
    assert no_show.json()["status"] == "no_show"
    assert db.query(MeetingSlot).filter_by(id=third_slot["id"]).one().status == "completed"

    fourth_slot = client.post("/api/v1/meeting-slots", headers=teacher_headers, json={
        "starts_at": future_iso(240),
        "ends_at": future_iso(270),
    }).json()
    fourth_booking = client.post("/api/v1/meeting-bookings", headers=parent_headers, json={
        "slot_id": fourth_slot["id"],
        "student_id": student["id"],
    }).json()
    assert client.post(
        f"/api/v1/meeting-bookings/{fourth_booking['id']}/status",
        headers=teacher_headers,
        json={"status": "confirmed"},
    ).status_code == 200
    rescheduled = client.post(
        f"/api/v1/meeting-bookings/{fourth_booking['id']}/status",
        headers=teacher_headers,
        json={"status": "rescheduled"},
    )
    assert rescheduled.status_code == 200
    assert rescheduled.json()["status"] == "rescheduled"
    assert db.query(MeetingSlot).filter_by(id=fourth_slot["id"]).one().status == "available"

    _create_notification(
        db, school["tenant_id"], parent["id"], "test", "Duplicate", dedupe_key="stagef-dup"
    )
    _create_notification(
        db, school["tenant_id"], parent["id"], "test", "Duplicate", dedupe_key="stagef-dup"
    )
    db.commit()
    assert db.query(Notification).filter_by(dedupe_key="stagef-dup").count() == 1


def test_correction_validation_and_teacher_scope(client, db):
    school = register(client, "stagef-validation@example.com", "Stage F Validation")
    admin_headers = headers(school["access_token"], school["tenant_id"])
    school_class = create_class(client, admin_headers)
    parent = create_user(client, admin_headers, "stagef-unlinked-parent@example.com", "parent")
    student = create_student(
        client, admin_headers, "SF-VAL-1", "Validation Student", school_class["id"]
    )
    mark_attendance(
        client, admin_headers, school_class["id"], student["id"], "2026-12-02", "present"
    )
    record_id = attendance_record_id(
        client, admin_headers, school_class["id"], "2026-12-02", student["id"]
    )
    parent_headers = headers(create_access_token(parent["id"]), school["tenant_id"])

    assert client.post("/api/v1/attendance/corrections", headers=parent_headers, json={
        "attendance_record_id": record_id,
        "requested_status": "present",
        "reason": "Unlinked parent attempt",
    }).status_code == 403
    assert client.post("/api/v1/attendance/corrections", headers=admin_headers, json={
        "attendance_record_id": record_id,
        "requested_status": "present",
        "reason": "Already present",
    }).status_code == 400
    assert client.post("/api/v1/attendance/corrections", headers=admin_headers, json={
        "attendance_record_id": record_id,
        "requested_status": "holiday",
        "reason": "Invalid status",
    }).status_code == 422
    assert client.post("/api/v1/attendance/corrections", headers=admin_headers, json={
        "attendance_record_id": record_id,
        "requested_status": "absent",
        "reason": "   ",
    }).status_code == 422

    created = client.post("/api/v1/attendance/corrections", headers=admin_headers, json={
        "attendance_record_id": record_id,
        "requested_status": "absent",
        "reason": "Correction needed",
    })
    assert created.status_code == 200
    rejected = client.post(
        f"/api/v1/attendance/corrections/{created.json()['id']}/review",
        headers=admin_headers,
        json={"decision": "rejected", "review_note": "No change needed."},
    )
    assert rejected.status_code == 200
    assert rejected.json()["status"] == "rejected"
    assert db.query(AttendanceCorrection).filter_by(
        id=created.json()["id"]
    ).one().status == "rejected"
    assert db.query(MeetingBooking).count() == 0
