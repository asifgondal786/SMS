import re
from fastapi import APIRouter, Depends, HTTPException
from fastapi.security import OAuth2PasswordRequestForm
from sqlalchemy.orm import Session
from sqlalchemy.exc import IntegrityError
from app.database import get_db
from app.models.models import Tenant, User, Membership, Student, SchoolClass, Conversation, ConversationMember, Message
from app.schemas import (
    AttendanceMarkRequest,
    AttendanceSingleMarkRequest,
    ClassCreate,
    ConversationCreate,
    ConversationMemberCreate,
    MessageCreate,
    RegisterRequest,
    SchoolUserCreate,
    StudentCreate,
    StudentOut,
    TokenResponse,
)
from app.core.security import hash_password, verify_password, create_access_token
from app.core.rate_limit import auth_rate_limit
from app.dependencies import current_context
from app.core.authorization import seed_school_roles, ensure_role, require_permission, effective_permissions
from app.modules.upgrade_models import (
    UserRole,
    ParentStudentLink,
    CommunicationRequest,
    Complaint,
    ComplaintHistory,
    Suggestion,
    SuggestionVote,
    AttendanceRecord,
    MeetingSlot,
    MeetingBooking,
    StudentTimelineEvent,
)
from datetime import date, datetime, timezone
import secrets

router = APIRouter(prefix="/api/v1")

def slugify(value: str) -> str:
    base = re.sub(r"[^a-z0-9]+", "-", value.lower()).strip("-") or "school"
    return base[:80]

@router.post(
    "/auth/register",
    response_model=TokenResponse,
    dependencies=[Depends(auth_rate_limit("register"))],
)
def register(payload: RegisterRequest, db: Session = Depends(get_db)):
    if db.query(User).filter(User.email == payload.email.lower()).first():
        raise HTTPException(409, "Email already registered")
    slug = slugify(payload.school_name)
    if db.query(Tenant).filter(Tenant.slug == slug).first():
        slug = f"{slug}-{abs(hash(payload.email)) % 100000}"
    tenant = Tenant(name=payload.school_name, slug=slug)
    user = User(email=payload.email.lower(), full_name=payload.full_name, password_hash=hash_password(payload.password))
    db.add_all([tenant, user])
    db.flush()
    db.add(Membership(tenant_id=tenant.id, user_id=user.id, role="school_admin"))
    admin_role = seed_school_roles(db, tenant.id)
    db.flush()
    db.add(UserRole(tenant_id=tenant.id, user_id=user.id, role_id=admin_role.id))
    db.commit()
    return TokenResponse(access_token=create_access_token(user.id), tenant_id=tenant.id)

@router.post(
    "/auth/login",
    dependencies=[Depends(auth_rate_limit("login"))],
)
def login(form: OAuth2PasswordRequestForm = Depends(), db: Session = Depends(get_db)):
    user = db.query(User).filter(User.email == form.username.lower()).first()
    if not user or not verify_password(form.password, user.password_hash):
        raise HTTPException(401, "Incorrect email or password")
    membership = db.query(Membership).filter(Membership.user_id == user.id, Membership.status == "active").first()
    if not membership:
        raise HTTPException(403, "No active school membership")
    return {"access_token": create_access_token(user.id), "token_type": "bearer", "tenant_id": membership.tenant_id}

@router.get("/auth/me")
def me(ctx=Depends(current_context)):
    u, m = ctx["user"], ctx["membership"]
    return {"id": u.id, "email": u.email, "full_name": u.full_name, "role": m.role, "tenant_id": m.tenant_id}

@router.post("/users")
def create_school_user(
    payload: SchoolUserCreate,
    ctx=Depends(current_context),
    db: Session = Depends(get_db),
):
    if ctx["membership"].role != "school_admin":
        raise HTTPException(403, "Only school administrators can create users")
    email = payload.email.lower()
    if db.query(User).filter(User.email == email).first():
        raise HTTPException(409, "Email already registered")
    role = ensure_role(db, ctx["tenant_id"], payload.role, ())
    user = User(
        email=email,
        full_name=payload.full_name,
        password_hash=hash_password(payload.password),
    )
    db.add(user)
    db.flush()
    membership = Membership(
        tenant_id=ctx["tenant_id"],
        user_id=user.id,
        role=payload.role,
    )
    user_role = UserRole(
        tenant_id=ctx["tenant_id"],
        user_id=user.id,
        role_id=role.id,
    )
    db.add_all([membership, user_role])
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "Email already registered")
    return {
        "id": user.id,
        "email": user.email,
        "full_name": user.full_name,
        "role": membership.role,
        "tenant_id": membership.tenant_id,
    }

@router.get("/students", response_model=list[StudentOut])
def list_students(ctx=Depends(current_context), db: Session = Depends(get_db)):
    return db.query(Student).filter(Student.tenant_id == ctx["tenant_id"]).order_by(Student.created_at.desc()).all()

@router.post("/students", response_model=StudentOut)
def create_student(payload: StudentCreate, ctx=Depends(current_context), db: Session = Depends(get_db)):
    if ctx["membership"].role not in ("school_admin", "principal", "teacher"):
        raise HTTPException(403, "Insufficient permissions")
    if payload.class_id and not db.query(SchoolClass).filter_by(
        id=payload.class_id,
        tenant_id=ctx["tenant_id"],
    ).first():
        raise HTTPException(404, "Class not found")
    if payload.user_id:
        student_membership = db.query(Membership).filter_by(
            tenant_id=ctx["tenant_id"],
            user_id=payload.user_id,
            role="student",
            status="active",
        ).first()
        if not student_membership:
            raise HTTPException(404, "Student account not found in this school")
        if db.query(Student).filter_by(
            tenant_id=ctx["tenant_id"],
            user_id=payload.user_id,
        ).first():
            raise HTTPException(409, "Student account is already linked")
    student = Student(tenant_id=ctx["tenant_id"], **payload.model_dump())
    db.add(student)
    try:
        db.commit()
        db.refresh(student)
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "Admission number or student account already exists in this school")
    return student

@router.get("/classes")
def list_classes(ctx=Depends(current_context), db: Session = Depends(get_db)):
    rows = db.query(SchoolClass).filter(SchoolClass.tenant_id == ctx["tenant_id"]).all()
    return [{"id": x.id, "name": x.name, "section": x.section} for x in rows]

@router.post("/classes")
def create_class(payload: ClassCreate, ctx=Depends(current_context), db: Session = Depends(get_db)):
    if ctx["membership"].role not in ("school_admin", "principal"):
        raise HTTPException(403, "Insufficient permissions")
    row = SchoolClass(tenant_id=ctx["tenant_id"], **payload.model_dump())
    db.add(row); db.commit(); db.refresh(row)
    return {"id": row.id, "name": row.name, "section": row.section}

@router.get("/chat/conversations")
def conversations(ctx=Depends(current_context), db: Session = Depends(get_db)):
    tenant_id, user_id = ctx["tenant_id"], ctx["user"].id
    rows = db.query(Conversation).join(ConversationMember).filter(
        Conversation.tenant_id == tenant_id, ConversationMember.user_id == user_id
    ).all()
    return [{"id": x.id, "title": x.title, "kind": x.kind} for x in rows]

@router.post("/chat/conversations")
def create_conversation(payload: ConversationCreate, ctx=Depends(current_context), db: Session = Depends(get_db)):
    row = Conversation(tenant_id=ctx["tenant_id"], title=payload.title, kind=payload.kind, created_by=ctx["user"].id)
    db.add(row); db.flush()
    db.add(ConversationMember(tenant_id=ctx["tenant_id"], conversation_id=row.id, user_id=ctx["user"].id))
    db.commit(); db.refresh(row)
    return {"id": row.id, "title": row.title, "kind": row.kind}

@router.post("/chat/conversations/{conversation_id}/members")
def add_conversation_member(
    conversation_id: str,
    payload: ConversationMemberCreate,
    ctx=Depends(current_context),
    db: Session = Depends(get_db),
):
    conversation = db.query(Conversation).filter_by(
        id=conversation_id,
        tenant_id=ctx["tenant_id"],
    ).first()
    if not conversation:
        raise HTTPException(404, "Conversation not found")
    if conversation.created_by != ctx["user"].id:
        raise HTTPException(403, "Only the conversation creator can add members")
    membership = db.query(Membership).filter_by(
        tenant_id=ctx["tenant_id"],
        user_id=payload.user_id,
        status="active",
    ).first()
    if not membership:
        raise HTTPException(404, "User is not an active member of this school")
    if db.query(ConversationMember).filter_by(
        tenant_id=ctx["tenant_id"],
        conversation_id=conversation_id,
        user_id=payload.user_id,
    ).first():
        raise HTTPException(409, "User is already a conversation member")
    member = ConversationMember(
        tenant_id=ctx["tenant_id"],
        conversation_id=conversation_id,
        user_id=payload.user_id,
    )
    db.add(member)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "User is already a conversation member")
    return {"id": member.id, "conversation_id": conversation_id, "user_id": member.user_id}

@router.get("/chat/conversations/{conversation_id}/messages")
def list_messages(conversation_id: str, ctx=Depends(current_context), db: Session = Depends(get_db)):
    member = db.query(ConversationMember).filter_by(
        tenant_id=ctx["tenant_id"], conversation_id=conversation_id, user_id=ctx["user"].id
    ).first()
    if not member:
        raise HTTPException(403, "Not a conversation member")
    rows = db.query(Message).filter_by(tenant_id=ctx["tenant_id"], conversation_id=conversation_id).order_by(Message.created_at.asc()).limit(200).all()
    return [{"id": x.id, "sender_id": x.sender_id, "content": x.content, "created_at": x.created_at.isoformat()} for x in rows]

@router.post("/chat/conversations/{conversation_id}/messages")
def send_message(conversation_id: str, payload: MessageCreate, ctx=Depends(current_context), db: Session = Depends(get_db)):
    member = db.query(ConversationMember).filter_by(
        tenant_id=ctx["tenant_id"], conversation_id=conversation_id, user_id=ctx["user"].id
    ).first()
    if not member:
        raise HTTPException(403, "Not a conversation member")
    row = Message(tenant_id=ctx["tenant_id"], conversation_id=conversation_id, sender_id=ctx["user"].id, **payload.model_dump())
    db.add(row); db.commit(); db.refresh(row)
    return {"id": row.id, "content": row.content, "created_at": row.created_at.isoformat()}


@router.get("/auth/memberships")
def list_memberships(ctx=Depends(current_context), db: Session = Depends(get_db)):
    return [
        {"tenant_id": row.tenant_id, "role": row.role, "status": row.status}
        for row in db.query(Membership).filter(
            Membership.user_id == ctx["user"].id,
            Membership.status == "active",
        ).all()
    ]


@router.post("/auth/switch-school")
def switch_school(payload: dict, ctx=Depends(current_context), db: Session = Depends(get_db)):
    tenant_id = payload.get("tenant_id")
    membership = db.query(Membership).filter(
        Membership.user_id == ctx["user"].id,
        Membership.tenant_id == tenant_id,
        Membership.status == "active",
    ).first()
    if not membership:
        raise HTTPException(403, "No active membership in that school")
    return {
        "access_token": create_access_token(ctx["user"].id),
        "tenant_id": membership.tenant_id,
        "role": membership.role,
    }


@router.post("/parent-links")
def create_parent_link(payload: dict, ctx=Depends(current_context), db: Session = Depends(get_db)):
    require_permission(db, ctx, "parents.create")
    student = db.query(Student).filter(
        Student.id == payload.get("student_id"),
        Student.tenant_id == ctx["tenant_id"],
    ).first()
    parent_membership = db.query(Membership).filter_by(
        tenant_id=ctx["tenant_id"],
        user_id=payload.get("parent_user_id"),
        role="parent",
        status="active",
    ).first()
    parent = db.query(User).filter_by(
        id=payload.get("parent_user_id"),
        is_active=True,
    ).first() if parent_membership else None
    if not student or not parent:
        raise HTTPException(404, "Parent or student not found")
    link = ParentStudentLink(
        tenant_id=ctx["tenant_id"],
        parent_user_id=parent.id,
        student_id=student.id,
        relationship_label=payload.get("relationship_label", "guardian"),
        verification_status="pending",
    )
    db.add(link)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "Parent/student link already exists")
    db.refresh(link)
    return {"id": link.id, "verification_status": link.verification_status}


@router.post("/parent-links/{link_id}/approve")
def approve_parent_link(link_id: str, ctx=Depends(current_context), db: Session = Depends(get_db)):
    require_permission(db, ctx, "parents.create")
    link = db.query(ParentStudentLink).filter(
        ParentStudentLink.id == link_id,
        ParentStudentLink.tenant_id == ctx["tenant_id"],
    ).first()
    if not link:
        raise HTTPException(404, "Parent/student link not found")
    link.verification_status = "verified"
    db.commit()
    return {"id": link.id, "verification_status": link.verification_status}


@router.post("/communication-requests")
def create_communication_request(payload: dict, ctx=Depends(current_context), db: Session = Depends(get_db)):
    target = db.query(User).filter(User.id == payload.get("target_user_id")).first()
    if not target:
        raise HTTPException(404, "Target user not found")
    membership = db.query(Membership).filter(
        Membership.user_id == target.id,
        Membership.tenant_id == ctx["tenant_id"],
        Membership.status == "active",
    ).first()
    if not membership or membership.role not in ("teacher", "school_admin"):
        raise HTTPException(400, "Target is not an eligible school staff member")
    student_id = payload.get("student_id")
    if student_id:
        link = db.query(ParentStudentLink).filter(
            ParentStudentLink.tenant_id == ctx["tenant_id"],
            ParentStudentLink.parent_user_id == ctx["user"].id,
            ParentStudentLink.student_id == student_id,
            ParentStudentLink.verification_status == "verified",
        ).first()
        if not link:
            raise HTTPException(403, "Student is not linked to this parent")
    request_row = CommunicationRequest(
        tenant_id=ctx["tenant_id"],
        requester_id=ctx["user"].id,
        target_user_id=target.id,
        student_id=student_id,
        purpose=payload.get("purpose", ""),
    )
    db.add(request_row)
    db.commit()
    db.refresh(request_row)
    return {"id": request_row.id, "status": request_row.status}


@router.post("/communication-requests/{request_id}/review")
def review_communication_request(request_id: str, payload: dict, ctx=Depends(current_context), db: Session = Depends(get_db)):
    row = db.query(CommunicationRequest).filter(
        CommunicationRequest.id == request_id,
        CommunicationRequest.tenant_id == ctx["tenant_id"],
    ).first()
    if not row:
        raise HTTPException(404, "Communication request not found")
    if row.target_user_id != ctx["user"].id:
        raise HTTPException(403, "Only the target teacher can review this request")
    decision = payload.get("decision")
    if decision not in ("approved", "rejected"):
        raise HTTPException(400, "Decision must be approved or rejected")
    row.status = decision
    row.reviewed_by = ctx["user"].id
    row.reviewed_at = datetime.now(timezone.utc)
    if decision == "approved":
        conversation = Conversation(
            tenant_id=ctx["tenant_id"],
            title="Approved parent-teacher conversation",
            kind="private",
            created_by=ctx["user"].id,
        )
        db.add(conversation)
        db.flush()
        db.add_all([
            ConversationMember(
                tenant_id=ctx["tenant_id"],
                conversation_id=conversation.id,
                user_id=row.requester_id,
            ),
            ConversationMember(
                tenant_id=ctx["tenant_id"],
                conversation_id=conversation.id,
                user_id=row.target_user_id,
            ),
        ])
    db.commit()
    return {"id": row.id, "status": row.status}


@router.post("/complaints")
def submit_complaint(payload: dict, ctx=Depends(current_context), db: Session = Depends(get_db)):
    tracking_code = "US-" + secrets.token_urlsafe(18).replace("-", "").replace("_", "")
    row = Complaint(
        tenant_id=ctx["tenant_id"],
        tracking_code=tracking_code,
        submitted_by=ctx["user"].id,
        category=payload["category"],
        title=payload["title"],
        description=payload["description"],
        priority=payload.get("priority", "normal"),
        confidential=payload.get("confidential", True),
    )
    db.add(row)
    db.flush()
    db.add(ComplaintHistory(
        tenant_id=ctx["tenant_id"],
        complaint_id=row.id,
        actor_id=ctx["user"].id,
        action="submitted",
        note="",
    ))
    db.commit()
    db.refresh(row)
    return {"id": row.id, "tracking_code": row.tracking_code, "status": row.status}


@router.get("/complaints/{complaint_id}")
def get_complaint(complaint_id: str, ctx=Depends(current_context), db: Session = Depends(get_db)):
    row = db.query(Complaint).filter(
        Complaint.id == complaint_id,
        Complaint.tenant_id == ctx["tenant_id"],
    ).first()
    if not row:
        raise HTTPException(404, "Complaint not found")
    can_admin = "complaints.resolve" in effective_permissions(db, ctx)
    if row.submitted_by != ctx["user"].id and row.assigned_to != ctx["user"].id and not can_admin:
        raise HTTPException(403, "Complaint is not visible")
    return {
        "id": row.id,
        "tracking_code": row.tracking_code,
        "category": row.category,
        "title": row.title,
        "description": row.description,
        "priority": row.priority,
        "status": row.status,
        "confidential": row.confidential,
    }


@router.post("/suggestions")
def create_suggestion(payload: dict, ctx=Depends(current_context), db: Session = Depends(get_db)):
    row = Suggestion(
        tenant_id=ctx["tenant_id"],
        submitted_by=None if payload.get("anonymous") else ctx["user"].id,
        category=payload["category"],
        title=payload["title"],
        description=payload["description"],
        anonymous=payload.get("anonymous", False),
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    return {"id": row.id, "status": row.status, "published": row.published}


@router.post("/suggestions/{suggestion_id}/vote")
def vote_suggestion(suggestion_id: str, ctx=Depends(current_context), db: Session = Depends(get_db)):
    suggestion = db.query(Suggestion).filter(
        Suggestion.id == suggestion_id,
        Suggestion.tenant_id == ctx["tenant_id"],
        Suggestion.published == True,
    ).first()
    if not suggestion:
        raise HTTPException(404, "Published suggestion not found")
    db.add(SuggestionVote(
        tenant_id=ctx["tenant_id"],
        suggestion_id=suggestion.id,
        user_id=ctx["user"].id,
    ))
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "Vote already submitted")
    return {"suggestion_id": suggestion.id, "voted": True}


def _require_attendance_staff(db: Session, ctx: dict) -> None:
    if ctx["membership"].role not in ("school_admin", "principal", "teacher"):
        raise HTTPException(403, "Only school administrators and teachers can access class attendance")
    require_permission(db, ctx, "attendance.mark")


def _attendance_student(student_id: str, ctx: dict, db: Session) -> Student:
    student = db.query(Student).filter(
        Student.id == student_id,
        Student.tenant_id == ctx["tenant_id"],
    ).first()
    if not student:
        raise HTTPException(404, "Student not found")
    return student


def _require_student_attendance_access(student: Student, ctx: dict, db: Session) -> None:
    role = ctx["membership"].role
    if role in ("school_admin", "principal", "teacher"):
        return
    if role == "student" and student.user_id == ctx["user"].id:
        return
    if role == "parent" and db.query(ParentStudentLink).filter_by(
        tenant_id=ctx["tenant_id"],
        parent_user_id=ctx["user"].id,
        student_id=student.id,
        verification_status="verified",
    ).first():
        return
    raise HTTPException(403, "Attendance is not accessible for this student")


def _month_bounds(month: str | None) -> tuple[str, str, str]:
    selected_month = month or date.today().strftime("%Y-%m")
    try:
        start = datetime.strptime(selected_month, "%Y-%m").date()
    except ValueError:
        raise HTTPException(422, "Month must use YYYY-MM format")
    if start.strftime("%Y-%m") != selected_month:
        raise HTTPException(422, "Month must use YYYY-MM format")
    if start.month == 12:
        next_month = date(start.year + 1, 1, 1)
    else:
        next_month = date(start.year, start.month + 1, 1)
    return start.isoformat(), next_month.isoformat(), selected_month


def _attendance_summary(rows: list[AttendanceRecord], month: str) -> dict:
    counts = {status: 0 for status in ("present", "absent", "late", "excused")}
    for row in rows:
        if row.status in counts:
            counts[row.status] += 1
    total = sum(counts.values())
    attended = counts["present"] + counts["late"]
    return {
        "month": month,
        "total_days": total,
        **counts,
        "attendance_rate": round(attended * 100 / total, 1) if total else 0.0,
    }


def _attendance_record_data(row: AttendanceRecord) -> dict:
    return {
        "id": row.id,
        "student_id": row.student_id,
        "class_id": row.class_id,
        "attendance_date": row.attendance_date,
        "status": row.status,
        "note": row.note,
        "marked_by": row.marked_by,
    }


@router.post("/attendance")
def mark_attendance(
    payload: AttendanceSingleMarkRequest,
    ctx=Depends(current_context),
    db: Session = Depends(get_db),
):
    _require_attendance_staff(db, ctx)
    student = _attendance_student(payload.student_id, ctx, db)
    class_id = payload.class_id or student.class_id
    if payload.class_id:
        school_class = db.query(SchoolClass).filter_by(
            id=payload.class_id,
            tenant_id=ctx["tenant_id"],
        ).first()
        if not school_class:
            raise HTTPException(404, "Class not found")
        if student.class_id != payload.class_id:
            raise HTTPException(400, "Student is not assigned to this class")
    row = AttendanceRecord(
        tenant_id=ctx["tenant_id"],
        student_id=student.id,
        class_id=class_id,
        attendance_date=payload.attendance_date.isoformat(),
        status=payload.status.value,
        marked_by=ctx["user"].id,
        note=payload.note,
    )
    db.add(row)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "Attendance already marked for this student and date")
    db.refresh(row)
    return {"id": row.id, "status": row.status, "attendance_date": row.attendance_date}


@router.post("/attendance/classes/{class_id}")
def mark_class_attendance(
    class_id: str,
    payload: AttendanceMarkRequest,
    ctx=Depends(current_context),
    db: Session = Depends(get_db),
):
    _require_attendance_staff(db, ctx)
    school_class = db.query(SchoolClass).filter_by(
        id=class_id,
        tenant_id=ctx["tenant_id"],
    ).first()
    if not school_class:
        raise HTTPException(404, "Class not found")

    student_ids = [entry.student_id for entry in payload.records]
    if len(set(student_ids)) != len(student_ids):
        raise HTTPException(422, "Each student may appear only once per attendance request")
    students = db.query(Student).filter(
        Student.tenant_id == ctx["tenant_id"],
        Student.class_id == class_id,
        Student.id.in_(student_ids),
    ).all()
    students_by_id = {student.id: student for student in students}
    if len(students_by_id) != len(student_ids):
        raise HTTPException(404, "One or more students are not assigned to this class")

    attendance_date = payload.attendance_date.isoformat()
    existing_rows = db.query(AttendanceRecord).filter(
        AttendanceRecord.tenant_id == ctx["tenant_id"],
        AttendanceRecord.student_id.in_(student_ids),
        AttendanceRecord.attendance_date == attendance_date,
    ).all()
    rows_by_student = {row.student_id: row for row in existing_rows}
    rows = []
    for entry in payload.records:
        row = rows_by_student.get(entry.student_id)
        if row is None:
            row = AttendanceRecord(
                tenant_id=ctx["tenant_id"],
                student_id=entry.student_id,
                class_id=class_id,
                attendance_date=attendance_date,
            )
            db.add(row)
        row.class_id = class_id
        row.status = entry.status.value
        row.marked_by = ctx["user"].id
        row.note = entry.note
        rows.append(row)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "Attendance changed concurrently; reload and try again")
    for row in rows:
        db.refresh(row)
    return {"attendance_date": attendance_date, "records": [_attendance_record_data(row) for row in rows]}


@router.get("/attendance/classes/{class_id}")
def class_attendance(
    class_id: str,
    attendance_date: date,
    ctx=Depends(current_context),
    db: Session = Depends(get_db),
):
    _require_attendance_staff(db, ctx)
    school_class = db.query(SchoolClass).filter_by(
        id=class_id,
        tenant_id=ctx["tenant_id"],
    ).first()
    if not school_class:
        raise HTTPException(404, "Class not found")
    date_value = attendance_date.isoformat()
    students_by_id = {
        student.id: student
        for student in db.query(Student).filter(
            Student.tenant_id == ctx["tenant_id"],
            Student.class_id == class_id,
            Student.status == "active",
        ).all()
    }
    records = db.query(AttendanceRecord, Student).join(
        Student,
        (Student.id == AttendanceRecord.student_id)
        & (Student.tenant_id == AttendanceRecord.tenant_id),
    ).filter(
        AttendanceRecord.tenant_id == ctx["tenant_id"],
        AttendanceRecord.class_id == class_id,
        AttendanceRecord.attendance_date == date_value,
    ).all()
    records_by_student = {}
    for record, student in records:
        students_by_id[student.id] = student
        records_by_student[student.id] = record

    roster = []
    for student in sorted(
        students_by_id.values(),
        key=lambda item: (item.full_name.casefold(), item.admission_number),
    ):
        record = records_by_student.get(student.id)
        roster.append({
            "student_id": student.id,
            "full_name": student.full_name,
            "admission_number": student.admission_number,
            "status": record.status if record else None,
            "note": record.note if record else "",
            "record_id": record.id if record else None,
        })
    return {
        "class_id": class_id,
        "attendance_date": date_value,
        "students": roster,
    }


@router.get("/attendance/students/{student_id}")
def student_attendance_history(
    student_id: str,
    ctx=Depends(current_context),
    db: Session = Depends(get_db),
):
    student = _attendance_student(student_id, ctx, db)
    _require_student_attendance_access(student, ctx, db)
    rows = db.query(AttendanceRecord).filter_by(
        tenant_id=ctx["tenant_id"],
        student_id=student.id,
    ).order_by(AttendanceRecord.attendance_date.desc()).all()
    return [_attendance_record_data(row) for row in rows]


@router.get("/attendance/students/{student_id}/summary")
def student_attendance_summary(
    student_id: str,
    month: str | None = None,
    ctx=Depends(current_context),
    db: Session = Depends(get_db),
):
    student = _attendance_student(student_id, ctx, db)
    _require_student_attendance_access(student, ctx, db)
    start_date, end_date, selected_month = _month_bounds(month)
    rows = db.query(AttendanceRecord).filter(
        AttendanceRecord.tenant_id == ctx["tenant_id"],
        AttendanceRecord.student_id == student.id,
        AttendanceRecord.attendance_date >= start_date,
        AttendanceRecord.attendance_date < end_date,
    ).all()
    return {
        "student_id": student.id,
        "full_name": student.full_name,
        **_attendance_summary(rows, selected_month),
    }


@router.get("/attendance/my")
def my_attendance(
    month: str | None = None,
    ctx=Depends(current_context),
    db: Session = Depends(get_db),
):
    start_date, end_date, selected_month = _month_bounds(month)
    role = ctx["membership"].role
    if role == "student":
        students = db.query(Student).filter_by(
            tenant_id=ctx["tenant_id"],
            user_id=ctx["user"].id,
        ).all()
    elif role == "parent":
        students = db.query(Student).join(
            ParentStudentLink,
            (ParentStudentLink.student_id == Student.id)
            & (ParentStudentLink.tenant_id == Student.tenant_id),
        ).filter(
            Student.tenant_id == ctx["tenant_id"],
            ParentStudentLink.parent_user_id == ctx["user"].id,
            ParentStudentLink.verification_status == "verified",
        ).all()
    else:
        raise HTTPException(403, "Only parents and students can view personal attendance")

    result = []
    for student in students:
        rows = db.query(AttendanceRecord).filter(
            AttendanceRecord.tenant_id == ctx["tenant_id"],
            AttendanceRecord.student_id == student.id,
            AttendanceRecord.attendance_date >= start_date,
            AttendanceRecord.attendance_date < end_date,
        ).order_by(AttendanceRecord.attendance_date.desc()).all()
        result.append({
            "student_id": student.id,
            "full_name": student.full_name,
            "records": [_attendance_record_data(row) for row in rows],
            "summary": _attendance_summary(rows, selected_month),
        })
    return {"month": selected_month, "students": result}


@router.post("/meeting-slots")
def create_meeting_slot(payload: dict, ctx=Depends(current_context), db: Session = Depends(get_db)):
    require_permission(db, ctx, "meetings.manage_slots")
    starts_at = datetime.fromisoformat(payload["starts_at"].replace("Z", "+00:00"))
    ends_at = datetime.fromisoformat(payload["ends_at"].replace("Z", "+00:00"))
    if starts_at >= ends_at:
        raise HTTPException(400, "Meeting end must be after start")
    row = MeetingSlot(
        tenant_id=ctx["tenant_id"],
        teacher_id=ctx["user"].id,
        starts_at=starts_at,
        ends_at=ends_at,
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    return {"id": row.id, "starts_at": row.starts_at.isoformat(), "ends_at": row.ends_at.isoformat()}


@router.post("/meeting-bookings")
def book_meeting(payload: dict, ctx=Depends(current_context), db: Session = Depends(get_db)):
    slot = db.query(MeetingSlot).filter(
        MeetingSlot.id == payload["slot_id"],
        MeetingSlot.tenant_id == ctx["tenant_id"],
        MeetingSlot.status == "available",
    ).first()
    if not slot:
        raise HTTPException(404, "Available meeting slot not found")
    link = db.query(ParentStudentLink).filter(
        ParentStudentLink.tenant_id == ctx["tenant_id"],
        ParentStudentLink.parent_user_id == ctx["user"].id,
        ParentStudentLink.student_id == payload["student_id"],
        ParentStudentLink.verification_status == "verified",
    ).first()
    if not link:
        raise HTTPException(403, "Student is not linked to this parent")
    existing = db.query(MeetingBooking).filter(
        MeetingBooking.slot_id == slot.id,
        MeetingBooking.status.in_(("requested", "confirmed")),
    ).first()
    if existing:
        raise HTTPException(409, "Meeting slot is already booked")
    row = MeetingBooking(
        tenant_id=ctx["tenant_id"],
        slot_id=slot.id,
        parent_id=ctx["user"].id,
        student_id=payload["student_id"],
        parent_note=payload.get("parent_note", ""),
    )
    db.add(row)
    db.flush()
    db.add(StudentTimelineEvent(
        tenant_id=ctx["tenant_id"],
        student_id=payload["student_id"],
        event_type="meeting",
        title="Parent-teacher meeting requested",
        description="A meeting booking was requested.",
        visibility="parent_visible",
        source_type="meeting_booking",
        source_id=row.id,
        created_by=ctx["user"].id,
    ))
    db.commit()
    db.refresh(row)
    return {"id": row.id, "status": row.status}


@router.get("/students/{student_id}/timeline")
def student_timeline(student_id: str, ctx=Depends(current_context), db: Session = Depends(get_db)):
    student = db.query(Student).filter(
        Student.id == student_id,
        Student.tenant_id == ctx["tenant_id"],
    ).first()
    if not student:
        raise HTTPException(404, "Student not found")
    allowed = ctx["membership"].role in ("school_admin", "principal", "teacher")
    if not allowed:
        allowed = db.query(ParentStudentLink).filter(
            ParentStudentLink.tenant_id == ctx["tenant_id"],
            ParentStudentLink.parent_user_id == ctx["user"].id,
            ParentStudentLink.student_id == student_id,
            ParentStudentLink.verification_status == "verified",
        ).first() is not None
    if not allowed:
        raise HTTPException(403, "Student timeline is not accessible")
    query = db.query(StudentTimelineEvent).filter(
        StudentTimelineEvent.tenant_id == ctx["tenant_id"],
        StudentTimelineEvent.student_id == student_id,
    )
    if ctx["membership"].role not in ("school_admin", "principal", "teacher"):
        query = query.filter(StudentTimelineEvent.visibility == "parent_visible")
    return [
        {
            "id": row.id,
            "event_type": row.event_type,
            "title": row.title,
            "description": row.description,
            "visibility": row.visibility,
            "created_at": row.created_at.isoformat(),
        }
        for row in query.order_by(StudentTimelineEvent.created_at.desc()).all()
    ]
