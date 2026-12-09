import os
from datetime import date, datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

os.environ.setdefault("DATABASE_URL", "sqlite:///:memory:")

from app.core.security import create_access_token
from app.database import Base, get_db
from app.main import app
from app.modules.upgrade_models import AuditLog, Complaint
from app.models.models import TenantSettings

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
    response = client.post(
        "/api/v1/auth/register",
        json={
            "email": email,
            "password": "SecurePassword123!",
            "full_name": "Settings Admin",
            "school_name": school,
        },
    )
    assert response.status_code == 200, response.text
    return response.json()


def headers(token, tenant_id=None):
    data = {"Authorization": f"Bearer {token}"}
    if tenant_id:
        data["X-Tenant-Id"] = tenant_id
    return data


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


def setup_school(client, suffix):
    school = register(client, f"settings-{suffix}@example.com", f"Settings School {suffix}")
    return {
        "school": school,
        "admin_headers": headers(school["access_token"], school["tenant_id"]),
    }


def test_settings_defaults_permissions_and_audit(client, db):
    env = setup_school(client, "main")
    other = setup_school(client, "other")
    teacher = create_user(
        client, env["admin_headers"], "settings-teacher@example.com",
        "teacher", "Settings Teacher",
    )
    teacher_headers = headers(
        create_access_token(teacher["id"]), env["school"]["tenant_id"]
    )

    defaults = client.get("/api/v1/settings", headers=env["admin_headers"])
    assert defaults.status_code == 200, defaults.text
    assert defaults.json() == {
        "timezone": "UTC",
        "default_language": "en",
        "attendance_allow_future": False,
        "complaint_sla_hours": 48,
        "complaint_rejection_enabled": True,
        "updated_by": None,
        "updated_at": None,
    }
    assert client.get("/api/v1/settings", headers=teacher_headers).status_code == 200
    assert client.patch(
        "/api/v1/settings", headers=teacher_headers, json={"default_language": "ur"}
    ).status_code == 403
    assert client.patch(
        "/api/v1/settings",
        headers=env["admin_headers"],
        json={"timezone": "Not/AZone"},
    ).status_code == 422
    assert client.patch(
        "/api/v1/settings",
        headers=env["admin_headers"],
        json={"complaint_sla_hours": 0},
    ).status_code == 422

    updated = client.patch(
        "/api/v1/settings",
        headers=env["admin_headers"],
        json={
            "timezone": "Asia/Karachi",
            "default_language": "ur",
            "attendance_allow_future": True,
            "complaint_sla_hours": 72,
            "complaint_rejection_enabled": False,
        },
    )
    assert updated.status_code == 200, updated.text
    body = updated.json()
    assert body["timezone"] == "Asia/Karachi"
    assert body["default_language"] == "ur"
    assert body["attendance_allow_future"] is True
    assert body["complaint_sla_hours"] == 72
    assert body["complaint_rejection_enabled"] is False
    admin_id = client.get(
        "/api/v1/auth/me", headers=env["admin_headers"]
    ).json()["id"]
    assert body["updated_by"] == admin_id
    assert body["updated_at"] is not None
    assert db.query(AuditLog).filter(
        AuditLog.action == "settings.updated"
    ).count() == 1

    other_settings = client.get(
        "/api/v1/settings", headers=other["admin_headers"]
    ).json()
    assert other_settings["timezone"] == "UTC"
    assert other_settings["complaint_sla_hours"] == 48

    receptionist = create_user(
        client, env["admin_headers"], "settings-desk@example.com",
        "receptionist", "Settings Desk",
    )
    desk_headers = headers(
        create_access_token(receptionist["id"]), env["school"]["tenant_id"]
    )
    assert client.patch(
        "/api/v1/settings",
        headers=desk_headers,
        json={"default_language": "en"},
    ).status_code == 403
    granted = client.post(
        "/api/v1/delegations",
        headers=env["admin_headers"],
        json={
            "grantee_id": receptionist["id"],
            "permission_code": "school.settings.update",
            "reason": "Cover settings updates",
        },
    )
    assert granted.status_code == 200, granted.text
    delegated_update = client.patch(
        "/api/v1/settings",
        headers=desk_headers,
        json={"default_language": "en"},
    )
    assert delegated_update.status_code == 200, delegated_update.text
    assert delegated_update.json()["default_language"] == "en"


def test_future_attendance_and_complaint_rejection_settings(client, db):
    env = setup_school(client, "rules")
    student = client.post(
        "/api/v1/students",
        headers=env["admin_headers"],
        json={
            "admission_number": "S-100",
            "full_name": "Settings Student",
            "class_name": "Grade 6",
        },
    )
    assert student.status_code == 200, student.text
    future = (date.today() + timedelta(days=2)).isoformat()
    attendance = {
        "student_id": student.json()["id"],
        "status": "present",
        "attendance_date": future,
        "note": "",
    }
    assert client.post(
        "/api/v1/attendance", headers=env["admin_headers"], json=attendance
    ).status_code == 422
    assert client.patch(
        "/api/v1/settings",
        headers=env["admin_headers"],
        json={"attendance_allow_future": True},
    ).status_code == 200
    assert client.post(
        "/api/v1/attendance", headers=env["admin_headers"], json=attendance
    ).status_code == 200

    complaint = client.post(
        "/api/v1/complaints",
        headers=env["admin_headers"],
        json={
            "category": "facilities",
            "title": "Settings complaint",
            "description": "Testing the rejection policy.",
            "priority": "normal",
            "confidential": True,
        },
    )
    assert complaint.status_code == 200, complaint.text
    complaint_id = complaint.json()["id"]
    db.query(Complaint).filter(Complaint.id == complaint_id).update(
        {"created_at": datetime.now(timezone.utc) - timedelta(hours=72)}
    )
    db.commit()
    detail = client.get(
        f"/api/v1/complaints/{complaint_id}", headers=env["admin_headers"]
    )
    assert detail.status_code == 200
    assert detail.json()["sla_hours"] == 48
    assert detail.json()["overdue"] is True

    assert client.patch(
        "/api/v1/settings",
        headers=env["admin_headers"],
        json={"complaint_sla_hours": 100, "complaint_rejection_enabled": False},
    ).status_code == 200
    detail = client.get(
        f"/api/v1/complaints/{complaint_id}", headers=env["admin_headers"]
    ).json()
    assert detail["sla_hours"] == 100
    assert detail["overdue"] is False
    rejected = client.post(
        f"/api/v1/complaints/{complaint_id}/status",
        headers=env["admin_headers"],
        json={"status": "rejected", "note": "Policy disabled"},
    )
    assert rejected.status_code == 422

    assert client.patch(
        "/api/v1/settings",
        headers=env["admin_headers"],
        json={"complaint_rejection_enabled": True},
    ).status_code == 200
    rejected = client.post(
        f"/api/v1/complaints/{complaint_id}/status",
        headers=env["admin_headers"],
        json={"status": "rejected", "note": "Policy enabled"},
    )
    assert rejected.status_code == 200, rejected.text
    assert rejected.json()["status"] == "rejected"
    assert rejected.json()["overdue"] is False
    settings_row = db.query(TenantSettings).filter_by(
        tenant_id=env["school"]["tenant_id"]
    ).one()
    assert settings_row.complaint_sla_hours == 100
