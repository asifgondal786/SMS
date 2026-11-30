import re
from fastapi import APIRouter, Depends, HTTPException
from fastapi.security import OAuth2PasswordRequestForm
from sqlalchemy.orm import Session
from sqlalchemy.exc import IntegrityError
from app.database import get_db
from app.models.models import Tenant, User, Membership, Student, SchoolClass, Conversation, ConversationMember, Message
from app.schemas import RegisterRequest, TokenResponse, StudentCreate, StudentOut, ClassCreate, ConversationCreate, ConversationMemberCreate, MessageCreate, SchoolUserCreate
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
from datetime import datetime, timezone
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
    student = Student(tenant_id=ctx["tenant_id"], **payload.model_dump())
    db.add(student)
    try:
        db.commit()
        db.refresh(student)
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "Admission number already exists in this school")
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
    parent = db.query(User).filter(User.id == payload.get("parent_user_id")).first()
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


@router.post("/attendance")
def mark_attendance(payload: dict, ctx=Depends(current_context), db: Session = Depends(get_db)):
    require_permission(db, ctx, "attendance.mark")
    student = db.query(Student).filter(
        Student.id == payload["student_id"],
        Student.tenant_id == ctx["tenant_id"],
    ).first()
    if not student:
        raise HTTPException(404, "Student not found")
    if payload["status"] not in ("present", "absent", "late", "excused"):
        raise HTTPException(400, "Invalid attendance status")
    row = AttendanceRecord(
        tenant_id=ctx["tenant_id"],
        student_id=student.id,
        class_id=payload.get("class_id"),
        attendance_date=payload["attendance_date"],
        status=payload["status"],
        marked_by=ctx["user"].id,
        note=payload.get("note", ""),
    )
    db.add(row)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "Attendance already marked for this student and date")
    db.refresh(row)
    return {"id": row.id, "status": row.status, "attendance_date": row.attendance_date}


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
