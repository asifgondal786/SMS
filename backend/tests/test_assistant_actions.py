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
    Announcement,
    AssistantActionProposal,
    AuditLog,
    Complaint,
    ComplaintHistory,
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


@pytest.fixture
def provider(monkeypatch):
    def set_provider(name):
        monkeypatch.setattr(settings, "ai_provider", name)

    monkeypatch.setattr(settings, "ai_provider", "disabled")
    return set_provider


def register(client, suffix):
    response = client.post(
        "/api/v1/auth/register",
        json={
            "email": f"assistant-{suffix}@example.com",
            "password": "SecurePassword123!",
            "full_name": f"Assistant Admin {suffix}",
            "school_name": f"Assistant School {suffix}",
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


def seed_school(client, suffix):
    school = register(client, suffix)
    tenant_id = school["tenant_id"]
    admin_headers = headers(school["access_token"], tenant_id)
    admin_id = client.get("/api/v1/auth/me", headers=admin_headers).json()["id"]
    teacher = create_user(
        client,
        admin_headers,
        f"assistant-teacher-{suffix}@example.com",
        "teacher",
        "Assistant Teacher",
    )
    teacher_headers = headers(create_access_token(teacher["id"]), tenant_id)
    return {
        "school": school,
        "tenant_id": tenant_id,
        "admin_headers": admin_headers,
        "admin_id": admin_id,
        "teacher": teacher,
        "teacher_headers": teacher_headers,
    }


def create_complaint(db, env, tracking_code="TRACK-ASSIST"):
    row = Complaint(
        tenant_id=env["tenant_id"],
        tracking_code=tracking_code,
        submitted_by=env["teacher"]["id"],
        category="academic",
        title="Assistant complaint",
        description="Please review",
        priority="normal",
        status="submitted",
        confidential=False,
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    return row


def future_slot():
    start = datetime.now(timezone.utc) + timedelta(days=2)
    return start.isoformat(), (start + timedelta(minutes=30)).isoformat()


def test_disabled_provider_returns_503_without_creating_proposal(client, db, provider):
    env = seed_school(client, "disabled")
    response = client.post(
        "/api/v1/assistant/proposals",
        headers=env["admin_headers"],
        json={"instruction": "announcement: Holiday | School closed"},
    )
    assert response.status_code == 503, response.text
    assert db.query(AssistantActionProposal).count() == 0


def test_structured_announcement_requires_approval_then_creates_draft(client, db, provider):
    env = seed_school(client, "announce")
    response = client.post(
        "/api/v1/assistant/proposals",
        headers=env["admin_headers"],
        json={
            "action_type": "announcement_draft",
            "parameters": {
                "title": "Parent meeting",
                "body": "The parent meeting is on Friday at 10am.",
                "priority": "normal",
            },
        },
    )
    assert response.status_code == 200, response.text
    proposal = response.json()
    assert proposal["status"] == "pending_approval"
    assert proposal["provider"] == "structured"
    assert db.query(Announcement).count() == 0

    approved = client.post(
        f"/api/v1/assistant/proposals/{proposal['id']}/approve",
        headers=env["admin_headers"],
        json={"note": "Reviewed"},
    )
    assert approved.status_code == 200, approved.text
    body = approved.json()
    assert body["status"] == "executed"
    assert body["result"]["status"] == "draft"

    announcement = db.query(Announcement).filter(
        Announcement.tenant_id == env["tenant_id"]
    ).first()
    assert announcement is not None
    assert announcement.status == "draft"
    assert announcement.title == "Parent meeting"
    assert db.query(Notification).count() == 0
    assert (
        db.query(AuditLog)
        .filter(AuditLog.action == "assistant.proposal_approved")
        .count()
        == 1
    )


def test_teacher_cannot_request_announcement_but_can_request_meeting(client, db, provider):
    env = seed_school(client, "teacher")
    denied = client.post(
        "/api/v1/assistant/proposals",
        headers=env["teacher_headers"],
        json={
            "action_type": "announcement_draft",
            "parameters": {"title": "Nope", "body": "Not allowed"},
        },
    )
    assert denied.status_code == 403, denied.text

    starts_at, ends_at = future_slot()
    created = client.post(
        "/api/v1/assistant/proposals",
        headers=env["teacher_headers"],
        json={
            "action_type": "meeting_slot",
            "parameters": {"starts_at": starts_at, "ends_at": ends_at},
        },
    )
    assert created.status_code == 200, created.text
    proposal = created.json()
    assert proposal["status"] == "pending_approval"

    approved = client.post(
        f"/api/v1/assistant/proposals/{proposal['id']}/approve",
        headers=env["teacher_headers"],
        json={},
    )
    assert approved.status_code == 200, approved.text
    slot_id = approved.json()["result"]["slot_id"]
    slot = db.query(MeetingSlot).filter(MeetingSlot.id == slot_id).first()
    assert slot is not None
    assert slot.teacher_id == env["teacher"]["id"]
    assert slot.status == "available"

    listed = client.get(
        "/api/v1/assistant/proposals", headers=env["teacher_headers"]
    ).json()
    assert [item["id"] for item in listed["items"]] == [proposal["id"]]


def test_complaint_assignment_executes_with_history_and_notification(client, db, provider):
    env = seed_school(client, "complaint")
    complaint = create_complaint(db, env)
    response = client.post(
        "/api/v1/assistant/proposals",
        headers=env["admin_headers"],
        json={
            "action_type": "complaint_assignment",
            "parameters": {
                "tracking_code": complaint.tracking_code,
                "assignee_email": env["teacher"]["email"],
                "note": "Please handle this week",
            },
        },
    )
    assert response.status_code == 200, response.text
    proposal = response.json()
    assert db.query(ComplaintHistory).count() == 0

    approved = client.post(
        f"/api/v1/assistant/proposals/{proposal['id']}/approve",
        headers=env["admin_headers"],
        json={},
    )
    assert approved.status_code == 200, approved.text
    result = approved.json()["result"]
    assert result["assigned_to"] == env["teacher"]["id"]

    db.refresh(complaint)
    assert complaint.status == "assigned"
    assert complaint.assigned_to == env["teacher"]["id"]
    history = db.query(ComplaintHistory).one()
    assert history.action == "assigned"
    assert history.note == "Please handle this week"
    note = db.query(Notification).filter(
        Notification.user_id == env["teacher"]["id"]
    ).one()
    assert "Complaint assigned" in note.title


def test_reject_requires_reason_and_blocks_approval(client, db, provider):
    env = seed_school(client, "reject")
    created = client.post(
        "/api/v1/assistant/proposals",
        headers=env["admin_headers"],
        json={
            "action_type": "announcement_draft",
            "parameters": {"title": "Draft", "body": "Body text"},
        },
    ).json()
    empty = client.post(
        f"/api/v1/assistant/proposals/{created['id']}/reject",
        headers=env["admin_headers"],
        json={},
    )
    assert empty.status_code == 422, empty.text
    rejected = client.post(
        f"/api/v1/assistant/proposals/{created['id']}/reject",
        headers=env["admin_headers"],
        json={"note": "Tone is wrong"},
    )
    assert rejected.status_code == 200, rejected.text
    assert rejected.json()["status"] == "rejected"
    cannot = client.post(
        f"/api/v1/assistant/proposals/{created['id']}/approve",
        headers=env["admin_headers"],
        json={},
    )
    assert cannot.status_code == 409, cannot.text


def test_mock_provider_parses_natural_language_announcement(client, db, provider):
    provider("mock")
    env = seed_school(client, "mock")
    response = client.post(
        "/api/v1/assistant/proposals",
        headers=env["admin_headers"],
        json={
            "instruction": "announcement: Sports day | Sports day starts at 9am | urgent"
        },
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["provider"] == "mock"
    assert body["action_type"] == "announcement_draft"
    assert body["parameters"]["title"] == "Sports day"
    assert body["parameters"]["priority"] == "urgent"
    assert body["summary"]


def test_proposals_are_tenant_scoped(client, db, provider):
    env = seed_school(client, "scope-a")
    other = seed_school(client, "scope-b")
    created = client.post(
        "/api/v1/assistant/proposals",
        headers=env["admin_headers"],
        json={
            "action_type": "announcement_draft",
            "parameters": {"title": "Internal", "body": "Tenant only"},
        },
    ).json()
    other_list = client.get(
        "/api/v1/assistant/proposals", headers=other["admin_headers"]
    )
    assert other_list.status_code == 200
    assert other_list.json()["items"] == []
    denied = client.post(
        f"/api/v1/assistant/proposals/{created['id']}/approve",
        headers=other["admin_headers"],
        json={},
    )
    assert denied.status_code == 404, denied.text
