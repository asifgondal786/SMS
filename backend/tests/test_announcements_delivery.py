import os
from datetime import date, timedelta
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.pool import StaticPool
from sqlalchemy.orm import sessionmaker

TEST_DB = Path(__file__).with_name("test_announcements_delivery.db")
TEST_DB.unlink(missing_ok=True)
os.environ.setdefault("DATABASE_URL", "sqlite:///:memory:")

from app.core.config import settings
from app.core.security import create_access_token
from app.database import Base, get_db
from app.main import app
from app.modules.notification_delivery import MockDeliveryProvider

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
        "full_name": "Announcement Admin",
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
        "full_name": full_name or f"Announcement {role.title()}",
        "role": role,
    })
    assert response.status_code == 200, response.text
    return response.json()


def create_class(client, admin_headers, name="Announcement Class", section="A"):
    response = client.post("/api/v1/classes", headers=admin_headers, json={
        "name": name,
        "section": section,
    })
    assert response.status_code == 200, response.text
    return response.json()


def create_student(client, admin_headers, admission_number, full_name, class_id):
    response = client.post("/api/v1/students", headers=admin_headers, json={
        "admission_number": admission_number,
        "full_name": full_name,
        "class_id": class_id,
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


def setup_school(client, suffix, with_second_class=False):
    school = register(client, f"ann-{suffix}@example.com", f"Announcement School {suffix}")
    admin_headers = headers(school["access_token"], school["tenant_id"])
    school_class = create_class(client, admin_headers)
    teacher = create_user(
        client, admin_headers, f"ann-teacher-{suffix}@example.com", "teacher"
    )
    parent = create_user(
        client, admin_headers, f"ann-parent-{suffix}@example.com", "parent"
    )
    student = create_student(
        client, admin_headers, f"AN-{suffix.upper()}-001", "Announcement Student",
        school_class["id"],
    )
    link_parent(client, admin_headers, parent["id"], student["id"])
    env = {
        "school": school,
        "admin_headers": admin_headers,
        "teacher": teacher,
        "parent": parent,
        "student": student,
        "class": school_class,
        "teacher_headers": headers(create_access_token(teacher["id"]), school["tenant_id"]),
        "parent_headers": headers(create_access_token(parent["id"]), school["tenant_id"]),
    }
    if with_second_class:
        other_class = create_class(client, admin_headers, "Announcement Other", "B")
        other_parent = create_user(
            client, admin_headers, f"ann-parent2-{suffix}@example.com", "parent"
        )
        other_student = create_student(
            client, admin_headers, f"AN-{suffix.upper()}-002", "Other Class Student",
            other_class["id"],
        )
        link_parent(client, admin_headers, other_parent["id"], other_student["id"])
        env.update({
            "other_class": other_class,
            "other_parent": other_parent,
            "other_student": other_student,
            "other_parent_headers": headers(
                create_access_token(other_parent["id"]), school["tenant_id"]
            ),
        })
    return env


def create_announcement(client, headers_value, **overrides):
    payload = {
        "title": "School reopens on Monday",
        "body": "Please arrive by 8:00 AM.",
        "audience": "school",
        "priority": "normal",
        "publish": False,
    }
    payload.update(overrides)
    return client.post("/api/v1/announcements", headers=headers_value, json=payload)


def test_announcement_role_and_audience_rules(client, db):
    env = setup_school(client, "roles")
    other = setup_school(client, "rolesother")

    assert create_announcement(client, env["parent_headers"]).status_code == 403
    assert create_announcement(client, env["teacher_headers"]).status_code == 403

    class_without_id = create_announcement(
        client, env["admin_headers"], audience="class"
    )
    assert class_without_id.status_code == 422

    cross_class = create_announcement(
        client, env["admin_headers"], audience="class", class_id=other["class"]["id"]
    )
    assert cross_class.status_code == 404

    draft = create_announcement(
        client,
        env["teacher_headers"],
        title="Class trip",
        audience="class",
        class_id=env["class"]["id"],
    )
    assert draft.status_code == 200, draft.text
    assert draft.json()["status"] == "draft"

    published = client.post(
        f"/api/v1/announcements/{draft.json()['id']}/publish",
        headers=env["teacher_headers"],
    )
    assert published.status_code == 200, published.text
    assert published.json()["status"] == "published"

    assert client.post(
        f"/api/v1/announcements/{draft.json()['id']}/publish",
        headers=env["teacher_headers"],
    ).status_code == 409

    archived = client.post(
        f"/api/v1/announcements/{draft.json()['id']}/archive",
        headers=env["admin_headers"],
    )
    assert archived.status_code == 200, archived.text
    assert archived.json()["status"] == "archived"
    assert client.post(
        f"/api/v1/announcements/{draft.json()['id']}/publish",
        headers=env["admin_headers"],
    ).status_code == 409

    assert client.get(
        f"/api/v1/announcements/{draft.json()['id']}", headers=other["admin_headers"]
    ).status_code == 404


def test_announcement_publish_notifications_read_and_visibility(client, db):
    env = setup_school(client, "publish", with_second_class=True)

    draft = create_announcement(
        client,
        env["admin_headers"],
        title="Class parents meeting",
        audience="class",
        class_id=env["class"]["id"],
    ).json()

    assert client.get(
        "/api/v1/announcements", headers=env["parent_headers"]
    ).json() == []

    published = client.post(
        f"/api/v1/announcements/{draft['id']}/publish",
        headers=env["admin_headers"],
    )
    assert published.status_code == 200, published.text

    parent_rows = client.get(
        "/api/v1/announcements", headers=env["parent_headers"]
    ).json()
    assert len(parent_rows) == 1
    assert parent_rows[0]["read"] is False
    assert parent_rows[0]["class_label"]

    notifications = client.get(
        "/api/v1/notifications", headers=env["parent_headers"]
    ).json()["notifications"]
    assert any(row["category"] == "announcement" for row in notifications)
    assert any(row["resource_id"] == draft["id"] for row in notifications)

    other_rows = client.get(
        "/api/v1/announcements", headers=env["other_parent_headers"]
    ).json()
    assert other_rows == []
    assert client.get(
        f"/api/v1/announcements/{draft['id']}",
        headers=env["other_parent_headers"],
    ).status_code == 404

    read = client.post(
        f"/api/v1/announcements/{draft['id']}/read",
        headers=env["parent_headers"],
    )
    assert read.status_code == 200
    parent_rows = client.get(
        "/api/v1/announcements", headers=env["parent_headers"]
    ).json()
    assert parent_rows[0]["read"] is True

    school_announcement = create_announcement(
        client,
        env["admin_headers"],
        title="Sports day",
        body="Sports day is next Friday.",
        publish=True,
    )
    assert school_announcement.status_code == 200, school_announcement.text
    for role_key in ("parent_headers", "other_parent_headers", "teacher_headers"):
        rows = client.get("/api/v1/announcements", headers=env[role_key]).json()
        assert any(row["title"] == "Sports day" for row in rows)

    expired = create_announcement(
        client,
        env["admin_headers"],
        title="Expired notice",
        audience="class",
        class_id=env["class"]["id"],
        expires_on=(date.today() - timedelta(days=1)).isoformat(),
    ).json()
    assert client.post(
        f"/api/v1/announcements/{expired['id']}/publish",
        headers=env["admin_headers"],
    ).status_code == 200
    parent_rows = client.get(
        "/api/v1/announcements", headers=env["parent_headers"]
    ).json()
    assert all(row["title"] != "Expired notice" for row in parent_rows)
    staff_rows = client.get(
        "/api/v1/announcements", headers=env["admin_headers"]
    ).json()
    assert any(row["title"] == "Expired notice" for row in staff_rows)


def test_delivery_disabled_by_default_and_mock_dispatch(
    client, db, monkeypatch
):
    env = setup_school(client, "delivery", with_second_class=True)

    status = client.get(
        "/api/v1/notifications/delivery/status", headers=env["admin_headers"]
    )
    assert status.status_code == 200
    assert status.json()["available"] is False
    assert status.json()["channels"] == []

    first = create_announcement(
        client, env["admin_headers"], title="Disabled delivery", publish=True
    )
    assert first.status_code == 200, first.text
    assert client.get(
        "/api/v1/notifications/deliveries", headers=env["admin_headers"]
    ).json() == []
    assert client.post(
        "/api/v1/notifications/deliveries/dispatch",
        headers=env["admin_headers"],
    ).status_code == 409

    monkeypatch.setattr(settings, "notification_provider", "mock")
    monkeypatch.setattr(settings, "notification_channels", "email")
    MockDeliveryProvider.sent = []

    second = create_announcement(
        client, env["admin_headers"], title="Mock delivery", publish=True
    )
    assert second.status_code == 200, second.text

    rows = client.get(
        "/api/v1/notifications/deliveries", headers=env["admin_headers"]
    ).json()
    assert len(rows) == 4  # admin, teacher, both parents
    assert all(row["status"] == "pending" for row in rows)
    assert all(row["channel"] == "email" for row in rows)
    assert all("***@" in row["recipient"] for row in rows)

    assert client.get(
        "/api/v1/notifications/deliveries", headers=env["teacher_headers"]
    ).status_code == 403

    mock_status = client.get(
        "/api/v1/notifications/delivery/status", headers=env["parent_headers"]
    )
    assert mock_status.status_code == 200
    assert mock_status.json()["available"] is True

    dispatched = client.post(
        "/api/v1/notifications/deliveries/dispatch",
        headers=env["admin_headers"],
    )
    assert dispatched.status_code == 200, dispatched.text
    assert dispatched.json()["processed"] == 4
    assert dispatched.json()["sent"] == 4
    assert dispatched.json()["failed"] == 0
    assert len(MockDeliveryProvider.sent) == 4
    assert all(item["channel"] == "email" for item in MockDeliveryProvider.sent)

    sent_rows = client.get(
        "/api/v1/notifications/deliveries?status=sent", headers=env["admin_headers"]
    ).json()
    assert len(sent_rows) == 4

    again = client.post(
        "/api/v1/notifications/deliveries/dispatch",
        headers=env["admin_headers"],
    )
    assert again.status_code == 200
    assert again.json()["processed"] == 0


def test_announcement_and_delivery_auth_boundaries(client, db):
    env = setup_school(client, "auth")
    other = setup_school(client, "authother")

    assert client.get("/api/v1/announcements").status_code == 401
    assert client.get("/api/v1/notifications/delivery/status").status_code == 401

    draft = create_announcement(
        client, env["admin_headers"], title="Boundary notice"
    ).json()

    for method, suffix in (
        ("post", "publish"),
        ("post", "archive"),
        ("post", "read"),
    ):
        response = getattr(client, method)(
            f"/api/v1/announcements/{draft['id']}/{suffix}",
            headers=other["admin_headers"],
        )
        assert response.status_code == 404

    assert client.get(
        "/api/v1/notifications/deliveries", headers=env["parent_headers"]
    ).status_code == 403
