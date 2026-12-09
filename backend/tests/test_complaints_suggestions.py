import os

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

os.environ.setdefault("DATABASE_URL", "sqlite:///:memory:")

from app.core.security import create_access_token
from app.database import Base, get_db
from app.main import app
from app.models.models import Membership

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
            "full_name": "Complaint Admin",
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


def setup_school(client, db, suffix):
    school = register(client, f"complaint-{suffix}@example.com", f"Complaint School {suffix}")
    admin_headers = headers(school["access_token"], school["tenant_id"])
    teacher = create_user(
        client, admin_headers, f"complaint-teacher-{suffix}@example.com", "teacher", "Teacher One"
    )
    other_teacher = create_user(
        client,
        admin_headers,
        f"complaint-teacher2-{suffix}@example.com",
        "teacher",
        "Teacher Two",
    )
    principal = create_user(
        client, admin_headers, f"complaint-principal-{suffix}@example.com", "teacher", "Head"
    )
    membership = db.query(Membership).filter_by(
        tenant_id=school["tenant_id"], user_id=principal["id"]
    ).first()
    membership.role = "principal"
    db.commit()
    parent = create_user(
        client, admin_headers, f"complaint-parent-{suffix}@example.com", "parent", "Parent One"
    )
    other_parent = create_user(
        client,
        admin_headers,
        f"complaint-parent2-{suffix}@example.com",
        "parent",
        "Parent Two",
    )
    student_user = create_user(
        client, admin_headers, f"complaint-student-{suffix}@example.com", "student", "Student One"
    )
    return {
        "school": school,
        "admin_headers": admin_headers,
        "teacher": teacher,
        "other_teacher": other_teacher,
        "parent": parent,
        "other_parent": other_parent,
        "teacher_headers": headers(create_access_token(teacher["id"]), school["tenant_id"]),
        "other_teacher_headers": headers(
            create_access_token(other_teacher["id"]), school["tenant_id"]
        ),
        "principal_headers": headers(
            create_access_token(principal["id"]), school["tenant_id"]
        ),
        "parent_headers": headers(create_access_token(parent["id"]), school["tenant_id"]),
        "other_parent_headers": headers(
            create_access_token(other_parent["id"]), school["tenant_id"]
        ),
        "student_headers": headers(
            create_access_token(student_user["id"]), school["tenant_id"]
        ),
    }


def submit_complaint(client, user_headers, title="Bus route complaint", confidential=True):
    return client.post(
        "/api/v1/complaints",
        headers=user_headers,
        json={
            "category": "transport",
            "title": title,
            "description": "The afternoon bus is consistently late.",
            "priority": "high",
            "confidential": confidential,
        },
    )


def test_complaint_lifecycle_assignment_notes_and_reopen(client, db):
    env = setup_school(client, db, "lifecycle")
    other = setup_school(client, db, "lifecycle-other")

    created = submit_complaint(client, env["parent_headers"])
    assert created.status_code == 200, created.text
    complaint_id = created.json()["id"]
    tracking_code = created.json()["tracking_code"]
    assert tracking_code.startswith("US-")
    assert created.json()["status"] == "submitted"

    parent_list = client.get("/api/v1/complaints", headers=env["parent_headers"])
    assert parent_list.status_code == 200
    assert [row["id"] for row in parent_list.json()] == [complaint_id]
    assert client.get(
        "/api/v1/complaints", headers=env["other_parent_headers"]
    ).json() == []
    assert client.get("/api/v1/complaints", headers=env["teacher_headers"]).json() == []
    assert len(client.get("/api/v1/complaints", headers=env["admin_headers"]).json()) == 1
    assert len(
        client.get("/api/v1/complaints", headers=env["principal_headers"]).json()
    ) == 1

    assert client.get(
        f"/api/v1/complaints/{complaint_id}", headers=env["teacher_headers"]
    ).status_code == 403
    assert client.post(
        f"/api/v1/complaints/{complaint_id}/assign",
        headers=env["teacher_headers"],
        json={"assigned_to": env["teacher"]["id"]},
    ).status_code == 403
    assert client.post(
        f"/api/v1/complaints/{complaint_id}/assign",
        headers=env["admin_headers"],
        json={"assigned_to": env["parent"]["id"]},
    ).status_code == 404
    assigned = client.post(
        f"/api/v1/complaints/{complaint_id}/assign",
        headers=env["admin_headers"],
        json={"assigned_to": env["teacher"]["id"], "note": "Please review the route."},
    )
    assert assigned.status_code == 200, assigned.text
    assert assigned.json()["status"] == "assigned"
    assert assigned.json()["assigned_name"] == "Teacher One"

    teacher_list = client.get("/api/v1/complaints", headers=env["teacher_headers"])
    assert teacher_list.status_code == 200
    assert [row["id"] for row in teacher_list.json()] == [complaint_id]
    assert client.get(
        "/api/v1/complaints", headers=env["other_teacher_headers"]
    ).json() == []

    assert client.post(
        f"/api/v1/complaints/{complaint_id}/status",
        headers=env["teacher_headers"],
        json={"status": "rejected"},
    ).status_code == 409
    assert client.post(
        f"/api/v1/complaints/{complaint_id}/status",
        headers=env["teacher_headers"],
        json={"status": "submitted"},
    ).status_code == 409

    note = client.post(
        f"/api/v1/complaints/{complaint_id}/notes",
        headers=env["teacher_headers"],
        json={"note": "Driver rota checked.", "visibility": "internal"},
    )
    assert note.status_code == 200
    assert note.json()["visibility"] == "internal"
    reply = client.post(
        f"/api/v1/complaints/{complaint_id}/notes",
        headers=env["teacher_headers"],
        json={"note": "We are adjusting the afternoon departure.", "visibility": "parent"},
    )
    assert reply.status_code == 200

    parent_detail = client.get(
        f"/api/v1/complaints/{complaint_id}", headers=env["parent_headers"]
    )
    assert parent_detail.status_code == 200
    actions = [row["action"] for row in parent_detail.json()["history"]]
    assert "reply" in actions
    assert "internal_note" not in actions
    manager_detail = client.get(
        f"/api/v1/complaints/{complaint_id}", headers=env["admin_headers"]
    )
    manager_actions = [row["action"] for row in manager_detail.json()["history"]]
    assert "internal_note" in manager_actions

    action_taken = client.post(
        f"/api/v1/complaints/{complaint_id}/status",
        headers=env["teacher_headers"],
        json={"status": "action_taken", "note": "Route adjusted."},
    )
    assert action_taken.status_code == 200
    resolved = client.post(
        f"/api/v1/complaints/{complaint_id}/status",
        headers=env["teacher_headers"],
        json={"status": "resolved"},
    )
    assert resolved.status_code == 200

    assert client.post(
        f"/api/v1/complaints/{complaint_id}/reopen",
        headers=env["teacher_headers"],
        json={"reason": "Not the submitter"},
    ).status_code == 403
    assert client.post(
        f"/api/v1/complaints/{complaint_id}/reopen",
        headers=env["parent_headers"],
        json={"reason": ""},
    ).status_code == 422
    reopened = client.post(
        f"/api/v1/complaints/{complaint_id}/reopen",
        headers=env["parent_headers"],
        json={"reason": "The bus is still late on Fridays."},
    )
    assert reopened.status_code == 200, reopened.text
    assert reopened.json()["status"] == "reopened"
    assert client.post(
        f"/api/v1/complaints/{complaint_id}/reopen",
        headers=env["parent_headers"],
        json={"reason": "Still late"},
    ).status_code == 409

    rejected = submit_complaint(client, env["parent_headers"], title="Second complaint")
    reject_id = rejected.json()["id"]
    assert client.post(
        f"/api/v1/complaints/{reject_id}/status",
        headers=env["principal_headers"],
        json={"status": "rejected", "note": "Duplicate"},
    ).status_code == 200
    assert client.post(
        f"/api/v1/complaints/{reject_id}/status",
        headers=env["admin_headers"],
        json={"status": "under_review"},
    ).status_code == 409
    assert client.post(
        f"/api/v1/complaints/{reject_id}/reopen",
        headers=env["parent_headers"],
        json={"reason": "Please reconsider"},
    ).json()["status"] == "reopened"

    assert client.get(
        f"/api/v1/complaints/{complaint_id}", headers=other["admin_headers"]
    ).status_code == 404
    assert client.get(
        "/api/v1/complaints", headers=other["admin_headers"]
    ).json() == []


def test_complaint_staff_visibility_and_filters(client, db):
    env = setup_school(client, db, "visibility")
    confidential = submit_complaint(client, env["parent_headers"], "Confidential case")
    open_case = submit_complaint(
        client, env["parent_headers"], "Open case", confidential=False
    )

    staff_rows = client.get("/api/v1/complaints", headers=env["teacher_headers"])
    assert staff_rows.status_code == 200
    assert staff_rows.json() == []
    assert client.get(
        f"/api/v1/complaints/{open_case.json()['id']}", headers=env["teacher_headers"]
    ).status_code == 200

    client.post(
        f"/api/v1/complaints/{confidential.json()['id']}/assign",
        headers=env["admin_headers"],
        json={"assigned_to": env["teacher"]["id"]},
    )
    filtered = client.get(
        "/api/v1/complaints?status=assigned&category=transport",
        headers=env["admin_headers"],
    )
    assert filtered.status_code == 200
    assert {row["id"] for row in filtered.json()} == {confidential.json()["id"]}
    assert client.get(
        f"/api/v1/complaints?assigned_to={env['teacher']['id']}",
        headers=env["teacher_headers"],
    ).status_code == 403

    student_created = submit_complaint(client, env["student_headers"], "Student case")
    student_list = client.get("/api/v1/complaints", headers=env["student_headers"])
    assert [row["id"] for row in student_list.json()] == [student_created.json()["id"]]


def test_suggestion_moderation_voting_and_anonymity(client, db):
    env = setup_school(client, db, "suggestions")
    other = setup_school(client, db, "suggestions-other")

    created = client.post(
        "/api/v1/suggestions",
        headers=env["parent_headers"],
        json={
            "category": "facilities",
            "title": "More water coolers",
            "description": "Add water coolers near the sports field.",
            "anonymous": False,
        },
    )
    assert created.status_code == 200, created.text
    suggestion_id = created.json()["id"]
    assert created.json()["published"] is False

    assert client.get("/api/v1/suggestions", headers=env["parent_headers"]).json() == []
    admin_rows = client.get(
        "/api/v1/suggestions?include_unpublished=true", headers=env["admin_headers"]
    )
    assert [row["id"] for row in admin_rows.json()] == [suggestion_id]
    assert client.get(
        "/api/v1/suggestions?include_unpublished=true", headers=env["parent_headers"]
    ).json() == []

    assert client.post(
        f"/api/v1/suggestions/{suggestion_id}/moderate",
        headers=env["parent_headers"],
        json={"published": True},
    ).status_code == 403
    assert client.post(
        f"/api/v1/suggestions/{suggestion_id}/moderate",
        headers=env["admin_headers"],
        json={"status": "unknown"},
    ).status_code == 422
    moderated = client.post(
        f"/api/v1/suggestions/{suggestion_id}/moderate",
        headers=env["admin_headers"],
        json={"published": True, "status": "planned", "response": "Planned for next term."},
    )
    assert moderated.status_code == 200, moderated.text
    assert moderated.json()["published"] is True

    published = client.get("/api/v1/suggestions", headers=env["parent_headers"])
    assert published.status_code == 200
    row = published.json()[0]
    assert row["status"] == "planned"
    assert row["response"] == "Planned for next term."
    assert row["author_name"] == "Parent One"
    assert row["vote_count"] == 0 and row["has_voted"] is False

    assert client.post(
        f"/api/v1/suggestions/{suggestion_id}/vote", headers=env["parent_headers"]
    ).status_code == 200
    assert client.post(
        f"/api/v1/suggestions/{suggestion_id}/vote", headers=env["parent_headers"]
    ).status_code == 409
    assert client.post(
        f"/api/v1/suggestions/{suggestion_id}/vote",
        headers=env["other_parent_headers"],
    ).status_code == 200
    voted = client.get("/api/v1/suggestions", headers=env["parent_headers"]).json()[0]
    assert voted["vote_count"] == 2 and voted["has_voted"] is True

    anonymous = client.post(
        "/api/v1/suggestions",
        headers=env["student_headers"],
        json={
            "category": "safety",
            "title": "Brighter hallway lights",
            "description": "The east hallway is dark after sunset.",
            "anonymous": True,
        },
    )
    anonymous_id = anonymous.json()["id"]
    client.post(
        f"/api/v1/suggestions/{anonymous_id}/moderate",
        headers=env["admin_headers"],
        json={"published": True, "status": "under_review"},
    )
    rows = client.get("/api/v1/suggestions", headers=env["teacher_headers"]).json()
    anonymous_row = next(row for row in rows if row["id"] == anonymous_id)
    assert anonymous_row["anonymous"] is True
    assert anonymous_row["author_name"] is None

    assert client.get(
        "/api/v1/suggestions", headers=other["admin_headers"]
    ).json() == []
    assert client.post(
        f"/api/v1/suggestions/{suggestion_id}/vote", headers=other["parent_headers"]
    ).status_code == 404
