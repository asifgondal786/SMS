import os
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from jose import jwt
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

TEST_DB = Path(__file__).with_name("test_stage_h.db")
TEST_DB.unlink(missing_ok=True)
os.environ.setdefault("DATABASE_URL", "sqlite:///:memory:")

from app.core.config import settings
from app.core.security import ALGORITHM, create_access_token, decode_token
from app.database import Base, get_db
from app.main import app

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


def register(client, email="stageh-admin@example.com", school="Stage H School"):
    response = client.post("/api/v1/auth/register", json={
        "email": email,
        "password": "SecurePassword123!",
        "full_name": "Stage H Admin",
        "school_name": school,
    })
    assert response.status_code == 200, response.text
    return response.json()


def auth_headers(token, tenant_id):
    return {"Authorization": f"Bearer {token}", "X-Tenant-Id": tenant_id}


def test_security_headers_and_request_id_on_health(client):
    response = client.get("/api/v1/health")

    assert response.status_code == 200
    assert response.headers["x-content-type-options"] == "nosniff"
    assert response.headers["x-frame-options"] == "DENY"
    assert response.headers["referrer-policy"] == "no-referrer"
    assert "camera=()" in response.headers["permissions-policy"]
    assert "default-src 'none'" in response.headers["content-security-policy"]
    assert response.headers["x-request-id"]


def test_request_id_is_echoed_when_valid_and_replaced_when_invalid(client):
    echoed = client.get("/api/v1/health", headers={"X-Request-ID": "req-stage-h-123"})
    assert echoed.headers["x-request-id"] == "req-stage-h-123"

    replaced = client.get("/api/v1/health", headers={"X-Request-ID": "bad id with spaces"})
    assert replaced.headers["x-request-id"] != "bad id with spaces"
    assert len(replaced.headers["x-request-id"]) == 32


def test_security_headers_are_present_on_authentication_errors(client):
    response = client.get("/api/v1/auth/me")

    assert response.status_code == 401
    assert "bearer" in response.headers.get("www-authenticate", "").lower()
    assert response.headers["x-content-type-options"] == "nosniff"
    assert response.headers["x-frame-options"] == "DENY"
    assert response.headers["x-request-id"]


def test_cors_preflight_allows_configured_origin_and_rejects_unknown_origin(client):
    allowed_origin = settings.cors_origins.split(",")[0].strip()
    preflight_headers = {
        "Origin": allowed_origin,
        "Access-Control-Request-Method": "GET",
        "Access-Control-Request-Headers": "authorization",
    }

    allowed = client.options("/api/v1/health", headers=preflight_headers)
    assert allowed.status_code == 200
    assert allowed.headers["access-control-allow-origin"] == allowed_origin
    assert "authorization" in allowed.headers["access-control-allow-headers"].lower()

    rejected = client.options(
        "/api/v1/health",
        headers={**preflight_headers, "Origin": "https://attacker.example"},
    )
    assert "access-control-allow-origin" not in rejected.headers


def test_readiness_endpoint_checks_the_database(client):
    response = client.get("/api/v1/health/ready")

    assert response.status_code == 200
    assert response.json() == {
        "status": "ok",
        "service": "unified-school-api",
        "database": "ok",
    }


def test_access_tokens_include_hardening_claims():
    token = create_access_token("user-123")
    payload = jwt.decode(
        token,
        settings.jwt_secret,
        algorithms=[ALGORITHM],
        options={"verify_aud": False},
    )

    assert payload["sub"] == "user-123"
    assert payload["typ"] == "access"
    assert payload["iss"] == settings.jwt_issuer
    assert payload["aud"] == settings.jwt_audience
    assert payload["jti"]
    assert payload["iat"]
    assert payload["nbf"]
    assert payload["exp"]
    assert decode_token(token) == "user-123"


def test_token_validation_rejects_wrong_type_issuer_audience_and_expiry():
    now = datetime.now(timezone.utc)
    base_claims = {
        "sub": "user-123",
        "iat": now,
        "nbf": now,
        "exp": now + timedelta(minutes=5),
        "typ": "access",
        "iss": settings.jwt_issuer,
        "aud": settings.jwt_audience,
    }

    def sign(**overrides):
        claims = {**base_claims, **overrides}
        return jwt.encode(claims, settings.jwt_secret, algorithm=ALGORITHM)

    assert decode_token(sign(typ="refresh")) is None
    assert decode_token(sign(iss="other-issuer")) is None
    assert decode_token(sign(aud="other-audience")) is None
    assert decode_token(sign(exp=now - timedelta(minutes=1))) is None


def test_legacy_tokens_without_stage_h_claims_still_work():
    legacy = jwt.encode(
        {
            "sub": "legacy-user",
            "exp": datetime.now(timezone.utc) + timedelta(minutes=5),
        },
        settings.jwt_secret,
        algorithm=ALGORITHM,
    )

    assert decode_token(legacy) == "legacy-user"


def test_password_strength_validation_on_registration_and_user_creation(client):
    weak = client.post("/api/v1/auth/register", json={
        "email": "weak-password@example.com",
        "password": "onlyletters",
        "full_name": "Weak Password",
        "school_name": "Stage H School",
    })
    assert weak.status_code == 422

    school = register(client)
    weak_user = client.post(
        "/api/v1/users",
        headers=auth_headers(school["access_token"], school["tenant_id"]),
        json={
            "email": "weak-teacher@example.com",
            "password": "onlyletters",
            "full_name": "Weak Teacher",
            "role": "teacher",
        },
    )
    assert weak_user.status_code == 422


def test_registration_rate_limit_returns_retry_after(client):
    payload = {
        "email": "rate-limit@example.com",
        "password": "SecurePassword123!",
        "full_name": "Rate Limit",
        "school_name": "Stage H Rate School",
    }
    assert client.post("/api/v1/auth/register", json=payload).status_code == 200

    limited = None
    for _ in range(10):
        response = client.post("/api/v1/auth/register", json=payload)
        if response.status_code == 429:
            limited = response
            break
        assert response.status_code == 409

    assert limited is not None
    assert limited.headers.get("retry-after")


def test_development_docs_are_not_blocked_by_the_api_csp(client):
    response = client.get("/docs")

    assert response.status_code == 200
    assert "content-security-policy" not in response.headers
    assert response.headers["x-content-type-options"] == "nosniff"


def test_production_app_enables_hsts_and_disables_docs():
    from app.main import create_app

    production_app = create_app("production")
    with TestClient(production_app) as production_client:
        response = production_client.get("/api/v1/health")
        assert response.status_code == 200
        assert "max-age=31536000" in response.headers["strict-transport-security"]
        assert response.headers["x-request-id"]
        assert production_client.get("/docs").status_code == 404
        assert production_client.get("/api/openapi.json").status_code == 404


def test_end_to_end_school_workspace_flow(client):
    school = register(client, email="e2e-admin@example.com", school="Stage H E2E School")
    headers = auth_headers(school["access_token"], school["tenant_id"])

    profile = client.get("/api/v1/auth/me", headers=headers)
    assert profile.status_code == 200
    assert profile.json()["role"] == "school_admin"

    classroom = client.post("/api/v1/classes", headers=headers, json={
        "name": "Grade 8",
        "section": "B",
    })
    assert classroom.status_code == 200, classroom.text
    class_id = classroom.json()["id"]

    student = client.post("/api/v1/students", headers=headers, json={
        "admission_number": "E2E-001",
        "full_name": "E2E Student",
        "class_id": class_id,
    })
    assert student.status_code == 200, student.text
    student_id = student.json()["id"]

    students = client.get("/api/v1/students", headers=headers)
    assert students.status_code == 200
    assert any(row["id"] == student_id for row in students.json())

    marked = client.post(f"/api/v1/attendance/classes/{class_id}", headers=headers, json={
        "attendance_date": "2026-12-05",
        "records": [{"student_id": student_id, "status": "present"}],
    })
    assert marked.status_code == 200, marked.text

    attendance = client.get(
        f"/api/v1/attendance/classes/{class_id}",
        headers=headers,
        params={"attendance_date": "2026-12-05"},
    )
    assert attendance.status_code == 200
    row = next(item for item in attendance.json()["students"] if item["student_id"] == student_id)
    assert row["status"] == "present"

    notifications = client.get("/api/v1/notifications", headers=headers)
    assert notifications.status_code == 200
    assert "notifications" in notifications.json()
