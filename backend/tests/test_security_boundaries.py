import os
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.pool import StaticPool
from sqlalchemy.orm import sessionmaker

TEST_DB = Path(__file__).with_name("test.db")
TEST_DB.unlink(missing_ok=True)
os.environ["DATABASE_URL"] = "sqlite:///:memory:"

from app.database import Base, get_db
from app.main import app, create_app
from app.models.models import Tenant, User, Membership, Student
from app.core.security import create_access_token, hash_password
from app.core.rate_limit import AUTH_RATE_LIMITS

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
        "full_name": "Test Administrator",
        "school_name": school,
    })
    assert response.status_code == 200
    return response.json()


def login(client, email):
    response = client.post(
        "/api/v1/auth/login",
        data={"username": email, "password": "SecurePassword123!"},
    )
    assert response.status_code == 200
    return response.json()


def auth_headers(token, tenant_id):
    return {"Authorization": f"Bearer {token}", "X-Tenant-Id": tenant_id}


def test_cross_tenant_student_is_denied(client, db):
    school_a = register(client, "a@example.com", "School A")
    school_b = register(client, "b@example.com", "School B")

    student = Student(
        tenant_id=school_b["tenant_id"],
        admission_number="B-001",
        full_name="Cross Tenant Student",
    )
    db.add(student)
    db.commit()

    response = client.get(
        "/api/v1/students",
        headers=auth_headers(school_a["access_token"], school_b["tenant_id"]),
    )
    assert response.status_code == 403


def test_production_app_disables_openapi_and_documentation(client):
    production_client = TestClient(create_app("production"))
    for path in ("/api/docs", "/api/redoc", "/api/openapi.json"):
        assert production_client.get(path).status_code == 404


def test_authentication_routes_are_rate_limited_per_client_ip(client):
    register_limit, _ = AUTH_RATE_LIMITS["register"]
    register_headers = {"X-Forwarded-For": "203.0.113.42"}
    for index in range(register_limit):
        response = client.post(
            "/api/v1/auth/register",
            headers=register_headers,
            json={
                "email": f"rate-limited-{index}@example.com",
                "password": "SecurePassword123!",
                "full_name": "Rate Limited User",
                "school_name": f"Rate Limited School {index}",
            },
        )
        assert response.status_code == 200
    blocked_register = client.post(
        "/api/v1/auth/register",
        headers=register_headers,
        json={
            "email": "rate-limited-extra@example.com",
            "password": "SecurePassword123!",
            "full_name": "Rate Limited User",
            "school_name": "Rate Limited Extra School",
        },
    )
    assert blocked_register.status_code == 429
    assert int(blocked_register.headers["Retry-After"]) > 0

    login_limit, _ = AUTH_RATE_LIMITS["login"]
    login_headers = {"X-Forwarded-For": "203.0.113.43"}
    for _ in range(login_limit):
        response = client.post(
            "/api/v1/auth/login",
            headers=login_headers,
            data={"username": "missing@example.com", "password": "wrong"},
        )
        assert response.status_code == 401
    blocked_login = client.post(
        "/api/v1/auth/login",
        headers=login_headers,
        data={"username": "missing@example.com", "password": "wrong"},
    )
    assert blocked_login.status_code == 429
    assert client.post(
        "/api/v1/auth/login",
        headers={"X-Forwarded-For": "203.0.113.44"},
        data={"username": "missing@example.com", "password": "wrong"},
    ).status_code == 401


def test_tenant_resources_and_conversation_membership_are_isolated(client, db):
    school_a = register(client, "admin-a@example.com", "School A")
    school_b = register(client, "admin-b@example.com", "School B")
    headers_a = auth_headers(school_a["access_token"], school_a["tenant_id"])
    headers_b = auth_headers(school_b["access_token"], school_b["tenant_id"])

    class_a = client.post(
        "/api/v1/classes",
        headers=headers_a,
        json={"name": "Class A", "section": "A"},
    )
    class_b = client.post(
        "/api/v1/classes",
        headers=headers_b,
        json={"name": "Class B", "section": "B"},
    )
    assert class_a.status_code == 200
    assert class_b.status_code == 200
    assert {row["name"] for row in client.get("/api/v1/classes", headers=headers_a).json()} == {"Class A"}
    assert {row["name"] for row in client.get("/api/v1/classes", headers=headers_b).json()} == {"Class B"}

    student_a = client.post(
        "/api/v1/students",
        headers=headers_a,
        json={"admission_number": "A-001", "full_name": "Student A"},
    )
    student_b = client.post(
        "/api/v1/students",
        headers=headers_b,
        json={"admission_number": "B-001", "full_name": "Student B"},
    )
    assert student_a.status_code == 200
    assert student_b.status_code == 200
    assert {row["full_name"] for row in client.get("/api/v1/students", headers=headers_a).json()} == {"Student A"}
    assert {row["full_name"] for row in client.get("/api/v1/students", headers=headers_b).json()} == {"Student B"}
    assert client.get(
        f"/api/v1/students/{student_a.json()['id']}/timeline",
        headers=headers_b,
    ).status_code == 404

    conversation_a = client.post(
        "/api/v1/chat/conversations",
        headers=headers_a,
        json={"title": "Conversation A"},
    )
    conversation_b = client.post(
        "/api/v1/chat/conversations",
        headers=headers_b,
        json={"title": "Conversation B"},
    )
    assert conversation_a.status_code == 200
    assert conversation_b.status_code == 200
    conversation_a_id = conversation_a.json()["id"]
    conversation_b_id = conversation_b.json()["id"]
    assert {row["id"] for row in client.get(
        "/api/v1/chat/conversations", headers=headers_a
    ).json()} == {conversation_a_id}
    assert {row["id"] for row in client.get(
        "/api/v1/chat/conversations", headers=headers_b
    ).json()} == {conversation_b_id}

    assert client.post(
        f"/api/v1/chat/conversations/{conversation_a_id}/messages",
        headers=headers_a,
        json={"content": "School A message"},
    ).status_code == 200
    for method, path, kwargs in (
        ("get", f"/api/v1/chat/conversations/{conversation_a_id}/messages", {}),
        (
            "post",
            f"/api/v1/chat/conversations/{conversation_a_id}/messages",
            {"json": {"content": "Unauthorized message"}},
        ),
    ):
        assert getattr(client, method)(path, headers=headers_b, **kwargs).status_code == 403
        assert getattr(client, method)(path, headers=headers_a, **kwargs).status_code != 403

    same_school_nonmember = User(
        email="nonmember@example.com",
        full_name="Conversation Non-member",
        password_hash=hash_password("SecurePassword123!"),
    )
    db.add(same_school_nonmember)
    db.flush()
    db.add(Membership(tenant_id=school_a["tenant_id"], user_id=same_school_nonmember.id))
    db.commit()
    nonmember_headers = auth_headers(
        create_access_token(same_school_nonmember.id),
        school_a["tenant_id"],
    )
    assert client.get(
        f"/api/v1/chat/conversations/{conversation_a_id}/messages",
        headers=nonmember_headers,
    ).status_code == 403
    assert client.post(
        f"/api/v1/chat/conversations/{conversation_a_id}/messages",
        headers=nonmember_headers,
        json={"content": "Non-member message"},
    ).status_code == 403


def test_school_admin_can_create_only_supported_roles_in_own_school(client, db):
    school_a = register(client, "onboarding-admin@example.com", "Onboarding School")
    school_b = register(client, "other-admin@example.com", "Other Onboarding School")
    headers_a = auth_headers(school_a["access_token"], school_a["tenant_id"])
    headers_b = auth_headers(school_b["access_token"], school_b["tenant_id"])

    roles = ("teacher", "parent", "student", "accountant", "receptionist")
    created_users = []
    for role in roles:
        response = client.post(
            "/api/v1/users",
            headers=headers_a,
            json={
                "email": f"new-{role}@example.com",
                "password": "SecurePassword123!",
                "full_name": f"New {role.title()}",
                "role": role,
            },
        )
        assert response.status_code == 200
        assert "password" not in response.json()
        assert response.json()["tenant_id"] == school_a["tenant_id"]
        assert response.json()["role"] == role
        created_users.append(db.query(User).filter_by(email=f"new-{role}@example.com").one())

    from app.modules.upgrade_models import Role, UserRole

    for user, role_name in zip(created_users, roles):
        membership = db.query(Membership).filter_by(
            tenant_id=school_a["tenant_id"],
            user_id=user.id,
        ).one()
        assert membership.role == role_name
        assigned_role = db.query(Role).filter_by(
            tenant_id=school_a["tenant_id"],
            name=role_name,
        ).one()
        assert db.query(UserRole).filter_by(
            tenant_id=school_a["tenant_id"],
            user_id=user.id,
            role_id=assigned_role.id,
        ).one()

    assert client.post(
        "/api/v1/users",
        headers=headers_a,
        json={
            "email": "new-teacher@example.com",
            "password": "SecurePassword123!",
            "full_name": "Duplicate User",
            "role": "teacher",
        },
    ).status_code == 409
    assert client.post(
        "/api/v1/users",
        headers=headers_b,
        json={
            "email": "cross-tenant@example.com",
            "password": "SecurePassword123!",
            "full_name": "Cross Tenant User",
            "role": "teacher",
        },
    ).status_code == 200
    assert client.post(
        "/api/v1/users",
        headers=auth_headers(school_b["access_token"], school_a["tenant_id"]),
        json={
            "email": "tenant-switch-attempt@example.com",
            "password": "SecurePassword123!",
            "full_name": "Unauthorized User",
            "role": "teacher",
        },
    ).status_code == 403

    non_admin = User(
        email="teacher-admin-denied@example.com",
        full_name="Teacher User",
        password_hash=hash_password("SecurePassword123!"),
    )
    db.add(non_admin)
    db.flush()
    db.add(Membership(
        tenant_id=school_a["tenant_id"],
        user_id=non_admin.id,
        role="teacher",
    ))
    db.commit()
    assert client.post(
        "/api/v1/users",
        headers=auth_headers(create_access_token(non_admin.id), school_a["tenant_id"]),
        json={
            "email": "teacher-created@example.com",
            "password": "SecurePassword123!",
            "full_name": "Should Not Be Created",
            "role": "teacher",
        },
    ).status_code == 403


def test_only_conversation_creator_can_add_active_same_school_members(client, db):
    school_a = register(client, "creator@example.com", "Creator School")
    school_b = register(client, "other-school@example.com", "Other School")
    conversation = client.post(
        "/api/v1/chat/conversations",
        headers=auth_headers(school_a["access_token"], school_a["tenant_id"]),
        json={"title": "Private conversation"},
    ).json()

    member = User(
        email="school-member@example.com",
        full_name="School Member",
        password_hash=hash_password("SecurePassword123!"),
    )
    db.add(member)
    db.flush()
    db.add(Membership(tenant_id=school_a["tenant_id"], user_id=member.id))
    db.commit()
    member_headers = auth_headers(
        create_access_token(member.id),
        school_a["tenant_id"],
    )

    add_path = f"/api/v1/chat/conversations/{conversation['id']}/members"
    add_member = client.post(
        add_path,
        headers=auth_headers(school_a["access_token"], school_a["tenant_id"]),
        json={"user_id": member.id},
    )
    assert add_member.status_code == 200
    assert add_member.json()["user_id"] == member.id
    assert client.post(
        add_path,
        headers=auth_headers(school_a["access_token"], school_a["tenant_id"]),
        json={"user_id": member.id},
    ).status_code == 409
    assert client.get(
        f"/api/v1/chat/conversations/{conversation['id']}/messages",
        headers=member_headers,
    ).status_code == 200

    other_school_user_id = db.query(User).filter_by(email="other-school@example.com").one().id
    assert client.post(
        add_path,
        headers=auth_headers(school_a["access_token"], school_a["tenant_id"]),
        json={"user_id": other_school_user_id},
    ).status_code == 404
    assert client.post(
        add_path,
        headers=member_headers,
        json={"user_id": other_school_user_id},
    ).status_code == 403


def test_suggestion_vote_is_unique(client, db):
    account = register(client, "parent@example.com", "Vote School")
    headers = auth_headers(account["access_token"], account["tenant_id"])
    created = client.post(
        "/api/v1/suggestions",
        headers=headers,
        json={
            "category": "Facilities",
            "title": "Library",
            "description": "Improve the library",
            "anonymous": False,
        },
    )
    assert created.status_code == 200
    from app.modules.upgrade_models import Suggestion

    suggestion = db.query(Suggestion).filter(
        Suggestion.id == created.json()["id"]
    ).first()
    suggestion.published = True
    db.commit()

    first = client.post(
        f"/api/v1/suggestions/{suggestion.id}/vote",
        headers=headers,
    )
    second = client.post(
        f"/api/v1/suggestions/{suggestion.id}/vote",
        headers=headers,
    )
    assert first.status_code == 200
    assert second.status_code == 409


def create_school_user(client, headers, email, full_name, role):
    response = client.post(
        "/api/v1/users",
        headers=headers,
        json={
            "email": email,
            "password": "SecurePassword123!",
            "full_name": full_name,
            "role": role,
        },
    )
    assert response.status_code == 200
    return response.json()


def create_class(client, headers, name="Class 1", section="A"):
    response = client.post(
        "/api/v1/classes",
        headers=headers,
        json={"name": name, "section": section},
    )
    assert response.status_code == 200
    return response.json()


def create_attendance_student(client, headers, admission_number, full_name, class_id, user_id=None):
    response = client.post(
        "/api/v1/students",
        headers=headers,
        json={
            "admission_number": admission_number,
            "full_name": full_name,
            "class_id": class_id,
            "user_id": user_id,
        },
    )
    assert response.status_code == 200
    return response.json()


def test_bulk_attendance_is_tenant_scoped_and_upserts_daily_records(client, db):
    school_a = register(client, "attendance-admin-a@example.com", "Attendance A")
    school_b = register(client, "attendance-admin-b@example.com", "Attendance B")
    headers_a = auth_headers(school_a["access_token"], school_a["tenant_id"])
    headers_b = auth_headers(school_b["access_token"], school_b["tenant_id"])

    class_a = create_class(client, headers_a)
    class_b = create_class(client, headers_b, name="Class 2")
    student_a = create_attendance_student(
        client, headers_a, "A-ATT-1", "Attendance Student A", class_a["id"]
    )
    student_b = create_attendance_student(
        client, headers_b, "B-ATT-1", "Attendance Student B", class_b["id"]
    )
    teacher = create_school_user(
        client, headers_a, "attendance-teacher@example.com", "Attendance Teacher", "teacher"
    )
    teacher_headers = auth_headers(
        create_access_token(teacher["id"]),
        school_a["tenant_id"],
    )

    payload = {
        "attendance_date": "2026-11-30",
        "records": [
            {"student_id": student_a["id"], "status": "present"},
        ],
    }
    marked = client.post(
        f"/api/v1/attendance/classes/{class_a['id']}",
        headers=teacher_headers,
        json=payload,
    )
    assert marked.status_code == 200
    assert marked.json()["records"][0]["status"] == "present"

    edited = client.post(
        f"/api/v1/attendance/classes/{class_a['id']}",
        headers=teacher_headers,
        json={
            **payload,
            "records": [{"student_id": student_a["id"], "status": "late", "note": "Bus delay"}],
        },
    )
    assert edited.status_code == 200
    assert edited.json()["records"][0]["status"] == "late"

    class_view = client.get(
        f"/api/v1/attendance/classes/{class_a['id']}",
        headers=headers_a,
        params={"attendance_date": "2026-11-30"},
    )
    assert class_view.status_code == 200
    assert class_view.json()["students"] == [{
        "student_id": student_a["id"],
        "full_name": "Attendance Student A",
        "admission_number": "A-ATT-1",
        "status": "late",
        "note": "Bus delay",
        "record_id": edited.json()["records"][0]["id"],
    }]
    history = client.get(
        f"/api/v1/attendance/students/{student_a['id']}",
        headers=headers_a,
    )
    assert history.status_code == 200
    assert len(history.json()) == 1
    summary = client.get(
        f"/api/v1/attendance/students/{student_a['id']}/summary",
        headers=headers_a,
        params={"month": "2026-11"},
    )
    assert summary.status_code == 200
    assert summary.json()["late"] == 1
    assert summary.json()["attendance_rate"] == 100.0
    legacy_mark = client.post(
        "/api/v1/attendance",
        headers=teacher_headers,
        json={
            "student_id": student_a["id"],
            "class_id": class_a["id"],
            "attendance_date": "2026-12-01",
            "status": "present",
        },
    )
    assert legacy_mark.status_code == 200
    assert client.post(
        "/api/v1/attendance",
        headers=teacher_headers,
        json={
            "student_id": student_a["id"],
            "class_id": class_b["id"],
            "attendance_date": "2026-12-02",
            "status": "present",
        },
    ).status_code == 404

    for method, url, kwargs in (
        ("get", f"/api/v1/attendance/classes/{class_b['id']}", {"params": {"attendance_date": "2026-11-30"}}),
        ("post", f"/api/v1/attendance/classes/{class_b['id']}", {"json": payload}),
        ("get", f"/api/v1/attendance/students/{student_b['id']}", {}),
    ):
        assert getattr(client, method)(url, headers=headers_a, **kwargs).status_code == 404

    assert client.post(
        f"/api/v1/attendance/classes/{class_a['id']}",
        headers=teacher_headers,
        json={
            "attendance_date": "2026-11-30",
            "records": [
                {"student_id": student_a["id"], "status": "present"},
                {"student_id": student_a["id"], "status": "absent"},
            ],
        },
    ).status_code == 422


def test_parent_and_student_can_read_only_their_own_attendance(client, db):
    school = register(client, "attendance-family-admin@example.com", "Attendance Family")
    admin_headers = auth_headers(school["access_token"], school["tenant_id"])
    school_class = create_class(client, admin_headers)
    parent = create_school_user(
        client, admin_headers, "attendance-parent@example.com", "Attendance Parent", "parent"
    )
    student_user = create_school_user(
        client, admin_headers, "attendance-student@example.com", "Attendance Login", "student"
    )
    linked_student = create_attendance_student(
        client, admin_headers, "F-ATT-1", "Linked Student", school_class["id"], student_user["id"]
    )
    other_student = create_attendance_student(
        client, admin_headers, "F-ATT-2", "Other Student", school_class["id"]
    )

    link = client.post(
        "/api/v1/parent-links",
        headers=admin_headers,
        json={
            "parent_user_id": parent["id"],
            "student_id": linked_student["id"],
            "relationship_label": "guardian",
        },
    )
    assert link.status_code == 200
    assert client.post(
        f"/api/v1/parent-links/{link.json()['id']}/approve",
        headers=admin_headers,
    ).status_code == 200

    marked = client.post(
        f"/api/v1/attendance/classes/{school_class['id']}",
        headers=admin_headers,
        json={
            "attendance_date": "2026-11-30",
            "records": [
                {"student_id": linked_student["id"], "status": "present"},
                {"student_id": other_student["id"], "status": "absent"},
            ],
        },
    )
    assert marked.status_code == 200

    parent_headers = auth_headers(create_access_token(parent["id"]), school["tenant_id"])
    parent_view = client.get(
        "/api/v1/attendance/my",
        headers=parent_headers,
        params={"month": "2026-11"},
    )
    assert parent_view.status_code == 200
    assert [row["student_id"] for row in parent_view.json()["students"]] == [linked_student["id"]]
    assert client.get(
        f"/api/v1/attendance/students/{other_student['id']}",
        headers=parent_headers,
    ).status_code == 403
    assert client.post(
        f"/api/v1/attendance/classes/{school_class['id']}",
        headers=parent_headers,
        json={
            "attendance_date": "2026-12-01",
            "records": [{"student_id": linked_student["id"], "status": "absent"}],
        },
    ).status_code == 403

    student_headers = auth_headers(
        create_access_token(student_user["id"]),
        school["tenant_id"],
    )
    own_summary = client.get(
        f"/api/v1/attendance/students/{linked_student['id']}/summary",
        headers=student_headers,
        params={"month": "2026-11"},
    )
    assert own_summary.status_code == 200
    assert own_summary.json()["present"] == 1
    assert [row["student_id"] for row in client.get(
        "/api/v1/attendance/my",
        headers=student_headers,
        params={"month": "2026-11"},
    ).json()["students"]] == [linked_student["id"]]
    assert client.get(
        f"/api/v1/attendance/students/{other_student['id']}",
        headers=student_headers,
    ).status_code == 403


def test_students_list_is_scoped_and_shows_class_label(client, db):
    school = register(client, "roster@example.com", "Roster School")
    admin_headers = auth_headers(school["access_token"], school["tenant_id"])
    school_class = client.post(
        "/api/v1/classes",
        headers=admin_headers,
        json={"name": "Grade 4", "section": "B"},
    ).json()
    first = client.post(
        "/api/v1/students",
        headers=admin_headers,
        json={
            "admission_number": "R-001",
            "full_name": "Linked Child",
            "class_id": school_class["id"],
        },
    ).json()
    second = client.post(
        "/api/v1/students",
        headers=admin_headers,
        json={
            "admission_number": "R-002",
            "full_name": "Other Child",
            "class_id": school_class["id"],
        },
    ).json()
    parent = client.post(
        "/api/v1/users",
        headers=admin_headers,
        json={
            "email": "roster-parent@example.com",
            "password": "SecurePassword123!",
            "full_name": "Roster Parent",
            "role": "parent",
        },
    ).json()
    link = client.post(
        "/api/v1/parent-links",
        headers=admin_headers,
        json={"parent_user_id": parent["id"], "student_id": first["id"]},
    ).json()
    assert client.post(
        f"/api/v1/parent-links/{link['id']}/approve",
        headers=admin_headers,
    ).status_code == 200

    admin_rows = client.get("/api/v1/students", headers=admin_headers).json()
    assert len(admin_rows) == 2
    assert {row["class_name"] for row in admin_rows} == {"Grade 4 · B"}

    parent_headers = auth_headers(create_access_token(parent["id"]), school["tenant_id"])
    parent_rows = client.get("/api/v1/students", headers=parent_headers).json()
    assert [row["full_name"] for row in parent_rows] == ["Linked Child"]
    assert parent_rows[0]["class_name"] == "Grade 4 · B"
    assert second["id"] not in {row["id"] for row in parent_rows}
