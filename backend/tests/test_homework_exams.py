import os
from datetime import date
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.pool import StaticPool
from sqlalchemy.orm import sessionmaker

TEST_DB = Path(__file__).with_name("test_homework_exams.db")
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
    response = client.post("/api/v1/auth/register", json={
        "email": email,
        "password": "SecurePassword123!",
        "full_name": "Academic Admin",
        "school_name": school,
    })
    assert response.status_code == 200, response.text
    return response.json()


def headers(token, tenant_id):
    return {"Authorization": f"Bearer {token}", "X-Tenant-Id": tenant_id}


def create_user(client, admin_headers, email, role, full_name=None):
    response = client.post("/api/v1/users", headers=admin_headers, json={
        "email": email,
        "password": "SecurePassword123!",
        "full_name": full_name or f"Academic {role.title()}",
        "role": role,
    })
    assert response.status_code == 200, response.text
    return response.json()


def create_class(client, admin_headers, name="Academic Class", section="A"):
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


def setup_school(client, suffix):
    school = register(client, f"academic-{suffix}@example.com", f"Academic School {suffix}")
    admin_headers = headers(school["access_token"], school["tenant_id"])
    school_class = create_class(client, admin_headers)
    teacher = create_user(client, admin_headers, f"academic-teacher-{suffix}@example.com", "teacher")
    parent = create_user(client, admin_headers, f"academic-parent-{suffix}@example.com", "parent")
    student = create_student(
        client, admin_headers, f"AC-{suffix.upper()}-001", "Academic Student", school_class["id"]
    )
    link_parent(client, admin_headers, parent["id"], student["id"])
    return {
        "school": school,
        "admin_headers": admin_headers,
        "teacher_headers": headers(create_access_token(teacher["id"]), school["tenant_id"]),
        "parent_headers": headers(create_access_token(parent["id"]), school["tenant_id"]),
        "teacher": teacher,
        "parent": parent,
        "student": student,
        "class": school_class,
    }


def create_subject(client, admin_headers, class_id, name="Mathematics", code="MATH"):
    return client.post("/api/v1/subjects", headers=admin_headers, json={
        "class_id": class_id,
        "name": name,
        "code": code,
    })


def create_homework(client, teacher_headers, class_id, subject_id, title="Fractions worksheet"):
    return client.post("/api/v1/homework", headers=teacher_headers, json={
        "class_id": class_id,
        "subject_id": subject_id,
        "title": title,
        "description": "Complete exercises 1 to 10.",
        "due_date": date.today().isoformat(),
    })


def create_exam(client, teacher_headers, class_id, subject_id, title="Midterm", total_marks=100):
    return client.post("/api/v1/exams", headers=teacher_headers, json={
        "class_id": class_id,
        "subject_id": subject_id,
        "title": title,
        "exam_date": date.today().isoformat(),
        "total_marks": total_marks,
    })


def test_subject_and_homework_flow_with_tenant_isolation(client, db):
    env = setup_school(client, "hw")
    other = setup_school(client, "hwother")

    subject = create_subject(client, env["admin_headers"], env["class"]["id"])
    assert subject.status_code == 200, subject.text
    subject_id = subject.json()["id"]

    duplicate = create_subject(client, env["admin_headers"], env["class"]["id"])
    assert duplicate.status_code == 409

    teacher_subject = create_subject(client, env["teacher_headers"], env["class"]["id"], "Science", "SCI")
    assert teacher_subject.status_code == 403

    homework = create_homework(client, env["teacher_headers"], env["class"]["id"], subject_id)
    assert homework.status_code == 200, homework.text
    assert homework.json()["submission_count"] == 0

    parent_homework = client.get(
        f"/api/v1/students/{env['student']['id']}/homework",
        headers=env["parent_headers"],
    )
    assert parent_homework.status_code == 200, parent_homework.text
    rows = parent_homework.json()
    assert len(rows) == 1
    assert rows[0]["subject_name"] == "Mathematics"
    assert rows[0]["submission"] is None

    assert client.post("/api/v1/homework", headers=env["parent_headers"], json={
        "class_id": env["class"]["id"],
        "title": "Parent cannot assign",
        "due_date": date.today().isoformat(),
    }).status_code == 403

    cross_tenant = client.get(
        f"/api/v1/students/{env['student']['id']}/homework",
        headers=other["admin_headers"],
    )
    assert cross_tenant.status_code == 404
    other_list = client.get("/api/v1/homework", headers=other["admin_headers"])
    assert other_list.status_code == 200
    assert other_list.json() == []


def test_homework_submission_and_grading(client, db):
    env = setup_school(client, "submit")
    subject = create_subject(client, env["admin_headers"], env["class"]["id"]).json()
    homework = create_homework(
        client, env["teacher_headers"], env["class"]["id"], subject["id"]
    ).json()

    submitted = client.post(
        f"/api/v1/homework/{homework['id']}/submissions",
        headers=env["parent_headers"],
        json={"student_id": env["student"]["id"], "content": "Completed all exercises."},
    )
    assert submitted.status_code == 200, submitted.text
    submission_id = submitted.json()["id"]
    assert submitted.json()["status"] == "submitted"

    resubmitted = client.post(
        f"/api/v1/homework/{homework['id']}/submissions",
        headers=env["parent_headers"],
        json={"student_id": env["student"]["id"], "content": "Updated answers."},
    )
    assert resubmitted.status_code == 200, resubmitted.text
    assert resubmitted.json()["id"] == submission_id
    assert resubmitted.json()["content"] == "Updated answers."

    assert client.post(
        f"/api/v1/homework-submissions/{submission_id}/grade",
        headers=env["parent_headers"],
        json={"grade": "A", "feedback": "Nice work"},
    ).status_code == 403

    graded = client.post(
        f"/api/v1/homework-submissions/{submission_id}/grade",
        headers=env["teacher_headers"],
        json={"grade": "A", "feedback": "Nice work"},
    )
    assert graded.status_code == 200, graded.text
    assert graded.json()["status"] == "graded"
    assert graded.json()["grade"] == "A"

    parent_rows = client.get(
        f"/api/v1/students/{env['student']['id']}/homework",
        headers=env["parent_headers"],
    ).json()
    assert parent_rows[0]["submission"]["grade"] == "A"
    assert parent_rows[0]["submission"]["feedback"] == "Nice work"

    staff_submissions = client.get(
        f"/api/v1/homework/{homework['id']}/submissions",
        headers=env["teacher_headers"],
    )
    assert staff_submissions.status_code == 200
    assert len(staff_submissions.json()) == 1
    assert staff_submissions.json()[0]["student_name"] == "Academic Student"

    unlinked_parent = create_user(
        client, env["admin_headers"], "academic-unlinked@example.com", "parent"
    )
    unlinked_headers = headers(
        create_access_token(unlinked_parent["id"]), env["school"]["tenant_id"]
    )
    forbidden = client.post(
        f"/api/v1/homework/{homework['id']}/submissions",
        headers=unlinked_headers,
        json={"student_id": env["student"]["id"], "content": "Not my child"},
    )
    assert forbidden.status_code == 403


def test_exam_results_publish_and_parent_visibility(client, db):
    env = setup_school(client, "exam")
    subject = create_subject(client, env["admin_headers"], env["class"]["id"]).json()
    exam = create_exam(
        client, env["teacher_headers"], env["class"]["id"], subject["id"]
    )
    assert exam.status_code == 200, exam.text
    exam_id = exam.json()["id"]

    too_many = client.post(
        f"/api/v1/exams/{exam_id}/results",
        headers=env["teacher_headers"],
        json={"records": [{
            "student_id": env["student"]["id"],
            "marks_obtained": 120,
            "grade": "A",
        }]},
    )
    assert too_many.status_code == 422

    recorded = client.post(
        f"/api/v1/exams/{exam_id}/results",
        headers=env["teacher_headers"],
        json={"records": [{
            "student_id": env["student"]["id"],
            "marks_obtained": 85,
            "grade": "A",
            "remarks": "Strong performance",
        }]},
    )
    assert recorded.status_code == 200, recorded.text
    assert recorded.json()[0]["marks_obtained"] == 85

    staff_results = client.get(
        f"/api/v1/exams/{exam_id}/results", headers=env["teacher_headers"]
    )
    assert staff_results.status_code == 200
    assert len(staff_results.json()) == 1
    assert staff_results.json()[0]["student_name"] == "Academic Student"

    before_publish = client.get(
        f"/api/v1/students/{env['student']['id']}/exams",
        headers=env["parent_headers"],
    )
    assert before_publish.status_code == 200
    assert before_publish.json() == []

    published = client.post(
        f"/api/v1/exams/{exam_id}/publish", headers=env["teacher_headers"]
    )
    assert published.status_code == 200, published.text
    assert published.json()["status"] == "published"

    assert client.post(
        f"/api/v1/exams/{exam_id}/publish", headers=env["teacher_headers"]
    ).status_code == 409

    after_publish = client.get(
        f"/api/v1/students/{env['student']['id']}/exams",
        headers=env["parent_headers"],
    )
    assert after_publish.status_code == 200
    rows = after_publish.json()
    assert len(rows) == 1
    assert rows[0]["result"]["marks_obtained"] == 85
    assert rows[0]["result"]["grade"] == "A"

    notifications = client.get("/api/v1/notifications", headers=env["parent_headers"])
    assert notifications.status_code == 200
    assert any(
        row["category"] == "exam"
        for row in notifications.json()["notifications"]
    )


def test_exam_role_and_class_boundaries(client, db):
    env = setup_school(client, "boundary")
    subject = create_subject(client, env["admin_headers"], env["class"]["id"]).json()
    exam = create_exam(
        client, env["teacher_headers"], env["class"]["id"], subject["id"]
    ).json()

    assert client.post("/api/v1/exams", headers=env["parent_headers"], json={
        "class_id": env["class"]["id"],
        "title": "Parent exam",
        "exam_date": date.today().isoformat(),
        "total_marks": 50,
    }).status_code == 403

    assert client.post(
        f"/api/v1/exams/{exam['id']}/results",
        headers=env["parent_headers"],
        json={"records": [{"student_id": env["student"]["id"], "marks_obtained": 10}]},
    ).status_code == 403

    other_class = create_class(client, env["admin_headers"], "Other Class", "B")
    other_student = create_student(
        client, env["admin_headers"], "AC-BOUNDARY-002", "Other Student", other_class["id"]
    )
    mismatch = client.post(
        f"/api/v1/exams/{exam['id']}/results",
        headers=env["teacher_headers"],
        json={"records": [{"student_id": other_student["id"], "marks_obtained": 10}]},
    )
    assert mismatch.status_code == 400


def test_academic_cross_tenant_isolation(client, db):
    first = setup_school(client, "first")
    second = setup_school(client, "second")
    subject = create_subject(client, first["admin_headers"], first["class"]["id"]).json()
    homework = create_homework(
        client, first["teacher_headers"], first["class"]["id"], subject["id"]
    ).json()
    exam = create_exam(
        client, first["teacher_headers"], first["class"]["id"], subject["id"]
    ).json()

    assert client.get(
        f"/api/v1/students/{first['student']['id']}/homework",
        headers=second["admin_headers"],
    ).status_code == 404
    assert client.get(
        f"/api/v1/students/{first['student']['id']}/exams",
        headers=second["admin_headers"],
    ).status_code == 404
    assert client.post(
        f"/api/v1/exams/{exam['id']}/results",
        headers=second["admin_headers"],
        json={"records": [{
            "student_id": second["student"]["id"],
            "marks_obtained": 10,
        }]},
    ).status_code == 404
    assert client.post(
        f"/api/v1/homework/{homework['id']}/submissions",
        headers=second["admin_headers"],
        json={"student_id": second["student"]["id"], "content": "Cross tenant"},
    ).status_code == 404
