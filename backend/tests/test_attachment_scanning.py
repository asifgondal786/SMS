import os
import socket
import struct
import threading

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
from app.modules.attachment_scan import (
    EICAR_MARKER,
    ERROR_MARKER,
    ClamAVScanProvider,
    DisabledScanProvider,
    MockScanProvider,
    get_scan_provider,
)
from app.modules.upgrade_models import ComplaintAttachment

engine = create_engine(
    "sqlite:///:memory:",
    connect_args={"check_same_thread": False},
    poolclass=StaticPool,
)
TestingSession = sessionmaker(bind=engine, autoflush=False, autocommit=False)

PDF_BYTES = b"%PDF-1.4\n1 0 obj\n<<>>\nendobj\ntrailer\n<<>>\n%%EOF\n"


def pdf_with(payload: bytes) -> bytes:
    return b"%PDF-1.4\n" + payload + b"\n%%EOF\n"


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


@pytest.fixture(autouse=True)
def reset_scanner(monkeypatch):
    monkeypatch.setattr(settings, "attachment_scan_provider", "disabled")
    monkeypatch.setattr(settings, "attachment_scan_fail_closed", True)


def register(client, email, school):
    response = client.post(
        "/api/v1/auth/register",
        json={
            "email": email,
            "password": "SecurePassword123!",
            "full_name": "Scanner Admin",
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
        client, f"scan-{suffix}@example.com", f"Scan School {suffix}"
    )
    return {
        "school": school,
        "admin_headers": headers(school["access_token"], school["tenant_id"]),
    }


def create_complaint(client, school_headers, title="Scanner complaint"):
    response = client.post(
        "/api/v1/complaints",
        headers=school_headers,
        json={
            "category": "transport",
            "title": title,
            "description": "Please inspect the attached file.",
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


def test_disabled_scanner_keeps_legacy_behaviour(client):
    env = setup_school(client, "disabled")
    complaint = create_complaint(client, env["admin_headers"])

    created = upload(client, complaint["id"], env["admin_headers"])
    assert created.status_code == 200, created.text
    attachment = created.json()
    assert attachment["scan_status"] == "not_scanned"
    assert attachment["scan_engine"] == ""
    assert attachment["scanned_at"] is None
    assert client.get(
        attachment["download_url"], headers=env["admin_headers"]
    ).status_code == 200

    status = client.get(
        "/api/v1/attachments/scanning-status", headers=env["admin_headers"]
    )
    assert status.status_code == 200, status.text
    body = status.json()
    assert body["provider"] == "disabled"
    assert body["available"] is False
    assert body["fail_closed"] is True


def test_clean_scan_records_engine_and_allows_download(client, monkeypatch):
    monkeypatch.setattr(settings, "attachment_scan_provider", "mock")
    env = setup_school(client, "clean")
    complaint = create_complaint(client, env["admin_headers"])

    created = upload(client, complaint["id"], env["admin_headers"])
    assert created.status_code == 200, created.text
    attachment = created.json()
    assert attachment["scan_status"] == "clean"
    assert attachment["scan_engine"] == "mock"
    assert attachment["scanned_at"]
    assert client.get(
        attachment["download_url"], headers=env["admin_headers"]
    ).status_code == 200

    status = client.get(
        "/api/v1/attachments/scanning-status", headers=env["admin_headers"]
    )
    assert status.json()["available"] is True


def test_infected_upload_is_rejected_and_not_stored(client, monkeypatch):
    monkeypatch.setattr(settings, "attachment_scan_provider", "mock")
    env = setup_school(client, "infected")
    complaint = create_complaint(client, env["admin_headers"])

    rejected = upload(
        client,
        complaint["id"],
        env["admin_headers"],
        data=pdf_with(EICAR_MARKER),
    )
    assert rejected.status_code == 422
    assert "malware" in rejected.json()["detail"].lower()

    listing = client.get(
        f"/api/v1/complaints/{complaint['id']}/attachments",
        headers=env["admin_headers"],
    )
    assert listing.json()["total"] == 0

    logs = client.get(
        "/api/v1/audit-logs?action=complaint.attachment_rejected",
        headers=env["admin_headers"],
    )
    assert logs.status_code == 200, logs.text
    assert logs.json()["total"] == 1


def test_scanner_failure_fails_closed(client, monkeypatch):
    monkeypatch.setattr(settings, "attachment_scan_provider", "mock")
    env = setup_school(client, "closed")
    complaint = create_complaint(client, env["admin_headers"])

    failed = upload(
        client,
        complaint["id"],
        env["admin_headers"],
        data=pdf_with(ERROR_MARKER),
    )
    assert failed.status_code == 503

    listing = client.get(
        f"/api/v1/complaints/{complaint['id']}/attachments",
        headers=env["admin_headers"],
    )
    assert listing.json()["total"] == 0


def test_scanner_failure_fail_open_marks_error(client, monkeypatch):
    monkeypatch.setattr(settings, "attachment_scan_provider", "mock")
    monkeypatch.setattr(settings, "attachment_scan_fail_closed", False)
    env = setup_school(client, "open")
    complaint = create_complaint(client, env["admin_headers"])

    created = upload(
        client,
        complaint["id"],
        env["admin_headers"],
        data=pdf_with(ERROR_MARKER),
    )
    assert created.status_code == 200, created.text
    attachment = created.json()
    assert attachment["scan_status"] == "error"
    assert attachment["scan_engine"] == "mock"
    assert client.get(
        attachment["download_url"], headers=env["admin_headers"]
    ).status_code == 200

    monkeypatch.setattr(settings, "attachment_scan_fail_closed", True)
    blocked = client.get(
        attachment["download_url"], headers=env["admin_headers"]
    )
    assert blocked.status_code == 409
    assert "cleared" in blocked.json()["detail"].lower()


def test_rescan_quarantines_infected_attachment(client, db, monkeypatch):
    env = setup_school(client, "rescan")
    complaint = create_complaint(client, env["admin_headers"])
    created = upload(client, complaint["id"], env["admin_headers"])
    assert created.status_code == 200, created.text
    attachment = created.json()

    stored = db.query(ComplaintAttachment).filter(
        ComplaintAttachment.id == attachment["id"]
    ).one()
    assert stored.scan_status == "not_scanned"
    stored.content = pdf_with(EICAR_MARKER)
    db.commit()

    monkeypatch.setattr(settings, "attachment_scan_provider", "mock")
    rescanned = client.post(
        f"/api/v1/complaints/{complaint['id']}/attachments/"
        f"{attachment['id']}/scan",
        headers=env["admin_headers"],
    )
    assert rescanned.status_code == 200, rescanned.text
    body = rescanned.json()
    assert body["scan_status"] == "infected"
    assert body["scan_engine"] == "mock"
    assert "eicar" in body["scan_detail"].lower()

    blocked = client.get(
        attachment["download_url"], headers=env["admin_headers"]
    )
    assert blocked.status_code == 409
    assert "quarantined" in blocked.json()["detail"].lower()

    logs = client.get(
        "/api/v1/audit-logs?action=complaint.attachment_quarantined",
        headers=env["admin_headers"],
    )
    assert logs.status_code == 200, logs.text
    assert logs.json()["total"] == 1


def test_rescan_requires_scanner_and_permissions(client, monkeypatch):
    env = setup_school(client, "permissions")
    other = setup_school(client, "other")
    teacher = create_user(
        client,
        env["admin_headers"],
        "scan-teacher@example.com",
        "teacher",
        "Scan Teacher",
    )
    teacher_headers = headers(
        create_access_token(teacher["id"]), env["school"]["tenant_id"]
    )
    complaint = create_complaint(client, env["admin_headers"])
    created = upload(client, complaint["id"], env["admin_headers"])
    attachment = created.json()

    path = (
        f"/api/v1/complaints/{complaint['id']}/attachments/"
        f"{attachment['id']}/scan"
    )
    assert client.post(path, headers=env["admin_headers"]).status_code == 409

    monkeypatch.setattr(settings, "attachment_scan_provider", "mock")
    assert client.post(path, headers=teacher_headers).status_code == 403
    assert client.post(path, headers=other["admin_headers"]).status_code == 404
    assert client.post(path, headers=env["admin_headers"]).status_code == 200


def test_scan_provider_factory(monkeypatch):
    assert isinstance(get_scan_provider(), DisabledScanProvider)
    monkeypatch.setattr(settings, "attachment_scan_provider", "mock")
    assert isinstance(get_scan_provider(), MockScanProvider)
    monkeypatch.setattr(settings, "attachment_scan_provider", "clamav")
    monkeypatch.setattr(settings, "attachment_scan_host", "127.0.0.1")
    provider = get_scan_provider()
    assert isinstance(provider, ClamAVScanProvider)
    assert provider.port == settings.attachment_scan_port


def _fake_clamd(response: bytes) -> tuple[int, threading.Thread]:
    server = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    server.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    server.bind(("127.0.0.1", 0))
    server.listen(1)
    port = server.getsockname()[1]

    def serve():
        try:
            conn, _ = server.accept()
            with conn:
                command = b""
                while not command.endswith(b"\0"):
                    command += conn.recv(1)
                assert command == b"zINSTREAM\0"
                while True:
                    head = b""
                    while len(head) < 4:
                        head += conn.recv(4 - len(head))
                    size = struct.unpack("!I", head)[0]
                    if size == 0:
                        break
                    chunk = b""
                    while len(chunk) < size:
                        chunk += conn.recv(size - len(chunk))
                    assert chunk
                conn.sendall(response)
        finally:
            server.close()

    thread = threading.Thread(target=serve, daemon=True)
    thread.start()
    return port, thread


def test_clamav_provider_streams_and_detects_infected():
    port, thread = _fake_clamd(b"stream: Eicar-Test-Signature FOUND\0")
    provider = ClamAVScanProvider(host="127.0.0.1", port=port, timeout=5)
    result = provider.scan(pdf_with(EICAR_MARKER))
    thread.join(timeout=5)
    assert result.status == "infected"
    assert result.engine == "clamav"
    assert result.detail == "Eicar-Test-Signature"


def test_clamav_provider_reports_clean():
    port, thread = _fake_clamd(b"stream: OK\0")
    provider = ClamAVScanProvider(host="127.0.0.1", port=port, timeout=5)
    result = provider.scan(PDF_BYTES)
    thread.join(timeout=5)
    assert result.status == "clean"
    assert result.engine == "clamav"
