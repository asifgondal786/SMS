import os
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

os.environ.setdefault("DATABASE_URL", "sqlite:///:memory:")

from app.api.routes import _attachment_signature
from app.core.config import settings
from app.core.security import create_access_token
from app.database import Base, get_db
from app.main import app

engine = create_engine(
    "sqlite:///:memory:",
    connect_args={"check_same_thread": False},
    poolclass=StaticPool,
)
TestingSession = sessionmaker(bind=engine, autoflush=False, autocommit=False)

PDF_BYTES = b"%PDF-1.4\n1 0 obj\n<<>>\nendobj\ntrailer\n<<>>\n%%EOF\n"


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
            "full_name": "Attachment Admin",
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
        client,
        f"attachments-{suffix}@example.com",
        f"Attachment School {suffix}",
    )
    return {
        "school": school,
        "admin_headers": headers(school["access_token"], school["tenant_id"]),
    }


def create_complaint(client, school_headers, title="Bus issue"):
    response = client.post(
        "/api/v1/complaints",
        headers=school_headers,
        json={
            "category": "transport",
            "title": title,
            "description": "The bus was late again.",
            "priority": "normal",
            "confidential": True,
        },
    )
    assert response.status_code == 200, response.text
    return response.json()


def upload(client, complaint_id, school_headers, name="note.pdf", data=PDF_BYTES):
    return client.post(
        f"/api/v1/complaints/{complaint_id}/attachments",
        headers=school_headers,
        files={"file": (name, data, "application/pdf")},
    )


def test_complaint_attachment_signed_download_and_access(client):
    env = setup_school(client, "main")
    other = setup_school(client, "other")
    parent = create_user(
        client,
        env["admin_headers"],
        "attachments-parent@example.com",
        "parent",
        "Attachment Parent",
    )
    teacher = create_user(
        client,
        env["admin_headers"],
        "attachments-teacher@example.com",
        "teacher",
        "Attachment Teacher",
    )
    second_parent = create_user(
        client,
        env["admin_headers"],
        "attachments-parent2@example.com",
        "parent",
        "Second Parent",
    )
    parent_headers = headers(
        create_access_token(parent["id"]), env["school"]["tenant_id"]
    )
    teacher_headers = headers(
        create_access_token(teacher["id"]), env["school"]["tenant_id"]
    )
    second_parent_headers = headers(
        create_access_token(second_parent["id"]), env["school"]["tenant_id"]
    )

    complaint = create_complaint(client, parent_headers)

    assert upload(
        client, complaint["id"], second_parent_headers, name="other.pdf"
    ).status_code == 403

    created = upload(client, complaint["id"], parent_headers)
    assert created.status_code == 200, created.text
    attachment = created.json()
    assert attachment["filename"] == "note.pdf"
    assert attachment["content_type"] == "application/pdf"
    assert attachment["size_bytes"] == len(PDF_BYTES)
    assert attachment["scan_status"] == "not_scanned"
    assert attachment["download_url"].startswith(
        f"/api/v1/complaints/{complaint['id']}/attachments/"
    )

    listing = client.get(
        f"/api/v1/complaints/{complaint['id']}/attachments",
        headers=parent_headers,
    )
    assert listing.status_code == 200, listing.text
    body = listing.json()
    assert body["total"] == 1
    assert body["max_bytes"] == settings.attachment_max_bytes
    assert body["items"][0]["id"] == attachment["id"]
    assert body["items"][0]["download_url"]

    download = client.get(attachment["download_url"], headers=parent_headers)
    assert download.status_code == 200, download.text
    assert download.content == PDF_BYTES
    assert download.headers["content-type"] == "application/pdf"
    assert "note.pdf" in download.headers["content-disposition"]
    assert download.headers["x-content-type-options"] == "nosniff"

    assert client.get(
        attachment["download_url"], headers=teacher_headers
    ).status_code == 403
    assert client.get(
        attachment["download_url"], headers=other["admin_headers"]
    ).status_code == 404
    assert client.get(
        f"{attachment['download_url']}0", headers=parent_headers
    ).status_code == 403

    expires = int(datetime.now(timezone.utc).timestamp()) - 5
    expired_signature = _attachment_signature(
        complaint["id"], attachment["id"], expires
    )
    expired = client.get(
        f"/api/v1/complaints/{complaint['id']}/attachments/"
        f"{attachment['id']}/download?expires={expires}"
        f"&signature={expired_signature}",
        headers=parent_headers,
    )
    assert expired.status_code == 403
    assert "expired" in expired.json()["detail"].lower()

    assert upload(
        client,
        complaint["id"],
        parent_headers,
        name="note.txt",
        data=b"plain text",
    ).status_code == 422
    assert upload(
        client,
        complaint["id"],
        parent_headers,
        name="note.pdf",
        data=b"\x89PNG\r\n\x1a\nnot-really",
    ).status_code == 422

    manager_upload = upload(
        client,
        complaint["id"],
        env["admin_headers"],
        name="manager.pdf",
    )
    assert manager_upload.status_code == 200, manager_upload.text


def test_complaint_attachment_limits_and_audit(client, monkeypatch):
    env = setup_school(client, "limits")
    parent = create_user(
        client,
        env["admin_headers"],
        "attachments-limit-parent@example.com",
        "parent",
        "Limit Parent",
    )
    parent_headers = headers(
        create_access_token(parent["id"]), env["school"]["tenant_id"]
    )
    monkeypatch.setattr(settings, "attachment_max_bytes", 500)
    monkeypatch.setattr(settings, "attachment_max_per_complaint", 2)
    complaint = create_complaint(client, parent_headers, title="Limits")

    assert upload(
        client,
        complaint["id"],
        parent_headers,
        name="large.pdf",
        data=PDF_BYTES + b"x" * 600,
    ).status_code == 413
    assert upload(
        client,
        complaint["id"],
        parent_headers,
        name="empty.pdf",
        data=b"",
    ).status_code == 422
    assert upload(
        client, complaint["id"], parent_headers, name="one.pdf"
    ).status_code == 200
    assert upload(
        client, complaint["id"], parent_headers, name="two.pdf"
    ).status_code == 200
    assert upload(
        client, complaint["id"], parent_headers, name="three.pdf"
    ).status_code == 409

    logs = client.get(
        "/api/v1/audit-logs?action=complaint.attachment_added",
        headers=env["admin_headers"],
    )
    assert logs.status_code == 200, logs.text
    assert logs.json()["total"] == 2
