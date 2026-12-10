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
from app.modules.upgrade_models import FeedbackResponse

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
            "full_name": "Feedback Admin",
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
    school = register(
        client, f"feedback-{suffix}@example.com", f"Feedback School {suffix}"
    )
    return {
        "school": school,
        "admin_headers": headers(school["access_token"], school["tenant_id"]),
    }


def test_feedback_surveys_identity_anonymity_and_isolation(client, db):
    env = setup_school(client, "main")
    other = setup_school(client, "other")
    parent = create_user(
        client,
        env["admin_headers"],
        "feedback-parent@example.com",
        "parent",
        "Feedback Parent",
    )
    teacher = create_user(
        client,
        env["admin_headers"],
        "feedback-teacher@example.com",
        "teacher",
        "Feedback Teacher",
    )
    parent_headers = headers(
        create_access_token(parent["id"]), env["school"]["tenant_id"]
    )
    teacher_headers = headers(
        create_access_token(teacher["id"]), env["school"]["tenant_id"]
    )

    assert client.post(
        "/api/v1/feedback/surveys",
        headers=parent_headers,
        json={"title": "Parent attempt", "status": "open"},
    ).status_code == 403

    created = client.post(
        "/api/v1/feedback/surveys",
        headers=env["admin_headers"],
        json={
            "title": "Transport satisfaction",
            "description": "How was the new bus route?",
            "anonymous": False,
            "status": "open",
        },
    )
    assert created.status_code == 200, created.text
    survey = created.json()
    assert survey["status"] == "open"
    assert survey["anonymous"] is False
    assert survey["response_count"] == 0

    listing = client.get(
        "/api/v1/feedback/surveys", headers=parent_headers
    )
    assert listing.status_code == 200, listing.text
    body = listing.json()
    assert body["total"] == 1
    assert body["items"][0]["has_responded"] is False
    assert "response_count" not in body["items"][0]

    assert client.post(
        f"/api/v1/feedback/surveys/{survey['id']}/responses",
        headers=teacher_headers,
        json={"rating": 5, "comment": "Not a parent"},
    ).status_code == 403

    submitted = client.post(
        f"/api/v1/feedback/surveys/{survey['id']}/responses",
        headers=parent_headers,
        json={"rating": 4, "comment": "Reliable but late"},
    )
    assert submitted.status_code == 200, submitted.text
    assert submitted.json()["anonymous"] is False
    assert client.post(
        f"/api/v1/feedback/surveys/{survey['id']}/responses",
        headers=parent_headers,
        json={"rating": 5, "comment": "Duplicate"},
    ).status_code == 409

    after = client.get(
        "/api/v1/feedback/surveys", headers=parent_headers
    ).json()["items"][0]
    assert after["has_responded"] is True
    assert after["my_response"]["rating"] == 4

    assert client.get(
        f"/api/v1/feedback/surveys/{survey['id']}/results",
        headers=parent_headers,
    ).status_code == 403

    results = client.get(
        f"/api/v1/feedback/surveys/{survey['id']}/results",
        headers=env["admin_headers"],
    )
    assert results.status_code == 200, results.text
    result_body = results.json()
    assert result_body["response_count"] == 1
    assert result_body["average_rating"] == 4
    assert result_body["distribution"]["4"] == 1
    assert result_body["items"][0]["respondent"]["email"] == (
        "feedback-parent@example.com"
    )

    assert client.patch(
        f"/api/v1/feedback/surveys/{survey['id']}",
        headers=env["admin_headers"],
        json={"anonymous": True},
    ).status_code == 422
    assert client.delete(
        f"/api/v1/feedback/surveys/{survey['id']}",
        headers=env["admin_headers"],
    ).status_code == 409

    closed = client.patch(
        f"/api/v1/feedback/surveys/{survey['id']}",
        headers=env["admin_headers"],
        json={"status": "closed"},
    )
    assert closed.status_code == 200
    assert closed.json()["status"] == "closed"
    assert client.get(
        "/api/v1/feedback/surveys", headers=parent_headers
    ).json()["total"] == 0
    assert client.post(
        f"/api/v1/feedback/surveys/{survey['id']}/responses",
        headers=parent_headers,
        json={"rating": 3},
    ).status_code == 422

    assert client.get(
        f"/api/v1/feedback/surveys/{survey['id']}/results",
        headers=other["admin_headers"],
    ).status_code == 404
    assert client.get(
        "/api/v1/feedback/surveys", headers=other["admin_headers"]
    ).json()["total"] == 0

    logs = client.get(
        "/api/v1/audit-logs?action=feedback.response_submitted",
        headers=env["admin_headers"],
    )
    assert logs.status_code == 200, logs.text
    assert logs.json()["total"] == 1


def test_feedback_anonymous_survey_hides_respondent(client, db):
    env = setup_school(client, "anonymous")
    parent = create_user(
        client,
        env["admin_headers"],
        "feedback-anon-parent@example.com",
        "parent",
        "Anonymous Parent",
    )
    parent_headers = headers(
        create_access_token(parent["id"]), env["school"]["tenant_id"]
    )

    draft = client.post(
        "/api/v1/feedback/surveys",
        headers=env["admin_headers"],
        json={"title": "Draft survey"},
    ).json()
    assert draft["status"] == "draft"
    assert client.get(
        "/api/v1/feedback/surveys", headers=parent_headers
    ).json()["total"] == 0

    opened = client.patch(
        f"/api/v1/feedback/surveys/{draft['id']}",
        headers=env["admin_headers"],
        json={"status": "open"},
    )
    assert opened.status_code == 200
    assert client.get(
        "/api/v1/feedback/surveys", headers=parent_headers
    ).json()["total"] == 1

    submitted = client.post(
        f"/api/v1/feedback/surveys/{draft['id']}/responses",
        headers=parent_headers,
        json={"rating": 2, "comment": "Could be better"},
    )
    assert submitted.status_code == 200, submitted.text
    assert submitted.json()["anonymous"] is True
    row = db.query(FeedbackResponse).filter_by(
        survey_id=draft["id"]
    ).one()
    assert row.respondent_user_id is None
    assert row.respondent_key

    results = client.get(
        f"/api/v1/feedback/surveys/{draft['id']}/results",
        headers=env["admin_headers"],
    )
    assert results.status_code == 200, results.text
    body = results.json()
    assert body["items"][0]["respondent"] is None
    assert body["items"][0]["comment"] == "Could be better"

    logs = client.get(
        "/api/v1/audit-logs?action=feedback.response_submitted",
        headers=env["admin_headers"],
    )
    assert logs.status_code == 200
    assert logs.json()["total"] == 0

    spare = client.post(
        "/api/v1/feedback/surveys",
        headers=env["admin_headers"],
        json={"title": "Spare survey"},
    ).json()
    assert client.delete(
        f"/api/v1/feedback/surveys/{spare['id']}",
        headers=env["admin_headers"],
    ).status_code == 200
