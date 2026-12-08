import os
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

TEST_DB = Path(__file__).with_name("test_teacher_workspace.db")
TEST_DB.unlink(missing_ok=True)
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
            "full_name": "Teacher Admin",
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


def create_class(client, admin_headers, name, section):
    response = client.post(
        "/api/v1/classes",
        headers=admin_headers,
        json={"name": name, "section": section},
    )
    assert response.status_code == 200, response.text
    return response.json()


def create_subject(client, admin_headers, class_id, name):
    response = client.post(
        "/api/v1/subjects",
        headers=admin_headers,
        json={"class_id": class_id, "name": name, "code": name[:3].upper()},
    )
    assert response.status_code == 200, response.text
    return response.json()


def create_student(client, admin_headers, admission_number, full_name, class_id):
    response = client.post(
        "/api/v1/students",
        headers=admin_headers,
        json={
            "admission_number": admission_number,
            "full_name": full_name,
            "class_id": class_id,
        },
    )
    assert response.status_code == 200, response.text
    return response.json()


def assign(client, admin_headers, teacher_user_id, class_id, subject_id=None):
    return client.post(
        "/api/v1/teacher-assignments",
        headers=admin_headers,
        json={
            "teacher_user_id": teacher_user_id,
            "class_id": class_id,
            "subject_id": subject_id,
        },
    )


def setup_school(client, db, suffix):
    school = register(client, f"teacher-{suffix}@example.com", f"Teacher School {suffix}")
    admin_headers = headers(school["access_token"], school["tenant_id"])
    teacher = create_user(
        client, admin_headers, f"teacher-a-{suffix}@example.com", "teacher", "Teacher Alpha"
    )
    other_teacher = create_user(
        client,
        admin_headers,
        f"teacher-b-{suffix}@example.com",
        "teacher",
        "Teacher Beta",
    )
    principal = create_user(
        client, admin_headers, f"teacher-principal-{suffix}@example.com", "teacher", "Head"
    )
    principal_membership = db.query(Membership).filter_by(
        tenant_id=school["tenant_id"], user_id=principal["id"]
    ).first()
    principal_membership.role = "principal"
    db.commit()
    parent = create_user(
        client, admin_headers, f"teacher-parent-{suffix}@example.com", "parent", "Parent"
    )
    student_user = create_user(
        client, admin_headers, f"teacher-student-{suffix}@example.com", "student", "Student"
    )
    classroom = create_class(client, admin_headers, "Grade 7", "A")
    other_class = create_class(client, admin_headers, "Grade 8", "B")
    subject = create_subject(client, admin_headers, classroom["id"], "Math")
    other_subject = create_subject(client, admin_headers, other_class["id"], "Science")
    student = create_student(
        client, admin_headers, f"TW-{suffix.upper()}-001", "Child One", classroom["id"]
    )
    other_student = create_student(
        client, admin_headers, f"TW-{suffix.upper()}-002", "Child Two", other_class["id"]
    )
    return {
        "school": school,
        "admin_headers": admin_headers,
        "teacher": teacher,
        "other_teacher": other_teacher,
        "principal": principal,
        "parent": parent,
        "student_user": student_user,
        "teacher_headers": headers(create_access_token(teacher["id"]), school["tenant_id"]),
        "other_teacher_headers": headers(
            create_access_token(other_teacher["id"]), school["tenant_id"]
        ),
        "principal_headers": headers(
            create_access_token(principal["id"]), school["tenant_id"]
        ),
        "parent_headers": headers(create_access_token(parent["id"]), school["tenant_id"]),
        "student_headers": headers(
            create_access_token(student_user["id"]), school["tenant_id"]
        ),
        "class": classroom,
        "other_class": other_class,
        "subject": subject,
        "other_subject": other_subject,
        "student": student,
        "other_student": other_student,
    }


def test_teacher_assignment_lifecycle_and_roles(client, db):
    env = setup_school(client, db, "lifecycle")

    created = assign(
        client,
        env["admin_headers"],
        env["teacher"]["id"],
        env["class"]["id"],
        env["subject"]["id"],
    )
    assert created.status_code == 200, created.text
    body = created.json()
    assert body["teacher_user_id"] == env["teacher"]["id"]
    assert body["class_label"] == "Grade 7 · A"
    assert body["subject_name"] == "Math"
    assert body["status"] == "active"
    assignment_id = body["id"]

    assert assign(
        client,
        env["admin_headers"],
        env["teacher"]["id"],
        env["class"]["id"],
        env["subject"]["id"],
    ).status_code == 409

    assert assign(
        client,
        env["principal_headers"],
        env["teacher"]["id"],
        env["class"]["id"],
        None,
    ).status_code == 403
    assert assign(
        client,
        env["teacher_headers"],
        env["teacher"]["id"],
        env["class"]["id"],
        None,
    ).status_code == 403
    assert assign(
        client,
        env["admin_headers"],
        "missing-teacher-id",
        env["class"]["id"],
        None,
    ).status_code == 404

    archived = client.post(
        f"/api/v1/teacher-assignments/{assignment_id}/archive",
        headers=env["admin_headers"],
    )
    assert archived.status_code == 200
    assert archived.json()["status"] == "archived"
    assert client.post(
        f"/api/v1/teacher-assignments/{assignment_id}/archive",
        headers=env["admin_headers"],
    ).status_code == 409

    reactivated = assign(
        client,
        env["admin_headers"],
        env["teacher"]["id"],
        env["class"]["id"],
        env["subject"]["id"],
    )
    assert reactivated.status_code == 200, reactivated.text
    assert reactivated.json()["id"] == assignment_id
    assert reactivated.json()["status"] == "active"

    mismatch = assign(
        client,
        env["admin_headers"],
        env["other_teacher"]["id"],
        env["other_class"]["id"],
        env["subject"]["id"],
    )
    assert mismatch.status_code == 422, mismatch.text


def test_teacher_workspace_scoping_and_isolation(client, db):
    env = setup_school(client, db, "workspace")
    other = setup_school(client, db, "workspace-other")

    created = assign(
        client,
        env["admin_headers"],
        env["teacher"]["id"],
        env["class"]["id"],
        env["subject"]["id"],
    )
    assert created.status_code == 200, created.text

    own = client.get("/api/v1/teacher-workspace", headers=env["teacher_headers"])
    assert own.status_code == 200, own.text
    body = own.json()
    assert body["teacher"]["email"] == "teacher-a-workspace@example.com"
    assert body["stats"]["assigned_classes"] == 1
    assert body["stats"]["students"] == 1
    assert [row["id"] for row in body["classes"]] == [env["class"]["id"]]
    assert body["classes"][0]["subjects"] == ["Math"]
    assert [row["full_name"] for row in body["classes"][0]["students"]] == ["Child One"]

    empty = client.get("/api/v1/teacher-workspace", headers=env["other_teacher_headers"])
    assert empty.status_code == 200
    assert empty.json()["classes"] == []
    assert empty.json()["stats"]["assigned_classes"] == 0

    assert client.get(
        "/api/v1/teacher-workspace", headers=env["admin_headers"]
    ).status_code == 422
    admin_view = client.get(
        f"/api/v1/teacher-workspace?teacher_user_id={env['teacher']['id']}",
        headers=env["admin_headers"],
    )
    assert admin_view.status_code == 200
    assert admin_view.json()["stats"]["students"] == 1
    principal_view = client.get(
        f"/api/v1/teacher-workspace?teacher_user_id={env['teacher']['id']}",
        headers=env["principal_headers"],
    )
    assert principal_view.status_code == 200

    assert client.get(
        "/api/v1/teacher-workspace", headers=env["parent_headers"]
    ).status_code == 403
    assert client.get(
        "/api/v1/teacher-workspace", headers=env["student_headers"]
    ).status_code == 403
    assert client.get(
        f"/api/v1/teacher-workspace?teacher_user_id={env['teacher']['id']}",
        headers=other["admin_headers"],
    ).status_code == 404

    other_teacher_view = client.get(
        f"/api/v1/teacher-workspace?teacher_user_id={env['teacher']['id']}",
        headers=other["admin_headers"],
    )
    assert other_teacher_view.status_code == 404


def test_teacher_assignment_visibility_filters(client, db):
    env = setup_school(client, db, "filters")
    first = assign(
        client,
        env["admin_headers"],
        env["teacher"]["id"],
        env["class"]["id"],
        env["subject"]["id"],
    )
    assert first.status_code == 200, first.text
    second = assign(
        client,
        env["admin_headers"],
        env["other_teacher"]["id"],
        env["other_class"]["id"],
        env["other_subject"]["id"],
    )
    assert second.status_code == 200, second.text

    admin_rows = client.get("/api/v1/teacher-assignments", headers=env["admin_headers"])
    assert admin_rows.status_code == 200
    assert len(admin_rows.json()) == 2

    teacher_rows = client.get(
        "/api/v1/teacher-assignments", headers=env["teacher_headers"]
    )
    assert teacher_rows.status_code == 200
    assert [row["id"] for row in teacher_rows.json()] == [first.json()["id"]]

    by_class = client.get(
        f"/api/v1/teacher-assignments?class_id={env['other_class']['id']}",
        headers=env["admin_headers"],
    )
    assert by_class.status_code == 200
    assert [row["teacher_name"] for row in by_class.json()] == ["Teacher Beta"]

    assert client.post(
        f"/api/v1/teacher-assignments/{first.json()['id']}/archive",
        headers=env["admin_headers"],
    ).status_code == 200
    active_only = client.get(
        "/api/v1/teacher-assignments", headers=env["admin_headers"]
    )
    assert len(active_only.json()) == 1
    with_archived = client.get(
        "/api/v1/teacher-assignments?include_archived=true",
        headers=env["admin_headers"],
    )
    assert len(with_archived.json()) == 2

    assert client.get(
        "/api/v1/teacher-assignments", headers=env["parent_headers"]
    ).status_code == 403
    assert client.get(
        "/api/v1/teacher-assignments", headers=env["student_headers"]
    ).status_code == 403
