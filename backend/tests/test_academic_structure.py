import os
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.pool import StaticPool
from sqlalchemy.orm import sessionmaker

TEST_DB = Path(__file__).with_name("test_academic_structure.db")
TEST_DB.unlink(missing_ok=True)
os.environ.setdefault("DATABASE_URL", "sqlite:///:memory:")

from app.core.security import create_access_token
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


def register(client, email, school):
    response = client.post(
        "/api/v1/auth/register",
        json={
            "email": email,
            "password": "SecurePassword123!",
            "full_name": "Structure Admin",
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


def create_user(client, admin_headers, email, role):
    response = client.post(
        "/api/v1/users",
        headers=admin_headers,
        json={
            "email": email,
            "password": "SecurePassword123!",
            "full_name": f"Structure {role.title()}",
            "role": role,
        },
    )
    assert response.status_code == 200, response.text
    return response.json()


def create_student(client, admin_headers, admission_number, full_name, class_id=None,
                   user_id=None):
    payload = {"admission_number": admission_number, "full_name": full_name}
    if class_id:
        payload["class_id"] = class_id
    if user_id:
        payload["user_id"] = user_id
    response = client.post("/api/v1/students", headers=admin_headers, json=payload)
    assert response.status_code == 200, response.text
    return response.json()


def link_parent(client, admin_headers, parent_id, student_id):
    link = client.post(
        "/api/v1/parent-links",
        headers=admin_headers,
        json={
            "parent_user_id": parent_id,
            "student_id": student_id,
            "relationship_label": "guardian",
        },
    )
    assert link.status_code == 200, link.text
    approved = client.post(
        f"/api/v1/parent-links/{link.json()['id']}/approve",
        headers=admin_headers,
    )
    assert approved.status_code == 200, approved.text


def setup_school(client, suffix):
    school = register(client, f"struct-{suffix}@example.com", f"Structure School {suffix}")
    admin_headers = headers(school["access_token"], school["tenant_id"])
    teacher = create_user(client, admin_headers, f"struct-teacher-{suffix}@example.com", "teacher")
    parent = create_user(client, admin_headers, f"struct-parent-{suffix}@example.com", "parent")
    student_user = create_user(
        client, admin_headers, f"struct-student-{suffix}@example.com", "student"
    )
    first_class = client.post(
        "/api/v1/classes", headers=admin_headers, json={"name": "Grade 1", "section": "A"}
    )
    assert first_class.status_code == 200, first_class.text
    first = create_student(
        client, admin_headers, f"STR-{suffix.upper()}-001", "Structure Student One",
        first_class.json()["id"],
    )
    second = create_student(
        client, admin_headers, f"STR-{suffix.upper()}-002", "Structure Student Two",
        first_class.json()["id"], user_id=student_user["id"],
    )
    link_parent(client, admin_headers, parent["id"], first["id"])
    return {
        "school": school,
        "admin_headers": admin_headers,
        "teacher_headers": headers(create_access_token(teacher["id"]), school["tenant_id"]),
        "parent_headers": headers(create_access_token(parent["id"]), school["tenant_id"]),
        "student_headers": headers(
            create_access_token(student_user["id"]), school["tenant_id"]
        ),
        "class": first_class.json(),
        "first": first,
        "second": second,
    }


def create_campus(client, headers_value, name="Main campus"):
    response = client.post(
        "/api/v1/campuses",
        headers=headers_value,
        json={"name": name, "code": "main", "address": "1 School Road"},
    )
    assert response.status_code == 200, response.text
    return response.json()


def create_session(client, headers_value, name="2026-2027"):
    response = client.post(
        "/api/v1/academic-sessions",
        headers=headers_value,
        json={"name": name, "start_date": "2026-04-01", "end_date": "2027-03-31"},
    )
    assert response.status_code == 200, response.text
    return response.json()


def test_campus_and_session_roles_lifecycle_and_tenant_isolation(client, db):
    env = setup_school(client, "admin")
    other = setup_school(client, "other")

    assert client.post(
        "/api/v1/campuses", headers=env["teacher_headers"], json={"name": "Blocked"}
    ).status_code == 403
    assert client.post(
        "/api/v1/campuses", headers=env["parent_headers"], json={"name": "Blocked"}
    ).status_code == 403
    assert client.get("/api/v1/campuses", headers=env["parent_headers"]).status_code == 403

    campus = create_campus(client, env["admin_headers"])
    assert campus["status"] == "active"
    assert campus["code"] == "MAIN"
    assert client.post(
        "/api/v1/campuses", headers=env["admin_headers"], json={"name": "Main campus"}
    ).status_code == 409
    teacher_view = client.get("/api/v1/campuses", headers=env["teacher_headers"])
    assert teacher_view.status_code == 200
    assert [row["id"] for row in teacher_view.json()] == [campus["id"]]
    assert client.get("/api/v1/campuses", headers=other["admin_headers"]).json() == []

    session = create_session(client, env["admin_headers"])
    assert session["start_date"] == "2026-04-01"
    second_session = client.post(
        "/api/v1/academic-sessions",
        headers=env["admin_headers"],
        json={"name": "2027-2028", "start_date": "2027-04-01", "end_date": "2028-03-31"},
    )
    assert second_session.status_code == 409
    assert client.post(
        "/api/v1/academic-sessions",
        headers=env["admin_headers"],
        json={"name": "Bad dates", "start_date": "2027-04-01", "end_date": "2026-03-31"},
    ).status_code == 422

    classroom = client.post(
        "/api/v1/classes",
        headers=env["admin_headers"],
        json={
            "name": "Grade 2",
            "section": "B",
            "campus_id": campus["id"],
            "academic_session_id": session["id"],
        },
    )
    assert classroom.status_code == 200, classroom.text
    classroom_row = classroom.json()
    assert classroom_row["campus_id"] == campus["id"]
    rows = client.get("/api/v1/classes", headers=env["teacher_headers"]).json()
    labeled = next(row for row in rows if row["id"] == classroom_row["id"])
    assert labeled["campus_name"] == "Main campus"
    assert labeled["academic_session_name"] == "2026-2027"

    assert client.post(
        f"/api/v1/campuses/{campus['id']}/archive", headers=env["admin_headers"]
    ).status_code == 409
    archived = client.post(
        f"/api/v1/campuses/{campus['id']}/archive", headers=env["admin_headers"]
    )
    assert archived.status_code == 409
    assert client.post(
        f"/api/v1/academic-sessions/{session['id']}/archive",
        headers=env["admin_headers"],
    ).status_code == 200

    other_campus = create_campus(client, other["admin_headers"], "Other campus")
    assert client.post(
        f"/api/v1/campuses/{other_campus['id']}/archive",
        headers=env["admin_headers"],
    ).status_code == 404


def test_bulk_enrollment_is_idempotent_and_scoped(client, db):
    env = setup_school(client, "bulk")
    session = create_session(client, env["admin_headers"])

    assert client.post(
        "/api/v1/enrollments",
        headers=env["admin_headers"],
        json={
            "student_id": env["first"]["id"],
            "class_id": env["class"]["id"],
            "academic_session_id": session["id"],
        },
    ).status_code == 200
    duplicate = client.post(
        "/api/v1/enrollments/bulk",
        headers=env["admin_headers"],
        json={
            "class_id": env["class"]["id"],
            "academic_session_id": session["id"],
            "student_ids": [env["first"]["id"], env["second"]["id"], "missing-id"],
        },
    )
    assert duplicate.status_code == 200, duplicate.text
    assert duplicate.json()["created"] == 1
    assert duplicate.json()["skipped"] == 2
    assert duplicate.json()["enrollments"][0]["student_name"] == "Structure Student Two"
    assert duplicate.json()["enrollments"][0]["class_label"] == "Grade 1 · A"

    again = client.post(
        "/api/v1/enrollments/bulk",
        headers=env["admin_headers"],
        json={
            "class_id": env["class"]["id"],
            "academic_session_id": session["id"],
            "student_ids": [env["first"]["id"], env["second"]["id"]],
        },
    )
    assert again.status_code == 200
    assert again.json()["created"] == 0
    assert again.json()["skipped"] == 2

    staff_rows = client.get("/api/v1/enrollments", headers=env["teacher_headers"]).json()
    assert len(staff_rows) == 2
    assert {row["status"] for row in staff_rows} == {"active"}
    assert client.post(
        "/api/v1/enrollments",
        headers=env["teacher_headers"],
        json={
            "student_id": env["first"]["id"],
            "class_id": env["class"]["id"],
            "academic_session_id": session["id"],
        },
    ).status_code == 403

    parent_view = client.get(
        f"/api/v1/students/{env['first']['id']}/enrollments",
        headers=env["parent_headers"],
    )
    assert parent_view.status_code == 200, parent_view.text
    assert len(parent_view.json()) == 1
    assert parent_view.json()[0]["academic_session_name"] == "2026-2027"
    assert client.get(
        f"/api/v1/students/{env['first']['id']}/enrollments",
        headers=env["student_headers"],
    ).status_code == 403
    assert client.get(
        f"/api/v1/students/{env['second']['id']}/enrollments",
        headers=env["student_headers"],
    ).status_code == 200
    assert client.get("/api/v1/enrollments").status_code == 401
    assert client.get(
        "/api/v1/enrollments", headers=env["parent_headers"]
    ).status_code == 403


def test_enrollment_withdrawal_and_archived_session_rules(client, db):
    env = setup_school(client, "withdraw")
    other = setup_school(client, "withdraw-other")
    session = create_session(client, env["admin_headers"])
    classroom = client.post(
        "/api/v1/classes",
        headers=env["admin_headers"],
        json={"name": "Grade 3", "section": "C", "academic_session_id": session["id"]},
    ).json()

    enrolled = client.post(
        "/api/v1/enrollments",
        headers=env["admin_headers"],
        json={
            "student_id": env["first"]["id"],
            "class_id": classroom["id"],
            "academic_session_id": session["id"],
        },
    )
    assert enrolled.status_code == 200, enrolled.text
    student_rows = client.get("/api/v1/students", headers=env["admin_headers"]).json()
    student = next(row for row in student_rows if row["id"] == env["first"]["id"])
    assert student["class_id"] == classroom["id"]

    assert client.post(
        f"/api/v1/enrollments/{enrolled.json()['id']}/withdraw",
        headers=env["admin_headers"],
    ).status_code == 200
    student_rows = client.get("/api/v1/students", headers=env["admin_headers"]).json()
    student = next(row for row in student_rows if row["id"] == env["first"]["id"])
    assert student["class_id"] is None
    assert client.post(
        f"/api/v1/enrollments/{enrolled.json()['id']}/withdraw",
        headers=env["admin_headers"],
    ).status_code == 409

    re_enrolled = client.post(
        "/api/v1/enrollments",
        headers=env["admin_headers"],
        json={
            "student_id": env["first"]["id"],
            "class_id": classroom["id"],
            "academic_session_id": session["id"],
        },
    )
    assert re_enrolled.status_code == 200, re_enrolled.text
    assert re_enrolled.json()["status"] == "active"
    assert re_enrolled.json()["class_label"] == "Grade 3 · C"
    history = client.get(
        f"/api/v1/enrollments?student_id={env['first']['id']}",
        headers=env["admin_headers"],
    ).json()
    assert len(history) == 1
    student_rows = client.get("/api/v1/students", headers=env["admin_headers"]).json()
    student = next(row for row in student_rows if row["id"] == env["first"]["id"])
    assert student["class_id"] == classroom["id"]

    assert client.post(
        f"/api/v1/academic-sessions/{session['id']}/archive",
        headers=env["admin_headers"],
    ).status_code == 200
    archived_enrollment = client.post(
        "/api/v1/enrollments",
        headers=env["admin_headers"],
        json={
            "student_id": env["second"]["id"],
            "class_id": classroom["id"],
            "academic_session_id": session["id"],
        },
    )
    assert archived_enrollment.status_code == 409

    other_session = create_session(client, other["admin_headers"])
    assert client.post(
        "/api/v1/enrollments",
        headers=env["admin_headers"],
        json={
            "student_id": env["second"]["id"],
            "class_id": classroom["id"],
            "academic_session_id": other_session["id"],
        },
    ).status_code == 404
