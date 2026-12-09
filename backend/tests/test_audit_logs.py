import csv
import io
import os
from datetime import date, datetime

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

os.environ.setdefault("DATABASE_URL", "sqlite:///:memory:")

from app.core.security import create_access_token
from app.database import Base, get_db
from app.main import app
from app.modules.upgrade_models import AuditLog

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
            "full_name": "User Admin",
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
    school = register(client, f"audit-{suffix}@example.com", f"Audit School {suffix}")
    return {
        "school": school,
        "admin_headers": headers(school["access_token"], school["tenant_id"]),
    }


def test_audit_logs_are_admin_scoped_and_filterable(client, db):
    env = setup_school(client, "main")
    other = setup_school(client, "other")
    teacher = create_user(
        client, env["admin_headers"], "audit-teacher@example.com", "teacher", "Audit Teacher"
    )
    teacher_headers = headers(
        create_access_token(teacher["id"]), env["school"]["tenant_id"]
    )
    assert client.get("/api/v1/audit-logs", headers=teacher_headers).status_code == 403
    assert client.get(
        "/api/v1/audit-logs/export", headers=teacher_headers
    ).status_code == 403

    client.patch(
        f"/api/v1/users/{teacher['id']}",
        headers=env["admin_headers"],
        json={"full_name": "Audit Teacher Renamed"},
    )
    client.post(
        "/api/v1/users/import",
        headers=env["admin_headers"],
        json={"rows": [{
            "email": "audit-imported@example.com",
            "full_name": "Audit Imported",
            "role": "parent",
            "password": "SecurePassword123!",
        }]},
    )
    db.add_all([
        AuditLog(
            tenant_id=env["school"]["tenant_id"],
            actor_id=teacher["id"],
            action="test.event",
            resource_type="student",
            resource_id="student-1",
            metadata_json={
                "safe": "visible",
                "password": "super-secret",
                "nested": {"api_token": "abc123", "reason": "check"},
            },
            ip_address="203.0.113.9",
            created_at=datetime(2026, 1, 15, 12, 0),
        ),
        AuditLog(
            tenant_id=other["school"]["tenant_id"],
            actor_id=None,
            action="test.event",
            resource_type="student",
            resource_id="other-student",
            metadata_json={"safe": "other-tenant"},
        ),
    ])
    db.commit()

    listed = client.get(
        "/api/v1/audit-logs?limit=200", headers=env["admin_headers"]
    )
    assert listed.status_code == 200, listed.text
    body = listed.json()
    assert body["total"] == 3
    assert {item["action"] for item in body["items"]} == {
        "user.updated",
        "users.imported",
        "test.event",
    }
    assert "other-tenant" not in str(body)

    filtered = client.get(
        "/api/v1/audit-logs?action=user.updated", headers=env["admin_headers"]
    ).json()
    assert filtered["total"] == 1
    assert filtered["items"][0]["resource_id"] == teacher["id"]
    assert filtered["items"][0]["actor"]["email"] == "audit-main@example.com"

    by_q = client.get(
        "/api/v1/audit-logs?q=audit-teacher@example.com",
        headers=env["admin_headers"],
    ).json()
    assert by_q["total"] == 1
    assert by_q["items"][0]["action"] == "test.event"
    assert by_q["items"][0]["metadata"] == {
        "safe": "visible",
        "password": "[redacted]",
        "nested": {"api_token": "[redacted]", "reason": "check"},
    }

    by_resource = client.get(
        "/api/v1/audit-logs?resource_type=student",
        headers=env["admin_headers"],
    ).json()
    assert by_resource["total"] == 1

    by_date = client.get(
        "/api/v1/audit-logs?date_from=2026-01-01&date_to=2026-01-31",
        headers=env["admin_headers"],
    ).json()
    assert by_date["total"] == 1
    assert by_date["items"][0]["resource_id"] == "student-1"

    paged = client.get(
        "/api/v1/audit-logs?limit=1&offset=1", headers=env["admin_headers"]
    ).json()
    assert paged["total"] == 3
    assert paged["limit"] == 1
    assert paged["offset"] == 1
    assert len(paged["items"]) == 1

    assert client.get(
        "/api/v1/audit-logs", headers=headers(
            create_access_token(teacher["id"]), other["school"]["tenant_id"]
        )
    ).status_code == 403
    assert db.query(AuditLog).filter(AuditLog.action == "test.event").count() == 2


def test_audit_log_csv_export_redacts_and_is_audited(client, db):
    env = setup_school(client, "export")
    teacher = create_user(
        client, env["admin_headers"], "audit-export-teacher@example.com",
        "teacher", "Export Teacher",
    )
    db.add(AuditLog(
        tenant_id=env["school"]["tenant_id"],
        actor_id=teacher["id"],
        action="test.export",
        resource_type="user",
        resource_id=teacher["id"],
        metadata_json={
            "reason": "manual check",
            "password": "do-not-leak",
            "nested": {"secret_key": "do-not-leak-either"},
        },
        ip_address="198.51.100.4",
        created_at=datetime(2026, 2, 2, 9, 30),
    ))
    db.commit()

    response = client.get(
        "/api/v1/audit-logs/export?action=test.export",
        headers=env["admin_headers"],
    )
    assert response.status_code == 200, response.text
    assert "text/csv" in response.headers["content-type"]
    assert "attachment" in response.headers["content-disposition"]
    text = response.content.decode("utf-8-sig")
    assert "do-not-leak" not in text
    assert "[redacted]" in text
    rows = list(csv.reader(io.StringIO(text)))
    assert rows[0][0] == "created_at"
    assert len(rows) == 2
    assert rows[1][3] == "test.export"
    assert rows[1][1] == "audit-export-teacher@example.com"
    assert "audit.exported" not in text
    exported = db.query(AuditLog).filter(
        AuditLog.action == "audit.exported"
    ).one()
    assert exported.metadata_json["rows"] == 1
    assert exported.metadata_json["action"] == "test.export"
