import csv
import hashlib
import hmac
import io
import json
import re
from fastapi import (
    APIRouter,
    Depends,
    File,
    Header,
    HTTPException,
    Query,
    Request,
    Response,
    UploadFile,
    WebSocket,
    WebSocketDisconnect,
)
from fastapi.security import OAuth2PasswordRequestForm
from sqlalchemy.orm import Session
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy import and_, func, insert, or_, select
from starlette.concurrency import run_in_threadpool
from urllib.parse import quote
from app.database import get_db, SessionLocal
from app.models.models import Tenant, TenantSettings, User, Membership, Student, SchoolClass, Conversation, ConversationMember, Message, AuthToken, uid
from app.schemas import (
    AcademicSessionCreate,
    AIReportReviewRequest,
    AnnouncementCreate,
    AttendanceMarkRequest,
    AttendanceSingleMarkRequest,
    CampusCreate,
    ClassCreate,
    ConversationCreate,
    ConversationMemberCreate,
    EnrollmentBulkCreate,
    EnrollmentCreate,
    ExamCreate,
    ExamResultsRequest,
    FeeStructureCreate,
    FeedbackResponseCreate,
    FeedbackSurveyCreate,
    FeedbackSurveyUpdate,
    HomeworkCreate,
    HomeworkGradeRequest,
    HomeworkSubmissionCreate,
    InvoiceCreate,
    InvoiceGenerateRequest,
    MessageCreate,
    DelegationCreate,
    PaymentCreate,
    AssistantProposalCreate,
    AssistantDecision,
    BillingCheckoutRequest,
    BillingInvoiceCreate,
    SubscriptionPlanCreate,
    SubscriptionPlanUpdate,
    TenantSubscriptionUpdate,
    RegisterRequest,
    EmailActionRequest,
    TokenConfirmRequest,
    PasswordResetConfirmRequest,
    SchoolSettingsUpdate,
    IpAllowlistUpdate,
    SchoolUserCreate,
    SchoolUserImport,
    SchoolUserUpdate,
    StudentCreate,
    StudentOut,
    SubjectCreate,
    TeacherAssignmentCreate,
    TokenResponse,
)
from app.core.security import (
    DUMMY_PASSWORD_HASH,
    create_access_token,
    decode_access_token,
    hash_password,
    verify_password,
)
from app.core.config import settings
from app.core.rate_limit import auth_rate_limit
from app.core.mfa import (
    enrollment_required,
    issue_mfa_challenge_for_user,
    load_mfa_settings,
    load_policy,
    mfa_enabled,
    mfa_schema_ready,
)
from app.dependencies import current_context, current_user
from app.core.authorization import (
    PERMISSIONS,
    seed_school_roles,
    ensure_role,
    require_permission,
    effective_permissions,
)
from app.modules.upgrade_models import (
    UserRole,
    ParentStudentLink,
    CommunicationRequest,
    Complaint,
    ComplaintHistory,
    ComplaintAttachment,
    Suggestion,
    SuggestionVote,
    FeedbackSurvey,
    FeedbackResponse,
    AttendanceRecord,
    AttendanceCorrection,
    Notification,
    MeetingSlot,
    MeetingBooking,
    StudentTimelineEvent,
    AIProgressReport,
    Subject,
    Homework,
    HomeworkSubmission,
    Exam,
    ExamResult,
    Announcement,
    NotificationDelivery,
    FeeStructure,
    Invoice,
    Payment,
    Campus,
    AcademicSession,
    Enrollment,
    TeacherAssignment,
    AuditLog,
    DelegatedPermission,
    Permission,
    Role,
    RolePermission,
    UserRole,
    AssistantActionProposal,
    SubscriptionPlan,
    TenantSubscription,
    BillingInvoice,
    BillingEvent,
)
from app.modules.billing import (
    STAFF_ROLES,
    billing_summary,
    enforce_plan_limit,
    ensure_default_plans,
    invoice_data,
    next_invoice_number,
    plan_by_code,
    plan_data,
    plan_limit_error,
    provider_status,
    record_event,
    subscription_data,
    tenant_or_404,
)
from app.core.platform import is_platform_admin
from app.core.ip_access import (
    MAX_ENTRIES,
    dump_ip_entries,
    ip_matches,
    load_policy_row,
    normalize_ip_entries,
    request_client_ip,
    stored_ip_entries,
    websocket_ip_allowed,
)
from app.modules.assistant_actions import (
    ACTION_DEFINITIONS,
    ActionValidationError,
    action_catalogue,
    generate_candidate,
)
from app.modules.ai_provider import (
    AIProviderError,
    AIUnavailableError,
    ai_status,
    build_progress_payload,
    generate_with_provider,
)
from app.modules.ai_safety import (
    AIReportContent,
    find_safety_flags,
    sanitize_text,
)
from app.modules.notification_delivery import (
    DeliveryError,
    DisabledDeliveryProvider,
    delivery_status,
    get_delivery_provider,
)
from app.modules.chat_realtime import ChatConnection, chat_realtime
from app.modules.chat_backplane import chat_backplane
from app.modules.notification_worker import dispatch_due_deliveries
from app.modules.attachment_scan import (
    ScanError,
    ScanResult,
    get_scan_provider,
    scanning_status,
)
from app.modules.selfhost import (
    UpdateManifestError,
    doctor_report,
    evaluate_update,
    fetch_update_manifest,
    is_system_admin,
    system_metadata,
)
from app.modules.analytics import ANALYTICS_ROLES, tenant_overview
from app.core.observability import metrics_snapshot
from datetime import date, datetime, time, timedelta, timezone
import secrets
from zoneinfo import ZoneInfo

router = APIRouter(prefix="/api/v1")

def slugify(value: str) -> str:
    base = re.sub(r"[^a-z0-9]+", "-", value.lower()).strip("-") or "school"
    return base[:80]


def _auth_token_hash(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def _auth_token_expired(row: AuthToken) -> bool:
    expires = row.expires_at
    if expires is None:
        return True
    if expires.tzinfo is None:
        expires = expires.replace(tzinfo=timezone.utc)
    return expires <= datetime.now(timezone.utc)


def _invalidate_auth_tokens(db: Session, user_id: str, purpose: str) -> None:
    now_value = datetime.now(timezone.utc)
    db.query(AuthToken).filter(
        AuthToken.user_id == user_id,
        AuthToken.purpose == purpose,
        AuthToken.used_at.is_(None),
    ).update({AuthToken.used_at: now_value}, synchronize_session=False)


def _issue_auth_token(
    db: Session, user: User, purpose: str, ttl_minutes: int
) -> str:
    raw = secrets.token_urlsafe(32)
    db.add(
        AuthToken(
            user_id=user.id,
            purpose=purpose,
            token_hash=_auth_token_hash(raw),
            expires_at=datetime.now(timezone.utc)
            + timedelta(minutes=max(1, ttl_minutes)),
        )
    )
    return raw


def _send_auth_email(user: User, purpose: str, token: str, ttl_minutes: int) -> bool:
    provider = get_delivery_provider()
    if isinstance(provider, DisabledDeliveryProvider):
        return False
    if purpose == "password_reset":
        subject = "Reset your Unified School password"
        body = (
            f"Use this code to reset your Unified School password: {token}\n"
            f"The code expires in {ttl_minutes} minutes. "
            "If you did not request this, ignore this email."
        )
    else:
        subject = "Verify your Unified School email"
        body = (
            f"Use this code to verify your Unified School email: {token}\n"
            f"The code expires in {ttl_minutes} minutes."
        )
    try:
        provider.send(
            channel="email",
            recipient=user.email,
            subject=subject,
            body=body,
        )
        return True
    except DeliveryError:
        return False


def _audit_user_event(
    db: Session, user_id: str, action: str, metadata: dict | None = None
) -> None:
    memberships = db.query(Membership).filter(
        Membership.user_id == user_id,
        Membership.status == "active",
    ).all()
    for membership in memberships:
        db.add(
            AuditLog(
                tenant_id=membership.tenant_id,
                actor_id=user_id,
                action=action,
                resource_type="user",
                resource_id=user_id,
                metadata_json=metadata or {},
            )
        )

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
    verification = _issue_auth_token(
        db, user, "email_verification", settings.email_verification_ttl_minutes
    )
    db.commit()
    _send_auth_email(
        user,
        "email_verification",
        verification,
        settings.email_verification_ttl_minutes,
    )
    return TokenResponse(
        access_token=create_access_token(user.id, user.token_version),
        tenant_id=tenant.id,
    )

@router.post(
    "/auth/login",
    dependencies=[Depends(auth_rate_limit("login"))],
)
def login(form: OAuth2PasswordRequestForm = Depends(), db: Session = Depends(get_db)):
    user = db.query(User).filter(User.email == form.username.lower()).first()
    password_hash = user.password_hash if user else DUMMY_PASSWORD_HASH
    password_valid = verify_password(form.password, password_hash)
    if not user or not password_valid:
        raise HTTPException(401, "Incorrect email or password")
    membership = db.query(Membership).filter(Membership.user_id == user.id, Membership.status == "active").first()
    if not membership:
        raise HTTPException(403, "No active school membership")
    # An enrolled account always completes the second step, even when the
    # tenant policy is optional. A required-role account that has not enrolled
    # receives a single-use enrolment challenge instead of a token, so it can
    # never be permanently locked out.
    if mfa_enabled(db, user.id):
        challenge, ttl = issue_mfa_challenge_for_user(
            db, user, membership.tenant_id, "verify"
        )
        db.commit()
        return {
            "mfa_required": True,
            "mfa_challenge": challenge,
            "expires_in": ttl,
            "token_type": "mfa_challenge",
            "tenant_id": membership.tenant_id,
        }
    required, _ = enrollment_required(
        db, membership.tenant_id, membership.role, user.id
    )
    if required:
        challenge, ttl = issue_mfa_challenge_for_user(
            db, user, membership.tenant_id, "enroll"
        )
        db.commit()
        return {
            "mfa_enrollment_required": True,
            "mfa_challenge": challenge,
            "expires_in": ttl,
            "token_type": "mfa_challenge",
            "tenant_id": membership.tenant_id,
        }
    return {"access_token": create_access_token(user.id, user.token_version), "token_type": "bearer", "tenant_id": membership.tenant_id}

@router.get("/auth/me")
def me(ctx=Depends(current_context), db: Session = Depends(get_db)):
    u, m = ctx["user"], ctx["membership"]
    available = mfa_schema_ready(db)
    enabled = mfa_enabled(db, u.id) if available else False
    policy, _ = load_policy(db, m.tenant_id) if available else ("optional", False)
    required, _ = (
        enrollment_required(db, m.tenant_id, m.role, u.id)
        if available
        else (False, False)
    )
    return {
        "id": u.id,
        "email": u.email,
        "full_name": u.full_name,
        "role": m.role,
        "tenant_id": m.tenant_id,
        "email_verified": bool(u.email_verified),
        "is_platform_admin": is_platform_admin(u),
        "mfa_available": available,
        "mfa_enabled": enabled,
        "mfa_enrollment_required": required,
        "mfa_policy": policy,
    }


def _load_auth_token(
    db: Session, token: str, purpose: str
) -> AuthToken | None:
    row = db.query(AuthToken).filter(
        AuthToken.token_hash == _auth_token_hash(token),
        AuthToken.purpose == purpose,
        AuthToken.used_at.is_(None),
    ).first()
    if not row or _auth_token_expired(row):
        return None
    return row


def _auth_request_response(dev_token: str | None = None) -> dict:
    status = delivery_status()
    payload = {
        "status": "accepted",
        "delivery": "email" if status["available"] else "unavailable",
    }
    if dev_token and settings.app_env.strip().lower() not in ("production", "prod"):
        payload["dev_token"] = dev_token
    return payload


@router.post(
    "/auth/email-verification/request",
    dependencies=[Depends(auth_rate_limit("email_verification"))],
)
def request_email_verification(
    payload: EmailActionRequest, db: Session = Depends(get_db)
):
    user = db.query(User).filter(
        func.lower(User.email) == payload.email.lower(),
        User.is_active == True,
    ).first()
    dev_token = None
    if user and not user.email_verified:
        _invalidate_auth_tokens(db, user.id, "email_verification")
        dev_token = _issue_auth_token(
            db, user, "email_verification", settings.email_verification_ttl_minutes
        )
        db.commit()
        _send_auth_email(
            user,
            "email_verification",
            dev_token,
            settings.email_verification_ttl_minutes,
        )
    return _auth_request_response(dev_token)


@router.post("/auth/email-verification/confirm")
def confirm_email_verification(
    payload: TokenConfirmRequest, db: Session = Depends(get_db)
):
    row = _load_auth_token(db, payload.token, "email_verification")
    if not row:
        raise HTTPException(400, "Invalid or expired verification token")
    user = db.query(User).filter(User.id == row.user_id).first()
    if not user or not user.is_active:
        raise HTTPException(400, "Invalid or expired verification token")
    row.used_at = datetime.now(timezone.utc)
    user.email_verified = True
    _audit_user_event(db, user.id, "auth.email_verified")
    db.commit()
    return {"status": "verified"}


@router.post(
    "/auth/password-reset/request",
    dependencies=[Depends(auth_rate_limit("password_reset"))],
)
def request_password_reset(
    payload: EmailActionRequest, db: Session = Depends(get_db)
):
    user = db.query(User).filter(
        func.lower(User.email) == payload.email.lower(),
        User.is_active == True,
    ).first()
    dev_token = None
    if user:
        _invalidate_auth_tokens(db, user.id, "password_reset")
        dev_token = _issue_auth_token(
            db, user, "password_reset", settings.password_reset_ttl_minutes
        )
        db.commit()
        _send_auth_email(
            user,
            "password_reset",
            dev_token,
            settings.password_reset_ttl_minutes,
        )
    return _auth_request_response(dev_token)


@router.post("/auth/password-reset/confirm")
def confirm_password_reset(
    payload: PasswordResetConfirmRequest, db: Session = Depends(get_db)
):
    row = _load_auth_token(db, payload.token, "password_reset")
    if not row:
        raise HTTPException(400, "Invalid or expired reset token")
    user = db.query(User).filter(User.id == row.user_id).first()
    if not user or not user.is_active:
        raise HTTPException(400, "Invalid or expired reset token")
    now_value = datetime.now(timezone.utc)
    row.used_at = now_value
    _invalidate_auth_tokens(db, user.id, "password_reset")
    user.password_hash = hash_password(payload.new_password)
    user.token_version = int(user.token_version or 0) + 1
    _audit_user_event(db, user.id, "auth.password_reset")
    db.commit()
    return {"status": "reset"}

@router.get("/users")
def list_school_users(
    role: str | None = None,
    status: str | None = None,
    include_inactive: bool = False,
    ctx=Depends(current_context),
    db: Session = Depends(get_db),
):
    if ctx["membership"].role != "school_admin":
        raise HTTPException(403, "Only school administrators can list users")
    query = db.query(Membership, User).join(
        User, User.id == Membership.user_id
    ).filter(
        Membership.tenant_id == ctx["tenant_id"],
    )
    if role:
        query = query.filter(Membership.role == role)
    if status:
        query = query.filter(Membership.status == status)
    elif not include_inactive:
        query = query.filter(Membership.status == "active")
    rows = query.order_by(User.full_name.asc()).all()
    return [
        {
            "id": user.id,
            "full_name": user.full_name,
            "email": user.email,
            "role": membership.role,
            "status": membership.status,
            "is_active": user.is_active,
            "created_at": user.created_at.isoformat() if user.created_at else None,
        }
        for membership, user in rows
    ]


@router.post("/users")
def create_school_user(
    payload: SchoolUserCreate,
    ctx=Depends(current_context),
    db: Session = Depends(get_db),
):
    if ctx["membership"].role != "school_admin":
        raise HTTPException(403, "Only school administrators can create users")
    if payload.role in STAFF_ROLES:
        enforce_plan_limit(db, ctx["tenant_id"], "staff")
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


def _write_audit(
    db: Session,
    ctx: dict,
    action: str,
    resource_type: str,
    resource_id: str | None,
    metadata: dict | None = None,
) -> None:
    db.add(AuditLog(
        tenant_id=ctx["tenant_id"],
        actor_id=ctx["user"].id,
        action=action,
        resource_type=resource_type,
        resource_id=resource_id,
        metadata_json=metadata or {},
    ))


@router.patch("/users/{user_id}")
def update_school_user(
    user_id: str,
    payload: SchoolUserUpdate,
    ctx=Depends(current_context),
    db: Session = Depends(get_db),
):
    if ctx["membership"].role != "school_admin":
        raise HTTPException(403, "Only school administrators can update users")
    membership = db.query(Membership).filter(
        Membership.tenant_id == ctx["tenant_id"],
        Membership.user_id == user_id,
    ).first()
    user = db.query(User).filter(User.id == user_id).first() if membership else None
    if not membership or not user:
        raise HTTPException(404, "User not found in this school")
    if user_id == ctx["user"].id and (
        payload.role is not None
        or (payload.status is not None and payload.status != membership.status)
    ):
        raise HTTPException(409, "You cannot change your own role or status")
    changed = {}
    if payload.full_name is not None and payload.full_name.strip() != user.full_name:
        user.full_name = payload.full_name.strip()
        changed["full_name"] = user.full_name
    if payload.role is not None and payload.role != membership.role:
        role = ensure_role(db, ctx["tenant_id"], payload.role, ())
        db.query(UserRole).filter_by(
            tenant_id=ctx["tenant_id"], user_id=user_id
        ).delete()
        db.add(UserRole(
            tenant_id=ctx["tenant_id"], user_id=user_id, role_id=role.id
        ))
        changed["role"] = payload.role
        membership.role = payload.role
    if payload.status is not None and payload.status != membership.status:
        membership.status = payload.status
        changed["status"] = payload.status
    if changed:
        _write_audit(
            db, ctx, "user.updated", "user", user.id, changed
        )
    db.commit()
    db.refresh(user)
    db.refresh(membership)
    return {
        "id": user.id,
        "email": user.email,
        "full_name": user.full_name,
        "role": membership.role,
        "status": membership.status,
        "is_active": user.is_active,
    }


@router.post("/users/import")
def import_school_users(
    payload: SchoolUserImport,
    ctx=Depends(current_context),
    db: Session = Depends(get_db),
):
    if ctx["membership"].role != "school_admin":
        raise HTTPException(403, "Only school administrators can import users")
    results = []
    created = 0
    seen: set[str] = set()
    for index, row in enumerate(payload.rows, start=1):
        email = row.email.lower()
        if email in seen:
            results.append({
                "row": index,
                "email": email,
                "status": "failed",
                "error": "Duplicate email in this import",
            })
            continue
        seen.add(email)
        if db.query(User).filter(User.email == email).first():
            results.append({
                "row": index,
                "email": email,
                "status": "failed",
                "error": "Email already registered",
            })
            continue
        if row.role in STAFF_ROLES:
            reason = plan_limit_error(db, ctx["tenant_id"], "staff")
            if reason:
                results.append({
                    "row": index,
                    "email": email,
                    "status": "failed",
                    "error": reason,
                })
                continue
        try:
            with db.begin_nested():
                role = ensure_role(db, ctx["tenant_id"], row.role, ())
                user = User(
                    email=email,
                    full_name=row.full_name.strip(),
                    password_hash=hash_password(row.password),
                )
                db.add(user)
                db.flush()
                db.add(Membership(
                    tenant_id=ctx["tenant_id"],
                    user_id=user.id,
                    role=row.role,
                ))
                db.add(UserRole(
                    tenant_id=ctx["tenant_id"],
                    user_id=user.id,
                    role_id=role.id,
                ))
        except IntegrityError:
            results.append({
                "row": index,
                "email": email,
                "status": "failed",
                "error": "Email already registered",
            })
            continue
        created += 1
        results.append({
            "row": index,
            "email": email,
            "status": "created",
            "error": "",
        })
    if created:
        _write_audit(
            db,
            ctx,
            "users.imported",
            "user",
            None,
            {"created": created, "failed": len(results) - created},
        )
    db.commit()
    return {
        "created": created,
        "failed": len(results) - created,
        "results": results,
    }


_AUDIT_REDACT_MARKERS = (
    "password",
    "token",
    "secret",
    "authorization",
    "api_key",
    "apikey",
    "credential",
    "private_key",
)
_AUDIT_EXPORT_LIMIT = 5000


def _redact_audit_value(value):
    if isinstance(value, dict):
        return {
            key: (
                "[redacted]"
                if any(marker in str(key).lower() for marker in _AUDIT_REDACT_MARKERS)
                else _redact_audit_value(item)
            )
            for key, item in value.items()
        }
    if isinstance(value, list):
        return [_redact_audit_value(item) for item in value]
    return value


def _audit_log_query(
    db: Session,
    tenant_id: str,
    action: str | None,
    resource_type: str | None,
    actor_id: str | None,
    date_from: date | None,
    date_to: date | None,
    q: str | None,
):
    query = db.query(AuditLog, User).outerjoin(
        User, User.id == AuditLog.actor_id
    ).filter(AuditLog.tenant_id == tenant_id)
    if action:
        query = query.filter(AuditLog.action == action)
    if resource_type:
        query = query.filter(AuditLog.resource_type == resource_type)
    if actor_id:
        query = query.filter(AuditLog.actor_id == actor_id)
    if date_from:
        query = query.filter(
            AuditLog.created_at >= datetime.combine(date_from, time.min)
        )
    if date_to:
        query = query.filter(
            AuditLog.created_at <= datetime.combine(date_to, time.max)
        )
    if q and q.strip():
        pattern = f"%{q.strip()}%"
        query = query.filter(or_(
            AuditLog.action.ilike(pattern),
            AuditLog.resource_type.ilike(pattern),
            AuditLog.resource_id.ilike(pattern),
            User.email.ilike(pattern),
            User.full_name.ilike(pattern),
        ))
    return query


def _serialize_audit_log(entry: AuditLog, actor: User | None) -> dict:
    return {
        "id": entry.id,
        "action": entry.action,
        "resource_type": entry.resource_type,
        "resource_id": entry.resource_id,
        "metadata": _redact_audit_value(entry.metadata_json or {}),
        "ip_address": entry.ip_address,
        "created_at": entry.created_at.isoformat() if entry.created_at else None,
        "actor": (
            {
                "id": actor.id,
                "email": actor.email,
                "full_name": actor.full_name,
            }
            if actor
            else None
        ),
    }


@router.get("/audit-logs")
def list_audit_logs(
    action: str | None = None,
    resource_type: str | None = None,
    actor_id: str | None = None,
    q: str | None = None,
    date_from: date | None = None,
    date_to: date | None = None,
    limit: int = 50,
    offset: int = 0,
    ctx=Depends(current_context),
    db: Session = Depends(get_db),
):
    if ctx["membership"].role != "school_admin":
        raise HTTPException(403, "Only school administrators can view audit logs")
    limit = max(1, min(limit, 200))
    offset = max(0, offset)
    query = _audit_log_query(
        db,
        ctx["tenant_id"],
        action,
        resource_type,
        actor_id,
        date_from,
        date_to,
        q,
    )
    total = query.count()
    rows = query.order_by(
        AuditLog.created_at.desc(), AuditLog.id.desc()
    ).offset(offset).limit(limit).all()
    return {
        "total": total,
        "limit": limit,
        "offset": offset,
        "items": [
            _serialize_audit_log(entry, actor) for entry, actor in rows
        ],
    }


@router.get("/audit-logs/export")
def export_audit_logs(
    action: str | None = None,
    resource_type: str | None = None,
    actor_id: str | None = None,
    q: str | None = None,
    date_from: date | None = None,
    date_to: date | None = None,
    ctx=Depends(current_context),
    db: Session = Depends(get_db),
):
    if ctx["membership"].role != "school_admin":
        raise HTTPException(403, "Only school administrators can export audit logs")
    query = _audit_log_query(
        db,
        ctx["tenant_id"],
        action,
        resource_type,
        actor_id,
        date_from,
        date_to,
        q,
    )
    rows = query.order_by(
        AuditLog.created_at.desc(), AuditLog.id.desc()
    ).limit(_AUDIT_EXPORT_LIMIT).all()
    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow([
        "created_at",
        "actor_email",
        "actor_name",
        "action",
        "resource_type",
        "resource_id",
        "ip_address",
        "metadata",
    ])
    for entry, actor in rows:
        writer.writerow([
            entry.created_at.isoformat() if entry.created_at else "",
            actor.email if actor else "",
            actor.full_name if actor else "",
            entry.action,
            entry.resource_type,
            entry.resource_id or "",
            entry.ip_address,
            json.dumps(
                _redact_audit_value(entry.metadata_json or {}),
                ensure_ascii=False,
                sort_keys=True,
            ),
        ])
    _write_audit(
        db,
        ctx,
        "audit.exported",
        "audit_log",
        None,
        {"rows": len(rows), "action": action or "", "resource_type": resource_type or ""},
    )
    db.commit()
    filename = f"audit-logs-{datetime.now(timezone.utc).date().isoformat()}.csv"
    return Response(
        content="\ufeff" + buffer.getvalue(),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


def _settings_row(
    db: Session, tenant_id: str, create: bool = False
) -> TenantSettings | None:
    row = db.query(TenantSettings).filter_by(tenant_id=tenant_id).first()
    if row is None and create:
        # A plain core insert keeps the statement limited to the columns of the
        # base settings table. The ORM insert would also write the IP allow-list
        # columns added in migration 023, which breaks deployments that have not
        # applied that migration yet (the feature then reports `available:
        # false` instead of failing the whole settings screen).
        db.execute(
            insert(TenantSettings.__table__).values(
                id=uid(),
                tenant_id=tenant_id,
                timezone="UTC",
                default_language="en",
                attendance_allow_future=False,
                complaint_sla_hours=48,
                complaint_rejection_enabled=True,
                created_at=datetime.now(timezone.utc),
            )
        )
        db.flush()
        row = db.query(TenantSettings).filter_by(tenant_id=tenant_id).first()
    return row


def _settings_data(row: TenantSettings) -> dict:
    return {
        "timezone": row.timezone,
        "default_language": row.default_language,
        "attendance_allow_future": row.attendance_allow_future,
        "complaint_sla_hours": row.complaint_sla_hours,
        "complaint_rejection_enabled": row.complaint_rejection_enabled,
        "updated_by": row.updated_by,
        "updated_at": row.updated_at.isoformat() if row.updated_at else None,
    }


def _school_timezone(row: TenantSettings | None):
    if row is not None:
        try:
            return ZoneInfo(row.timezone)
        except Exception:
            pass
    return timezone.utc


def _school_today(row: TenantSettings | None) -> date:
    return datetime.now(_school_timezone(row)).date()


def _require_attendance_date_allowed(
    db: Session, ctx: dict, attendance_date: date
) -> None:
    row = _settings_row(db, ctx["tenant_id"])
    allow_future = row.attendance_allow_future if row is not None else False
    if not allow_future and attendance_date > _school_today(row):
        raise HTTPException(
            422, "Future attendance is disabled by school settings"
        )


@router.get("/settings")
def get_school_settings(
    ctx=Depends(current_context), db: Session = Depends(get_db)
):
    row = _settings_row(db, ctx["tenant_id"], create=True)
    db.commit()
    return _settings_data(row)


@router.patch("/settings")
def update_school_settings(
    payload: SchoolSettingsUpdate,
    ctx=Depends(current_context),
    db: Session = Depends(get_db),
):
    require_permission(db, ctx, "school.settings.update")
    row = _settings_row(db, ctx["tenant_id"], create=True)
    changed = {}
    if payload.timezone is not None:
        try:
            ZoneInfo(payload.timezone)
        except Exception:
            raise HTTPException(422, "Unknown timezone")
        if payload.timezone != row.timezone:
            row.timezone = payload.timezone
            changed["timezone"] = payload.timezone
    if (
        payload.default_language is not None
        and payload.default_language != row.default_language
    ):
        row.default_language = payload.default_language
        changed["default_language"] = payload.default_language
    if (
        payload.attendance_allow_future is not None
        and payload.attendance_allow_future != row.attendance_allow_future
    ):
        row.attendance_allow_future = payload.attendance_allow_future
        changed["attendance_allow_future"] = payload.attendance_allow_future
    if (
        payload.complaint_sla_hours is not None
        and payload.complaint_sla_hours != row.complaint_sla_hours
    ):
        row.complaint_sla_hours = payload.complaint_sla_hours
        changed["complaint_sla_hours"] = payload.complaint_sla_hours
    if (
        payload.complaint_rejection_enabled is not None
        and payload.complaint_rejection_enabled
        != row.complaint_rejection_enabled
    ):
        row.complaint_rejection_enabled = payload.complaint_rejection_enabled
        changed["complaint_rejection_enabled"] = payload.complaint_rejection_enabled
    if changed:
        row.updated_by = ctx["user"].id
        _write_audit(db, ctx, "settings.updated", "settings", row.id, changed)
    db.commit()
    db.refresh(row)
    return _settings_data(row)


def _ip_allowlist_data(row: TenantSettings | None, request: Request) -> dict:
    entries = stored_ip_entries(row)
    enabled = bool(row.ip_allowlist_enabled) if row is not None else False
    client_ip = request_client_ip(request)
    return {
        "available": True,
        "enabled": enabled,
        "entries": entries,
        "client_ip": client_ip,
        "client_ip_allowed": (not enabled) or ip_matches(client_ip, entries),
        "trust_proxy_headers": settings.trust_proxy_headers,
        "max_entries": MAX_ENTRIES,
        "updated_by": row.updated_by if row is not None else None,
        "updated_at": (
            row.updated_at.isoformat()
            if row is not None and row.updated_at
            else None
        ),
    }


@router.get("/security/ip-allowlist")
def get_ip_allowlist(
    request: Request,
    ctx=Depends(current_context),
    db: Session = Depends(get_db),
):
    """Read the school IP allow-list. Administrators only."""

    require_permission(db, ctx, "school.settings.update")
    row, ready = load_policy_row(db, ctx["tenant_id"])
    data = _ip_allowlist_data(row, request)
    data["available"] = ready
    return data


@router.put("/security/ip-allowlist")
def update_ip_allowlist(
    payload: IpAllowlistUpdate,
    request: Request,
    ctx=Depends(current_context),
    db: Session = Depends(get_db),
):
    """Replace the school IP allow-list.

    Enabling the rule requires the caller's own address to be included, so a
    policy change cannot lock out the administrator who made it. Disabling is
    always allowed.
    """

    require_permission(db, ctx, "school.settings.update")
    _, ready = load_policy_row(db, ctx["tenant_id"])
    if not ready:
        raise HTTPException(
            503,
            "The IP allow-list is unavailable until database migration 023 "
            "is applied",
        )
    try:
        entries = normalize_ip_entries(payload.entries)
    except ValueError as error:
        raise HTTPException(422, str(error)) from None

    client_ip = request_client_ip(request)
    if payload.enabled:
        if not client_ip:
            raise HTTPException(
                422,
                "The client IP address cannot be determined; add a trusted "
                "proxy configuration before enabling the allow-list",
            )
        if not ip_matches(client_ip, entries):
            raise HTTPException(
                422,
                f"Your current IP ({client_ip}) must be included in the "
                "allow-list before it can be enabled",
            )

    row, _ = load_policy_row(db, ctx["tenant_id"])
    if row is None:
        row = _settings_row(db, ctx["tenant_id"], create=True)
    changes = {}
    entries_json = dump_ip_entries(entries)
    if bool(row.ip_allowlist_enabled) != payload.enabled:
        row.ip_allowlist_enabled = payload.enabled
        changes["ip_allowlist_enabled"] = payload.enabled
    if (row.ip_allowlist_json or "") != entries_json:
        row.ip_allowlist_json = entries_json
        changes["ip_allowlist_entries"] = len(entries)
    if changes:
        row.updated_by = ctx["user"].id
        _write_audit(
            db,
            ctx,
            "security.ip_allowlist_updated",
            "settings",
            row.id,
            {**changes, "client_ip": client_ip},
        )
    db.commit()
    db.refresh(row)
    loaded, _ = load_policy_row(db, ctx["tenant_id"])
    return _ip_allowlist_data(loaded or row, request)


def _role_permission_codes(db: Session, role_id: str) -> list[str]:
    rows = db.query(Permission).join(
        RolePermission, RolePermission.permission_id == Permission.id
    ).filter(RolePermission.role_id == role_id).all()
    return sorted(row.code for row in rows)


def _serialize_role(db: Session, role: Role) -> dict:
    return {
        "id": role.id,
        "name": role.name,
        "is_system": role.is_system,
        "permissions": _role_permission_codes(db, role.id),
        "user_count": db.query(UserRole).filter_by(
            tenant_id=role.tenant_id, role_id=role.id
        ).count(),
    }


def _validate_role_name(value: str) -> str:
    name = re.sub(r"[^a-z0-9_-]+", "_", value.strip().lower()).strip("_")
    if len(name) < 2 or len(name) > 80:
        raise HTTPException(
            422, "Role name must be 2-80 characters using letters, digits, _ or -"
        )
    return name


def _validated_permission_codes(value) -> list[str]:
    if not isinstance(value, list) or not all(isinstance(item, str) for item in value):
        raise HTTPException(422, "permissions must be a list of permission codes")
    unknown = sorted({item for item in value if item not in PERMISSIONS})
    if unknown:
        raise HTTPException(422, f"Unknown permission codes: {', '.join(unknown)}")
    return sorted(set(value))


def _set_role_permissions(
    db: Session, role: Role, codes: list[str]
) -> None:
    wanted = {
        row.id
        for row in db.query(Permission).filter(Permission.code.in_(codes)).all()
    } if codes else set()
    current = {
        row.permission_id: row
        for row in db.query(RolePermission).filter_by(role_id=role.id).all()
    }
    for permission_id, row in current.items():
        if permission_id not in wanted:
            db.delete(row)
    for permission_id in wanted:
        if permission_id not in current:
            db.add(RolePermission(role_id=role.id, permission_id=permission_id))
    db.flush()


@router.get("/roles")
def list_roles(ctx=Depends(current_context), db: Session = Depends(get_db)):
    if ctx["membership"].role != "school_admin":
        raise HTTPException(403, "Only school administrators can view roles")
    rows = db.query(Role).filter(
        Role.tenant_id == ctx["tenant_id"]
    ).order_by(Role.is_system.desc(), Role.name.asc()).all()
    return {
        "items": [_serialize_role(db, row) for row in rows],
        "total": len(rows),
        "permission_codes": list(PERMISSIONS),
    }


@router.post("/roles")
def create_role(payload: dict, ctx=Depends(current_context), db: Session = Depends(get_db)):
    if ctx["membership"].role != "school_admin":
        raise HTTPException(403, "Only school administrators can create roles")
    name = _validate_role_name(payload.get("name") or "")
    codes = _validated_permission_codes(payload.get("permissions") or [])
    if db.query(Role).filter_by(tenant_id=ctx["tenant_id"], name=name).first():
        raise HTTPException(409, "A role with that name already exists")
    role = Role(tenant_id=ctx["tenant_id"], name=name, is_system=False)
    db.add(role)
    db.flush()
    _set_role_permissions(db, role, codes)
    _write_audit(
        db, ctx, "role.created", "role", role.id,
        {"name": name, "permissions": codes},
    )
    db.commit()
    db.refresh(role)
    return _serialize_role(db, role)


@router.patch("/roles/{role_id}")
def update_role(
    role_id: str, payload: dict,
    ctx=Depends(current_context), db: Session = Depends(get_db),
):
    if ctx["membership"].role != "school_admin":
        raise HTTPException(403, "Only school administrators can update roles")
    role = db.query(Role).filter(
        Role.id == role_id, Role.tenant_id == ctx["tenant_id"]
    ).first()
    if not role:
        raise HTTPException(404, "Role not found")
    if role.is_system and role.name == "school_admin":
        raise HTTPException(
            403, "The school administrator role always keeps every permission"
        )
    changed = {}
    if "name" in payload and payload["name"] is not None:
        if role.is_system:
            raise HTTPException(403, "System roles cannot be renamed")
        name = _validate_role_name(payload["name"])
        if name != role.name:
            if db.query(Role).filter_by(
                tenant_id=ctx["tenant_id"], name=name
            ).first():
                raise HTTPException(409, "A role with that name already exists")
            role.name = name
            changed["name"] = name
    if "permissions" in payload and payload["permissions"] is not None:
        codes = _validated_permission_codes(payload["permissions"])
        if codes != _role_permission_codes(db, role.id):
            _set_role_permissions(db, role, codes)
            changed["permissions"] = codes
    if changed:
        _write_audit(db, ctx, "role.updated", "role", role.id, changed)
    db.commit()
    db.refresh(role)
    return _serialize_role(db, role)


@router.delete("/roles/{role_id}")
def delete_role(
    role_id: str, ctx=Depends(current_context), db: Session = Depends(get_db)
):
    if ctx["membership"].role != "school_admin":
        raise HTTPException(403, "Only school administrators can delete roles")
    role = db.query(Role).filter(
        Role.id == role_id, Role.tenant_id == ctx["tenant_id"]
    ).first()
    if not role:
        raise HTTPException(404, "Role not found")
    if role.is_system:
        raise HTTPException(403, "System roles cannot be deleted")
    assigned = db.query(UserRole).filter_by(role_id=role.id).count()
    if assigned:
        raise HTTPException(409, "Remove all user assignments before deleting this role")
    db.query(RolePermission).filter_by(role_id=role.id).delete()
    db.delete(role)
    _write_audit(
        db, ctx, "role.deleted", "role", role_id, {"name": role.name}
    )
    db.commit()
    return {"id": role_id, "deleted": True}


@router.get("/users/{user_id}/roles")
def list_user_roles(
    user_id: str, ctx=Depends(current_context), db: Session = Depends(get_db)
):
    if ctx["membership"].role != "school_admin":
        raise HTTPException(403, "Only school administrators can view role assignments")
    membership = db.query(Membership).filter_by(
        tenant_id=ctx["tenant_id"], user_id=user_id
    ).first()
    if not membership:
        raise HTTPException(404, "User not found in this school")
    rows = db.query(Role).join(
        UserRole, UserRole.role_id == Role.id
    ).filter(
        UserRole.tenant_id == ctx["tenant_id"],
        UserRole.user_id == user_id,
    ).all()
    return {
        "user_id": user_id,
        "items": [_serialize_role(db, row) for row in rows],
    }


@router.post("/users/{user_id}/roles")
def assign_user_role(
    user_id: str, payload: dict,
    ctx=Depends(current_context), db: Session = Depends(get_db),
):
    if ctx["membership"].role != "school_admin":
        raise HTTPException(403, "Only school administrators can assign roles")
    if user_id == ctx["user"].id:
        raise HTTPException(422, "You cannot change your own role assignments")
    membership = db.query(Membership).filter_by(
        tenant_id=ctx["tenant_id"], user_id=user_id, status="active"
    ).first()
    if not membership:
        raise HTTPException(404, "Actively enrolled user not found in this school")
    role = db.query(Role).filter(
        Role.id == payload.get("role_id"), Role.tenant_id == ctx["tenant_id"]
    ).first()
    if not role:
        raise HTTPException(404, "Role not found")
    if role.is_system and role.name == "school_admin":
        raise HTTPException(422, "The school administrator role cannot be assigned")
    existing = db.query(UserRole).filter_by(
        tenant_id=ctx["tenant_id"], user_id=user_id, role_id=role.id
    ).first()
    if existing:
        raise HTTPException(409, "That role is already assigned to this user")
    assignment = UserRole(
        tenant_id=ctx["tenant_id"], user_id=user_id, role_id=role.id
    )
    db.add(assignment)
    _write_audit(
        db, ctx, "role.assigned", "user", user_id,
        {"role_id": role.id, "role": role.name},
    )
    db.commit()
    return {"user_id": user_id, "role_id": role.id, "assigned": True}


@router.delete("/users/{user_id}/roles/{role_id}")
def unassign_user_role(
    user_id: str, role_id: str,
    ctx=Depends(current_context), db: Session = Depends(get_db),
):
    if ctx["membership"].role != "school_admin":
        raise HTTPException(403, "Only school administrators can remove role assignments")
    if user_id == ctx["user"].id:
        raise HTTPException(422, "You cannot change your own role assignments")
    assignment = db.query(UserRole).filter_by(
        tenant_id=ctx["tenant_id"], user_id=user_id, role_id=role_id
    ).first()
    if not assignment:
        raise HTTPException(404, "Role assignment not found")
    db.delete(assignment)
    _write_audit(
        db, ctx, "role.unassigned", "user", user_id, {"role_id": role_id}
    )
    db.commit()
    return {"user_id": user_id, "role_id": role_id, "assigned": False}


def _delegation_status(row: DelegatedPermission) -> str:
    if row.revoked_at is not None:
        return "revoked"
    if row.expires_at is not None:
        expires_at = row.expires_at
        if expires_at.tzinfo is None:
            expires_at = expires_at.replace(tzinfo=timezone.utc)
        if expires_at <= datetime.now(timezone.utc):
            return "expired"
    return "active"


def _serialize_delegation(
    row: DelegatedPermission, users: dict[str, User]
) -> dict:
    grantor = users.get(row.grantor_id)
    grantee = users.get(row.grantee_id)
    return {
        "id": row.id,
        "permission_code": row.permission_code,
        "scope_type": row.scope_type,
        "scope_id": row.scope_id,
        "reason": row.reason,
        "status": _delegation_status(row),
        "expires_at": row.expires_at.isoformat() if row.expires_at else None,
        "revoked_at": row.revoked_at.isoformat() if row.revoked_at else None,
        "created_at": row.created_at.isoformat() if row.created_at else None,
        "grantor": (
            {
                "id": grantor.id,
                "email": grantor.email,
                "full_name": grantor.full_name,
            }
            if grantor
            else None
        ),
        "grantee": (
            {
                "id": grantee.id,
                "email": grantee.email,
                "full_name": grantee.full_name,
            }
            if grantee
            else None
        ),
    }


def _delegation_users(
    db: Session, rows: list[DelegatedPermission]
) -> dict[str, User]:
    user_ids = {row.grantor_id for row in rows} | {row.grantee_id for row in rows}
    if not user_ids:
        return {}
    return {
        user.id: user
        for user in db.query(User).filter(User.id.in_(user_ids)).all()
    }


@router.get("/access/permissions")
def list_permissions(
    ctx=Depends(current_context), db: Session = Depends(get_db)
):
    if ctx["membership"].role != "school_admin":
        raise HTTPException(403, "Only school administrators can view permissions")
    return [
        {
            "code": code,
            "description": f"Unified School permission: {code}",
        }
        for code in PERMISSIONS
    ]


@router.get("/delegations")
def list_delegations(
    ctx=Depends(current_context), db: Session = Depends(get_db)
):
    if ctx["membership"].role != "school_admin":
        raise HTTPException(403, "Only school administrators can view delegations")
    rows = db.query(DelegatedPermission).filter(
        DelegatedPermission.tenant_id == ctx["tenant_id"]
    ).order_by(DelegatedPermission.created_at.desc()).limit(200).all()
    users = _delegation_users(db, rows)
    return {
        "items": [_serialize_delegation(row, users) for row in rows],
        "total": len(rows),
    }


@router.get("/delegations/me")
def list_my_delegations(
    ctx=Depends(current_context), db: Session = Depends(get_db)
):
    rows = db.query(DelegatedPermission).filter(
        DelegatedPermission.tenant_id == ctx["tenant_id"],
        DelegatedPermission.grantee_id == ctx["user"].id,
    ).order_by(DelegatedPermission.created_at.desc()).limit(200).all()
    users = _delegation_users(db, rows)
    active_codes = sorted({
        row.permission_code for row in rows if _delegation_status(row) == "active"
    })
    return {
        "permissions": active_codes,
        "items": [_serialize_delegation(row, users) for row in rows],
    }


@router.post("/delegations")
def create_delegation(
    payload: DelegationCreate,
    ctx=Depends(current_context),
    db: Session = Depends(get_db),
):
    if ctx["membership"].role != "school_admin":
        raise HTTPException(403, "Only school administrators can grant delegations")
    if payload.permission_code not in PERMISSIONS:
        raise HTTPException(422, "Unknown permission code")
    if payload.grantee_id == ctx["user"].id:
        raise HTTPException(422, "You cannot delegate permissions to yourself")
    grantee = db.query(User).filter(
        User.id == payload.grantee_id, User.is_active.is_(True)
    ).first()
    membership = db.query(Membership).filter(
        Membership.tenant_id == ctx["tenant_id"],
        Membership.user_id == payload.grantee_id,
        Membership.status == "active",
    ).first()
    if not grantee or not membership:
        raise HTTPException(404, "Grantee not found in this school")
    if payload.permission_code not in effective_permissions(db, ctx):
        raise HTTPException(403, "You cannot grant a permission you do not hold")
    expires_at = payload.expires_at
    if expires_at is not None:
        if expires_at.tzinfo is None:
            expires_at = expires_at.replace(tzinfo=timezone.utc)
        if expires_at <= datetime.now(timezone.utc):
            raise HTTPException(422, "Expiry must be in the future")
    existing = db.query(DelegatedPermission).filter(
        DelegatedPermission.tenant_id == ctx["tenant_id"],
        DelegatedPermission.grantee_id == grantee.id,
        DelegatedPermission.permission_code == payload.permission_code,
    ).all()
    if any(_delegation_status(row) == "active" for row in existing):
        raise HTTPException(409, "An active delegation already exists for this permission")
    row = DelegatedPermission(
        tenant_id=ctx["tenant_id"],
        grantor_id=ctx["user"].id,
        grantee_id=grantee.id,
        permission_code=payload.permission_code,
        scope_type=payload.scope_type,
        scope_id=None,
        expires_at=expires_at,
        reason=payload.reason.strip(),
    )
    db.add(row)
    db.flush()
    _write_audit(
        db,
        ctx,
        "delegation.granted",
        "delegation",
        row.id,
        {
            "permission_code": payload.permission_code,
            "grantee_id": grantee.id,
            "expires_at": expires_at.isoformat() if expires_at else "",
        },
    )
    db.commit()
    db.refresh(row)
    users = {ctx["user"].id: ctx["user"], grantee.id: grantee}
    return _serialize_delegation(row, users)


@router.post("/delegations/{delegation_id}/revoke")
def revoke_delegation(
    delegation_id: str,
    ctx=Depends(current_context),
    db: Session = Depends(get_db),
):
    if ctx["membership"].role != "school_admin":
        raise HTTPException(403, "Only school administrators can revoke delegations")
    row = db.query(DelegatedPermission).filter(
        DelegatedPermission.id == delegation_id,
        DelegatedPermission.tenant_id == ctx["tenant_id"],
    ).first()
    if not row:
        raise HTTPException(404, "Delegation not found")
    if row.revoked_at is not None:
        raise HTTPException(409, "Delegation is already revoked")
    row.revoked_at = datetime.now(timezone.utc)
    _write_audit(
        db,
        ctx,
        "delegation.revoked",
        "delegation",
        row.id,
        {
            "permission_code": row.permission_code,
            "grantee_id": row.grantee_id,
        },
    )
    db.commit()
    db.refresh(row)
    users = _delegation_users(db, [row])
    return _serialize_delegation(row, users)


@router.get("/students", response_model=list[StudentOut])
def list_students(ctx=Depends(current_context), db: Session = Depends(get_db)):
    role = ctx["membership"].role
    query = db.query(Student).filter(Student.tenant_id == ctx["tenant_id"])
    if role == "parent":
        query = query.join(
            ParentStudentLink,
            (ParentStudentLink.student_id == Student.id)
            & (ParentStudentLink.tenant_id == Student.tenant_id),
        ).filter(
            ParentStudentLink.parent_user_id == ctx["user"].id,
            ParentStudentLink.verification_status == "verified",
        )
    elif role == "student":
        query = query.filter(Student.user_id == ctx["user"].id)
    rows = query.order_by(Student.created_at.desc()).all()
    labels = _class_labels(
        db,
        ctx["tenant_id"],
        {row.class_id for row in rows if row.class_id},
    )
    return [
        {
            "id": row.id,
            "admission_number": row.admission_number,
            "full_name": row.full_name,
            "class_name": labels.get(row.class_id or "", row.class_name or ""),
            "class_id": row.class_id,
            "status": row.status,
        }
        for row in rows
    ]

@router.post("/students", response_model=StudentOut)
def create_student(payload: StudentCreate, ctx=Depends(current_context), db: Session = Depends(get_db)):
    if ctx["membership"].role not in ("school_admin", "principal", "teacher"):
        raise HTTPException(403, "Insufficient permissions")
    enforce_plan_limit(db, ctx["tenant_id"], "students")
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
    if student.class_id and not student.class_name:
        student.class_name = _class_labels(
            db, ctx["tenant_id"], {student.class_id}
        ).get(student.class_id, "")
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
    campus_ids = {row.campus_id for row in rows if row.campus_id}
    session_ids = {row.academic_session_id for row in rows if row.academic_session_id}
    campuses = {
        item.id: item.name
        for item in db.query(Campus).filter(
            Campus.tenant_id == ctx["tenant_id"], Campus.id.in_(campus_ids)
        ).all()
    } if campus_ids else {}
    sessions = {
        item.id: item.name
        for item in db.query(AcademicSession).filter(
            AcademicSession.tenant_id == ctx["tenant_id"],
            AcademicSession.id.in_(session_ids),
        ).all()
    } if session_ids else {}
    return [
        {
            "id": x.id,
            "name": x.name,
            "section": x.section,
            "campus_id": x.campus_id,
            "campus_name": campuses.get(x.campus_id or "", ""),
            "academic_session_id": x.academic_session_id,
            "academic_session_name": sessions.get(x.academic_session_id or "", ""),
        }
        for x in rows
    ]

@router.post("/classes")
def create_class(payload: ClassCreate, ctx=Depends(current_context), db: Session = Depends(get_db)):
    if ctx["membership"].role not in ("school_admin", "principal"):
        raise HTTPException(403, "Insufficient permissions")
    if payload.campus_id:
        _structure_campus(payload.campus_id, ctx, db)
    if payload.academic_session_id:
        _structure_session(payload.academic_session_id, ctx, db)
    row = SchoolClass(tenant_id=ctx["tenant_id"], **payload.model_dump())
    db.add(row); db.commit(); db.refresh(row)
    return {
        "id": row.id,
        "name": row.name,
        "section": row.section,
        "campus_id": row.campus_id,
        "academic_session_id": row.academic_session_id,
    }


# ---------------------------------------------------------------------------
# P1 — Campuses, academic sessions, sections and enrollments
# ---------------------------------------------------------------------------

STRUCTURE_ADMIN_ROLES = ("school_admin", "principal")
STRUCTURE_VIEW_ROLES = ("school_admin", "principal", "teacher")


def _require_structure_admin(ctx: dict) -> None:
    if ctx["membership"].role not in STRUCTURE_ADMIN_ROLES:
        raise HTTPException(403, "Only school administrators can manage academic structure")


def _require_structure_view(ctx: dict) -> None:
    if ctx["membership"].role not in STRUCTURE_VIEW_ROLES:
        raise HTTPException(403, "Academic structure is not accessible for this role")


def _structure_campus(campus_id: str, ctx: dict, db: Session) -> Campus:
    row = db.query(Campus).filter(
        Campus.id == campus_id,
        Campus.tenant_id == ctx["tenant_id"],
    ).first()
    if not row:
        raise HTTPException(404, "Campus not found")
    return row


def _structure_session(session_id: str, ctx: dict, db: Session) -> AcademicSession:
    row = db.query(AcademicSession).filter(
        AcademicSession.id == session_id,
        AcademicSession.tenant_id == ctx["tenant_id"],
    ).first()
    if not row:
        raise HTTPException(404, "Academic session not found")
    return row


def _structure_class(class_id: str, ctx: dict, db: Session) -> SchoolClass:
    row = db.query(SchoolClass).filter(
        SchoolClass.id == class_id,
        SchoolClass.tenant_id == ctx["tenant_id"],
    ).first()
    if not row:
        raise HTTPException(404, "Class not found")
    return row


def _campus_data(row: Campus) -> dict:
    return {
        "id": row.id,
        "name": row.name,
        "code": row.code,
        "address": row.address,
        "status": row.status,
        "created_at": row.created_at.isoformat() if row.created_at else None,
    }


def _session_data(row: AcademicSession) -> dict:
    return {
        "id": row.id,
        "name": row.name,
        "start_date": row.start_date,
        "end_date": row.end_date,
        "status": row.status,
        "created_at": row.created_at.isoformat() if row.created_at else None,
    }


def _enrollment_data(
    row: Enrollment,
    student: Student | None,
    class_row: SchoolClass | None,
    session: AcademicSession | None,
) -> dict:
    class_label = f"{class_row.name} · {class_row.section}" if class_row else ""
    return {
        "id": row.id,
        "student_id": row.student_id,
        "student_name": student.full_name if student else "",
        "admission_number": student.admission_number if student else "",
        "class_id": row.class_id,
        "class_label": class_label,
        "academic_session_id": row.academic_session_id,
        "academic_session_name": session.name if session else "",
        "status": row.status,
        "enrolled_at": row.enrolled_at.isoformat() if row.enrolled_at else None,
    }


def _enrollment_rows_data(db: Session, ctx: dict, rows: list[Enrollment]) -> list[dict]:
    if not rows:
        return []
    student_ids = {row.student_id for row in rows}
    class_ids = {row.class_id for row in rows}
    session_ids = {row.academic_session_id for row in rows}
    students = {
        item.id: item
        for item in db.query(Student).filter(
            Student.tenant_id == ctx["tenant_id"], Student.id.in_(student_ids)
        ).all()
    }
    classes = {
        item.id: item
        for item in db.query(SchoolClass).filter(
            SchoolClass.tenant_id == ctx["tenant_id"], SchoolClass.id.in_(class_ids)
        ).all()
    }
    sessions = {
        item.id: item
        for item in db.query(AcademicSession).filter(
            AcademicSession.tenant_id == ctx["tenant_id"],
            AcademicSession.id.in_(session_ids),
        ).all()
    }
    return [
        _enrollment_data(
            row,
            students.get(row.student_id),
            classes.get(row.class_id),
            sessions.get(row.academic_session_id),
        )
        for row in rows
    ]


@router.get("/campuses")
def list_campuses(
    include_archived: bool = False,
    ctx=Depends(current_context),
    db: Session = Depends(get_db),
):
    _require_structure_view(ctx)
    query = db.query(Campus).filter(Campus.tenant_id == ctx["tenant_id"])
    if not include_archived:
        query = query.filter(Campus.status == "active")
    rows = query.order_by(Campus.name.asc()).all()
    return [_campus_data(row) for row in rows]


@router.post("/campuses")
def create_campus(
    payload: CampusCreate,
    ctx=Depends(current_context),
    db: Session = Depends(get_db),
):
    _require_structure_admin(ctx)
    name = payload.name.strip()
    if db.query(Campus).filter(
        Campus.tenant_id == ctx["tenant_id"], Campus.name == name
    ).first():
        raise HTTPException(409, "A campus with this name already exists")
    row = Campus(
        tenant_id=ctx["tenant_id"],
        name=name,
        code=payload.code.strip().upper(),
        address=payload.address.strip(),
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    return _campus_data(row)


@router.post("/campuses/{campus_id}/archive")
def archive_campus(
    campus_id: str,
    ctx=Depends(current_context),
    db: Session = Depends(get_db),
):
    _require_structure_admin(ctx)
    row = _structure_campus(campus_id, ctx, db)
    if row.status == "archived":
        raise HTTPException(409, "Campus is already archived")
    if db.query(SchoolClass).filter(
        SchoolClass.tenant_id == ctx["tenant_id"],
        SchoolClass.campus_id == row.id,
    ).first():
        raise HTTPException(409, "Move or remove classes before archiving this campus")
    row.status = "archived"
    db.commit()
    db.refresh(row)
    return _campus_data(row)


@router.get("/academic-sessions")
def list_academic_sessions(
    include_archived: bool = False,
    ctx=Depends(current_context),
    db: Session = Depends(get_db),
):
    _require_structure_view(ctx)
    query = db.query(AcademicSession).filter(
        AcademicSession.tenant_id == ctx["tenant_id"]
    )
    if not include_archived:
        query = query.filter(AcademicSession.status == "active")
    rows = query.order_by(AcademicSession.start_date.desc()).all()
    return [_session_data(row) for row in rows]


@router.post("/academic-sessions")
def create_academic_session(
    payload: AcademicSessionCreate,
    ctx=Depends(current_context),
    db: Session = Depends(get_db),
):
    _require_structure_admin(ctx)
    if payload.end_date < payload.start_date:
        raise HTTPException(422, "Session end date cannot be before the start date")
    name = payload.name.strip()
    if db.query(AcademicSession).filter(
        AcademicSession.tenant_id == ctx["tenant_id"],
        AcademicSession.name == name,
    ).first():
        raise HTTPException(409, "An academic session with this name already exists")
    if db.query(AcademicSession).filter(
        AcademicSession.tenant_id == ctx["tenant_id"],
        AcademicSession.status == "active",
    ).first():
        raise HTTPException(
            409, "An active academic session already exists; archive it first"
        )
    row = AcademicSession(
        tenant_id=ctx["tenant_id"],
        name=name,
        start_date=payload.start_date.isoformat(),
        end_date=payload.end_date.isoformat(),
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    return _session_data(row)


@router.post("/academic-sessions/{session_id}/archive")
def archive_academic_session(
    session_id: str,
    ctx=Depends(current_context),
    db: Session = Depends(get_db),
):
    _require_structure_admin(ctx)
    row = _structure_session(session_id, ctx, db)
    if row.status == "archived":
        raise HTTPException(409, "Academic session is already archived")
    row.status = "archived"
    db.commit()
    db.refresh(row)
    return _session_data(row)


def _enroll_student(
    db: Session,
    ctx: dict,
    student: Student,
    class_row: SchoolClass,
    session: AcademicSession,
) -> Enrollment:
    existing = db.query(Enrollment).filter(
        Enrollment.tenant_id == ctx["tenant_id"],
        Enrollment.student_id == student.id,
        Enrollment.academic_session_id == session.id,
    ).first()
    if existing:
        if existing.status == "active":
            raise HTTPException(
                409,
                "Student is already enrolled for this academic session",
            )
        existing.status = "active"
        existing.class_id = class_row.id
        existing.enrolled_at = datetime.now(timezone.utc)
        student.class_id = class_row.id
        student.class_name = f"{class_row.name} · {class_row.section}"
        db.flush()
        return existing
    row = Enrollment(
        tenant_id=ctx["tenant_id"],
        student_id=student.id,
        class_id=class_row.id,
        academic_session_id=session.id,
    )
    db.add(row)
    student.class_id = class_row.id
    student.class_name = f"{class_row.name} · {class_row.section}"
    db.flush()
    return row


@router.get("/enrollments")
def list_enrollments(
    class_id: str | None = None,
    academic_session_id: str | None = None,
    student_id: str | None = None,
    status: str | None = None,
    ctx=Depends(current_context),
    db: Session = Depends(get_db),
):
    _require_structure_view(ctx)
    query = db.query(Enrollment).filter(Enrollment.tenant_id == ctx["tenant_id"])
    if class_id:
        _structure_class(class_id, ctx, db)
        query = query.filter(Enrollment.class_id == class_id)
    if academic_session_id:
        _structure_session(academic_session_id, ctx, db)
        query = query.filter(Enrollment.academic_session_id == academic_session_id)
    if student_id:
        _attendance_student(student_id, ctx, db)
        query = query.filter(Enrollment.student_id == student_id)
    if status:
        if status not in ("active", "completed", "withdrawn"):
            raise HTTPException(422, "Unknown enrollment status")
        query = query.filter(Enrollment.status == status)
    rows = query.order_by(Enrollment.created_at.desc()).all()
    return _enrollment_rows_data(db, ctx, rows)


@router.post("/enrollments")
def create_enrollment(
    payload: EnrollmentCreate,
    ctx=Depends(current_context),
    db: Session = Depends(get_db),
):
    _require_structure_admin(ctx)
    student = _attendance_student(payload.student_id, ctx, db)
    class_row = _structure_class(payload.class_id, ctx, db)
    session = _structure_session(payload.academic_session_id, ctx, db)
    if session.status != "active":
        raise HTTPException(409, "Cannot enroll into an archived academic session")
    row = _enroll_student(db, ctx, student, class_row, session)
    db.commit()
    db.refresh(row)
    return _enrollment_rows_data(db, ctx, [row])[0]


@router.post("/enrollments/bulk")
def bulk_create_enrollments(
    payload: EnrollmentBulkCreate,
    ctx=Depends(current_context),
    db: Session = Depends(get_db),
):
    _require_structure_admin(ctx)
    class_row = _structure_class(payload.class_id, ctx, db)
    session = _structure_session(payload.academic_session_id, ctx, db)
    if session.status != "active":
        raise HTTPException(409, "Cannot enroll into an archived academic session")
    unique_ids = list(dict.fromkeys(payload.student_ids))
    students = {
        item.id: item
        for item in db.query(Student).filter(
            Student.tenant_id == ctx["tenant_id"], Student.id.in_(unique_ids)
        ).all()
    }
    existing = {
        item.student_id: item
        for item in db.query(Enrollment).filter(
            Enrollment.tenant_id == ctx["tenant_id"],
            Enrollment.academic_session_id == session.id,
            Enrollment.student_id.in_(unique_ids),
        ).all()
    }
    created: list[Enrollment] = []
    errors = []
    for student_id in unique_ids:
        student = students.get(student_id)
        if not student:
            errors.append({"student_id": student_id, "error": "Student not found"})
            continue
        previous = existing.get(student_id)
        if previous and previous.status == "active":
            errors.append(
                {"student_id": student_id, "error": "Already enrolled for this session"}
            )
            continue
        created.append(_enroll_student(db, ctx, student, class_row, session))
    db.commit()
    for row in created:
        db.refresh(row)
    return {
        "created": len(created),
        "skipped": len(errors),
        "errors": errors,
        "enrollments": _enrollment_rows_data(db, ctx, created),
    }


@router.post("/enrollments/{enrollment_id}/withdraw")
def withdraw_enrollment(
    enrollment_id: str,
    ctx=Depends(current_context),
    db: Session = Depends(get_db),
):
    _require_structure_admin(ctx)
    row = db.query(Enrollment).filter(
        Enrollment.id == enrollment_id,
        Enrollment.tenant_id == ctx["tenant_id"],
    ).first()
    if not row:
        raise HTTPException(404, "Enrollment not found")
    if row.status != "active":
        raise HTTPException(409, "Only active enrollments can be withdrawn")
    row.status = "withdrawn"
    student = db.query(Student).filter(
        Student.id == row.student_id,
        Student.tenant_id == ctx["tenant_id"],
    ).first()
    if student and student.class_id == row.class_id:
        student.class_id = None
        student.class_name = ""
    db.commit()
    db.refresh(row)
    return _enrollment_rows_data(db, ctx, [row])[0]


@router.get("/students/{student_id}/enrollments")
def list_student_enrollments(
    student_id: str,
    ctx=Depends(current_context),
    db: Session = Depends(get_db),
):
    student = _attendance_student(student_id, ctx, db)
    _require_student_attendance_access(student, ctx, db)
    rows = db.query(Enrollment).filter(
        Enrollment.tenant_id == ctx["tenant_id"],
        Enrollment.student_id == student.id,
    ).order_by(Enrollment.created_at.desc()).all()
    return _enrollment_rows_data(db, ctx, rows)

@router.get("/chat/conversations")
def conversations(ctx=Depends(current_context), db: Session = Depends(get_db)):
    tenant_id, user_id = ctx["tenant_id"], ctx["user"].id
    rows = db.query(Conversation).join(ConversationMember).filter(
        Conversation.tenant_id == tenant_id,
        ConversationMember.user_id == user_id,
        ConversationMember.status == "active",
    ).all()
    return [
        {
            "id": x.id,
            "title": x.title,
            "kind": x.kind,
            "created_by": x.created_by,
        }
        for x in rows
    ]

@router.post("/chat/conversations")
def create_conversation(payload: ConversationCreate, ctx=Depends(current_context), db: Session = Depends(get_db)):
    row = Conversation(tenant_id=ctx["tenant_id"], title=payload.title, kind=payload.kind, created_by=ctx["user"].id)
    db.add(row); db.flush()
    db.add(ConversationMember(
        tenant_id=ctx["tenant_id"],
        conversation_id=row.id,
        user_id=ctx["user"].id,
        role_in_group="owner",
        added_by=ctx["user"].id,
    ))
    db.commit(); db.refresh(row)
    return {"id": row.id, "title": row.title, "kind": row.kind, "created_by": row.created_by}


def _conversation_for_user(
    conversation_id: str, ctx: dict, db: Session
) -> tuple[Conversation, ConversationMember]:
    conversation = db.query(Conversation).filter_by(
        id=conversation_id, tenant_id=ctx["tenant_id"]
    ).first()
    if not conversation:
        raise HTTPException(403, "Not a conversation member")
    member = db.query(ConversationMember).filter_by(
        tenant_id=ctx["tenant_id"],
        conversation_id=conversation_id,
        user_id=ctx["user"].id,
        status="active",
    ).first()
    if not member:
        raise HTTPException(403, "Not a conversation member")
    return conversation, member


@router.get("/chat/conversations/{conversation_id}/members")
def list_conversation_members(
    conversation_id: str, ctx=Depends(current_context), db: Session = Depends(get_db)
):
    conversation, _ = _conversation_for_user(conversation_id, ctx, db)
    rows = db.query(ConversationMember, User).join(
        User, User.id == ConversationMember.user_id
    ).filter(
        ConversationMember.tenant_id == ctx["tenant_id"],
        ConversationMember.conversation_id == conversation_id,
        ConversationMember.status == "active",
    ).order_by(ConversationMember.joined_at.asc()).all()
    return [
        {
            "id": member.id,
            "user_id": member.user_id,
            "full_name": user.full_name,
            "email": user.email,
            "role_in_group": member.role_in_group,
            "joined_at": member.joined_at.isoformat() if member.joined_at else None,
            "is_creator": member.user_id == conversation.created_by,
        }
        for member, user in rows
    ]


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
    is_admin = ctx["membership"].role == "school_admin"
    if conversation.created_by != ctx["user"].id:
        raise HTTPException(403, "Only the conversation creator can add members")
    membership = db.query(Membership).filter_by(
        tenant_id=ctx["tenant_id"],
        user_id=payload.user_id,
        status="active",
    ).first()
    if not membership:
        raise HTTPException(404, "User is not an active member of this school")
    existing = db.query(ConversationMember).filter_by(
        tenant_id=ctx["tenant_id"],
        conversation_id=conversation_id,
        user_id=payload.user_id,
    ).first()
    if existing and existing.status == "active":
        raise HTTPException(409, "User is already a conversation member")
    if existing:
        existing.status = "active"
        existing.removed_at = None
        existing.removed_by = None
        existing.added_by = ctx["user"].id
        existing.joined_at = datetime.now(timezone.utc)
        member = existing
    else:
        member = ConversationMember(
            tenant_id=ctx["tenant_id"],
            conversation_id=conversation_id,
            user_id=payload.user_id,
            role_in_group="member",
            added_by=ctx["user"].id,
        )
        db.add(member)
    _write_audit(
        db,
        ctx,
        "chat.member_added",
        "conversation",
        conversation_id,
        {"user_id": payload.user_id},
    )
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "User is already a conversation member")
    return {"id": member.id, "conversation_id": conversation_id, "user_id": member.user_id}


@router.delete("/chat/conversations/{conversation_id}/members/{user_id}")
async def remove_conversation_member(
    conversation_id: str,
    user_id: str,
    ctx=Depends(current_context),
    db: Session = Depends(get_db),
):
    def _remove() -> dict:
        conversation = db.query(Conversation).filter_by(
            id=conversation_id,
            tenant_id=ctx["tenant_id"],
        ).first()
        if not conversation:
            raise HTTPException(404, "Conversation not found")
        is_admin = ctx["membership"].role == "school_admin"
        if conversation.created_by != ctx["user"].id and not is_admin:
            raise HTTPException(403, "Only the conversation creator or a school administrator can remove members")
        if user_id == conversation.created_by:
            raise HTTPException(403, "The conversation creator cannot be removed")
        member = db.query(ConversationMember).filter_by(
            tenant_id=ctx["tenant_id"],
            conversation_id=conversation_id,
            user_id=user_id,
            status="active",
        ).first()
        if not member:
            raise HTTPException(404, "Active conversation member not found")
        member.status = "removed"
        member.removed_at = datetime.now(timezone.utc)
        member.removed_by = ctx["user"].id
        _write_audit(
            db,
            ctx,
            "chat.member_removed",
            "conversation",
            conversation_id,
            {"user_id": user_id},
        )
        db.commit()
        return {
            "status": "removed",
            "conversation_id": conversation_id,
            "user_id": user_id,
        }

    result = await run_in_threadpool(_remove)
    # Every instance re-checks its sockets and closes the removed member.
    await _chat_broadcast(db, conversation_id, {"type": "membership_sync"})
    return result


@router.get("/chat/conversations/{conversation_id}/messages")
def list_messages(conversation_id: str, ctx=Depends(current_context), db: Session = Depends(get_db)):
    _conversation_for_user(conversation_id, ctx, db)
    rows = db.query(Message).filter_by(tenant_id=ctx["tenant_id"], conversation_id=conversation_id).order_by(Message.created_at.asc()).limit(200).all()
    return [{"id": x.id, "sender_id": x.sender_id, "content": x.content, "created_at": x.created_at.isoformat()} for x in rows]

def _chat_message_data(row: Message) -> dict:
    return {
        "id": row.id,
        "conversation_id": row.conversation_id,
        "sender_id": row.sender_id,
        "content": row.content,
        "created_at": row.created_at.isoformat(),
    }


def _chat_can_participate(
    db: Session,
    user_id: str,
    token_version: int,
    tenant_id: str,
    conversation_id: str,
) -> bool:
    """Re-check user state and active membership against the database.

    Column queries are used deliberately so the Session identity map cannot
    serve a stale ``active`` membership after a removal or a token revocation.
    """

    try:
        user_row = db.execute(
            select(User.is_active, User.token_version).where(User.id == user_id)
        ).first()
        member_status = db.execute(
            select(ConversationMember.status).where(
                ConversationMember.tenant_id == tenant_id,
                ConversationMember.conversation_id == conversation_id,
                ConversationMember.user_id == user_id,
            )
        ).scalar()
    finally:
        db.rollback()
    if not user_row or not user_row.is_active:
        return False
    if int(user_row.token_version or 0) != int(token_version or 0):
        return False
    return member_status == "active"


def _chat_ws_identity(
    db: Session,
    token: str,
    tenant_id: str,
    conversation_id: str,
) -> tuple[dict | None, tuple[int, str] | None]:
    claims = decode_access_token(token)
    if not claims:
        return None, (4401, "Invalid or expired token")
    try:
        user_row = db.execute(
            select(User.id, User.is_active, User.token_version).where(
                User.id == claims["sub"]
            )
        ).first()
        if not user_row or not user_row.is_active:
            return None, (4401, "User not found or inactive")
        if int(claims.get("ver") or 0) != int(user_row.token_version or 0):
            return None, (4401, "Session has been revoked")
        school_membership = db.execute(
            select(Membership.id).where(
                Membership.user_id == user_row.id,
                Membership.tenant_id == tenant_id,
                Membership.status == "active",
            )
        ).first()
        if not school_membership:
            return None, (4403, "No active school membership")
        conversation = db.execute(
            select(Conversation.id).where(
                Conversation.id == conversation_id,
                Conversation.tenant_id == tenant_id,
            )
        ).first()
        if not conversation:
            return None, (4403, "Conversation not available")
        member = db.execute(
            select(ConversationMember.id).where(
                ConversationMember.tenant_id == tenant_id,
                ConversationMember.conversation_id == conversation_id,
                ConversationMember.user_id == user_row.id,
                ConversationMember.status == "active",
            )
        ).first()
        if not member:
            return None, (4403, "Not a conversation member")
        return {
            "user_id": user_row.id,
            "token_version": int(user_row.token_version or 0),
        }, None
    finally:
        db.rollback()


def _chat_store_message(
    db: Session,
    user_id: str,
    token_version: int,
    tenant_id: str,
    conversation_id: str,
    content: str,
) -> dict | None:
    if not _chat_can_participate(
        db, user_id, token_version, tenant_id, conversation_id
    ):
        return None
    row = Message(
        tenant_id=tenant_id,
        conversation_id=conversation_id,
        sender_id=user_id,
        content=content,
        message_type="text",
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    data = _chat_message_data(row)
    db.rollback()
    return data


async def _deliver_chat_payload(
    db: Session, conversation_id: str, payload: dict
) -> None:
    """Deliver a frame only to connections that are still allowed to read."""

    control_only = payload.get("type") == "membership_sync"
    for connection in await chat_realtime.snapshot(conversation_id):
        try:
            allowed = await run_in_threadpool(
                _chat_can_participate,
                db,
                connection.user_id,
                connection.token_version,
                connection.tenant_id,
                conversation_id,
            )
        except SQLAlchemyError:
            allowed = False
        if not allowed:
            await chat_realtime.remove(conversation_id, connection)
            try:
                await connection.websocket.close(
                    code=4403, reason="Not a conversation member"
                )
            except Exception:
                pass
            continue
        if control_only:
            continue
        try:
            await connection.websocket.send_json(payload)
        except Exception:
            await chat_realtime.remove(conversation_id, connection)


async def _chat_broadcast(
    db: Session, conversation_id: str, payload: dict
) -> None:
    """Publish to the shared backplane, else deliver to this process only.

    With Redis configured every instance (including this one) receives the
    event through its subscriber, so the direct local pass is skipped to avoid
    duplicate frames. If publishing fails, local delivery keeps chat working
    instead of dropping the message.
    """

    published = await chat_backplane.publish(conversation_id, payload)
    if published:
        return
    await _deliver_chat_payload(db, conversation_id, payload)


async def _handle_chat_backplane_event(
    conversation_id: str, raw: str
) -> None:
    """Deliver a frame received from the shared backplane to local sockets."""

    try:
        payload = json.loads(raw)
    except (TypeError, ValueError):
        return
    if not isinstance(payload, dict):
        return
    db = SessionLocal()
    try:
        await _deliver_chat_payload(db, conversation_id, payload)
    finally:
        db.close()


async def start_chat_backplane() -> None:
    await chat_backplane.start(_handle_chat_backplane_event)


async def stop_chat_backplane() -> None:
    await chat_backplane.stop()


@router.post("/chat/conversations/{conversation_id}/messages")
async def send_message(
    conversation_id: str,
    payload: MessageCreate,
    ctx=Depends(current_context),
    db: Session = Depends(get_db),
):
    def _create() -> dict:
        _conversation_for_user(conversation_id, ctx, db)
        row = Message(
            tenant_id=ctx["tenant_id"],
            conversation_id=conversation_id,
            sender_id=ctx["user"].id,
            **payload.model_dump(),
        )
        db.add(row)
        db.commit()
        db.refresh(row)
        data = _chat_message_data(row)
        db.rollback()
        return data

    message = await run_in_threadpool(_create)
    await _chat_broadcast(
        db, conversation_id, {"type": "message", "message": message}
    )
    return message


@router.websocket("/chat/conversations/{conversation_id}/ws")
async def chat_conversation_websocket(
    websocket: WebSocket,
    conversation_id: str,
    token: str | None = Query(default=None),
    tenant_id: str | None = Query(default=None),
    db: Session = Depends(get_db),
):
    """Realtime chat transport.

    Authentication uses the ``token``/``tenant_id`` query parameters (browsers
    cannot set an Authorization header during the WebSocket handshake) and also
    accepts the ``Authorization`` and ``X-Tenant-Id`` headers for non-browser
    clients. Every write re-checks the database, so removed members are closed
    out even if their socket is still attached.
    """

    await websocket.accept()
    origin = websocket.headers.get("origin")
    allowed_origins = {
        item.strip() for item in settings.cors_origins.split(",") if item.strip()
    }
    if origin and allowed_origins and origin not in allowed_origins:
        await websocket.close(code=4403, reason="Origin not allowed")
        return

    authorization = websocket.headers.get("authorization", "")
    header_token = (
        authorization[7:].strip()
        if authorization.lower().startswith("bearer ")
        else None
    )
    effective_token = token or header_token
    effective_tenant = tenant_id or websocket.headers.get("x-tenant-id")
    if not effective_token or not effective_tenant:
        await websocket.close(code=4401, reason="Missing token or tenant")
        return

    identity, rejection = await run_in_threadpool(
        _chat_ws_identity,
        db,
        effective_token,
        effective_tenant,
        conversation_id,
    )
    if rejection:
        await websocket.close(code=rejection[0], reason=rejection[1])
        return

    ip_allowed = await run_in_threadpool(
        websocket_ip_allowed,
        db,
        effective_tenant,
        websocket.client.host if websocket.client else None,
        websocket.headers.get("x-forwarded-for"),
        websocket.headers.get("x-real-ip"),
    )
    if not ip_allowed:
        await websocket.close(
            code=4403, reason="Access restricted by school IP allow-list"
        )
        return

    connection = ChatConnection(
        websocket=websocket,
        user_id=identity["user_id"],
        tenant_id=effective_tenant,
        token_version=identity["token_version"],
    )
    await chat_realtime.add(conversation_id, connection)
    await websocket.send_json(
        {
            "type": "ready",
            "conversation_id": conversation_id,
            "user_id": connection.user_id,
        }
    )
    try:
        while True:
            raw = await websocket.receive_text()
            if len(raw.encode("utf-8")) > 65536:
                await websocket.send_json(
                    {"type": "error", "detail": "Message frame is too large"}
                )
                continue
            try:
                data = json.loads(raw)
            except (TypeError, ValueError):
                await websocket.send_json(
                    {"type": "error", "detail": "Message must be valid JSON"}
                )
                continue
            content = data.get("content") if isinstance(data, dict) else None
            if not isinstance(content, str) or not 1 <= len(content) <= 10000:
                await websocket.send_json(
                    {
                        "type": "error",
                        "detail": "content must be between 1 and 10000 characters",
                    }
                )
                continue
            try:
                message = await run_in_threadpool(
                    _chat_store_message,
                    db,
                    connection.user_id,
                    connection.token_version,
                    effective_tenant,
                    conversation_id,
                    content,
                )
            except SQLAlchemyError:
                await websocket.send_json(
                    {"type": "error", "detail": "Message could not be stored"}
                )
                continue
            if message is None:
                await chat_realtime.remove(conversation_id, connection)
                await websocket.close(
                    code=4403, reason="Not a conversation member"
                )
                break
            await _chat_broadcast(
                db, conversation_id, {"type": "message", "message": message}
            )
    except WebSocketDisconnect:
        pass
    finally:
        await chat_realtime.remove(conversation_id, connection)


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
        "access_token": create_access_token(ctx["user"].id, ctx["user"].token_version),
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
        existing = db.query(ParentStudentLink).filter_by(
            tenant_id=ctx["tenant_id"],
            parent_user_id=parent.id,
            student_id=student.id,
        ).first()
        if not existing:
            raise HTTPException(409, "Parent/student link already exists")
        if existing.verification_status in ("pending", "verified"):
            raise HTTPException(
                409,
                "A link for this parent and student already exists",
            )
        existing.verification_status = "pending"
        existing.relationship_label = payload.get("relationship_label", "guardian")
        db.commit()
        db.refresh(existing)
        return {"id": existing.id, "verification_status": existing.verification_status}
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


@router.post("/parent-links/{link_id}/reject")
def reject_parent_link(link_id: str, ctx=Depends(current_context), db: Session = Depends(get_db)):
    require_permission(db, ctx, "parents.create")
    link = db.query(ParentStudentLink).filter(
        ParentStudentLink.id == link_id,
        ParentStudentLink.tenant_id == ctx["tenant_id"],
    ).first()
    if not link:
        raise HTTPException(404, "Parent/student link not found")
    if link.verification_status != "pending":
        raise HTTPException(409, "Only pending links can be rejected")
    link.verification_status = "rejected"
    db.commit()
    return {"id": link.id, "verification_status": link.verification_status}


@router.post("/parent-links/{link_id}/revoke")
def revoke_parent_link(link_id: str, ctx=Depends(current_context), db: Session = Depends(get_db)):
    require_permission(db, ctx, "parents.create")
    link = db.query(ParentStudentLink).filter(
        ParentStudentLink.id == link_id,
        ParentStudentLink.tenant_id == ctx["tenant_id"],
    ).first()
    if not link:
        raise HTTPException(404, "Parent/student link not found")
    if link.verification_status != "verified":
        raise HTTPException(409, "Only verified links can be revoked")
    link.verification_status = "revoked"
    db.commit()
    return {"id": link.id, "verification_status": link.verification_status}


@router.get("/parent-links")
def list_parent_links(ctx=Depends(current_context), db: Session = Depends(get_db)):
    role = ctx["membership"].role
    if role not in ("school_admin", "principal", "teacher", "parent"):
        raise HTTPException(403, "Parent links are not accessible")
    query = db.query(ParentStudentLink, Student, User).join(
        Student,
        (Student.id == ParentStudentLink.student_id)
        & (Student.tenant_id == ParentStudentLink.tenant_id),
    ).join(User, User.id == ParentStudentLink.parent_user_id).filter(
        ParentStudentLink.tenant_id == ctx["tenant_id"]
    )
    if role == "parent":
        query = query.filter(ParentStudentLink.parent_user_id == ctx["user"].id)
    return [
        {
            "id": link.id,
            "parent_user_id": link.parent_user_id,
            "parent_name": parent.full_name,
            "parent_email": parent.email,
            "student_id": link.student_id,
            "student_name": student.full_name,
            "student_admission_number": student.admission_number,
            "student_class_name": student.class_name,
            "relationship_label": link.relationship_label,
            "verification_status": link.verification_status,
        }
        for link, student, parent in query.order_by(Student.full_name.asc()).all()
    ]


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
    row = _complaint_or_404(complaint_id, ctx, db)
    manager = _complaint_manager(ctx)
    names = {
        item.id: item.full_name
        for item in db.query(User).filter(
            User.id.in_({row.submitted_by, row.assigned_to} - {None})
        ).all()
    }
    data = _complaint_row(db, row, names)
    data["history"] = _complaint_history_data(db, row.id, ctx, manager)
    return data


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


# ---------------------------------------------------------------------------
# Complaint and suggestion dashboards
# ---------------------------------------------------------------------------

COMPLAINT_MANAGER_ROLES = ("school_admin", "principal")
COMPLAINT_STAFF_ROLES = ("school_admin", "principal", "teacher")
COMPLAINT_TRANSITIONS = {
    "submitted": {"under_review", "assigned", "rejected"},
    "under_review": {"assigned", "action_taken", "resolved", "rejected"},
    "assigned": {"under_review", "action_taken", "resolved"},
    "action_taken": {"resolved", "reopened"},
    "resolved": {"reopened"},
    "reopened": {"under_review", "assigned", "resolved"},
    "rejected": set(),
}
SUGGESTION_STATUSES = ("under_review", "planned", "in_progress", "implemented", "declined")


def _complaint_manager(ctx: dict) -> bool:
    return ctx["membership"].role in COMPLAINT_MANAGER_ROLES


def _complaint_row(db: Session, row: Complaint, names: dict[str, str]) -> dict:
    settings_row = _settings_row(db, row.tenant_id)
    sla_hours = settings_row.complaint_sla_hours if settings_row else 48
    created_at = row.created_at
    overdue = False
    if (
        sla_hours
        and row.status not in ("resolved", "rejected")
        and created_at is not None
    ):
        if created_at.tzinfo is None:
            created_at = created_at.replace(tzinfo=timezone.utc)
        overdue = (
            datetime.now(timezone.utc) - created_at
        ) > timedelta(hours=sla_hours)
    return {
        "id": row.id,
        "tracking_code": row.tracking_code,
        "sla_hours": sla_hours,
        "overdue": overdue,
        "category": row.category,
        "title": row.title,
        "description": row.description,
        "priority": row.priority,
        "status": row.status,
        "confidential": row.confidential,
        "assigned_to": row.assigned_to,
        "assigned_name": names.get(row.assigned_to or "", ""),
        "submitted_by": row.submitted_by,
        "submitter_name": names.get(row.submitted_by, ""),
        "created_at": row.created_at.isoformat() if row.created_at else None,
        "updated_at": row.updated_at.isoformat() if row.updated_at else None,
    }


def _complaint_visible(row: Complaint, ctx: dict, manager: bool) -> bool:
    if manager or row.submitted_by == ctx["user"].id or row.assigned_to == ctx["user"].id:
        return True
    if not row.confidential and ctx["membership"].role in COMPLAINT_STAFF_ROLES:
        return True
    return False


def _complaint_or_404(complaint_id: str, ctx: dict, db: Session) -> Complaint:
    row = db.query(Complaint).filter(
        Complaint.id == complaint_id,
        Complaint.tenant_id == ctx["tenant_id"],
    ).first()
    if not row:
        raise HTTPException(404, "Complaint not found")
    if not _complaint_visible(row, ctx, _complaint_manager(ctx)):
        raise HTTPException(403, "Complaint is not visible")
    return row


def _complaint_history_data(
    db: Session, complaint_id: str, ctx: dict, manager: bool
) -> list[dict]:
    rows = db.query(ComplaintHistory).filter(
        ComplaintHistory.tenant_id == ctx["tenant_id"],
        ComplaintHistory.complaint_id == complaint_id,
    ).order_by(ComplaintHistory.created_at.asc()).all()
    actor_ids = {row.actor_id for row in rows}
    names = {
        item.id: item.full_name
        for item in db.query(User).filter(User.id.in_(actor_ids)).all()
    } if actor_ids else {}
    submitter = db.query(Complaint).filter(
        Complaint.id == complaint_id,
        Complaint.tenant_id == ctx["tenant_id"],
    ).first()
    is_submitter = bool(submitter and submitter.submitted_by == ctx["user"].id)
    data = []
    for row in rows:
        internal = row.action == "internal_note"
        if internal and is_submitter and not manager:
            continue
        data.append({
            "id": row.id,
            "action": row.action,
            "note": row.note,
            "actor_name": names.get(row.actor_id, ""),
            "visibility": "internal" if internal else "parent",
            "created_at": row.created_at.isoformat() if row.created_at else None,
        })
    return data


COMPLAINT_ATTACHMENT_TYPES = {
    "application/pdf": {".pdf"},
    "image/png": {".png"},
    "image/jpeg": {".jpg", ".jpeg"},
}


def _attachment_signature(
    complaint_id: str, attachment_id: str, expires: int
) -> str:
    message = f"{complaint_id}:{attachment_id}:{expires}".encode("utf-8")
    return hmac.new(
        settings.jwt_secret.encode("utf-8"), message, hashlib.sha256
    ).hexdigest()


def _sanitize_attachment_filename(value: str | None) -> str:
    name = (value or "").replace("\\", "/").split("/")[-1]
    name = re.sub(r"[\x00-\x1f\x7f]+", "", name).strip().strip(".")
    return name[:255]


def _detect_attachment_type(content: bytes) -> str | None:
    if content.startswith(b"%PDF-"):
        return "application/pdf"
    if content.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if content.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if (
        len(content) >= 12
        and content[:4] == b"RIFF"
        and content[8:12] == b"WEBP"
    ):
        return "image/webp"
    return None


def _attachment_can_manage(row: Complaint, ctx: dict) -> bool:
    return bool(
        _complaint_manager(ctx)
        or row.submitted_by == ctx["user"].id
        or row.assigned_to == ctx["user"].id
    )


def _attachment_metadata(
    row: ComplaintAttachment, expires: int
) -> dict:
    signature = _attachment_signature(
        row.complaint_id, row.id, expires
    )
    return {
        "id": row.id,
        "filename": row.filename,
        "content_type": row.content_type,
        "size_bytes": row.size_bytes,
        "sha256": row.sha256,
        "scan_status": row.scan_status,
        "scan_engine": row.scan_engine or "",
        "scan_detail": row.scan_detail or "",
        "scanned_at": row.scanned_at.isoformat() if row.scanned_at else None,
        "uploaded_by": row.uploaded_by,
        "created_at": row.created_at.isoformat() if row.created_at else None,
        "download_url": (
            f"/api/v1/complaints/{row.complaint_id}/attachments/{row.id}/download"
            f"?expires={expires}&signature={signature}"
        ),
        "expires_at": expires,
    }


async def _run_attachment_scan(content: bytes) -> ScanResult:
    provider = get_scan_provider()
    if not provider.available:
        return ScanResult(status="not_scanned")
    try:
        return await run_in_threadpool(provider.scan, content)
    except ScanError:
        if settings.attachment_scan_fail_closed:
            raise HTTPException(
                503, "Attachment scanning is unavailable; try again later"
            )
        return ScanResult(
            status="error", engine=provider.name, detail="Scanner unavailable"
        )


@router.get("/attachments/scanning-status")
def attachment_scanning_status(ctx=Depends(current_context)):
    data = scanning_status()
    data["max_bytes"] = settings.attachment_max_bytes
    return data


@router.get("/complaints/{complaint_id}/attachments")
def list_complaint_attachments(
    complaint_id: str,
    ctx=Depends(current_context),
    db: Session = Depends(get_db),
):
    complaint = _complaint_or_404(complaint_id, ctx, db)
    rows = db.query(ComplaintAttachment).filter(
        ComplaintAttachment.tenant_id == ctx["tenant_id"],
        ComplaintAttachment.complaint_id == complaint.id,
    ).order_by(ComplaintAttachment.created_at.asc()).all()
    expires = int(datetime.now(timezone.utc).timestamp()) + (
        settings.attachment_url_ttl_seconds
    )
    return {
        "items": [_attachment_metadata(row, expires) for row in rows],
        "total": len(rows),
        "max_bytes": settings.attachment_max_bytes,
        "max_per_complaint": settings.attachment_max_per_complaint,
        "url_ttl_seconds": settings.attachment_url_ttl_seconds,
    }


@router.post("/complaints/{complaint_id}/attachments")
async def upload_complaint_attachment(
    complaint_id: str,
    file: UploadFile = File(...),
    ctx=Depends(current_context),
    db: Session = Depends(get_db),
):
    complaint = _complaint_or_404(complaint_id, ctx, db)
    if not _attachment_can_manage(complaint, ctx):
        raise HTTPException(
            403, "Only the submitter, assignee or a manager can attach files"
        )
    existing = db.query(ComplaintAttachment).filter(
        ComplaintAttachment.tenant_id == ctx["tenant_id"],
        ComplaintAttachment.complaint_id == complaint.id,
    ).count()
    if existing >= settings.attachment_max_per_complaint:
        raise HTTPException(
            409,
            f"A complaint can have at most "
            f"{settings.attachment_max_per_complaint} attachments",
        )
    filename = _sanitize_attachment_filename(file.filename)
    if not filename:
        raise HTTPException(422, "A safe file name is required")
    content = await file.read(settings.attachment_max_bytes + 1)
    if not content:
        raise HTTPException(422, "Attachment is empty")
    if len(content) > settings.attachment_max_bytes:
        raise HTTPException(
            413,
            f"Attachment exceeds the {settings.attachment_max_bytes}-byte limit",
        )
    content_type = _detect_attachment_type(content)
    if not content_type:
        raise HTTPException(
            422, "Only PDF, PNG, JPEG or WebP attachments are supported"
        )
    suffix = (
        "." + filename.rsplit(".", 1)[-1].lower()
        if "." in filename
        else ""
    )
    if suffix not in COMPLAINT_ATTACHMENT_TYPES[content_type]:
        raise HTTPException(
            422, "File extension does not match the detected file type"
        )
    scan = await _run_attachment_scan(content)
    if scan.infected:
        _write_audit(
            db,
            ctx,
            "complaint.attachment_rejected",
            "complaint",
            complaint.id,
            {
                "reason": "malware_detected",
                "content_type": content_type,
                "engine": scan.engine,
            },
        )
        db.commit()
        raise HTTPException(422, "Attachment failed malware scanning")
    attachment = ComplaintAttachment(
        tenant_id=ctx["tenant_id"],
        complaint_id=complaint.id,
        uploaded_by=ctx["user"].id,
        filename=filename,
        content_type=content_type,
        size_bytes=len(content),
        sha256=hashlib.sha256(content).hexdigest(),
        scan_status=scan.status,
        scan_engine=scan.engine,
        scan_detail=scan.detail,
        scanned_at=(
            datetime.now(timezone.utc)
            if scan.status in ("clean", "error")
            else None
        ),
        content=content,
    )
    db.add(attachment)
    _write_audit(
        db,
        ctx,
        "complaint.attachment_added",
        "complaint",
        complaint.id,
        {
            "content_type": content_type,
            "size_bytes": len(content),
            "scan_status": scan.status,
            "scan_engine": scan.engine,
        },
    )
    db.commit()
    db.refresh(attachment)
    expires = int(datetime.now(timezone.utc).timestamp()) + (
        settings.attachment_url_ttl_seconds
    )
    return _attachment_metadata(attachment, expires)


@router.post(
    "/complaints/{complaint_id}/attachments/{attachment_id}/scan"
)
async def rescan_complaint_attachment(
    complaint_id: str,
    attachment_id: str,
    ctx=Depends(current_context),
    db: Session = Depends(get_db),
):
    complaint = _complaint_or_404(complaint_id, ctx, db)
    if not _attachment_can_manage(complaint, ctx):
        raise HTTPException(
            403, "Only the submitter, assignee or a manager can scan files"
        )
    attachment = db.query(ComplaintAttachment).filter(
        ComplaintAttachment.id == attachment_id,
        ComplaintAttachment.tenant_id == ctx["tenant_id"],
        ComplaintAttachment.complaint_id == complaint.id,
    ).first()
    if not attachment:
        raise HTTPException(404, "Attachment not found")
    if not get_scan_provider().available:
        raise HTTPException(409, "Attachment scanning is not configured")
    scan = await _run_attachment_scan(attachment.content)
    attachment.scan_status = scan.status
    attachment.scan_engine = scan.engine
    attachment.scan_detail = scan.detail
    attachment.scanned_at = datetime.now(timezone.utc)
    _write_audit(
        db,
        ctx,
        "complaint.attachment_scanned",
        "complaint",
        complaint.id,
        {
            "attachment_id": attachment.id,
            "status": scan.status,
            "engine": scan.engine,
        },
    )
    if scan.infected:
        _write_audit(
            db,
            ctx,
            "complaint.attachment_quarantined",
            "complaint",
            complaint.id,
            {"attachment_id": attachment.id, "engine": scan.engine},
        )
    db.commit()
    db.refresh(attachment)
    expires = int(datetime.now(timezone.utc).timestamp()) + (
        settings.attachment_url_ttl_seconds
    )
    return _attachment_metadata(attachment, expires)


@router.get(
    "/complaints/{complaint_id}/attachments/{attachment_id}/download"
)
def download_complaint_attachment(
    complaint_id: str,
    attachment_id: str,
    expires: int,
    signature: str,
    ctx=Depends(current_context),
    db: Session = Depends(get_db),
):
    complaint = _complaint_or_404(complaint_id, ctx, db)
    attachment = db.query(ComplaintAttachment).filter(
        ComplaintAttachment.id == attachment_id,
        ComplaintAttachment.tenant_id == ctx["tenant_id"],
        ComplaintAttachment.complaint_id == complaint.id,
    ).first()
    if not attachment:
        raise HTTPException(404, "Attachment not found")
    now = int(datetime.now(timezone.utc).timestamp())
    if expires < now:
        raise HTTPException(403, "Download link has expired")
    expected = _attachment_signature(complaint.id, attachment.id, expires)
    if not hmac.compare_digest(signature, expected):
        raise HTTPException(403, "Invalid download signature")
    if attachment.scan_status == "infected":
        raise HTTPException(
            409, "Attachment is quarantined after a malware scan"
        )
    if (
        settings.attachment_scan_fail_closed
        and attachment.scan_status == "error"
    ):
        raise HTTPException(409, "Attachment is not cleared for download")
    fallback = attachment.filename.replace('"', "")
    headers = {
        "Content-Disposition": (
            f'attachment; filename="{fallback}"; '
            f"filename*=UTF-8''{quote(attachment.filename)}"
        ),
        "Cache-Control": "private, no-store",
        "X-Content-Type-Options": "nosniff",
    }
    return Response(
        content=attachment.content,
        media_type=attachment.content_type,
        headers=headers,
    )


@router.get("/complaints")
def list_complaints(
    status: str | None = None,
    category: str | None = None,
    assigned_to: str | None = None,
    ctx=Depends(current_context),
    db: Session = Depends(get_db),
):
    role = ctx["membership"].role
    manager = _complaint_manager(ctx)
    query = db.query(Complaint).filter(Complaint.tenant_id == ctx["tenant_id"])
    if manager:
        pass
    elif role in COMPLAINT_STAFF_ROLES:
        query = query.filter(Complaint.assigned_to == ctx["user"].id)
    else:
        query = query.filter(Complaint.submitted_by == ctx["user"].id)
    if status:
        query = query.filter(Complaint.status == status)
    if category:
        query = query.filter(Complaint.category == category)
    if assigned_to:
        if not manager:
            raise HTTPException(403, "Only managers can filter by assignee")
        query = query.filter(Complaint.assigned_to == assigned_to)
    rows = query.order_by(Complaint.created_at.desc()).all()
    user_ids = {row.submitted_by for row in rows} | {
        row.assigned_to for row in rows if row.assigned_to
    }
    names = {
        item.id: item.full_name
        for item in db.query(User).filter(User.id.in_(user_ids)).all()
    } if user_ids else {}
    return [_complaint_row(db, row, names) for row in rows]


@router.post("/complaints/{complaint_id}/status")
def update_complaint_status(
    complaint_id: str,
    payload: dict,
    ctx=Depends(current_context),
    db: Session = Depends(get_db),
):
    row = _complaint_or_404(complaint_id, ctx, db)
    manager = _complaint_manager(ctx)
    if not manager and row.assigned_to != ctx["user"].id:
        raise HTTPException(403, "Only managers or the assigned officer can change status")
    target = (payload.get("status") or "").strip()
    if target not in COMPLAINT_TRANSITIONS.get(row.status, set()):
        raise HTTPException(409, f"Cannot move complaint from {row.status} to {target or 'unknown'}")
    if target in ("assigned", "rejected") and not manager:
        raise HTTPException(403, "Only managers can assign or reject complaints")
    if target == "rejected":
        settings_row = _settings_row(db, ctx["tenant_id"])
        if (
            settings_row is not None
            and not settings_row.complaint_rejection_enabled
        ):
            raise HTTPException(
                422, "Complaint rejection is disabled by school settings"
            )
    row.status = target
    db.add(ComplaintHistory(
        tenant_id=ctx["tenant_id"],
        complaint_id=row.id,
        actor_id=ctx["user"].id,
        action=f"status:{target}",
        note=(payload.get("note") or "").strip(),
    ))
    db.commit()
    db.refresh(row)
    names = {
        item.id: item.full_name
        for item in db.query(User).filter(
            User.id.in_({row.submitted_by, row.assigned_to} - {None})
        ).all()
    }
    return _complaint_row(db, row, names)


@router.post("/complaints/{complaint_id}/assign")
def assign_complaint(
    complaint_id: str,
    payload: dict,
    ctx=Depends(current_context),
    db: Session = Depends(get_db),
):
    if not _complaint_manager(ctx):
        raise HTTPException(403, "Only managers can assign complaints")
    row = _complaint_or_404(complaint_id, ctx, db)
    assignee_id = payload.get("assigned_to") or ""
    membership = db.query(Membership).filter(
        Membership.tenant_id == ctx["tenant_id"],
        Membership.user_id == assignee_id,
        Membership.status == "active",
    ).first()
    if not membership or membership.role not in COMPLAINT_STAFF_ROLES:
        raise HTTPException(404, "Staff member not found in this school")
    if row.status not in ("submitted", "under_review", "assigned", "reopened"):
        raise HTTPException(409, "Complaints can only be assigned before resolution")
    row.assigned_to = assignee_id
    row.status = "assigned"
    db.add(ComplaintHistory(
        tenant_id=ctx["tenant_id"],
        complaint_id=row.id,
        actor_id=ctx["user"].id,
        action="assigned",
        note=(payload.get("note") or "").strip(),
    ))
    db.commit()
    db.refresh(row)
    names = {
        item.id: item.full_name
        for item in db.query(User).filter(
            User.id.in_({row.submitted_by, row.assigned_to} - {None})
        ).all()
    }
    return _complaint_row(db, row, names)


@router.post("/complaints/{complaint_id}/notes")
def add_complaint_note(
    complaint_id: str,
    payload: dict,
    ctx=Depends(current_context),
    db: Session = Depends(get_db),
):
    row = _complaint_or_404(complaint_id, ctx, db)
    manager = _complaint_manager(ctx)
    if not manager and row.assigned_to != ctx["user"].id:
        raise HTTPException(403, "Only managers or the assigned officer can add notes")
    note = (payload.get("note") or "").strip()
    if not note:
        raise HTTPException(422, "Note text is required")
    visibility = payload.get("visibility", "internal")
    if visibility not in ("internal", "parent"):
        raise HTTPException(422, "Visibility must be internal or parent")
    action = "internal_note" if visibility == "internal" else "reply"
    history = ComplaintHistory(
        tenant_id=ctx["tenant_id"],
        complaint_id=row.id,
        actor_id=ctx["user"].id,
        action=action,
        note=note,
    )
    db.add(history)
    db.commit()
    db.refresh(history)
    return {
        "id": history.id,
        "action": history.action,
        "note": history.note,
        "visibility": visibility,
        "created_at": history.created_at.isoformat() if history.created_at else None,
    }


@router.post("/complaints/{complaint_id}/reopen")
def reopen_complaint(
    complaint_id: str,
    payload: dict,
    ctx=Depends(current_context),
    db: Session = Depends(get_db),
):
    row = db.query(Complaint).filter(
        Complaint.id == complaint_id,
        Complaint.tenant_id == ctx["tenant_id"],
    ).first()
    if not row:
        raise HTTPException(404, "Complaint not found")
    if row.submitted_by != ctx["user"].id:
        raise HTTPException(403, "Only the submitter can request reopening")
    if row.status not in ("action_taken", "resolved", "rejected"):
        raise HTTPException(409, "Only resolved, action-taken or rejected complaints can be reopened")
    reason = (payload.get("reason") or "").strip()
    if not reason:
        raise HTTPException(422, "Reopen reason is required")
    row.status = "reopened"
    db.add(ComplaintHistory(
        tenant_id=ctx["tenant_id"],
        complaint_id=row.id,
        actor_id=ctx["user"].id,
        action="reopened",
        note=reason,
    ))
    db.commit()
    db.refresh(row)
    names = {
        item.id: item.full_name
        for item in db.query(User).filter(User.id == row.submitted_by).all()
    }
    return _complaint_row(db, row, names)


@router.get("/suggestions")
def list_suggestions(
    include_unpublished: bool = False,
    status: str | None = None,
    ctx=Depends(current_context),
    db: Session = Depends(get_db),
):
    manager = _complaint_manager(ctx)
    query = db.query(Suggestion).filter(Suggestion.tenant_id == ctx["tenant_id"])
    if include_unpublished and manager:
        pass
    else:
        query = query.filter(Suggestion.published == True)
    if status:
        query = query.filter(Suggestion.status == status)
    rows = query.order_by(Suggestion.created_at.desc()).all()
    votes = db.query(SuggestionVote).filter(
        SuggestionVote.tenant_id == ctx["tenant_id"],
        SuggestionVote.suggestion_id.in_([row.id for row in rows]),
    ).all() if rows else []
    vote_counts: dict[str, int] = {}
    my_votes: set[str] = set()
    for vote in votes:
        vote_counts[vote.suggestion_id] = vote_counts.get(vote.suggestion_id, 0) + 1
        if vote.user_id == ctx["user"].id:
            my_votes.add(vote.suggestion_id)
    author_ids = {row.submitted_by for row in rows if row.submitted_by}
    authors = {
        item.id: item.full_name
        for item in db.query(User).filter(User.id.in_(author_ids)).all()
    } if author_ids else {}
    return [
        {
            "id": row.id,
            "category": row.category,
            "title": row.title,
            "description": row.description,
            "status": row.status,
            "published": row.published,
            "anonymous": row.anonymous,
            "author_name": None if row.anonymous else authors.get(row.submitted_by or "", ""),
            "vote_count": vote_counts.get(row.id, 0),
            "has_voted": row.id in my_votes,
            "response": getattr(row, "response", "") or "",
            "created_at": row.created_at.isoformat() if row.created_at else None,
        }
        for row in rows
    ]


@router.post("/suggestions/{suggestion_id}/moderate")
def moderate_suggestion(
    suggestion_id: str,
    payload: dict,
    ctx=Depends(current_context),
    db: Session = Depends(get_db),
):
    if not _complaint_manager(ctx):
        raise HTTPException(403, "Only managers can moderate suggestions")
    row = db.query(Suggestion).filter(
        Suggestion.id == suggestion_id,
        Suggestion.tenant_id == ctx["tenant_id"],
    ).first()
    if not row:
        raise HTTPException(404, "Suggestion not found")
    if "status" in payload:
        status = (payload.get("status") or "").strip()
        if status not in SUGGESTION_STATUSES:
            raise HTTPException(422, "Unknown suggestion status")
        row.status = status
    if "published" in payload:
        row.published = bool(payload.get("published"))
    if "response" in payload:
        row.response = (payload.get("response") or "").strip()
        row.responded_at = (
            datetime.now(timezone.utc) if row.response else None
        )
    db.commit()
    db.refresh(row)
    return {
        "id": row.id,
        "status": row.status,
        "published": row.published,
        "response": row.response or "",
    }


# ---------------------------------------------------------------------------
# Parent feedback and satisfaction surveys
# ---------------------------------------------------------------------------

FEEDBACK_MANAGER_ROLES = ("school_admin", "principal")
FEEDBACK_STATUSES = ("draft", "open", "closed")


def _feedback_manager(ctx: dict) -> bool:
    return ctx["membership"].role in FEEDBACK_MANAGER_ROLES


def _feedback_respondent_key(tenant_id: str, survey_id: str, user_id: str) -> str:
    message = f"{tenant_id}:{survey_id}:{user_id}".encode("utf-8")
    return hmac.new(
        settings.jwt_secret.encode("utf-8"), message, hashlib.sha256
    ).hexdigest()


def _feedback_survey_data(
    survey: FeedbackSurvey,
    responses: list[FeedbackResponse],
    user_key: str,
    manager: bool,
) -> dict:
    ratings = [row.rating for row in responses]
    has_responded = any(row.respondent_key == user_key for row in responses)
    mine = next(
        (row for row in responses if row.respondent_key == user_key), None
    )
    data = {
        "id": survey.id,
        "title": survey.title,
        "description": survey.description or "",
        "anonymous": survey.anonymous,
        "status": survey.status,
        "created_at": survey.created_at.isoformat() if survey.created_at else None,
        "updated_at": survey.updated_at.isoformat() if survey.updated_at else None,
        "has_responded": has_responded,
    }
    if mine is not None:
        data["my_response"] = {
            "rating": mine.rating,
            "comment": mine.comment or "",
            "submitted_at": mine.created_at.isoformat()
            if mine.created_at
            else None,
        }
    if manager:
        data["response_count"] = len(ratings)
        data["average_rating"] = (
            round(sum(ratings) / len(ratings), 2) if ratings else None
        )
    return data


@router.get("/feedback/surveys")
def list_feedback_surveys(
    ctx=Depends(current_context), db: Session = Depends(get_db)
):
    manager = _feedback_manager(ctx)
    query = db.query(FeedbackSurvey).filter(
        FeedbackSurvey.tenant_id == ctx["tenant_id"]
    )
    if not manager:
        query = query.filter(FeedbackSurvey.status == "open")
    rows = query.order_by(FeedbackSurvey.created_at.desc()).all()
    survey_ids = [row.id for row in rows]
    responses = (
        db.query(FeedbackResponse)
        .filter(
            FeedbackResponse.tenant_id == ctx["tenant_id"],
            FeedbackResponse.survey_id.in_(survey_ids),
        )
        .all()
        if survey_ids
        else []
    )
    grouped: dict[str, list[FeedbackResponse]] = {row.id: [] for row in rows}
    for response in responses:
        grouped.setdefault(response.survey_id, []).append(response)
    return {
        "items": [
            _feedback_survey_data(
                row,
                grouped.get(row.id, []),
                _feedback_respondent_key(
                    ctx["tenant_id"], row.id, ctx["user"].id
                ),
                manager,
            )
            for row in rows
        ],
        "total": len(rows),
    }


@router.post("/feedback/surveys")
def create_feedback_survey(
    payload: FeedbackSurveyCreate,
    ctx=Depends(current_context),
    db: Session = Depends(get_db),
):
    if not _feedback_manager(ctx):
        raise HTTPException(
            403, "Only school managers can create feedback surveys"
        )
    row = FeedbackSurvey(
        tenant_id=ctx["tenant_id"],
        title=payload.title.strip(),
        description=payload.description.strip(),
        anonymous=payload.anonymous,
        status=payload.status,
        created_by=ctx["user"].id,
    )
    db.add(row)
    db.flush()
    _write_audit(
        db,
        ctx,
        "feedback.survey_created",
        "feedback_survey",
        row.id,
        {"anonymous": row.anonymous, "status": row.status},
    )
    db.commit()
    db.refresh(row)
    return _feedback_survey_data(row, [], "", True)


@router.patch("/feedback/surveys/{survey_id}")
def update_feedback_survey(
    survey_id: str,
    payload: FeedbackSurveyUpdate,
    ctx=Depends(current_context),
    db: Session = Depends(get_db),
):
    if not _feedback_manager(ctx):
        raise HTTPException(
            403, "Only school managers can update feedback surveys"
        )
    row = db.query(FeedbackSurvey).filter(
        FeedbackSurvey.id == survey_id,
        FeedbackSurvey.tenant_id == ctx["tenant_id"],
    ).first()
    if not row:
        raise HTTPException(404, "Feedback survey not found")
    responses = db.query(FeedbackResponse).filter(
        FeedbackResponse.tenant_id == ctx["tenant_id"],
        FeedbackResponse.survey_id == row.id,
    ).all()
    changed = {}
    if payload.title is not None:
        row.title = payload.title.strip()
        changed["title"] = row.title
    if payload.description is not None:
        row.description = payload.description.strip()
        changed["description"] = row.description
    if payload.status is not None and payload.status != row.status:
        row.status = payload.status
        changed["status"] = row.status
    if payload.anonymous is not None and payload.anonymous != row.anonymous:
        if responses:
            raise HTTPException(
                422,
                "Anonymity cannot change after the survey has responses",
            )
        row.anonymous = payload.anonymous
        changed["anonymous"] = row.anonymous
    if changed:
        _write_audit(
            db,
            ctx,
            "feedback.survey_updated",
            "feedback_survey",
            row.id,
            changed,
        )
    db.commit()
    db.refresh(row)
    return _feedback_survey_data(
        row,
        responses,
        _feedback_respondent_key(ctx["tenant_id"], row.id, ctx["user"].id),
        True,
    )


@router.delete("/feedback/surveys/{survey_id}")
def delete_feedback_survey(
    survey_id: str,
    ctx=Depends(current_context),
    db: Session = Depends(get_db),
):
    if not _feedback_manager(ctx):
        raise HTTPException(
            403, "Only school managers can delete feedback surveys"
        )
    row = db.query(FeedbackSurvey).filter(
        FeedbackSurvey.id == survey_id,
        FeedbackSurvey.tenant_id == ctx["tenant_id"],
    ).first()
    if not row:
        raise HTTPException(404, "Feedback survey not found")
    if db.query(FeedbackResponse).filter(
        FeedbackResponse.tenant_id == ctx["tenant_id"],
        FeedbackResponse.survey_id == row.id,
    ).first():
        raise HTTPException(
            409, "Survey has responses and cannot be deleted; close it instead"
        )
    _write_audit(
        db, ctx, "feedback.survey_deleted", "feedback_survey", row.id,
        {"title": row.title},
    )
    db.delete(row)
    db.commit()
    return {"deleted": True, "id": survey_id}


@router.get("/feedback/surveys/{survey_id}/results")
def feedback_survey_results(
    survey_id: str,
    ctx=Depends(current_context),
    db: Session = Depends(get_db),
):
    if not _feedback_manager(ctx):
        raise HTTPException(
            403, "Only school managers can view feedback results"
        )
    row = db.query(FeedbackSurvey).filter(
        FeedbackSurvey.id == survey_id,
        FeedbackSurvey.tenant_id == ctx["tenant_id"],
    ).first()
    if not row:
        raise HTTPException(404, "Feedback survey not found")
    responses = (
        db.query(FeedbackResponse)
        .filter(
            FeedbackResponse.tenant_id == ctx["tenant_id"],
            FeedbackResponse.survey_id == row.id,
        )
        .order_by(FeedbackResponse.created_at.desc())
        .all()
    )
    respondent_ids = {
        item.respondent_user_id
        for item in responses
        if item.respondent_user_id
    }
    respondents = {
        item.id: item
        for item in db.query(User).filter(User.id.in_(respondent_ids)).all()
    } if respondent_ids else {}
    ratings = [item.rating for item in responses]
    distribution = {
        str(score): len([rating for rating in ratings if rating == score])
        for score in range(1, 6)
    }
    return {
        "survey": {
            "id": row.id,
            "title": row.title,
            "description": row.description or "",
            "anonymous": row.anonymous,
            "status": row.status,
            "created_at": row.created_at.isoformat()
            if row.created_at
            else None,
        },
        "response_count": len(responses),
        "average_rating": (
            round(sum(ratings) / len(ratings), 2) if ratings else None
        ),
        "distribution": distribution,
        "items": [
            {
                "id": item.id,
                "rating": item.rating,
                "comment": item.comment or "",
                "submitted_at": item.created_at.isoformat()
                if item.created_at
                else None,
                "respondent": (
                    {
                        "id": user.id,
                        "full_name": user.full_name,
                        "email": user.email,
                    }
                    if not row.anonymous
                    and (user := respondents.get(item.respondent_user_id or ""))
                    else None
                ),
            }
            for item in responses
        ],
    }


@router.post("/feedback/surveys/{survey_id}/responses")
def submit_feedback_response(
    survey_id: str,
    payload: FeedbackResponseCreate,
    ctx=Depends(current_context),
    db: Session = Depends(get_db),
):
    if ctx["membership"].role != "parent":
        raise HTTPException(403, "Only parents can submit feedback")
    row = db.query(FeedbackSurvey).filter(
        FeedbackSurvey.id == survey_id,
        FeedbackSurvey.tenant_id == ctx["tenant_id"],
    ).first()
    if not row:
        raise HTTPException(404, "Feedback survey not found")
    if row.status != "open":
        raise HTTPException(422, "This survey is not accepting responses")
    key = _feedback_respondent_key(ctx["tenant_id"], row.id, ctx["user"].id)
    if db.query(FeedbackResponse).filter(
        FeedbackResponse.survey_id == row.id,
        FeedbackResponse.respondent_key == key,
    ).first():
        raise HTTPException(409, "You have already responded to this survey")
    response = FeedbackResponse(
        tenant_id=ctx["tenant_id"],
        survey_id=row.id,
        respondent_user_id=None if row.anonymous else ctx["user"].id,
        respondent_key=key,
        rating=payload.rating,
        comment=payload.comment.strip(),
    )
    db.add(response)
    if not row.anonymous:
        _write_audit(
            db,
            ctx,
            "feedback.response_submitted",
            "feedback_survey",
            row.id,
            {"rating": response.rating},
        )
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "You have already responded to this survey")
    db.refresh(response)
    return {
        "id": response.id,
        "survey_id": row.id,
        "rating": response.rating,
        "comment": response.comment,
        "anonymous": row.anonymous,
        "created_at": response.created_at.isoformat()
        if response.created_at
        else None,
    }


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


ATTENDANCE_STATUS_VALUES = {"present", "absent", "late", "excused"}


def _is_reviewer(ctx: dict) -> bool:
    return ctx["membership"].role in ("school_admin", "principal")


def _require_reviewer(ctx: dict) -> None:
    if not _is_reviewer(ctx):
        raise HTTPException(
            403, "Only school administrators can review attendance corrections"
        )


def _queue_notification_deliveries(
    db: Session, notification: Notification
) -> None:
    provider = get_delivery_provider()
    if isinstance(provider, DisabledDeliveryProvider) or not provider.channels:
        return
    user = db.query(User).filter(User.id == notification.user_id).first()
    if not user or not user.email:
        return
    for channel in provider.channels:
        # Only email has a recipient stored on the user record today. Other
        # channels stay unqueued until a recipient directory is configured.
        if channel != "email":
            continue
        existing = db.query(NotificationDelivery).filter_by(
            notification_id=notification.id,
            channel=channel,
        ).first()
        if existing:
            continue
        db.add(
            NotificationDelivery(
                tenant_id=notification.tenant_id,
                notification_id=notification.id,
                user_id=notification.user_id,
                channel=channel,
                provider=provider.name,
                recipient=user.email,
                subject=notification.title,
                body=notification.body,
            )
        )


def _create_notification(
    db: Session,
    tenant_id: str,
    user_id: str,
    category: str,
    title: str,
    body: str = "",
    resource_type: str = "",
    resource_id: str | None = None,
    dedupe_key: str | None = None,
) -> Notification:
    if dedupe_key:
        existing = db.query(Notification).filter_by(
            tenant_id=tenant_id,
            user_id=user_id,
            dedupe_key=dedupe_key,
        ).first()
        if existing:
            return existing
    row = Notification(
        tenant_id=tenant_id,
        user_id=user_id,
        category=category,
        title=title,
        body=body,
        resource_type=resource_type,
        resource_id=resource_id,
        dedupe_key=dedupe_key,
    )
    db.add(row)
    db.flush()
    _queue_notification_deliveries(db, row)
    return row


def _notification_data(row: Notification) -> dict:
    return {
        "id": row.id,
        "category": row.category,
        "title": row.title,
        "body": row.body,
        "resource_type": row.resource_type,
        "resource_id": row.resource_id,
        "read": row.read_at is not None,
        "read_at": row.read_at.isoformat() if row.read_at else None,
        "created_at": row.created_at.isoformat(),
    }


def _upsert_timeline_event(
    db: Session,
    tenant_id: str,
    student_id: str,
    created_by: str,
    event_type: str,
    title: str,
    description: str = "",
    visibility: str = "parent_visible",
    source_type: str = "manual",
    source_id: str | None = None,
) -> StudentTimelineEvent:
    row = None
    if source_id:
        row = db.query(StudentTimelineEvent).filter_by(
            tenant_id=tenant_id,
            student_id=student_id,
            source_type=source_type,
            source_id=source_id,
        ).first()
    if row is None:
        row = StudentTimelineEvent(
            tenant_id=tenant_id,
            student_id=student_id,
            event_type=event_type,
            title=title,
            description=description,
            visibility=visibility,
            source_type=source_type,
            source_id=source_id,
            created_by=created_by,
        )
        db.add(row)
    else:
        row.event_type = event_type
        row.title = title
        row.description = description
        row.visibility = visibility
    db.flush()
    return row


def _aware(value: datetime) -> datetime:
    return value if value.tzinfo is not None else value.replace(tzinfo=timezone.utc)


def _timeline_event_data(row: StudentTimelineEvent) -> dict:
    return {
        "id": row.id,
        "event_type": row.event_type,
        "title": row.title,
        "description": row.description,
        "visibility": row.visibility,
        "source_type": row.source_type,
        "source_id": row.source_id,
        "created_at": row.created_at.isoformat(),
    }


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
    _require_attendance_date_allowed(db, ctx, payload.attendance_date)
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
    _require_attendance_date_allowed(db, ctx, payload.attendance_date)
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
    if _aware(ends_at) <= datetime.now(timezone.utc):
        raise HTTPException(400, "Meeting slot must be in the future")
    row = MeetingSlot(
        tenant_id=ctx["tenant_id"],
        teacher_id=ctx["user"].id,
        starts_at=starts_at,
        ends_at=ends_at,
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    return {
        "id": row.id,
        "teacher_id": row.teacher_id,
        "teacher_name": ctx["user"].full_name,
        "starts_at": row.starts_at.isoformat(),
        "ends_at": row.ends_at.isoformat(),
        "status": row.status,
    }


@router.post("/meeting-bookings")
def book_meeting(payload: dict, ctx=Depends(current_context), db: Session = Depends(get_db)):
    if ctx["membership"].role != "parent":
        raise HTTPException(403, "Only parents can book parent-teacher meetings")
    slot = db.query(MeetingSlot).filter(
        MeetingSlot.id == payload["slot_id"],
        MeetingSlot.tenant_id == ctx["tenant_id"],
        MeetingSlot.status == "available",
    ).first()
    if not slot:
        raise HTTPException(404, "Available meeting slot not found")
    if _aware(slot.starts_at) <= datetime.now(timezone.utc):
        raise HTTPException(400, "Meeting slot is no longer available")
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
    try:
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
        _create_notification(
            db,
            ctx["tenant_id"],
            slot.teacher_id,
            "meeting",
            "New parent-teacher meeting request",
            f"{ctx['user'].full_name} requested a meeting.",
            resource_type="meeting_booking",
            resource_id=row.id,
            dedupe_key=f"meeting-booking:{row.id}:requested",
        )
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "Meeting slot is already booked")
    db.refresh(row)
    return {"id": row.id, "status": row.status, "slot_id": row.slot_id}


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
        _timeline_event_data(row)
        for row in query.order_by(StudentTimelineEvent.created_at.desc()).all()
    ]


@router.post("/students/{student_id}/timeline")
def create_student_timeline_event(
    student_id: str,
    payload: dict,
    ctx=Depends(current_context),
    db: Session = Depends(get_db),
):
    if ctx["membership"].role not in ("school_admin", "principal", "teacher"):
        raise HTTPException(403, "Only school staff can add timeline events")
    student = db.query(Student).filter(
        Student.id == student_id,
        Student.tenant_id == ctx["tenant_id"],
    ).first()
    if not student:
        raise HTTPException(404, "Student not found")
    title = (payload.get("title") or "").strip()
    if not title:
        raise HTTPException(422, "Timeline title is required")
    event_type = (payload.get("event_type") or "note").strip() or "note"
    visibility = payload.get("visibility", "parent_visible")
    if visibility not in ("parent_visible", "staff_only"):
        raise HTTPException(422, "Visibility must be parent_visible or staff_only")
    row = _upsert_timeline_event(
        db,
        ctx["tenant_id"],
        student.id,
        ctx["user"].id,
        event_type,
        title[:180],
        payload.get("description", ""),
        visibility,
        payload.get("source_type", "manual"),
        payload.get("source_id"),
    )
    db.commit()
    db.refresh(row)
    return _timeline_event_data(row)


@router.get("/notifications")
def list_notifications(
    unread_only: bool = False,
    limit: int = 50,
    ctx=Depends(current_context),
    db: Session = Depends(get_db),
):
    limit = max(1, min(limit, 100))
    query = db.query(Notification).filter(
        Notification.tenant_id == ctx["tenant_id"],
        Notification.user_id == ctx["user"].id,
    )
    if unread_only:
        query = query.filter(Notification.read_at.is_(None))
    rows = query.order_by(Notification.created_at.desc()).limit(limit).all()
    unread = db.query(Notification).filter(
        Notification.tenant_id == ctx["tenant_id"],
        Notification.user_id == ctx["user"].id,
        Notification.read_at.is_(None),
    ).count()
    return {
        "unread": unread,
        "notifications": [_notification_data(row) for row in rows],
    }


@router.post("/notifications/{notification_id}/read")
def mark_notification_read(
    notification_id: str,
    ctx=Depends(current_context),
    db: Session = Depends(get_db),
):
    row = db.query(Notification).filter(
        Notification.id == notification_id,
        Notification.tenant_id == ctx["tenant_id"],
        Notification.user_id == ctx["user"].id,
    ).first()
    if not row:
        raise HTTPException(404, "Notification not found")
    if row.read_at is None:
        row.read_at = datetime.now(timezone.utc)
        db.commit()
        db.refresh(row)
    return _notification_data(row)


@router.post("/notifications/read-all")
def mark_all_notifications_read(
    ctx=Depends(current_context),
    db: Session = Depends(get_db),
):
    updated = db.query(Notification).filter(
        Notification.tenant_id == ctx["tenant_id"],
        Notification.user_id == ctx["user"].id,
        Notification.read_at.is_(None),
    ).update(
        {Notification.read_at: datetime.now(timezone.utc)},
        synchronize_session=False,
    )
    db.commit()
    return {"updated": updated}


def _attendance_record_for_tenant(
    record_id: str | None, ctx: dict, db: Session
) -> AttendanceRecord:
    row = db.query(AttendanceRecord).filter(
        AttendanceRecord.id == record_id,
        AttendanceRecord.tenant_id == ctx["tenant_id"],
    ).first()
    if not row:
        raise HTTPException(404, "Attendance record not found")
    return row


def _require_correction_access(
    record: AttendanceRecord, ctx: dict, db: Session
) -> None:
    role = ctx["membership"].role
    if role in ("school_admin", "principal", "teacher"):
        return
    student = db.query(Student).filter(
        Student.id == record.student_id,
        Student.tenant_id == ctx["tenant_id"],
    ).first()
    if not student:
        raise HTTPException(404, "Student not found")
    if role == "student" and student.user_id == ctx["user"].id:
        return
    if role == "parent" and db.query(ParentStudentLink).filter_by(
        tenant_id=ctx["tenant_id"],
        parent_user_id=ctx["user"].id,
        student_id=student.id,
        verification_status="verified",
    ).first():
        return
    raise HTTPException(
        403, "Attendance correction is not accessible for this student"
    )


def _correction_data(
    correction: AttendanceCorrection,
    record: AttendanceRecord,
    student: Student,
) -> dict:
    return {
        "id": correction.id,
        "attendance_record_id": correction.attendance_record_id,
        "student_id": record.student_id,
        "student_name": student.full_name,
        "attendance_date": record.attendance_date,
        "current_status": record.status,
        "original_status": correction.original_status,
        "requested_status": correction.requested_status,
        "reason": correction.reason,
        "status": correction.status,
        "requested_by": correction.requested_by,
        "reviewed_by": correction.reviewed_by,
        "reviewed_at": (
            correction.reviewed_at.isoformat() if correction.reviewed_at else None
        ),
        "review_note": correction.review_note,
        "created_at": correction.created_at.isoformat(),
    }


@router.post("/attendance/corrections")
def request_attendance_correction(
    payload: dict,
    ctx=Depends(current_context),
    db: Session = Depends(get_db),
):
    record = _attendance_record_for_tenant(
        payload.get("attendance_record_id"), ctx, db
    )
    _require_correction_access(record, ctx, db)
    requested_status = payload.get("requested_status")
    if requested_status not in ATTENDANCE_STATUS_VALUES:
        raise HTTPException(422, "Requested status is not valid")
    if record.status == requested_status:
        raise HTTPException(400, "Attendance already has the requested status")
    reason = (payload.get("reason") or "").strip()
    if not reason:
        raise HTTPException(422, "Correction reason is required")
    existing = db.query(AttendanceCorrection).filter(
        AttendanceCorrection.tenant_id == ctx["tenant_id"],
        AttendanceCorrection.attendance_record_id == record.id,
        AttendanceCorrection.status == "pending",
    ).first()
    if existing:
        raise HTTPException(409, "A pending correction already exists for this record")
    student = db.query(Student).filter(
        Student.id == record.student_id,
        Student.tenant_id == ctx["tenant_id"],
    ).first()
    row = AttendanceCorrection(
        tenant_id=ctx["tenant_id"],
        attendance_record_id=record.id,
        requested_by=ctx["user"].id,
        original_status=record.status,
        requested_status=requested_status,
        reason=reason,
    )
    db.add(row)
    db.flush()
    reviewers = db.query(Membership).filter(
        Membership.tenant_id == ctx["tenant_id"],
        Membership.role.in_(("school_admin", "principal")),
        Membership.status == "active",
    ).all()
    for reviewer in reviewers:
        _create_notification(
            db,
            ctx["tenant_id"],
            reviewer.user_id,
            "attendance_correction",
            "Attendance correction requested",
            f"{student.full_name if student else 'A student'} · "
            f"{record.attendance_date}: {record.status} → {requested_status}",
            resource_type="attendance_correction",
            resource_id=row.id,
            dedupe_key=f"attendance-correction:{row.id}:requested",
        )
    db.commit()
    db.refresh(row)
    return {
        "id": row.id,
        "status": row.status,
        "attendance_record_id": row.attendance_record_id,
        "requested_status": row.requested_status,
    }


@router.get("/attendance/corrections")
def list_attendance_corrections(
    status: str | None = None,
    ctx=Depends(current_context),
    db: Session = Depends(get_db),
):
    if status and status not in ("pending", "approved", "rejected"):
        raise HTTPException(422, "Correction status filter is not valid")
    query = db.query(AttendanceCorrection, AttendanceRecord, Student).join(
        AttendanceRecord,
        (AttendanceRecord.id == AttendanceCorrection.attendance_record_id)
        & (AttendanceRecord.tenant_id == AttendanceCorrection.tenant_id),
    ).join(
        Student,
        (Student.id == AttendanceRecord.student_id)
        & (Student.tenant_id == AttendanceRecord.tenant_id),
    ).filter(AttendanceCorrection.tenant_id == ctx["tenant_id"])
    if not _is_reviewer(ctx):
        query = query.filter(
            AttendanceCorrection.requested_by == ctx["user"].id
        )
    if status:
        query = query.filter(AttendanceCorrection.status == status)
    rows = query.order_by(AttendanceCorrection.created_at.desc()).all()
    return [
        _correction_data(correction, record, student)
        for correction, record, student in rows
    ]


@router.post("/attendance/corrections/{correction_id}/review")
def review_attendance_correction(
    correction_id: str,
    payload: dict,
    ctx=Depends(current_context),
    db: Session = Depends(get_db),
):
    _require_reviewer(ctx)
    correction = db.query(AttendanceCorrection).filter(
        AttendanceCorrection.id == correction_id,
        AttendanceCorrection.tenant_id == ctx["tenant_id"],
    ).first()
    if not correction:
        raise HTTPException(404, "Attendance correction not found")
    if correction.status != "pending":
        raise HTTPException(409, "Attendance correction has already been reviewed")
    decision = payload.get("decision")
    if decision not in ("approved", "rejected"):
        raise HTTPException(400, "Decision must be approved or rejected")
    record = _attendance_record_for_tenant(
        correction.attendance_record_id, ctx, db
    )
    review_note = (payload.get("review_note") or "").strip()
    if decision == "approved":
        record.status = correction.requested_status
        record.marked_by = ctx["user"].id
        if review_note:
            record.note = review_note
        _upsert_timeline_event(
            db,
            ctx["tenant_id"],
            record.student_id,
            ctx["user"].id,
            "attendance",
            "Attendance corrected",
            f"{record.attendance_date}: {correction.requested_status}"
            + (f" · {review_note}" if review_note else ""),
            "parent_visible",
            "attendance_correction",
            correction.id,
        )
    correction.status = decision
    correction.reviewed_by = ctx["user"].id
    correction.reviewed_at = datetime.now(timezone.utc)
    correction.review_note = review_note
    _create_notification(
        db,
        ctx["tenant_id"],
        correction.requested_by,
        "attendance_correction",
        f"Attendance correction {decision}",
        review_note
        or f"Your correction request for {record.attendance_date} was {decision}.",
        resource_type="attendance_correction",
        resource_id=correction.id,
        dedupe_key=f"attendance-correction:{correction.id}:review",
    )
    db.commit()
    db.refresh(correction)
    return {
        "id": correction.id,
        "status": correction.status,
        "attendance_record_id": correction.attendance_record_id,
        "requested_status": correction.requested_status,
        "review_note": correction.review_note,
    }


@router.get("/meeting-slots")
def list_meeting_slots(
    ctx=Depends(current_context),
    db: Session = Depends(get_db),
):
    role = ctx["membership"].role
    if role not in (
        "school_admin",
        "principal",
        "teacher",
        "parent",
        "student",
    ):
        raise HTTPException(403, "Meeting slots are not accessible")
    query = db.query(MeetingSlot, User).join(
        User, User.id == MeetingSlot.teacher_id
    ).filter(MeetingSlot.tenant_id == ctx["tenant_id"])
    if role == "teacher":
        query = query.filter(MeetingSlot.teacher_id == ctx["user"].id)
    rows = query.order_by(MeetingSlot.starts_at.asc()).all()
    if role in ("parent", "student"):
        now = datetime.now(timezone.utc)
        rows = [
            (slot, teacher)
            for slot, teacher in rows
            if slot.status == "available" and _aware(slot.ends_at) >= now
        ]
    return [
        {
            "id": slot.id,
            "teacher_id": slot.teacher_id,
            "teacher_name": teacher.full_name,
            "starts_at": slot.starts_at.isoformat(),
            "ends_at": slot.ends_at.isoformat(),
            "status": slot.status,
        }
        for slot, teacher in rows
    ]


@router.post("/meeting-slots/{slot_id}/cancel")
def cancel_meeting_slot(
    slot_id: str,
    ctx=Depends(current_context),
    db: Session = Depends(get_db),
):
    require_permission(db, ctx, "meetings.manage_slots")
    slot = db.query(MeetingSlot).filter(
        MeetingSlot.id == slot_id,
        MeetingSlot.tenant_id == ctx["tenant_id"],
    ).first()
    if not slot:
        raise HTTPException(404, "Meeting slot not found")
    if (
        slot.teacher_id != ctx["user"].id
        and ctx["membership"].role not in ("school_admin", "principal")
    ):
        raise HTTPException(403, "Only the slot owner can cancel this slot")
    if slot.status != "available":
        raise HTTPException(409, "Only available slots can be cancelled")
    slot.status = "cancelled"
    db.commit()
    return {"id": slot.id, "status": slot.status}


@router.get("/meeting-bookings")
def list_meeting_bookings(
    ctx=Depends(current_context),
    db: Session = Depends(get_db),
):
    role = ctx["membership"].role
    if role not in (
        "school_admin",
        "principal",
        "teacher",
        "parent",
    ):
        raise HTTPException(403, "Meeting bookings are not accessible")
    query = db.query(MeetingBooking, MeetingSlot, Student, User).join(
        MeetingSlot, MeetingSlot.id == MeetingBooking.slot_id
    ).join(
        Student,
        (Student.id == MeetingBooking.student_id)
        & (Student.tenant_id == MeetingBooking.tenant_id),
    ).join(User, User.id == MeetingBooking.parent_id).filter(
        MeetingBooking.tenant_id == ctx["tenant_id"]
    )
    if role == "parent":
        query = query.filter(MeetingBooking.parent_id == ctx["user"].id)
    elif role == "teacher":
        query = query.filter(MeetingSlot.teacher_id == ctx["user"].id)
    rows = query.order_by(MeetingSlot.starts_at.asc()).all()
    teacher_ids = {slot.teacher_id for _, slot, _, _ in rows}
    teacher_names = {}
    if teacher_ids:
        teacher_names = {
            teacher.id: teacher.full_name
            for teacher in db.query(User).filter(User.id.in_(teacher_ids)).all()
        }
    return [
        {
            "id": booking.id,
            "slot_id": booking.slot_id,
            "teacher_id": slot.teacher_id,
            "teacher_name": teacher_names.get(slot.teacher_id, ""),
            "parent_id": booking.parent_id,
            "parent_name": parent.full_name,
            "student_id": booking.student_id,
            "student_name": student.full_name,
            "starts_at": slot.starts_at.isoformat(),
            "ends_at": slot.ends_at.isoformat(),
            "status": booking.status,
            "parent_note": booking.parent_note,
            "teacher_note": booking.teacher_note,
            "created_at": booking.created_at.isoformat(),
        }
        for booking, slot, student, parent in rows
    ]


@router.post("/meeting-bookings/{booking_id}/status")
def update_meeting_booking_status(
    booking_id: str,
    payload: dict,
    ctx=Depends(current_context),
    db: Session = Depends(get_db),
):
    new_status = payload.get("status")
    if new_status not in (
        "confirmed",
        "cancelled",
        "completed",
        "no_show",
        "rescheduled",
    ):
        raise HTTPException(
            400,
            "Status must be confirmed, cancelled, completed, no_show or rescheduled",
        )
    booking = db.query(MeetingBooking).filter(
        MeetingBooking.id == booking_id,
        MeetingBooking.tenant_id == ctx["tenant_id"],
    ).first()
    if not booking:
        raise HTTPException(404, "Meeting booking not found")
    slot = db.query(MeetingSlot).filter(
        MeetingSlot.id == booking.slot_id,
        MeetingSlot.tenant_id == ctx["tenant_id"],
    ).first()
    if not slot:
        raise HTTPException(404, "Meeting slot not found")
    role = ctx["membership"].role
    transitions = {
        "requested": {"confirmed", "cancelled", "rescheduled"},
        "confirmed": {"completed", "cancelled", "no_show", "rescheduled"},
    }
    if role == "parent":
        if booking.parent_id != ctx["user"].id:
            raise HTTPException(403, "This booking belongs to another parent")
        if new_status != "cancelled":
            raise HTTPException(403, "Parents can only cancel their booking")
        if booking.status not in ("requested", "confirmed"):
            raise HTTPException(409, "Booking cannot be cancelled")
    elif role == "teacher":
        if slot.teacher_id != ctx["user"].id:
            raise HTTPException(403, "Only the meeting teacher can update this booking")
        if new_status not in transitions.get(booking.status, set()):
            raise HTTPException(409, "Invalid booking status transition")
    elif role in ("school_admin", "principal"):
        if new_status not in transitions.get(booking.status, set()):
            raise HTTPException(409, "Invalid booking status transition")
    else:
        raise HTTPException(403, "Meeting bookings are not accessible")

    booking.status = new_status
    if payload.get("teacher_note") is not None:
        booking.teacher_note = payload.get("teacher_note")
    if new_status == "confirmed":
        slot.status = "booked"
    elif new_status in ("cancelled", "rescheduled"):
        slot.status = "available"
    else:
        slot.status = "completed"

    titles = {
        "confirmed": "Parent-teacher meeting confirmed",
        "cancelled": "Parent-teacher meeting cancelled",
        "completed": "Parent-teacher meeting completed",
        "no_show": "Parent-teacher meeting marked no-show",
        "rescheduled": "Parent-teacher meeting rescheduled",
    }
    _upsert_timeline_event(
        db,
        ctx["tenant_id"],
        booking.student_id,
        ctx["user"].id,
        "meeting",
        titles[new_status],
        f"Meeting status changed to {new_status}.",
        "parent_visible",
        "meeting_booking",
        booking.id,
    )
    if new_status == "cancelled" and ctx["user"].id == booking.parent_id:
        notify_user_id = slot.teacher_id
        notify_title = "Parent cancelled a meeting"
    else:
        notify_user_id = booking.parent_id
        notify_title = titles[new_status]
    _create_notification(
        db,
        ctx["tenant_id"],
        notify_user_id,
        "meeting",
        notify_title,
        f"Meeting status: {new_status}.",
        resource_type="meeting_booking",
        resource_id=booking.id,
        dedupe_key=f"meeting-booking:{booking.id}:{new_status}",
    )
    db.commit()
    db.refresh(booking)
    return {
        "id": booking.id,
        "status": booking.status,
        "slot_id": booking.slot_id,
        "teacher_note": booking.teacher_note,
    }


# ---------------------------------------------------------------------------
# Stage G — AI student progress assistant (advisory, human-reviewed)
# ---------------------------------------------------------------------------

AI_STAFF_ROLES = ("school_admin", "principal", "teacher")
AI_REVIEWER_ROLES = ("school_admin", "principal")


def _require_ai_staff(ctx: dict) -> None:
    if ctx["membership"].role not in AI_STAFF_ROLES:
        raise HTTPException(403, "Only school staff can generate progress reports")


def _require_ai_reviewer(ctx: dict) -> None:
    if ctx["membership"].role not in AI_REVIEWER_ROLES:
        raise HTTPException(
            403, "Only school administrators and principals can review progress reports"
        )


def _require_ai_read_access(student: Student, ctx: dict, db: Session) -> None:
    role = ctx["membership"].role
    if role in AI_STAFF_ROLES:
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
    raise HTTPException(403, "Progress reports are not accessible for this student")


def _ai_monthly_trend(records: list[AttendanceRecord], months: int = 3) -> list[dict]:
    buckets: dict[str, list[AttendanceRecord]] = {}
    for row in records:
        buckets.setdefault(row.attendance_date[:7], []).append(row)
    trend = []
    for month in sorted(buckets)[-months:]:
        summary = _attendance_summary(buckets[month], month)
        trend.append({
            "month": month,
            "total_days": summary["total_days"],
            "attendance_rate": summary["attendance_rate"],
        })
    return trend


def _ai_report_content(row: AIProgressReport) -> AIReportContent:
    return AIReportContent(
        summary=row.summary or "",
        strengths=row.strengths or [],
        areas_to_review=row.areas_to_review or [],
        attendance_trend=row.attendance_trend or "",
        subject_trends=row.subject_trends or [],
        suggested_learning_support=row.suggested_learning_support or [],
        evidence_references=row.evidence_references or [],
    )


def _ai_report_data(row: AIProgressReport, *, parent_view: bool = False) -> dict:
    if parent_view:
        content = row.parent_visible_version or {}
        return {
            "id": row.id,
            "student_id": row.student_id,
            "status": row.status,
            "summary": content.get("summary", ""),
            "strengths": content.get("strengths", []),
            "areas_to_review": content.get("areas_to_review", []),
            "attendance_trend": content.get("attendance_trend", ""),
            "subject_trends": content.get("subject_trends", []),
            "suggested_learning_support": content.get("suggested_learning_support", []),
            "evidence_references": content.get("evidence_references", []),
            "reviewed_at": row.reviewed_at.isoformat() if row.reviewed_at else None,
            "published_at": row.published_at.isoformat() if row.published_at else None,
            "parent_visible": True,
        }
    return {
        "id": row.id,
        "student_id": row.student_id,
        "status": row.status,
        "provider": row.provider,
        "model": row.model,
        "prompt_version": row.prompt_version,
        "input_refs": row.input_refs or {},
        "summary": row.summary,
        "strengths": row.strengths or [],
        "areas_to_review": row.areas_to_review or [],
        "attendance_trend": row.attendance_trend,
        "subject_trends": row.subject_trends or [],
        "suggested_learning_support": row.suggested_learning_support or [],
        "evidence_references": row.evidence_references or [],
        "safety_flags": row.safety_flags or [],
        "generated_at": row.generated_at.isoformat() if row.generated_at else None,
        "requested_by": row.requested_by,
        "reviewed_by": row.reviewed_by,
        "reviewed_at": row.reviewed_at.isoformat() if row.reviewed_at else None,
        "review_note": row.review_note,
        "parent_visible_version": row.parent_visible_version,
        "published_at": row.published_at.isoformat() if row.published_at else None,
        "created_at": row.created_at.isoformat() if row.created_at else None,
    }


@router.get("/ai/status")
def get_ai_status(ctx=Depends(current_context)):
    return ai_status()


@router.post("/students/{student_id}/ai-progress-reports")
def generate_ai_progress_report(
    student_id: str,
    ctx=Depends(current_context),
    db: Session = Depends(get_db),
):
    _require_ai_staff(ctx)
    student = _attendance_student(student_id, ctx, db)

    today = date.today()
    start = today - timedelta(days=60)
    records = db.query(AttendanceRecord).filter(
        AttendanceRecord.tenant_id == ctx["tenant_id"],
        AttendanceRecord.student_id == student.id,
        AttendanceRecord.attendance_date >= start.isoformat(),
        AttendanceRecord.attendance_date <= today.isoformat(),
    ).order_by(AttendanceRecord.attendance_date.desc()).all()

    class_label = student.class_name or ""
    if student.class_id:
        school_class = db.query(SchoolClass).filter_by(
            id=student.class_id,
            tenant_id=ctx["tenant_id"],
        ).first()
        if school_class:
            class_label = f"{school_class.name} · {school_class.section}"

    observations = db.query(StudentTimelineEvent).filter(
        StudentTimelineEvent.tenant_id == ctx["tenant_id"],
        StudentTimelineEvent.student_id == student.id,
        StudentTimelineEvent.visibility == "parent_visible",
    ).order_by(StudentTimelineEvent.created_at.desc()).limit(20).all()

    payload = build_progress_payload(
        student_id=student.id,
        display_name=student.full_name,
        class_label=class_label,
        attendance_summary=_attendance_summary(records, today.strftime("%Y-%m")),
        monthly_trend=_ai_monthly_trend(records),
        recent_records=[
            {"date": row.attendance_date, "status": row.status}
            for row in records[:10]
        ],
        observations=[
            {
                "title": sanitize_text(row.title, 180),
                "description": sanitize_text(row.description, 500),
            }
            for row in observations
        ],
    )

    try:
        provider, content, flags = generate_with_provider(payload)
    except AIUnavailableError:
        raise HTTPException(503, "AI provider is not configured")
    except AIProviderError:
        raise HTTPException(502, "AI provider request failed")

    if not content.summary.strip():
        raise HTTPException(502, "AI provider returned an empty summary")

    row = AIProgressReport(
        tenant_id=ctx["tenant_id"],
        student_id=student.id,
        requested_by=ctx["user"].id,
        status="draft",
        provider=provider.name,
        model=provider.model,
        prompt_version=settings.ai_prompt_version,
        input_refs={
            "student_id": student.id,
            "attendance_start": start.isoformat(),
            "attendance_end": today.isoformat(),
            "attendance_record_ids": [item.id for item in records[:50]],
            "timeline_event_ids": [item.id for item in observations],
        },
        summary=content.summary,
        strengths=content.strengths,
        areas_to_review=content.areas_to_review,
        attendance_trend=content.attendance_trend,
        subject_trends=content.subject_trends,
        suggested_learning_support=content.suggested_learning_support,
        evidence_references=content.evidence_references,
        safety_flags=flags,
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    return _ai_report_data(row)


@router.get("/students/{student_id}/ai-progress-reports")
def list_ai_progress_reports(
    student_id: str,
    ctx=Depends(current_context),
    db: Session = Depends(get_db),
):
    student = _attendance_student(student_id, ctx, db)
    _require_ai_read_access(student, ctx, db)
    parent_view = ctx["membership"].role in ("parent", "student")
    query = db.query(AIProgressReport).filter(
        AIProgressReport.tenant_id == ctx["tenant_id"],
        AIProgressReport.student_id == student.id,
    )
    if parent_view:
        query = query.filter(AIProgressReport.status == "approved")
    rows = query.order_by(AIProgressReport.created_at.desc()).all()
    return [_ai_report_data(row, parent_view=parent_view) for row in rows]


@router.get("/ai-progress-reports/{report_id}")
def get_ai_progress_report(
    report_id: str,
    ctx=Depends(current_context),
    db: Session = Depends(get_db),
):
    row = db.query(AIProgressReport).filter(
        AIProgressReport.id == report_id,
        AIProgressReport.tenant_id == ctx["tenant_id"],
    ).first()
    if not row:
        raise HTTPException(404, "Progress report not found")
    student = _attendance_student(row.student_id, ctx, db)
    _require_ai_read_access(student, ctx, db)
    parent_view = ctx["membership"].role in ("parent", "student")
    if parent_view and row.status != "approved":
        raise HTTPException(404, "Progress report not found")
    return _ai_report_data(row, parent_view=parent_view)


@router.post("/ai-progress-reports/{report_id}/review")
def review_ai_progress_report(
    report_id: str,
    payload: AIReportReviewRequest,
    ctx=Depends(current_context),
    db: Session = Depends(get_db),
):
    _require_ai_reviewer(ctx)
    row = db.query(AIProgressReport).filter(
        AIProgressReport.id == report_id,
        AIProgressReport.tenant_id == ctx["tenant_id"],
    ).first()
    if not row:
        raise HTTPException(404, "Progress report not found")
    if row.status != "draft":
        raise HTTPException(409, "Only draft reports can be reviewed")

    reviewed_at = datetime.now(timezone.utc)
    if payload.decision == "rejected":
        row.status = "rejected"
        row.reviewed_by = ctx["user"].id
        row.reviewed_at = reviewed_at
        row.review_note = payload.review_note
        db.commit()
        db.refresh(row)
        return _ai_report_data(row)

    content = payload.content or _ai_report_content(row)
    if not content.summary.strip():
        raise HTTPException(422, "A report summary is required before approval")
    safety_flags = find_safety_flags(content)
    if safety_flags:
        raise HTTPException(
            422,
            {
                "message": (
                    "Report contains language that cannot be published. "
                    "Edit the report or reject it."
                ),
                "safety_flags": safety_flags,
            },
        )

    row.summary = content.summary
    row.strengths = content.strengths
    row.areas_to_review = content.areas_to_review
    row.attendance_trend = content.attendance_trend
    row.subject_trends = content.subject_trends
    row.suggested_learning_support = content.suggested_learning_support
    row.evidence_references = content.evidence_references
    row.safety_flags = []
    row.status = "approved"
    row.reviewed_by = ctx["user"].id
    row.reviewed_at = reviewed_at
    row.review_note = payload.review_note
    row.parent_visible_version = content.model_dump()
    row.published_at = reviewed_at

    student = db.query(Student).filter(
        Student.id == row.student_id,
        Student.tenant_id == ctx["tenant_id"],
    ).first()
    if student:
        recipients = {
            link.parent_user_id
            for link in db.query(ParentStudentLink).filter_by(
                tenant_id=ctx["tenant_id"],
                student_id=student.id,
                verification_status="verified",
            ).all()
        }
        if student.user_id:
            recipients.add(student.user_id)
        for user_id in recipients:
            _create_notification(
                db,
                ctx["tenant_id"],
                user_id,
                "ai_progress",
                "New reviewed progress report available",
                f"A reviewed progress report for {student.full_name} is now available.",
                resource_type="ai_progress_report",
                resource_id=row.id,
                dedupe_key=f"ai-progress:{row.id}:published",
            )

    db.commit()
    db.refresh(row)
    return _ai_report_data(row)


# ---------------------------------------------------------------------------
# P1 — Academic operations: subjects, homework and exams
# ---------------------------------------------------------------------------

ACADEMIC_STAFF_ROLES = ("school_admin", "principal", "teacher")


def _require_academic_staff(ctx: dict) -> None:
    if ctx["membership"].role not in ACADEMIC_STAFF_ROLES:
        raise HTTPException(403, "Only school staff can manage academic records")


def _academic_class(class_id: str, ctx: dict, db: Session) -> SchoolClass:
    row = db.query(SchoolClass).filter(
        SchoolClass.id == class_id,
        SchoolClass.tenant_id == ctx["tenant_id"],
    ).first()
    if not row:
        raise HTTPException(404, "Class not found")
    return row


def _academic_subject(subject_id: str, class_id: str, ctx: dict, db: Session) -> Subject:
    row = db.query(Subject).filter(
        Subject.id == subject_id,
        Subject.tenant_id == ctx["tenant_id"],
    ).first()
    if not row or row.class_id != class_id:
        raise HTTPException(404, "Subject not found for this class")
    return row


def _academic_homework(homework_id: str, ctx: dict, db: Session) -> Homework:
    row = db.query(Homework).filter(
        Homework.id == homework_id,
        Homework.tenant_id == ctx["tenant_id"],
    ).first()
    if not row:
        raise HTTPException(404, "Homework not found")
    return row


def _academic_exam(exam_id: str, ctx: dict, db: Session) -> Exam:
    row = db.query(Exam).filter(
        Exam.id == exam_id,
        Exam.tenant_id == ctx["tenant_id"],
    ).first()
    if not row:
        raise HTTPException(404, "Exam not found")
    return row


def _class_labels(db: Session, tenant_id: str, class_ids: set[str]) -> dict[str, str]:
    if not class_ids:
        return {}
    rows = db.query(SchoolClass).filter(
        SchoolClass.tenant_id == tenant_id,
        SchoolClass.id.in_(class_ids),
    ).all()
    return {row.id: f"{row.name} · {row.section}" for row in rows}


def _subject_names(db: Session, tenant_id: str, subject_ids: set[str]) -> dict[str, str]:
    if not subject_ids:
        return {}
    rows = db.query(Subject).filter(
        Subject.tenant_id == tenant_id,
        Subject.id.in_(subject_ids),
    ).all()
    return {row.id: row.name for row in rows}


def _homework_submission_data(row: HomeworkSubmission | None) -> dict | None:
    if not row:
        return None
    return {
        "id": row.id,
        "homework_id": row.homework_id,
        "student_id": row.student_id,
        "status": row.status,
        "content": row.content,
        "grade": row.grade,
        "feedback": row.feedback,
        "submitted_at": row.submitted_at.isoformat() if row.submitted_at else None,
        "graded_at": row.graded_at.isoformat() if row.graded_at else None,
    }


def _homework_data(
    row: Homework,
    *,
    class_label: str = "",
    subject_name: str = "",
    submission: HomeworkSubmission | None = None,
    include_submission: bool = False,
    submission_count: int | None = None,
) -> dict:
    data = {
        "id": row.id,
        "class_id": row.class_id,
        "class_label": class_label,
        "subject_id": row.subject_id,
        "subject_name": subject_name,
        "title": row.title,
        "description": row.description,
        "due_date": row.due_date,
        "status": row.status,
        "created_at": row.created_at.isoformat() if row.created_at else None,
    }
    if include_submission:
        data["submission"] = _homework_submission_data(submission)
    if submission_count is not None:
        data["submission_count"] = submission_count
    return data


def _exam_result_data(row: ExamResult | None) -> dict | None:
    if not row:
        return None
    return {
        "id": row.id,
        "exam_id": row.exam_id,
        "student_id": row.student_id,
        "marks_obtained": row.marks_obtained,
        "grade": row.grade,
        "remarks": row.remarks,
        "recorded_at": row.updated_at.isoformat() if row.updated_at else None,
    }


def _exam_data(
    row: Exam,
    *,
    class_label: str = "",
    subject_name: str = "",
    result: ExamResult | None = None,
    include_result: bool = False,
    result_count: int | None = None,
) -> dict:
    data = {
        "id": row.id,
        "class_id": row.class_id,
        "class_label": class_label,
        "subject_id": row.subject_id,
        "subject_name": subject_name,
        "title": row.title,
        "exam_date": row.exam_date,
        "total_marks": row.total_marks,
        "status": row.status,
        "created_at": row.created_at.isoformat() if row.created_at else None,
    }
    if include_result:
        data["result"] = _exam_result_data(result)
    if result_count is not None:
        data["result_count"] = result_count
    return data


def _notify_class_guardians(
    db: Session,
    ctx: dict,
    class_id: str,
    category: str,
    title: str,
    body: str,
    resource_type: str,
    resource_id: str,
    dedupe_key: str,
) -> None:
    students = db.query(Student).filter(
        Student.tenant_id == ctx["tenant_id"],
        Student.class_id == class_id,
    ).all()
    student_ids = [row.id for row in students]
    recipients = {row.user_id for row in students if row.user_id}
    if student_ids:
        recipients.update(
            link.parent_user_id
            for link in db.query(ParentStudentLink).filter(
                ParentStudentLink.tenant_id == ctx["tenant_id"],
                ParentStudentLink.student_id.in_(student_ids),
                ParentStudentLink.verification_status == "verified",
            ).all()
        )
    for user_id in recipients:
        _create_notification(
            db,
            ctx["tenant_id"],
            user_id,
            category,
            title,
            body,
            resource_type=resource_type,
            resource_id=resource_id,
            dedupe_key=dedupe_key,
        )


@router.post("/subjects")
def create_subject(
    payload: SubjectCreate,
    ctx=Depends(current_context),
    db: Session = Depends(get_db),
):
    if ctx["membership"].role not in ("school_admin", "principal"):
        raise HTTPException(403, "Only school administrators can manage subjects")
    _academic_class(payload.class_id, ctx, db)
    row = Subject(
        tenant_id=ctx["tenant_id"],
        class_id=payload.class_id,
        name=payload.name.strip(),
        code=payload.code.strip(),
    )
    db.add(row)
    try:
        db.commit()
        db.refresh(row)
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "Subject already exists for this class")
    return {
        "id": row.id,
        "class_id": row.class_id,
        "name": row.name,
        "code": row.code,
    }


@router.get("/subjects")
def list_subjects(
    class_id: str | None = None,
    ctx=Depends(current_context),
    db: Session = Depends(get_db),
):
    query = db.query(Subject).filter(Subject.tenant_id == ctx["tenant_id"])
    if class_id:
        _academic_class(class_id, ctx, db)
        query = query.filter(Subject.class_id == class_id)
    rows = query.order_by(Subject.name.asc()).all()
    return [
        {"id": row.id, "class_id": row.class_id, "name": row.name, "code": row.code}
        for row in rows
    ]


@router.post("/homework")
def create_homework(
    payload: HomeworkCreate,
    ctx=Depends(current_context),
    db: Session = Depends(get_db),
):
    _require_academic_staff(ctx)
    _academic_class(payload.class_id, ctx, db)
    subject_name = ""
    if payload.subject_id:
        subject = _academic_subject(payload.subject_id, payload.class_id, ctx, db)
        subject_name = subject.name
    row = Homework(
        tenant_id=ctx["tenant_id"],
        class_id=payload.class_id,
        subject_id=payload.subject_id,
        title=payload.title.strip(),
        description=payload.description,
        due_date=payload.due_date.isoformat(),
        created_by=ctx["user"].id,
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    _notify_class_guardians(
        db,
        ctx,
        row.class_id,
        "homework",
        "New homework assigned",
        f"{row.title} is due on {row.due_date}.",
        resource_type="homework",
        resource_id=row.id,
        dedupe_key=f"homework:{row.id}:assigned",
    )
    db.commit()
    return _homework_data(
        row,
        class_label=_class_labels(db, ctx["tenant_id"], {row.class_id}).get(row.class_id, ""),
        subject_name=subject_name,
        submission_count=0,
    )


@router.get("/homework")
def list_homework(
    class_id: str | None = None,
    ctx=Depends(current_context),
    db: Session = Depends(get_db),
):
    _require_academic_staff(ctx)
    query = db.query(Homework).filter(Homework.tenant_id == ctx["tenant_id"])
    if class_id:
        _academic_class(class_id, ctx, db)
        query = query.filter(Homework.class_id == class_id)
    rows = query.order_by(Homework.due_date.desc(), Homework.created_at.desc()).all()
    labels = _class_labels(db, ctx["tenant_id"], {row.class_id for row in rows})
    subjects = _subject_names(
        db, ctx["tenant_id"], {row.subject_id for row in rows if row.subject_id}
    )
    counts: dict[str, int] = {}
    if rows:
        for submission in db.query(HomeworkSubmission).filter(
            HomeworkSubmission.tenant_id == ctx["tenant_id"],
            HomeworkSubmission.homework_id.in_([row.id for row in rows]),
        ).all():
            counts[submission.homework_id] = counts.get(submission.homework_id, 0) + 1
    return [
        _homework_data(
            row,
            class_label=labels.get(row.class_id, ""),
            subject_name=subjects.get(row.subject_id or "", ""),
            submission_count=counts.get(row.id, 0),
        )
        for row in rows
    ]


@router.get("/students/{student_id}/homework")
def list_student_homework(
    student_id: str,
    ctx=Depends(current_context),
    db: Session = Depends(get_db),
):
    student = _attendance_student(student_id, ctx, db)
    _require_student_attendance_access(student, ctx, db)
    if not student.class_id:
        return []
    rows = db.query(Homework).filter(
        Homework.tenant_id == ctx["tenant_id"],
        Homework.class_id == student.class_id,
    ).order_by(Homework.due_date.desc(), Homework.created_at.desc()).all()
    submissions = {
        row.homework_id: row
        for row in db.query(HomeworkSubmission).filter(
            HomeworkSubmission.tenant_id == ctx["tenant_id"],
            HomeworkSubmission.student_id == student.id,
            HomeworkSubmission.homework_id.in_([item.id for item in rows]),
        ).all()
    } if rows else {}
    labels = _class_labels(db, ctx["tenant_id"], {student.class_id})
    subjects = _subject_names(
        db, ctx["tenant_id"], {row.subject_id for row in rows if row.subject_id}
    )
    return [
        _homework_data(
            row,
            class_label=labels.get(row.class_id, ""),
            subject_name=subjects.get(row.subject_id or "", ""),
            submission=submissions.get(row.id),
            include_submission=True,
        )
        for row in rows
    ]


@router.post("/homework/{homework_id}/submissions")
def submit_homework(
    homework_id: str,
    payload: HomeworkSubmissionCreate,
    ctx=Depends(current_context),
    db: Session = Depends(get_db),
):
    homework = _academic_homework(homework_id, ctx, db)
    student = _attendance_student(payload.student_id, ctx, db)
    _require_student_attendance_access(student, ctx, db)
    if not student.class_id or student.class_id != homework.class_id:
        raise HTTPException(400, "Homework is not assigned to this student's class")
    row = db.query(HomeworkSubmission).filter(
        HomeworkSubmission.tenant_id == ctx["tenant_id"],
        HomeworkSubmission.homework_id == homework.id,
        HomeworkSubmission.student_id == student.id,
    ).first()
    if row:
        row.content = payload.content
        row.status = "submitted"
        row.grade = ""
        row.feedback = ""
        row.graded_by = None
        row.graded_at = None
        row.submitted_at = datetime.now(timezone.utc)
    else:
        row = HomeworkSubmission(
            tenant_id=ctx["tenant_id"],
            homework_id=homework.id,
            student_id=student.id,
            content=payload.content,
        )
        db.add(row)
    db.commit()
    db.refresh(row)
    return _homework_submission_data(row)


@router.get("/homework/{homework_id}/submissions")
def list_homework_submissions(
    homework_id: str,
    ctx=Depends(current_context),
    db: Session = Depends(get_db),
):
    _require_academic_staff(ctx)
    homework = _academic_homework(homework_id, ctx, db)
    rows = db.query(HomeworkSubmission, Student).join(
        Student, Student.id == HomeworkSubmission.student_id
    ).filter(
        HomeworkSubmission.tenant_id == ctx["tenant_id"],
        HomeworkSubmission.homework_id == homework.id,
        Student.tenant_id == ctx["tenant_id"],
    ).order_by(Student.full_name.asc()).all()
    return [
        {**_homework_submission_data(submission), "student_name": student.full_name}
        for submission, student in rows
    ]


@router.post("/homework-submissions/{submission_id}/grade")
def grade_homework_submission(
    submission_id: str,
    payload: HomeworkGradeRequest,
    ctx=Depends(current_context),
    db: Session = Depends(get_db),
):
    _require_academic_staff(ctx)
    row = db.query(HomeworkSubmission).filter(
        HomeworkSubmission.id == submission_id,
        HomeworkSubmission.tenant_id == ctx["tenant_id"],
    ).first()
    if not row:
        raise HTTPException(404, "Homework submission not found")
    row.grade = payload.grade.strip()
    row.feedback = payload.feedback
    row.status = "graded"
    row.graded_by = ctx["user"].id
    row.graded_at = datetime.now(timezone.utc)
    db.commit()
    db.refresh(row)
    return _homework_submission_data(row)


@router.post("/exams")
def create_exam(
    payload: ExamCreate,
    ctx=Depends(current_context),
    db: Session = Depends(get_db),
):
    _require_academic_staff(ctx)
    _academic_class(payload.class_id, ctx, db)
    subject_name = ""
    if payload.subject_id:
        subject = _academic_subject(payload.subject_id, payload.class_id, ctx, db)
        subject_name = subject.name
    row = Exam(
        tenant_id=ctx["tenant_id"],
        class_id=payload.class_id,
        subject_id=payload.subject_id,
        title=payload.title.strip(),
        exam_date=payload.exam_date.isoformat(),
        total_marks=payload.total_marks,
        created_by=ctx["user"].id,
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    return _exam_data(
        row,
        class_label=_class_labels(db, ctx["tenant_id"], {row.class_id}).get(row.class_id, ""),
        subject_name=subject_name,
        result_count=0,
    )


@router.get("/exams")
def list_exams(
    class_id: str | None = None,
    ctx=Depends(current_context),
    db: Session = Depends(get_db),
):
    _require_academic_staff(ctx)
    query = db.query(Exam).filter(Exam.tenant_id == ctx["tenant_id"])
    if class_id:
        _academic_class(class_id, ctx, db)
        query = query.filter(Exam.class_id == class_id)
    rows = query.order_by(Exam.exam_date.desc(), Exam.created_at.desc()).all()
    labels = _class_labels(db, ctx["tenant_id"], {row.class_id for row in rows})
    subjects = _subject_names(
        db, ctx["tenant_id"], {row.subject_id for row in rows if row.subject_id}
    )
    counts: dict[str, int] = {}
    if rows:
        for result in db.query(ExamResult).filter(
            ExamResult.tenant_id == ctx["tenant_id"],
            ExamResult.exam_id.in_([row.id for row in rows]),
        ).all():
            counts[result.exam_id] = counts.get(result.exam_id, 0) + 1
    return [
        _exam_data(
            row,
            class_label=labels.get(row.class_id, ""),
            subject_name=subjects.get(row.subject_id or "", ""),
            result_count=counts.get(row.id, 0),
        )
        for row in rows
    ]


@router.get("/students/{student_id}/exams")
def list_student_exams(
    student_id: str,
    ctx=Depends(current_context),
    db: Session = Depends(get_db),
):
    student = _attendance_student(student_id, ctx, db)
    _require_student_attendance_access(student, ctx, db)
    if not student.class_id:
        return []
    is_staff = ctx["membership"].role in ACADEMIC_STAFF_ROLES
    query = db.query(Exam).filter(
        Exam.tenant_id == ctx["tenant_id"],
        Exam.class_id == student.class_id,
    )
    if not is_staff:
        query = query.filter(Exam.status == "published")
    rows = query.order_by(Exam.exam_date.desc(), Exam.created_at.desc()).all()
    results = {
        row.exam_id: row
        for row in db.query(ExamResult).filter(
            ExamResult.tenant_id == ctx["tenant_id"],
            ExamResult.student_id == student.id,
            ExamResult.exam_id.in_([item.id for item in rows]),
        ).all()
    } if rows else {}
    labels = _class_labels(db, ctx["tenant_id"], {student.class_id})
    subjects = _subject_names(
        db, ctx["tenant_id"], {row.subject_id for row in rows if row.subject_id}
    )
    return [
        _exam_data(
            row,
            class_label=labels.get(row.class_id, ""),
            subject_name=subjects.get(row.subject_id or "", ""),
            result=results.get(row.id),
            include_result=True,
        )
        for row in rows
    ]


@router.post("/exams/{exam_id}/results")
def record_exam_results(
    exam_id: str,
    payload: ExamResultsRequest,
    ctx=Depends(current_context),
    db: Session = Depends(get_db),
):
    _require_academic_staff(ctx)
    exam = _academic_exam(exam_id, ctx, db)
    seen: set[str] = set()
    validated = []
    for entry in payload.records:
        if entry.student_id in seen:
            raise HTTPException(422, "Duplicate student in results payload")
        seen.add(entry.student_id)
        if entry.marks_obtained > exam.total_marks:
            raise HTTPException(
                422,
                f"Marks for {entry.student_id} cannot exceed the exam total of {exam.total_marks}",
            )
        student = _attendance_student(entry.student_id, ctx, db)
        if student.class_id != exam.class_id:
            raise HTTPException(
                400, "Student is not enrolled in the exam's class"
            )
        validated.append((entry, student))
    for entry, student in validated:
        row = db.query(ExamResult).filter(
            ExamResult.tenant_id == ctx["tenant_id"],
            ExamResult.exam_id == exam.id,
            ExamResult.student_id == student.id,
        ).first()
        if row:
            row.marks_obtained = entry.marks_obtained
            row.grade = entry.grade.strip()
            row.remarks = entry.remarks
            row.recorded_by = ctx["user"].id
        else:
            db.add(ExamResult(
                tenant_id=ctx["tenant_id"],
                exam_id=exam.id,
                student_id=student.id,
                marks_obtained=entry.marks_obtained,
                grade=entry.grade.strip(),
                remarks=entry.remarks,
                recorded_by=ctx["user"].id,
            ))
    db.commit()
    rows = db.query(ExamResult).filter(
        ExamResult.tenant_id == ctx["tenant_id"],
        ExamResult.exam_id == exam.id,
    ).all()
    return [_exam_result_data(row) for row in rows]


@router.get("/exams/{exam_id}/results")
def list_exam_results(
    exam_id: str,
    ctx=Depends(current_context),
    db: Session = Depends(get_db),
):
    _require_academic_staff(ctx)
    exam = _academic_exam(exam_id, ctx, db)
    rows = db.query(ExamResult, Student).join(
        Student, Student.id == ExamResult.student_id
    ).filter(
        ExamResult.tenant_id == ctx["tenant_id"],
        ExamResult.exam_id == exam.id,
        Student.tenant_id == ctx["tenant_id"],
    ).order_by(Student.full_name.asc()).all()
    return [
        {**_exam_result_data(result), "student_name": student.full_name}
        for result, student in rows
    ]


@router.post("/exams/{exam_id}/publish")
def publish_exam(
    exam_id: str,
    ctx=Depends(current_context),
    db: Session = Depends(get_db),
):
    _require_academic_staff(ctx)
    exam = _academic_exam(exam_id, ctx, db)
    if exam.status == "published":
        raise HTTPException(409, "Exam results are already published")
    exam.status = "published"
    _notify_class_guardians(
        db,
        ctx,
        exam.class_id,
        "exam",
        "Exam results published",
        f"Results for {exam.title} are now available.",
        resource_type="exam",
        resource_id=exam.id,
        dedupe_key=f"exam:{exam.id}:published",
    )
    db.commit()
    db.refresh(exam)
    return _exam_data(
        exam,
        class_label=_class_labels(db, ctx["tenant_id"], {exam.class_id}).get(exam.class_id, ""),
        subject_name=_subject_names(
            db, ctx["tenant_id"], {exam.subject_id} if exam.subject_id else set()
        ).get(exam.subject_id or "", ""),
    )


# ---------------------------------------------------------------------------
# P1 — Announcements and notification delivery
# ---------------------------------------------------------------------------

ANNOUNCEMENT_STAFF_ROLES = ("school_admin", "principal", "teacher")
ANNOUNCEMENT_SCHOOL_ROLES = ("school_admin", "principal")


def _require_announcement_staff(ctx: dict) -> None:
    if ctx["membership"].role not in ANNOUNCEMENT_STAFF_ROLES:
        raise HTTPException(403, "Only school staff can manage announcements")


def _require_delivery_admin(ctx: dict) -> None:
    if ctx["membership"].role not in ANNOUNCEMENT_SCHOOL_ROLES:
        raise HTTPException(403, "Only school administrators can manage delivery")


def _member_class_ids(ctx: dict, db: Session) -> set[str]:
    role = ctx["membership"].role
    if role == "student":
        student = db.query(Student).filter_by(
            tenant_id=ctx["tenant_id"],
            user_id=ctx["user"].id,
        ).first()
        return {student.class_id} if student and student.class_id else set()
    if role == "parent":
        rows = db.query(Student.class_id).join(
            ParentStudentLink,
            (ParentStudentLink.student_id == Student.id)
            & (ParentStudentLink.tenant_id == Student.tenant_id),
        ).filter(
            Student.tenant_id == ctx["tenant_id"],
            ParentStudentLink.parent_user_id == ctx["user"].id,
            ParentStudentLink.verification_status == "verified",
            Student.class_id.isnot(None),
        ).all()
        return {row[0] for row in rows if row[0]}
    return set()


def _announcement_visible(row: Announcement, ctx: dict, db: Session) -> bool:
    if ctx["membership"].role in ANNOUNCEMENT_STAFF_ROLES:
        return True
    if row.status != "published":
        return False
    if row.expires_on and row.expires_on < date.today().isoformat():
        return False
    if row.audience == "school":
        return True
    if row.audience == "class" and row.class_id:
        return row.class_id in _member_class_ids(ctx, db)
    return False


def _get_announcement(
    announcement_id: str, ctx: dict, db: Session
) -> Announcement:
    row = db.query(Announcement).filter(
        Announcement.id == announcement_id,
        Announcement.tenant_id == ctx["tenant_id"],
    ).first()
    if not row or not _announcement_visible(row, ctx, db):
        raise HTTPException(404, "Announcement not found")
    return row


def _announcement_read_state(
    row: Announcement, ctx: dict, db: Session
) -> bool:
    return (
        db.query(Notification)
        .filter(
            Notification.tenant_id == ctx["tenant_id"],
            Notification.user_id == ctx["user"].id,
            Notification.resource_type == "announcement",
            Notification.resource_id == row.id,
            Notification.read_at.isnot(None),
        )
        .first()
        is not None
    )


def _announcement_data(row: Announcement, ctx: dict, db: Session) -> dict:
    labels = (
        _class_labels(db, ctx["tenant_id"], {row.class_id})
        if row.class_id
        else {}
    )
    return {
        "id": row.id,
        "title": row.title,
        "body": row.body,
        "audience": row.audience,
        "class_id": row.class_id,
        "class_label": labels.get(row.class_id, ""),
        "priority": row.priority,
        "status": row.status,
        "expires_on": row.expires_on,
        "read": _announcement_read_state(row, ctx, db),
        "created_by": row.created_by,
        "published_at": row.published_at.isoformat() if row.published_at else None,
        "created_at": row.created_at.isoformat() if row.created_at else None,
    }


def _announcement_recipients(
    db: Session, ctx: dict, row: Announcement
) -> set[str]:
    if row.audience == "class" and row.class_id:
        students = db.query(Student).filter(
            Student.tenant_id == ctx["tenant_id"],
            Student.class_id == row.class_id,
        ).all()
        recipients = {student.user_id for student in students if student.user_id}
        if students:
            recipients.update(
                link.parent_user_id
                for link in db.query(ParentStudentLink).filter(
                    ParentStudentLink.tenant_id == ctx["tenant_id"],
                    ParentStudentLink.student_id.in_(
                        [student.id for student in students]
                    ),
                    ParentStudentLink.verification_status == "verified",
                ).all()
            )
        return recipients
    return {
        row[0]
        for row in db.query(Membership.user_id).filter(
            Membership.tenant_id == ctx["tenant_id"],
            Membership.status == "active",
        ).all()
    }


def _publish_announcement(
    db: Session, ctx: dict, row: Announcement
) -> Announcement:
    if row.status == "published":
        raise HTTPException(409, "Announcement is already published")
    if row.status == "archived":
        raise HTTPException(409, "Archived announcements cannot be published")
    row.status = "published"
    row.published_at = datetime.now(timezone.utc)
    title = f"Announcement: {row.title}"[:180]
    for user_id in _announcement_recipients(db, ctx, row):
        _create_notification(
            db,
            ctx["tenant_id"],
            user_id,
            "announcement",
            title,
            row.body,
            resource_type="announcement",
            resource_id=row.id,
            dedupe_key=f"announcement:{row.id}:published",
        )
    db.commit()
    db.refresh(row)
    return row


@router.post("/announcements")
def create_announcement(
    payload: AnnouncementCreate,
    ctx=Depends(current_context),
    db: Session = Depends(get_db),
):
    _require_announcement_staff(ctx)
    role = ctx["membership"].role
    if payload.audience == "school" and role not in ANNOUNCEMENT_SCHOOL_ROLES:
        raise HTTPException(
            403, "Only school administrators can publish school-wide announcements"
        )
    class_id = None
    if payload.audience == "class":
        if not payload.class_id:
            raise HTTPException(422, "class_id is required for class announcements")
        _academic_class(payload.class_id, ctx, db)
        class_id = payload.class_id
    if payload.publish and payload.expires_on:
        if payload.expires_on.isoformat() < date.today().isoformat():
            raise HTTPException(422, "Expiry date cannot be in the past")
    row = Announcement(
        tenant_id=ctx["tenant_id"],
        class_id=class_id,
        title=payload.title.strip(),
        body=payload.body,
        audience=payload.audience,
        priority=payload.priority,
        expires_on=payload.expires_on.isoformat() if payload.expires_on else None,
        created_by=ctx["user"].id,
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    if payload.publish:
        row = _publish_announcement(db, ctx, row)
    return _announcement_data(row, ctx, db)


@router.get("/announcements")
def list_announcements(
    class_id: str | None = None,
    ctx=Depends(current_context),
    db: Session = Depends(get_db),
):
    is_staff = ctx["membership"].role in ANNOUNCEMENT_STAFF_ROLES
    query = db.query(Announcement).filter(
        Announcement.tenant_id == ctx["tenant_id"]
    )
    if class_id:
        _academic_class(class_id, ctx, db)
        query = query.filter(Announcement.class_id == class_id)
    if not is_staff:
        query = query.filter(Announcement.status == "published")
        query = query.filter(
            or_(
                Announcement.expires_on.is_(None),
                Announcement.expires_on >= date.today().isoformat(),
            )
        )
        my_classes = _member_class_ids(ctx, db)
        if my_classes:
            query = query.filter(
                or_(
                    Announcement.audience == "school",
                    and_(
                        Announcement.audience == "class",
                        Announcement.class_id.in_(my_classes),
                    ),
                )
            )
        else:
            query = query.filter(Announcement.audience == "school")
    rows = query.order_by(
        Announcement.created_at.desc(), Announcement.id.desc()
    ).all()
    return [_announcement_data(row, ctx, db) for row in rows]


@router.get("/announcements/{announcement_id}")
def get_announcement(
    announcement_id: str,
    ctx=Depends(current_context),
    db: Session = Depends(get_db),
):
    row = _get_announcement(announcement_id, ctx, db)
    return _announcement_data(row, ctx, db)


@router.post("/announcements/{announcement_id}/publish")
def publish_announcement(
    announcement_id: str,
    ctx=Depends(current_context),
    db: Session = Depends(get_db),
):
    _require_announcement_staff(ctx)
    row = db.query(Announcement).filter(
        Announcement.id == announcement_id,
        Announcement.tenant_id == ctx["tenant_id"],
    ).first()
    if not row:
        raise HTTPException(404, "Announcement not found")
    row = _publish_announcement(db, ctx, row)
    return _announcement_data(row, ctx, db)


@router.post("/announcements/{announcement_id}/archive")
def archive_announcement(
    announcement_id: str,
    ctx=Depends(current_context),
    db: Session = Depends(get_db),
):
    _require_announcement_staff(ctx)
    row = db.query(Announcement).filter(
        Announcement.id == announcement_id,
        Announcement.tenant_id == ctx["tenant_id"],
    ).first()
    if not row:
        raise HTTPException(404, "Announcement not found")
    if row.status == "archived":
        raise HTTPException(409, "Announcement is already archived")
    row.status = "archived"
    db.commit()
    db.refresh(row)
    return _announcement_data(row, ctx, db)


@router.post("/announcements/{announcement_id}/read")
def mark_announcement_read(
    announcement_id: str,
    ctx=Depends(current_context),
    db: Session = Depends(get_db),
):
    row = _get_announcement(announcement_id, ctx, db)
    notification = db.query(Notification).filter(
        Notification.tenant_id == ctx["tenant_id"],
        Notification.user_id == ctx["user"].id,
        Notification.resource_type == "announcement",
        Notification.resource_id == row.id,
    ).first()
    if notification and notification.read_at is None:
        notification.read_at = datetime.now(timezone.utc)
        db.commit()
        db.refresh(notification)
    return {"id": row.id, "read": True}


def _delivery_data(row: NotificationDelivery) -> dict:
    local, separator, domain = (row.recipient or "").partition("@")
    masked = f"{local[:1]}***@{domain}" if separator and local else "***"
    return {
        "id": row.id,
        "notification_id": row.notification_id,
        "channel": row.channel,
        "provider": row.provider,
        "recipient": masked,
        "subject": row.subject,
        "status": row.status,
        "attempts": row.attempts,
        "last_error": row.last_error[:200],
        "next_attempt_at": (
            row.next_attempt_at.isoformat() if row.next_attempt_at else None
        ),
        "created_at": row.created_at.isoformat() if row.created_at else None,
        "sent_at": row.sent_at.isoformat() if row.sent_at else None,
    }


@router.get("/notifications/delivery/status")
def get_notification_delivery_status(ctx=Depends(current_context)):
    return delivery_status()


@router.get("/notifications/deliveries")
def list_notification_deliveries(
    status: str | None = None,
    limit: int = 50,
    ctx=Depends(current_context),
    db: Session = Depends(get_db),
):
    _require_delivery_admin(ctx)
    limit = max(1, min(limit, 100))
    query = db.query(NotificationDelivery).filter(
        NotificationDelivery.tenant_id == ctx["tenant_id"]
    )
    if status:
        if status not in (
            "pending",
            "processing",
            "sent",
            "failed",
            "skipped",
        ):
            raise HTTPException(422, "Unknown delivery status")
        query = query.filter(NotificationDelivery.status == status)
    rows = query.order_by(NotificationDelivery.created_at.desc()).limit(limit).all()
    return [_delivery_data(row) for row in rows]


@router.post("/notifications/deliveries/dispatch")
def dispatch_notification_deliveries(
    limit: int = 20,
    ctx=Depends(current_context),
    db: Session = Depends(get_db),
):
    _require_delivery_admin(ctx)
    provider = get_delivery_provider()
    if isinstance(provider, DisabledDeliveryProvider):
        raise HTTPException(409, "Notification delivery provider is not configured")
    return dispatch_due_deliveries(
        db, provider, limit=limit, tenant_id=ctx["tenant_id"]
    )


def _require_worker_token(
    x_internal_token: str | None = Header(default=None, alias="X-Internal-Token"),
) -> None:
    expected = (settings.notification_worker_token or "").strip()
    if not expected:
        raise HTTPException(404, "Not found")
    if not x_internal_token or not hmac.compare_digest(
        x_internal_token, expected
    ):
        raise HTTPException(401, "Invalid worker token")


@router.post("/internal/notifications/dispatch")
def dispatch_all_notification_deliveries(
    limit: int = 50,
    _: None = Depends(_require_worker_token),
    db: Session = Depends(get_db),
):
    provider = get_delivery_provider()
    if isinstance(provider, DisabledDeliveryProvider):
        raise HTTPException(409, "Notification delivery provider is not configured")
    result = dispatch_due_deliveries(db, provider, limit=limit)
    result["provider"] = provider.name
    return result


# ---------------------------------------------------------------------------
# P1 — Finance and fee ledger
# ---------------------------------------------------------------------------

FINANCE_STAFF_ROLES = ("school_admin", "principal", "accountant")
INVOICE_STATUSES = ("unpaid", "partial", "paid", "void")


def _require_finance_staff(ctx: dict) -> None:
    if ctx["membership"].role not in FINANCE_STAFF_ROLES:
        raise HTTPException(403, "Only finance staff can manage fee records")


def _finance_structure(structure_id: str, ctx: dict, db: Session) -> FeeStructure:
    row = db.query(FeeStructure).filter(
        FeeStructure.id == structure_id,
        FeeStructure.tenant_id == ctx["tenant_id"],
    ).first()
    if not row:
        raise HTTPException(404, "Fee structure not found")
    return row


def _finance_invoice(invoice_id: str, ctx: dict, db: Session) -> Invoice:
    row = db.query(Invoice).filter(
        Invoice.id == invoice_id,
        Invoice.tenant_id == ctx["tenant_id"],
    ).first()
    if not row:
        raise HTTPException(404, "Invoice not found")
    return row


def _require_invoice_access(invoice: Invoice, ctx: dict, db: Session) -> Student:
    student = db.query(Student).filter(
        Student.id == invoice.student_id,
        Student.tenant_id == ctx["tenant_id"],
    ).first()
    if not student:
        raise HTTPException(404, "Student not found")
    if ctx["membership"].role in FINANCE_STAFF_ROLES:
        return student
    if invoice.status == "void":
        raise HTTPException(404, "Invoice not found")
    _require_student_attendance_access(student, ctx, db)
    return student


def _invoice_status(amount: int, paid: int) -> str:
    if paid >= amount:
        return "paid"
    if paid > 0:
        return "partial"
    return "unpaid"


def _invoice_paid_totals(
    db: Session, tenant_id: str, invoice_ids: list[str]
) -> dict[str, int]:
    if not invoice_ids:
        return {}
    rows = db.query(Payment.invoice_id, func.sum(Payment.amount)).filter(
        Payment.tenant_id == tenant_id,
        Payment.invoice_id.in_(invoice_ids),
    ).group_by(Payment.invoice_id).all()
    return {row[0]: int(row[1] or 0) for row in rows}


def _payment_data(row: Payment) -> dict:
    return {
        "id": row.id,
        "invoice_id": row.invoice_id,
        "student_id": row.student_id,
        "amount": row.amount,
        "currency": row.currency,
        "method": row.method,
        "reference": row.reference,
        "note": row.note,
        "receipt_number": row.receipt_number,
        "received_by": row.received_by,
        "paid_at": row.paid_at.isoformat() if row.paid_at else None,
        "created_at": row.created_at.isoformat() if row.created_at else None,
    }


def _fee_structure_data(row: FeeStructure, class_label: str = "") -> dict:
    return {
        "id": row.id,
        "class_id": row.class_id,
        "class_label": class_label,
        "title": row.title,
        "amount": row.amount,
        "currency": row.currency,
        "frequency": row.frequency,
        "status": row.status,
        "created_at": row.created_at.isoformat() if row.created_at else None,
    }


def _invoice_data(
    row: Invoice,
    paid: int,
    *,
    student: Student | None = None,
    class_label: str = "",
    payments: list[Payment] | None = None,
    include_payments: bool = False,
) -> dict:
    today = date.today().isoformat()
    status = "void" if row.status == "void" else _invoice_status(row.amount, paid)
    balance = max(row.amount - paid, 0)
    data = {
        "id": row.id,
        "student_id": row.student_id,
        "student_name": student.full_name if student else "",
        "admission_number": student.admission_number if student else "",
        "class_label": class_label,
        "fee_structure_id": row.fee_structure_id,
        "title": row.title,
        "period_label": row.period_label,
        "amount": row.amount,
        "amount_paid": paid,
        "balance": balance,
        "currency": row.currency,
        "due_date": row.due_date,
        "status": status,
        "is_overdue": status not in ("paid", "void") and row.due_date < today,
        "created_at": row.created_at.isoformat() if row.created_at else None,
    }
    if include_payments:
        data["payments"] = [_payment_data(item) for item in (payments or [])]
    return data


def _invoice_rows_data(
    db: Session,
    ctx: dict,
    rows: list[Invoice],
    *,
    include_payments: bool = False,
) -> list[dict]:
    if not rows:
        return []
    invoice_ids = [row.id for row in rows]
    student_ids = {row.student_id for row in rows}
    students = {
        item.id: item
        for item in db.query(Student).filter(
            Student.tenant_id == ctx["tenant_id"],
            Student.id.in_(student_ids),
        ).all()
    }
    labels = _class_labels(
        db,
        ctx["tenant_id"],
        {item.class_id for item in students.values() if item.class_id},
    )
    paid_totals = _invoice_paid_totals(db, ctx["tenant_id"], invoice_ids)
    payments_by_invoice: dict[str, list[Payment]] = {}
    if include_payments:
        for item in db.query(Payment).filter(
            Payment.tenant_id == ctx["tenant_id"],
            Payment.invoice_id.in_(invoice_ids),
        ).order_by(Payment.paid_at.asc()).all():
            payments_by_invoice.setdefault(item.invoice_id, []).append(item)
    result = []
    for row in rows:
        student = students.get(row.student_id)
        result.append(
            _invoice_data(
                row,
                paid_totals.get(row.id, 0),
                student=student,
                class_label=labels.get(student.class_id or "", "") if student else "",
                payments=payments_by_invoice.get(row.id),
                include_payments=include_payments,
            )
        )
    return result


def _invoice_summary(rows: list[Invoice], paid_totals: dict[str, int]) -> dict:
    today = date.today().isoformat()
    invoiced = sum(row.amount for row in rows)
    collected = sum(paid_totals.get(row.id, 0) for row in rows)
    outstanding = max(invoiced - collected, 0)
    overdue_rows = [
        row
        for row in rows
        if row.status not in ("paid", "void") and row.due_date < today
    ]
    statuses = [
        "void" if row.status == "void" else _invoice_status(row.amount, paid_totals.get(row.id, 0))
        for row in rows
    ]
    return {
        "currency": rows[0].currency if rows else "PKR",
        "invoiced": invoiced,
        "collected": collected,
        "outstanding": outstanding,
        "invoice_count": len(rows),
        "paid_count": statuses.count("paid"),
        "partial_count": statuses.count("partial"),
        "unpaid_count": statuses.count("unpaid"),
        "void_count": statuses.count("void"),
        "overdue_count": len(overdue_rows),
        "overdue_amount": sum(
            max(row.amount - paid_totals.get(row.id, 0), 0) for row in overdue_rows
        ),
    }


def _notify_invoice_guardians(
    db: Session,
    ctx: dict,
    student: Student,
    invoice: Invoice,
    *,
    title: str,
    body: str,
    dedupe_key: str,
) -> None:
    recipients = {student.user_id} if student.user_id else set()
    recipients.update(
        link.parent_user_id
        for link in db.query(ParentStudentLink).filter(
            ParentStudentLink.tenant_id == ctx["tenant_id"],
            ParentStudentLink.student_id == student.id,
            ParentStudentLink.verification_status == "verified",
        ).all()
    )
    for user_id in recipients:
        _create_notification(
            db,
            ctx["tenant_id"],
            user_id,
            "finance",
            title,
            body,
            resource_type="invoice",
            resource_id=invoice.id,
            dedupe_key=dedupe_key,
        )


@router.post("/fee-structures")
def create_fee_structure(
    payload: FeeStructureCreate,
    ctx=Depends(current_context),
    db: Session = Depends(get_db),
):
    _require_finance_staff(ctx)
    if payload.class_id:
        _academic_class(payload.class_id, ctx, db)
    query = db.query(FeeStructure).filter(
        FeeStructure.tenant_id == ctx["tenant_id"],
        FeeStructure.title == payload.title.strip(),
        FeeStructure.status == "active",
    )
    if payload.class_id:
        query = query.filter(FeeStructure.class_id == payload.class_id)
    else:
        query = query.filter(FeeStructure.class_id.is_(None))
    if query.first():
        raise HTTPException(
            409, "An active fee structure with this title already exists for the class"
        )
    row = FeeStructure(
        tenant_id=ctx["tenant_id"],
        class_id=payload.class_id,
        title=payload.title.strip(),
        amount=payload.amount,
        currency=payload.currency,
        frequency=payload.frequency,
        created_by=ctx["user"].id,
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    label = (
        _class_labels(db, ctx["tenant_id"], {row.class_id}).get(row.class_id, "")
        if row.class_id
        else ""
    )
    return _fee_structure_data(row, label)


@router.get("/fee-structures")
def list_fee_structures(
    class_id: str | None = None,
    include_archived: bool = False,
    ctx=Depends(current_context),
    db: Session = Depends(get_db),
):
    _require_finance_staff(ctx)
    query = db.query(FeeStructure).filter(FeeStructure.tenant_id == ctx["tenant_id"])
    if class_id:
        _academic_class(class_id, ctx, db)
        query = query.filter(
            or_(FeeStructure.class_id == class_id, FeeStructure.class_id.is_(None))
        )
    if not include_archived:
        query = query.filter(FeeStructure.status == "active")
    rows = query.order_by(FeeStructure.created_at.desc()).all()
    labels = _class_labels(
        db, ctx["tenant_id"], {row.class_id for row in rows if row.class_id}
    )
    return [_fee_structure_data(row, labels.get(row.class_id or "", "")) for row in rows]


@router.post("/fee-structures/{structure_id}/archive")
def archive_fee_structure(
    structure_id: str,
    ctx=Depends(current_context),
    db: Session = Depends(get_db),
):
    _require_finance_staff(ctx)
    row = _finance_structure(structure_id, ctx, db)
    if row.status == "archived":
        raise HTTPException(409, "Fee structure is already archived")
    row.status = "archived"
    db.commit()
    db.refresh(row)
    label = (
        _class_labels(db, ctx["tenant_id"], {row.class_id}).get(row.class_id, "")
        if row.class_id
        else ""
    )
    return _fee_structure_data(row, label)


@router.post("/invoices")
def create_invoice(
    payload: InvoiceCreate,
    ctx=Depends(current_context),
    db: Session = Depends(get_db),
):
    _require_finance_staff(ctx)
    student = _attendance_student(payload.student_id, ctx, db)
    if payload.fee_structure_id:
        structure = _finance_structure(payload.fee_structure_id, ctx, db)
        if structure.status != "active":
            raise HTTPException(409, "Fee structure is archived")
        if structure.class_id and student.class_id and structure.class_id != student.class_id:
            raise HTTPException(422, "Fee structure does not belong to the student's class")
        if payload.period_label and db.query(Invoice).filter_by(
            tenant_id=ctx["tenant_id"],
            student_id=student.id,
            fee_structure_id=structure.id,
            period_label=payload.period_label,
        ).first():
            raise HTTPException(409, "An invoice already exists for this fee period")
    row = Invoice(
        tenant_id=ctx["tenant_id"],
        student_id=student.id,
        fee_structure_id=payload.fee_structure_id,
        title=payload.title.strip(),
        period_label=payload.period_label.strip(),
        amount=payload.amount,
        currency="PKR",
        due_date=payload.due_date.isoformat(),
        created_by=ctx["user"].id,
    )
    db.add(row)
    db.flush()
    _notify_invoice_guardians(
        db,
        ctx,
        student,
        row,
        title="Fee invoice issued",
        body=f"{row.title} · {row.currency} {row.amount} due {row.due_date}.",
        dedupe_key=f"invoice:{row.id}:issued",
    )
    db.commit()
    db.refresh(row)
    return _invoice_rows_data(db, ctx, [row])[0]


@router.post("/fee-structures/{structure_id}/invoices")
def generate_fee_invoices(
    structure_id: str,
    payload: InvoiceGenerateRequest,
    ctx=Depends(current_context),
    db: Session = Depends(get_db),
):
    _require_finance_staff(ctx)
    structure = _finance_structure(structure_id, ctx, db)
    if structure.status != "active":
        raise HTTPException(409, "Fee structure is archived")
    class_id = structure.class_id or payload.class_id
    if not class_id:
        raise HTTPException(422, "class_id is required for a school-wide fee structure")
    if structure.class_id and payload.class_id and structure.class_id != payload.class_id:
        raise HTTPException(422, "Fee structure does not belong to this class")
    _academic_class(class_id, ctx, db)
    students = db.query(Student).filter(
        Student.tenant_id == ctx["tenant_id"],
        Student.class_id == class_id,
        Student.status == "active",
    ).order_by(Student.full_name.asc()).all()
    if not students:
        raise HTTPException(404, "No active students in this class")
    existing = {
        item.student_id
        for item in db.query(Invoice).filter(
            Invoice.tenant_id == ctx["tenant_id"],
            Invoice.fee_structure_id == structure.id,
            Invoice.period_label == payload.period_label.strip(),
        ).all()
    }
    created: list[Invoice] = []
    for student in students:
        if student.id in existing:
            continue
        row = Invoice(
            tenant_id=ctx["tenant_id"],
            student_id=student.id,
            fee_structure_id=structure.id,
            title=structure.title,
            period_label=payload.period_label.strip(),
            amount=structure.amount,
            currency=structure.currency,
            due_date=payload.due_date.isoformat(),
            created_by=ctx["user"].id,
        )
        db.add(row)
        db.flush()
        _notify_invoice_guardians(
            db,
            ctx,
            student,
            row,
            title="Fee invoice issued",
            body=f"{row.title} · {row.currency} {row.amount} due {row.due_date}.",
            dedupe_key=f"invoice:{row.id}:issued",
        )
        created.append(row)
    db.commit()
    for row in created:
        db.refresh(row)
    return {
        "created": len(created),
        "skipped": len(students) - len(created),
        "invoices": _invoice_rows_data(db, ctx, created),
    }


@router.get("/invoices")
def list_invoices(
    student_id: str | None = None,
    status: str | None = None,
    class_id: str | None = None,
    ctx=Depends(current_context),
    db: Session = Depends(get_db),
):
    _require_finance_staff(ctx)
    query = db.query(Invoice).filter(Invoice.tenant_id == ctx["tenant_id"])
    if student_id:
        _attendance_student(student_id, ctx, db)
        query = query.filter(Invoice.student_id == student_id)
    if class_id:
        _academic_class(class_id, ctx, db)
        query = query.join(Student, Student.id == Invoice.student_id).filter(
            Student.class_id == class_id
        )
    if status:
        if status == "overdue":
            query = query.filter(
                Invoice.status.notin_(("paid", "void")),
                Invoice.due_date < date.today().isoformat(),
            )
        elif status in INVOICE_STATUSES:
            query = query.filter(Invoice.status == status)
        else:
            raise HTTPException(422, "Unknown invoice status")
    rows = query.order_by(Invoice.due_date.desc(), Invoice.created_at.desc()).all()
    return _invoice_rows_data(db, ctx, rows)


@router.get("/invoices/{invoice_id}")
def get_invoice(
    invoice_id: str,
    ctx=Depends(current_context),
    db: Session = Depends(get_db),
):
    row = _finance_invoice(invoice_id, ctx, db)
    _require_invoice_access(row, ctx, db)
    return _invoice_rows_data(db, ctx, [row], include_payments=True)[0]


@router.get("/invoices/{invoice_id}/payments")
def list_invoice_payments(
    invoice_id: str,
    ctx=Depends(current_context),
    db: Session = Depends(get_db),
):
    row = _finance_invoice(invoice_id, ctx, db)
    _require_invoice_access(row, ctx, db)
    payments = db.query(Payment).filter(
        Payment.tenant_id == ctx["tenant_id"],
        Payment.invoice_id == row.id,
    ).order_by(Payment.paid_at.asc()).all()
    return [_payment_data(item) for item in payments]


@router.post("/invoices/{invoice_id}/payments")
def record_payment(
    invoice_id: str,
    payload: PaymentCreate,
    ctx=Depends(current_context),
    db: Session = Depends(get_db),
):
    _require_finance_staff(ctx)
    invoice = _finance_invoice(invoice_id, ctx, db)
    if invoice.status == "void":
        raise HTTPException(409, "Void invoices cannot receive payments")
    if invoice.status == "paid":
        raise HTTPException(409, "Invoice is already fully paid")
    paid = _invoice_paid_totals(db, ctx["tenant_id"], [invoice.id]).get(invoice.id, 0)
    outstanding = invoice.amount - paid
    if payload.amount > outstanding:
        raise HTTPException(
            422, f"Payment exceeds the outstanding balance of {outstanding}"
        )
    student = db.query(Student).filter(
        Student.id == invoice.student_id,
        Student.tenant_id == ctx["tenant_id"],
    ).first()
    if not student:
        raise HTTPException(404, "Student not found")
    payment = Payment(
        tenant_id=ctx["tenant_id"],
        invoice_id=invoice.id,
        student_id=invoice.student_id,
        amount=payload.amount,
        currency=invoice.currency,
        method=payload.method,
        reference=payload.reference.strip(),
        note=payload.note.strip(),
        receipt_number=f"RCPT-{secrets.token_hex(5).upper()}",
        received_by=ctx["user"].id,
        paid_at=payload.paid_at or datetime.now(timezone.utc),
    )
    db.add(payment)
    db.flush()
    new_paid = paid + payload.amount
    invoice.status = _invoice_status(invoice.amount, new_paid)
    _notify_invoice_guardians(
        db,
        ctx,
        student,
        invoice,
        title="Fee payment received",
        body=(
            f"{invoice.title}: {invoice.currency} {payload.amount} received "
            f"({payment.receipt_number}). Balance {invoice.currency} "
            f"{max(invoice.amount - new_paid, 0)}."
        ),
        dedupe_key=f"payment:{payment.id}:recorded",
    )
    db.commit()
    db.refresh(invoice)
    data = _invoice_rows_data(db, ctx, [invoice], include_payments=True)[0]
    data["payment"] = _payment_data(payment)
    return data


@router.post("/invoices/{invoice_id}/void")
def void_invoice(
    invoice_id: str,
    ctx=Depends(current_context),
    db: Session = Depends(get_db),
):
    _require_finance_staff(ctx)
    invoice = _finance_invoice(invoice_id, ctx, db)
    if invoice.status == "void":
        raise HTTPException(409, "Invoice is already void")
    paid = _invoice_paid_totals(db, ctx["tenant_id"], [invoice.id]).get(invoice.id, 0)
    if paid:
        raise HTTPException(409, "Invoices with recorded payments cannot be voided")
    invoice.status = "void"
    db.commit()
    db.refresh(invoice)
    return _invoice_rows_data(db, ctx, [invoice])[0]


@router.get("/finance/summary")
def finance_summary(
    class_id: str | None = None,
    ctx=Depends(current_context),
    db: Session = Depends(get_db),
):
    _require_finance_staff(ctx)
    query = db.query(Invoice).filter(
        Invoice.tenant_id == ctx["tenant_id"],
        Invoice.status != "void",
    )
    if class_id:
        _academic_class(class_id, ctx, db)
        query = query.join(Student, Student.id == Invoice.student_id).filter(
            Student.class_id == class_id
        )
    rows = query.all()
    paid_totals = _invoice_paid_totals(db, ctx["tenant_id"], [row.id for row in rows])
    return _invoice_summary(rows, paid_totals)


@router.get("/students/{student_id}/invoices")
def list_student_invoices(
    student_id: str,
    ctx=Depends(current_context),
    db: Session = Depends(get_db),
):
    student = _attendance_student(student_id, ctx, db)
    _require_student_attendance_access(student, ctx, db)
    rows = db.query(Invoice).filter(
        Invoice.tenant_id == ctx["tenant_id"],
        Invoice.student_id == student.id,
        Invoice.status != "void",
    ).order_by(Invoice.due_date.desc(), Invoice.created_at.desc()).all()
    data = _invoice_rows_data(db, ctx, rows, include_payments=True)
    paid_totals = _invoice_paid_totals(
        db, ctx["tenant_id"], [row.id for row in rows]
    )
    return {
        "student": {
            "id": student.id,
            "full_name": student.full_name,
            "admission_number": student.admission_number,
        },
        "summary": _invoice_summary(rows, paid_totals),
        "invoices": data,
    }


# ---------------------------------------------------------------------------
# P1 — Teacher assignments and teacher workspace
# ---------------------------------------------------------------------------

TEACHER_VIEW_ROLES = ("school_admin", "principal", "teacher")


def _require_teacher_admin(ctx: dict) -> None:
    if ctx["membership"].role != "school_admin":
        raise HTTPException(403, "Only school administrators can manage teacher assignments")


def _teacher_membership(teacher_user_id: str, ctx: dict, db: Session) -> Membership:
    membership = db.query(Membership).filter(
        Membership.tenant_id == ctx["tenant_id"],
        Membership.user_id == teacher_user_id,
        Membership.role == "teacher",
        Membership.status == "active",
    ).first()
    if not membership:
        raise HTTPException(404, "Teacher not found in this school")
    return membership


def _teacher_assignment_subject(
    subject_id: str, class_id: str, ctx: dict, db: Session
) -> Subject:
    subject = db.query(Subject).filter(
        Subject.id == subject_id,
        Subject.tenant_id == ctx["tenant_id"],
    ).first()
    if not subject:
        raise HTTPException(404, "Subject not found")
    if subject.class_id != class_id:
        raise HTTPException(422, "Subject does not belong to this class")
    return subject


def _teacher_assignment_rows(
    db: Session, ctx: dict, rows: list[TeacherAssignment]
) -> list[dict]:
    if not rows:
        return []
    user_ids = {row.teacher_user_id for row in rows}
    class_ids = {row.class_id for row in rows}
    subject_ids = {row.subject_id for row in rows if row.subject_id}
    users = {
        item.id: item
        for item in db.query(User).filter(User.id.in_(user_ids)).all()
    }
    classes = {
        item.id: item
        for item in db.query(SchoolClass).filter(
            SchoolClass.tenant_id == ctx["tenant_id"],
            SchoolClass.id.in_(class_ids),
        ).all()
    }
    subjects = {
        item.id: item
        for item in db.query(Subject).filter(
            Subject.tenant_id == ctx["tenant_id"],
            Subject.id.in_(subject_ids),
        ).all()
    } if subject_ids else {}
    data = []
    for row in rows:
        teacher = users.get(row.teacher_user_id)
        class_row = classes.get(row.class_id)
        subject = subjects.get(row.subject_id or "")
        data.append({
            "id": row.id,
            "teacher_user_id": row.teacher_user_id,
            "teacher_name": teacher.full_name if teacher else "",
            "teacher_email": teacher.email if teacher else "",
            "class_id": row.class_id,
            "class_label": (
                f"{class_row.name} · {class_row.section}" if class_row else ""
            ),
            "subject_id": row.subject_id,
            "subject_name": subject.name if subject else "",
            "status": row.status,
            "created_at": row.created_at.isoformat() if row.created_at else None,
        })
    return data


@router.get("/teacher-assignments")
def list_teacher_assignments(
    teacher_user_id: str | None = None,
    class_id: str | None = None,
    include_archived: bool = False,
    ctx=Depends(current_context),
    db: Session = Depends(get_db),
):
    role = ctx["membership"].role
    if role not in TEACHER_VIEW_ROLES:
        raise HTTPException(403, "Teacher assignments are not accessible for this role")
    query = db.query(TeacherAssignment).filter(
        TeacherAssignment.tenant_id == ctx["tenant_id"]
    )
    if role == "teacher":
        query = query.filter(TeacherAssignment.teacher_user_id == ctx["user"].id)
    elif teacher_user_id:
        _teacher_membership(teacher_user_id, ctx, db)
        query = query.filter(TeacherAssignment.teacher_user_id == teacher_user_id)
    if class_id:
        _structure_class(class_id, ctx, db)
        query = query.filter(TeacherAssignment.class_id == class_id)
    if not include_archived:
        query = query.filter(TeacherAssignment.status == "active")
    rows = query.order_by(TeacherAssignment.created_at.desc()).all()
    return _teacher_assignment_rows(db, ctx, rows)


@router.post("/teacher-assignments")
def create_teacher_assignment(
    payload: TeacherAssignmentCreate,
    ctx=Depends(current_context),
    db: Session = Depends(get_db),
):
    _require_teacher_admin(ctx)
    _teacher_membership(payload.teacher_user_id, ctx, db)
    class_row = _structure_class(payload.class_id, ctx, db)
    subject_id = payload.subject_id or None
    if subject_id:
        _teacher_assignment_subject(subject_id, class_row.id, ctx, db)
    query = db.query(TeacherAssignment).filter(
        TeacherAssignment.tenant_id == ctx["tenant_id"],
        TeacherAssignment.teacher_user_id == payload.teacher_user_id,
        TeacherAssignment.class_id == class_row.id,
    )
    if subject_id:
        query = query.filter(TeacherAssignment.subject_id == subject_id)
    else:
        query = query.filter(TeacherAssignment.subject_id.is_(None))
    existing = query.first()
    if existing:
        if existing.status == "active":
            raise HTTPException(409, "This teacher is already assigned to the class")
        existing.status = "active"
        existing.created_by = ctx["user"].id
        db.commit()
        db.refresh(existing)
        return _teacher_assignment_rows(db, ctx, [existing])[0]
    row = TeacherAssignment(
        tenant_id=ctx["tenant_id"],
        teacher_user_id=payload.teacher_user_id,
        class_id=class_row.id,
        subject_id=subject_id,
        created_by=ctx["user"].id,
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    return _teacher_assignment_rows(db, ctx, [row])[0]


@router.post("/teacher-assignments/{assignment_id}/archive")
def archive_teacher_assignment(
    assignment_id: str,
    ctx=Depends(current_context),
    db: Session = Depends(get_db),
):
    _require_teacher_admin(ctx)
    row = db.query(TeacherAssignment).filter(
        TeacherAssignment.id == assignment_id,
        TeacherAssignment.tenant_id == ctx["tenant_id"],
    ).first()
    if not row:
        raise HTTPException(404, "Teacher assignment not found")
    if row.status == "archived":
        raise HTTPException(409, "Teacher assignment is already archived")
    row.status = "archived"
    db.commit()
    db.refresh(row)
    return _teacher_assignment_rows(db, ctx, [row])[0]


@router.get("/teacher-workspace")
def teacher_workspace(
    teacher_user_id: str | None = None,
    ctx=Depends(current_context),
    db: Session = Depends(get_db),
):
    role = ctx["membership"].role
    if role == "teacher":
        target_id = ctx["user"].id
    elif role in ("school_admin", "principal"):
        if not teacher_user_id:
            raise HTTPException(
                422, "teacher_user_id is required for staff workspace views"
            )
        target_id = teacher_user_id
    else:
        raise HTTPException(403, "Teacher workspace is not accessible for this role")
    _teacher_membership(target_id, ctx, db)
    teacher = db.query(User).filter(User.id == target_id).first()
    assignments = db.query(TeacherAssignment).filter(
        TeacherAssignment.tenant_id == ctx["tenant_id"],
        TeacherAssignment.teacher_user_id == target_id,
        TeacherAssignment.status == "active",
    ).all()
    class_ids = {row.class_id for row in assignments}
    subject_ids = {row.subject_id for row in assignments if row.subject_id}
    classes = {
        item.id: item
        for item in db.query(SchoolClass).filter(
            SchoolClass.tenant_id == ctx["tenant_id"],
            SchoolClass.id.in_(class_ids),
        ).all()
    } if class_ids else {}
    subjects = {
        item.id: item
        for item in db.query(Subject).filter(
            Subject.tenant_id == ctx["tenant_id"],
            Subject.id.in_(subject_ids),
        ).all()
    } if subject_ids else {}
    students = db.query(Student).filter(
        Student.tenant_id == ctx["tenant_id"],
        Student.class_id.in_(class_ids),
        Student.status == "active",
    ).order_by(Student.full_name.asc()).all() if class_ids else []
    homework_count = db.query(func.count(Homework.id)).filter(
        Homework.tenant_id == ctx["tenant_id"],
        Homework.class_id.in_(class_ids),
    ).scalar() if class_ids else 0
    exam_count = db.query(func.count(Exam.id)).filter(
        Exam.tenant_id == ctx["tenant_id"],
        Exam.class_id.in_(class_ids),
    ).scalar() if class_ids else 0
    pending_corrections = db.query(func.count(AttendanceCorrection.id)).join(
        AttendanceRecord,
        AttendanceRecord.id == AttendanceCorrection.attendance_record_id,
    ).filter(
        AttendanceCorrection.tenant_id == ctx["tenant_id"],
        AttendanceCorrection.status == "pending",
        AttendanceRecord.class_id.in_(class_ids),
    ).scalar() if class_ids else 0
    roster_by_class: dict[str, list[dict]] = {class_id: [] for class_id in class_ids}
    for student in students:
        roster_by_class.setdefault(student.class_id, []).append({
            "id": student.id,
            "full_name": student.full_name,
            "admission_number": student.admission_number,
            "class_name": student.class_name,
            "status": student.status,
        })
    subjects_by_class: dict[str, list[str]] = {class_id: [] for class_id in class_ids}
    for row in assignments:
        subject = subjects.get(row.subject_id or "")
        if subject:
            names = subjects_by_class.setdefault(row.class_id, [])
            if subject.name not in names:
                names.append(subject.name)
    class_rows = []
    for class_id in class_ids:
        class_row = classes.get(class_id)
        if not class_row:
            continue
        class_rows.append({
            "id": class_row.id,
            "name": class_row.name,
            "section": class_row.section,
            "class_label": f"{class_row.name} · {class_row.section}",
            "subjects": subjects_by_class.get(class_id, []),
            "student_count": len(roster_by_class.get(class_id, [])),
            "students": roster_by_class.get(class_id, []),
        })
    class_rows.sort(key=lambda item: item["class_label"])
    return {
        "teacher": {
            "id": teacher.id if teacher else target_id,
            "full_name": teacher.full_name if teacher else "",
            "email": teacher.email if teacher else "",
        },
        "classes": class_rows,
        "stats": {
            "assigned_classes": len(class_rows),
            "students": len(students),
            "homework": homework_count or 0,
            "exams": exam_count or 0,
            "pending_corrections": pending_corrections or 0,
        },
    }


DASHBOARD_MANAGER_ROLES = ("school_admin", "principal")
DASHBOARD_FINANCE_ROLES = ("school_admin", "principal", "accountant")
DASHBOARD_OPEN_COMPLAINT_STATUSES = (
    "submitted",
    "under_review",
    "assigned",
    "action_taken",
    "reopened",
)


def _dashboard_card(key: str, value, **extra) -> dict:
    return {"key": key, "value": value, **extra}


def _dashboard_panel(key: str, link: str, items: list[dict]) -> dict:
    return {"key": key, "link": link, "items": items}


def _dashboard_student_data(row: Student) -> dict:
    return {
        "id": row.id,
        "admission_number": row.admission_number,
        "full_name": row.full_name,
        "class_name": row.class_name or "",
        "class_id": row.class_id,
        "status": row.status,
    }


def _dashboard_parent_students(db: Session, ctx: dict) -> list[Student]:
    return (
        db.query(Student)
        .join(
            ParentStudentLink,
            (ParentStudentLink.student_id == Student.id)
            & (ParentStudentLink.tenant_id == Student.tenant_id),
        )
        .filter(
            Student.tenant_id == ctx["tenant_id"],
            ParentStudentLink.parent_user_id == ctx["user"].id,
            ParentStudentLink.verification_status == "verified",
        )
        .order_by(Student.full_name.asc())
        .all()
    )


def _dashboard_own_student(db: Session, ctx: dict) -> Student | None:
    return db.query(Student).filter(
        Student.tenant_id == ctx["tenant_id"],
        Student.user_id == ctx["user"].id,
    ).first()


def _dashboard_teacher_class_ids(db: Session, ctx: dict) -> set[str]:
    rows = db.query(TeacherAssignment.class_id).filter(
        TeacherAssignment.tenant_id == ctx["tenant_id"],
        TeacherAssignment.teacher_user_id == ctx["user"].id,
        TeacherAssignment.status == "active",
    ).all()
    return {row[0] for row in rows if row[0]}


def _dashboard_attendance(
    db: Session,
    tenant_id: str,
    on_date: str,
    student_ids: list[str] | None = None,
) -> dict:
    if student_ids is not None and not student_ids:
        return {
            "total": 0,
            "present": 0,
            "absent": 0,
            "late": 0,
            "excused": 0,
            "rate": 0.0,
        }
    query = db.query(
        AttendanceRecord.status, func.count(AttendanceRecord.id)
    ).filter(
        AttendanceRecord.tenant_id == tenant_id,
        AttendanceRecord.attendance_date == on_date,
    )
    if student_ids is not None:
        query = query.filter(AttendanceRecord.student_id.in_(student_ids))
    counts = {status: 0 for status in ("present", "absent", "late", "excused")}
    for status, count in query.group_by(AttendanceRecord.status).all():
        if status in counts:
            counts[status] += int(count or 0)
    total = sum(counts.values())
    attended = counts["present"] + counts["late"]
    return {
        "total": total,
        **counts,
        "rate": round(attended * 100 / total, 1) if total else 0.0,
    }


def _dashboard_attendance_month(
    db: Session, tenant_id: str, student_ids: list[str]
) -> dict:
    if not student_ids:
        return {"total": 0, "present": 0, "late": 0, "absent": 0, "excused": 0, "rate": 0.0}
    start_date, end_date, _ = _month_bounds(None)
    rows = db.query(AttendanceRecord).filter(
        AttendanceRecord.tenant_id == tenant_id,
        AttendanceRecord.student_id.in_(student_ids),
        AttendanceRecord.attendance_date >= start_date,
        AttendanceRecord.attendance_date < end_date,
    ).all()
    summary = _attendance_summary(rows, "")
    return {
        "total": summary["total_days"],
        "present": summary["present"],
        "late": summary["late"],
        "absent": summary["absent"],
        "excused": summary["excused"],
        "rate": summary["attendance_rate"],
    }


def _dashboard_notification_count(db: Session, ctx: dict) -> int:
    return db.query(func.count(Notification.id)).filter(
        Notification.tenant_id == ctx["tenant_id"],
        Notification.user_id == ctx["user"].id,
        Notification.read_at.is_(None),
    ).scalar() or 0


def _dashboard_finance(
    db: Session, tenant_id: str, student_ids: list[str] | None = None
) -> dict:
    query = db.query(Invoice).filter(
        Invoice.tenant_id == tenant_id,
        Invoice.status != "void",
    )
    if student_ids is not None:
        if not student_ids:
            return _invoice_summary([], {})
        query = query.filter(Invoice.student_id.in_(student_ids))
    rows = query.all()
    paid_totals = _invoice_paid_totals(db, tenant_id, [row.id for row in rows])
    return _invoice_summary(rows, paid_totals)


def _dashboard_meeting_panel(db: Session, ctx: dict) -> tuple[dict, int]:
    role = ctx["membership"].role
    now = datetime.now(timezone.utc)
    query = db.query(MeetingBooking, MeetingSlot, Student).join(
        MeetingSlot, MeetingSlot.id == MeetingBooking.slot_id
    ).join(
        Student,
        (Student.id == MeetingBooking.student_id)
        & (Student.tenant_id == MeetingBooking.tenant_id),
    ).filter(MeetingBooking.tenant_id == ctx["tenant_id"])
    if role == "parent":
        query = query.filter(MeetingBooking.parent_id == ctx["user"].id)
    elif role == "teacher":
        query = query.filter(MeetingSlot.teacher_id == ctx["user"].id)
    elif role == "student":
        own = _dashboard_own_student(db, ctx)
        if own:
            query = query.filter(MeetingBooking.student_id == own.id)
        else:
            query = query.filter(MeetingBooking.student_id == "")
    rows = query.order_by(MeetingSlot.starts_at.asc()).all()
    teacher_ids = {slot.teacher_id for _, slot, _ in rows}
    teacher_names = {
        user.id: user.full_name
        for user in db.query(User).filter(User.id.in_(teacher_ids)).all()
    } if teacher_ids else {}
    upcoming = []
    for booking, slot, student in rows:
        if booking.status not in ("requested", "confirmed"):
            continue
        if _aware(slot.starts_at) < now:
            continue
        starts_at = slot.starts_at.isoformat()
        teacher_name = teacher_names.get(slot.teacher_id, "")
        upcoming.append(
            {
                "id": booking.id,
                "primary": student.full_name,
                "secondary": f"{starts_at} · {teacher_name}".strip(" ·"),
                "badge": booking.status,
                "status": booking.status,
                "starts_at": starts_at,
            }
        )
    upcoming.sort(key=lambda item: item["starts_at"])
    available_slots = 0
    if role in ("school_admin", "principal", "teacher", "receptionist"):
        slot_rows = db.query(MeetingSlot).filter(
            MeetingSlot.tenant_id == ctx["tenant_id"],
            MeetingSlot.status == "available",
        )
        if role == "teacher":
            slot_rows = slot_rows.filter(
                MeetingSlot.teacher_id == ctx["user"].id
            )
        available_slots = sum(
            1 for slot in slot_rows.all() if _aware(slot.ends_at) >= now
        )
    return _dashboard_panel("meetings", "Meetings", upcoming[:5]), available_slots


def _dashboard_announcements_panel(db: Session, ctx: dict) -> dict:
    today = _school_today(_settings_row(db, ctx["tenant_id"])).isoformat()
    rows = db.query(Announcement).filter(
        Announcement.tenant_id == ctx["tenant_id"],
        Announcement.status == "published",
    ).order_by(
        Announcement.published_at.desc(), Announcement.created_at.desc()
    ).limit(20).all()
    visible = []
    for row in rows:
        if row.expires_on and row.expires_on < today:
            continue
        if not _announcement_visible(row, ctx, db):
            continue
        visible.append(row)
        if len(visible) == 5:
            break
    return _dashboard_panel(
        "announcements",
        "Announcements",
        [
            {
                "id": row.id,
                "primary": row.title,
                "secondary": (
                    row.published_at.date().isoformat()
                    if row.published_at
                    else ""
                ),
                "badge": row.priority,
            }
            for row in visible
        ],
    )


def _dashboard_complaint_panel(db: Session, ctx: dict) -> tuple[dict, int]:
    query = db.query(Complaint).filter(
        Complaint.tenant_id == ctx["tenant_id"],
        Complaint.status.in_(DASHBOARD_OPEN_COMPLAINT_STATUSES),
    )
    if ctx["membership"].role not in DASHBOARD_MANAGER_ROLES:
        query = query.filter(Complaint.assigned_to == ctx["user"].id)
    total = query.count()
    rows = query.order_by(Complaint.created_at.desc()).limit(5).all()
    return _dashboard_panel(
        "complaints",
        "Complaints",
        [
            {
                "id": row.id,
                "primary": row.title,
                "secondary": f"{row.tracking_code} · {row.priority}",
                "badge": row.status,
            }
            for row in rows
        ],
    ), total


def _dashboard_homework_rows(
    db: Session, tenant_id: str, student: Student, limit: int = 5
) -> list[Homework]:
    if not student.class_id:
        return []
    today = date.today().isoformat()
    submitted = db.query(HomeworkSubmission.homework_id).filter(
        HomeworkSubmission.tenant_id == tenant_id,
        HomeworkSubmission.student_id == student.id,
    ).subquery()
    return db.query(Homework).filter(
        Homework.tenant_id == tenant_id,
        Homework.class_id == student.class_id,
        Homework.status == "assigned",
        Homework.due_date >= today,
        ~Homework.id.in_(select(submitted.c.homework_id)),
    ).order_by(Homework.due_date.asc()).limit(limit).all()


def _dashboard_exam_rows(
    db: Session, tenant_id: str, student: Student, limit: int = 5
) -> list[Exam]:
    if not student.class_id:
        return []
    return db.query(Exam).filter(
        Exam.tenant_id == tenant_id,
        Exam.class_id == student.class_id,
        Exam.exam_date >= date.today().isoformat(),
        Exam.status == "scheduled",
    ).order_by(Exam.exam_date.asc()).limit(limit).all()


@router.get("/dashboard")
def dashboard_summary(
    ctx=Depends(current_context), db: Session = Depends(get_db)
):
    role = ctx["membership"].role
    tenant_id = ctx["tenant_id"]
    settings_row = _settings_row(db, tenant_id)
    today = _school_today(settings_row).isoformat()
    cards: list[dict] = []
    panels: list[dict] = []
    unread = _dashboard_notification_count(db, ctx)
    meeting_panel, available_slots = _dashboard_meeting_panel(db, ctx)
    announcements_panel = _dashboard_announcements_panel(db, ctx)

    if role in ("school_admin", "principal"):
        active_students = db.query(Student).filter(
            Student.tenant_id == tenant_id,
            Student.status == "active",
        ).all()
        teachers_total = db.query(func.count(Membership.id)).filter(
            Membership.tenant_id == tenant_id,
            Membership.role == "teacher",
            Membership.status == "active",
        ).scalar() or 0
        attendance = _dashboard_attendance(
            db, tenant_id, today, [row.id for row in active_students]
        )
        finance = _dashboard_finance(db, tenant_id)
        complaints_panel, open_complaints = _dashboard_complaint_panel(db, ctx)
        cards = [
            _dashboard_card("students_total", len(active_students)),
            _dashboard_card("teachers_total", teachers_total),
            _dashboard_card(
                "attendance_rate",
                attendance["rate"],
                marked=attendance["total"],
                expected=len(active_students),
            ),
            _dashboard_card(
                "fees_collected",
                finance["collected"],
                currency=finance["currency"],
                invoiced=finance["invoiced"],
                outstanding=finance["outstanding"],
            ),
            _dashboard_card("open_complaints", open_complaints),
            _dashboard_card("unread_notifications", unread),
        ]
        panels = [
            _dashboard_panel(
                "students",
                "Students",
                [
                    {
                        "id": row.id,
                        "primary": row.full_name,
                        "secondary": f"{row.admission_number} · {row.class_name}".strip(" ·"),
                        "badge": row.status,
                    }
                    for row in active_students[:5]
                ],
            ),
            complaints_panel,
            meeting_panel,
            announcements_panel,
        ]
    elif role == "accountant":
        finance = _dashboard_finance(db, tenant_id)
        overdue = db.query(Invoice, Student).join(
            Student,
            (Student.id == Invoice.student_id)
            & (Student.tenant_id == Invoice.tenant_id),
        ).filter(
            Invoice.tenant_id == tenant_id,
            Invoice.status.notin_(("paid", "void")),
            Invoice.due_date < today,
        ).order_by(Invoice.due_date.asc()).limit(5).all()
        cards = [
            _dashboard_card(
                "fees_collected",
                finance["collected"],
                currency=finance["currency"],
                invoiced=finance["invoiced"],
                outstanding=finance["outstanding"],
            ),
            _dashboard_card(
                "fees_outstanding",
                finance["outstanding"],
                currency=finance["currency"],
                count=finance["unpaid_count"] + finance["partial_count"],
            ),
            _dashboard_card("invoices_total", finance["invoice_count"]),
            _dashboard_card("overdue_invoices", finance["overdue_count"]),
            _dashboard_card("unread_notifications", unread),
        ]
        panels = [
            _dashboard_panel(
                "invoices",
                "Finance",
                [
                    {
                        "id": invoice.id,
                        "primary": student.full_name,
                        "secondary": f"{invoice.title} · {invoice.due_date}",
                        "badge": invoice.currency,
                    }
                    for invoice, student in overdue
                ],
            ),
            announcements_panel,
        ]
    elif role == "teacher":
        class_ids = _dashboard_teacher_class_ids(db, ctx)
        if class_ids:
            students = db.query(Student).filter(
                Student.tenant_id == tenant_id,
                Student.class_id.in_(class_ids),
                Student.status == "active",
            ).order_by(Student.full_name.asc()).all()
            class_rows = db.query(SchoolClass).filter(
                SchoolClass.tenant_id == tenant_id,
                SchoolClass.id.in_(class_ids),
            ).order_by(SchoolClass.name.asc()).all()
        else:
            students = []
            class_rows = []
        attendance = _dashboard_attendance(
            db, tenant_id, today, [row.id for row in students]
        )
        homework_total = db.query(func.count(Homework.id)).filter(
            Homework.tenant_id == tenant_id,
            Homework.class_id.in_(class_ids),
        ).scalar() if class_ids else 0
        pending_corrections = db.query(func.count(AttendanceCorrection.id)).join(
            AttendanceRecord,
            AttendanceRecord.id == AttendanceCorrection.attendance_record_id,
        ).filter(
            AttendanceCorrection.tenant_id == tenant_id,
            AttendanceCorrection.status == "pending",
            AttendanceRecord.class_id.in_(class_ids),
        ).scalar() if class_ids else 0
        complaints_panel, open_complaints = _dashboard_complaint_panel(db, ctx)
        students_by_class: dict[str, int] = {}
        for student in students:
            students_by_class[student.class_id] = (
                students_by_class.get(student.class_id, 0) + 1
            )
        cards = [
            _dashboard_card("assigned_classes", len(class_rows)),
            _dashboard_card("students_total", len(students)),
            _dashboard_card(
                "attendance_rate",
                attendance["rate"],
                marked=attendance["total"],
                expected=len(students),
            ),
            _dashboard_card("homework_total", homework_total or 0),
            _dashboard_card("pending_corrections", pending_corrections or 0),
            _dashboard_card("open_complaints", open_complaints),
        ]
        panels = [
            _dashboard_panel(
                "classes",
                "Academics",
                [
                    {
                        "id": row.id,
                        "primary": f"{row.name} · {row.section}",
                        "secondary": f"{students_by_class.get(row.id, 0)} students",
                    }
                    for row in class_rows
                ],
            ),
            complaints_panel,
            meeting_panel,
            announcements_panel,
        ]
    elif role == "parent":
        children = _dashboard_parent_students(db, ctx)
        child_ids = [row.id for row in children]
        attendance = _dashboard_attendance_month(db, tenant_id, child_ids)
        finance = _dashboard_finance(db, tenant_id, child_ids)
        cards = [
            _dashboard_card("children_total", len(children)),
            _dashboard_card(
                "attendance_rate",
                attendance["rate"],
                marked=attendance["total"],
            ),
            _dashboard_card(
                "fees_outstanding",
                finance["outstanding"],
                currency=finance["currency"],
                count=finance["unpaid_count"] + finance["partial_count"],
            ),
            _dashboard_card("unread_notifications", unread),
        ]
        child_items = []
        for child in children:
            child_finance = _dashboard_finance(db, tenant_id, [child.id])
            child_attendance = _dashboard_attendance_month(
                db, tenant_id, [child.id]
            )
            child_items.append(
                {
                    "id": child.id,
                    "primary": child.full_name,
                    "secondary": f"{child.class_name} · {child_attendance['rate']}%",
                    "badge": (
                        f"{child_finance['currency']} {child_finance['outstanding']}"
                        if child_finance["outstanding"]
                        else "paid"
                    ),
                }
            )
        panels = [
            _dashboard_panel("children", "Students", child_items),
            meeting_panel,
            announcements_panel,
        ]
    elif role == "student":
        student = _dashboard_own_student(db, ctx)
        if student:
            attendance = _dashboard_attendance_month(db, tenant_id, [student.id])
            homework_rows = _dashboard_homework_rows(db, tenant_id, student)
            exam_rows = _dashboard_exam_rows(db, tenant_id, student)
            finance = _dashboard_finance(db, tenant_id, [student.id])
            homework_count = db.query(func.count(Homework.id)).filter(
                Homework.tenant_id == tenant_id,
                Homework.class_id == student.class_id,
                Homework.status == "assigned",
                Homework.due_date >= today,
            ).scalar() if student.class_id else 0
        else:
            attendance = {"rate": 0.0, "total": 0}
            homework_rows = []
            exam_rows = []
            finance = _dashboard_finance(db, tenant_id, ["-"])
            homework_count = 0
        cards = [
            _dashboard_card(
                "attendance_rate",
                attendance["rate"],
                marked=attendance["total"],
            ),
            _dashboard_card("homework_due", homework_count or 0),
            _dashboard_card("upcoming_exams", len(exam_rows)),
            _dashboard_card(
                "fees_outstanding",
                finance["outstanding"],
                currency=finance["currency"],
            ),
            _dashboard_card("unread_notifications", unread),
        ]
        panels = [
            _dashboard_panel(
                "homework",
                "Homework",
                [
                    {
                        "id": row.id,
                        "primary": row.title,
                        "secondary": f"Due {row.due_date}",
                    }
                    for row in homework_rows
                ],
            ),
            _dashboard_panel(
                "exams",
                "Exams",
                [
                    {
                        "id": row.id,
                        "primary": row.title,
                        "secondary": f"{row.exam_date} · {row.total_marks} marks",
                    }
                    for row in exam_rows
                ],
            ),
            announcements_panel,
        ]
    elif role == "receptionist":
        active_students = db.query(Student).filter(
            Student.tenant_id == tenant_id,
            Student.status == "active",
        ).order_by(Student.created_at.desc()).all()
        cards = [
            _dashboard_card("students_total", len(active_students)),
            _dashboard_card("available_slots", available_slots),
            _dashboard_card("unread_notifications", unread),
        ]
        panels = [
            _dashboard_panel(
                "students",
                "Students",
                [
                    {
                        "id": row.id,
                        "primary": row.full_name,
                        "secondary": f"{row.admission_number} · {row.class_name}".strip(" ·"),
                        "badge": row.status,
                    }
                    for row in active_students[:5]
                ],
            ),
            meeting_panel,
            announcements_panel,
        ]
    else:
        cards = [_dashboard_card("unread_notifications", unread)]
        panels = [
            meeting_panel,
            announcements_panel,
        ]

    return {
        "role": role,
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "cards": cards,
        "panels": panels,
    }


def _assistant_requester_names(
    db: Session, rows: list[AssistantActionProposal]
) -> dict[str, str]:
    user_ids = {
        value
        for row in rows
        for value in (row.requested_by, row.reviewed_by)
        if value
    }
    if not user_ids:
        return {}
    return {
        user.id: user.full_name
        for user in db.query(User).filter(User.id.in_(user_ids)).all()
    }


def _assistant_proposal_data(
    row: AssistantActionProposal, names: dict[str, str]
) -> dict:
    definition = ACTION_DEFINITIONS.get(row.action_type, {})
    return {
        "id": row.id,
        "conversation_id": row.conversation_id,
        "action_type": row.action_type,
        "label": definition.get("label", row.action_type),
        "status": row.status,
        "provider": row.provider,
        "model": row.model,
        "prompt_version": row.prompt_version,
        "instruction": row.instruction,
        "parameters": row.payload or {},
        "summary": row.summary,
        "safety_flags": row.safety_flags or [],
        "requested_by": row.requested_by,
        "requested_by_name": names.get(row.requested_by, ""),
        "reviewed_by": row.reviewed_by,
        "reviewed_by_name": names.get(row.reviewed_by or "", ""),
        "reviewed_at": row.reviewed_at.isoformat() if row.reviewed_at else None,
        "review_note": row.review_note,
        "result": row.result,
        "error": row.error,
        "created_at": row.created_at.isoformat() if row.created_at else None,
        "updated_at": row.updated_at.isoformat() if row.updated_at else None,
    }


@router.get("/assistant/actions")
def assistant_actions(ctx=Depends(current_context)):
    return {
        "provider": ai_status()["provider"],
        "available": ai_status()["available"],
        "model": ai_status()["model"],
        "prompt_version": settings.ai_action_prompt_version,
        "actions": action_catalogue(ctx["membership"].role),
    }


@router.get("/assistant/proposals")
def list_assistant_proposals(
    status: str | None = None,
    limit: int = 50,
    ctx=Depends(current_context),
    db: Session = Depends(get_db),
):
    role = ctx["membership"].role
    limit = max(1, min(limit, 100))
    query = db.query(AssistantActionProposal).filter(
        AssistantActionProposal.tenant_id == ctx["tenant_id"]
    )
    if role not in ("school_admin", "principal"):
        query = query.filter(
            AssistantActionProposal.requested_by == ctx["user"].id
        )
    if status:
        query = query.filter(AssistantActionProposal.status == status)
    rows = query.order_by(
        AssistantActionProposal.created_at.desc()
    ).limit(limit).all()
    names = _assistant_requester_names(db, rows)
    return {
        "items": [_assistant_proposal_data(row, names) for row in rows],
        "total": len(rows),
    }


@router.post("/assistant/proposals")
def create_assistant_proposal(
    payload: AssistantProposalCreate,
    ctx=Depends(current_context),
    db: Session = Depends(get_db),
):
    role = ctx["membership"].role
    if payload.conversation_id:
        member = db.query(ConversationMember).filter(
            ConversationMember.tenant_id == ctx["tenant_id"],
            ConversationMember.conversation_id == payload.conversation_id,
            ConversationMember.user_id == ctx["user"].id,
            ConversationMember.status == "active",
        ).first()
        if not member:
            raise HTTPException(404, "Conversation not found")
    if payload.action_type:
        definition = ACTION_DEFINITIONS.get(payload.action_type)
        if not definition:
            raise HTTPException(422, "Unsupported assistant action")
        if role not in definition["request_roles"]:
            raise HTTPException(
                403, "This action is not available for your role"
            )
    try:
        candidate = generate_candidate(
            payload.instruction,
            action_type=payload.action_type,
            parameters=payload.parameters,
        )
    except AIUnavailableError:
        raise HTTPException(503, "AI provider is not configured")
    except ActionValidationError as exc:
        raise HTTPException(422, str(exc))
    except AIProviderError:
        raise HTTPException(502, "AI provider request failed")
    definition = ACTION_DEFINITIONS[candidate["action_type"]]
    if role not in definition["request_roles"]:
        raise HTTPException(403, "This action is not available for your role")
    row = AssistantActionProposal(
        tenant_id=ctx["tenant_id"],
        conversation_id=payload.conversation_id,
        action_type=candidate["action_type"],
        status="pending_approval",
        provider=candidate["provider"],
        model=candidate["model"],
        prompt_version=candidate["prompt_version"],
        instruction=sanitize_text(payload.instruction or "", 2000),
        payload=candidate["payload"],
        summary=candidate["summary"],
        safety_flags=candidate["safety_flags"],
        requested_by=ctx["user"].id,
    )
    db.add(row)
    db.flush()
    _write_audit(
        db,
        ctx,
        "assistant.proposal_created",
        "assistant_proposal",
        row.id,
        {
            "action_type": row.action_type,
            "provider": row.provider,
            "safety_flags": row.safety_flags,
        },
    )
    db.commit()
    db.refresh(row)
    names = {ctx["user"].id: ctx["user"].full_name}
    return _assistant_proposal_data(row, names)


def _execute_assistant_action(
    db: Session, ctx: dict, row: AssistantActionProposal
) -> dict:
    role = ctx["membership"].role
    payload = row.payload or {}

    if row.action_type == "announcement_draft":
        if role not in ANNOUNCEMENT_SCHOOL_ROLES:
            raise HTTPException(403, "Only school administrators can approve school-wide announcements")
        announcement = Announcement(
            tenant_id=ctx["tenant_id"],
            class_id=None,
            title=payload["title"],
            body=payload["body"],
            audience="school",
            priority=payload["priority"],
            status="draft",
            created_by=ctx["user"].id,
        )
        db.add(announcement)
        db.flush()
        _write_audit(
            db,
            ctx,
            "announcement.created",
            "announcement",
            announcement.id,
            {"source": "assistant_proposal", "proposal_id": row.id},
        )
        return {
            "announcement_id": announcement.id,
            "status": announcement.status,
        }

    if row.action_type == "complaint_assignment":
        if role not in COMPLAINT_MANAGER_ROLES:
            raise HTTPException(403, "Only managers can approve complaint assignments")
        complaint = db.query(Complaint).filter(
            Complaint.tenant_id == ctx["tenant_id"],
            Complaint.tracking_code == payload["tracking_code"],
        ).first()
        if not complaint:
            raise HTTPException(404, "Complaint not found")
        if complaint.status not in (
            "submitted",
            "under_review",
            "assigned",
            "reopened",
        ):
            raise HTTPException(409, "Complaints can only be assigned before resolution")
        assignee = db.query(User).filter(
            User.email == payload["assignee_email"],
            User.is_active == True,
        ).first()
        membership = db.query(Membership).filter(
            Membership.tenant_id == ctx["tenant_id"],
            Membership.user_id == assignee.id if assignee else "",
            Membership.status == "active",
        ).first() if assignee else None
        if not assignee or not membership or membership.role not in COMPLAINT_STAFF_ROLES:
            raise HTTPException(422, "Assignee must be an active staff member in this school")
        complaint.assigned_to = assignee.id
        complaint.status = "assigned"
        db.add(ComplaintHistory(
            tenant_id=ctx["tenant_id"],
            complaint_id=complaint.id,
            actor_id=ctx["user"].id,
            action="assigned",
            note=(payload.get("note") or "").strip(),
        ))
        _create_notification(
            db,
            ctx["tenant_id"],
            assignee.id,
            "complaint",
            "Complaint assigned",
            f"{complaint.tracking_code}: {complaint.title}",
            resource_type="complaint",
            resource_id=complaint.id,
            dedupe_key=f"assistant-complaint-{row.id}",
        )
        _write_audit(
            db,
            ctx,
            "complaint.assigned",
            "complaint",
            complaint.id,
            {
                "assigned_to": assignee.id,
                "source": "assistant_proposal",
                "proposal_id": row.id,
            },
        )
        return {
            "complaint_id": complaint.id,
            "assigned_to": assignee.id,
            "status": complaint.status,
        }

    if row.action_type == "meeting_slot":
        require_permission(db, ctx, "meetings.manage_slots")
        starts_at = datetime.fromisoformat(payload["starts_at"])
        ends_at = datetime.fromisoformat(payload["ends_at"])
        if starts_at >= ends_at:
            raise HTTPException(422, "Meeting end must be after start")
        if _aware(ends_at) <= datetime.now(timezone.utc):
            raise HTTPException(422, "Meeting slot must be in the future")
        slot = MeetingSlot(
            tenant_id=ctx["tenant_id"],
            teacher_id=ctx["user"].id,
            starts_at=starts_at,
            ends_at=ends_at,
        )
        db.add(slot)
        db.flush()
        _write_audit(
            db,
            ctx,
            "meeting.slot_created",
            "meeting_slot",
            slot.id,
            {"source": "assistant_proposal", "proposal_id": row.id},
        )
        return {
            "slot_id": slot.id,
            "starts_at": slot.starts_at.isoformat(),
            "ends_at": slot.ends_at.isoformat(),
            "status": slot.status,
        }

    raise HTTPException(422, "Unsupported assistant action")


def _assistant_proposal_or_404(
    proposal_id: str, ctx: dict, db: Session
) -> AssistantActionProposal:
    row = db.query(AssistantActionProposal).filter(
        AssistantActionProposal.id == proposal_id,
        AssistantActionProposal.tenant_id == ctx["tenant_id"],
    ).first()
    if not row:
        raise HTTPException(404, "Assistant proposal not found")
    return row


@router.post("/assistant/proposals/{proposal_id}/approve")
def approve_assistant_proposal(
    proposal_id: str,
    payload: AssistantDecision,
    ctx=Depends(current_context),
    db: Session = Depends(get_db),
):
    row = _assistant_proposal_or_404(proposal_id, ctx, db)
    if row.status != "pending_approval":
        raise HTTPException(409, "Only pending proposals can be approved")
    definition = ACTION_DEFINITIONS.get(row.action_type)
    if not definition or ctx["membership"].role not in definition["approve_roles"]:
        raise HTTPException(403, "This action is not available for your role")
    try:
        result = _execute_assistant_action(db, ctx, row)
    except HTTPException as exc:
        db.rollback()
        failed = _assistant_proposal_or_404(proposal_id, ctx, db)
        failed.status = "failed"
        failed.error = str(exc.detail)
        failed.reviewed_by = ctx["user"].id
        failed.reviewed_at = datetime.now(timezone.utc)
        failed.review_note = sanitize_text(payload.note, 1000)
        _write_audit(
            db,
            ctx,
            "assistant.proposal_failed",
            "assistant_proposal",
            failed.id,
            {"action_type": failed.action_type, "error": failed.error},
        )
        db.commit()
        raise
    row.status = "executed"
    row.result = result
    row.error = ""
    row.reviewed_by = ctx["user"].id
    row.reviewed_at = datetime.now(timezone.utc)
    row.review_note = sanitize_text(payload.note, 1000)
    _write_audit(
        db,
        ctx,
        "assistant.proposal_approved",
        "assistant_proposal",
        row.id,
        {"action_type": row.action_type, "result": result},
    )
    db.commit()
    db.refresh(row)
    names = _assistant_requester_names(db, [row])
    return _assistant_proposal_data(row, names)


@router.post("/assistant/proposals/{proposal_id}/reject")
def reject_assistant_proposal(
    proposal_id: str,
    payload: AssistantDecision,
    ctx=Depends(current_context),
    db: Session = Depends(get_db),
):
    row = _assistant_proposal_or_404(proposal_id, ctx, db)
    if row.status != "pending_approval":
        raise HTTPException(409, "Only pending proposals can be rejected")
    definition = ACTION_DEFINITIONS.get(row.action_type)
    can_review = ctx["membership"].role in (
        definition["approve_roles"] if definition else ()
    )
    if row.requested_by != ctx["user"].id and not can_review:
        raise HTTPException(403, "You cannot reject this proposal")
    note = sanitize_text(payload.note, 1000).strip()
    if not note:
        raise HTTPException(422, "A rejection reason is required")
    row.status = "rejected"
    row.reviewed_by = ctx["user"].id
    row.reviewed_at = datetime.now(timezone.utc)
    row.review_note = note
    _write_audit(
        db,
        ctx,
        "assistant.proposal_rejected",
        "assistant_proposal",
        row.id,
        {"action_type": row.action_type, "reason": note},
    )
    db.commit()
    db.refresh(row)
    names = _assistant_requester_names(db, [row])
    return _assistant_proposal_data(row, names)


# --------------------------------------------------------------------------- #
# SaaS plans and billing
# --------------------------------------------------------------------------- #

BILLING_VIEW_ROLES = ("school_admin", "principal", "accountant")


def _billing_viewer(ctx: dict) -> None:
    if ctx["membership"].role not in BILLING_VIEW_ROLES:
        raise HTTPException(403, "Billing is available to school administrators and finance staff")


def _require_platform_admin(user: User) -> None:
    if not is_platform_admin(user):
        raise HTTPException(403, "Platform administrator access required")


@router.get("/billing/plan")
def get_billing_plan(ctx=Depends(current_context), db: Session = Depends(get_db)):
    _billing_viewer(ctx)
    return billing_summary(db, ctx["tenant_id"])


@router.get("/billing/plans")
def list_billing_plans(ctx=Depends(current_context), db: Session = Depends(get_db)):
    _billing_viewer(ctx)
    ensure_default_plans(db)
    rows = (
        db.query(SubscriptionPlan)
        .filter(SubscriptionPlan.is_active == True)
        .order_by(SubscriptionPlan.sort_order, SubscriptionPlan.price_cents)
        .all()
    )
    return {
        "items": [plan_data(row) for row in rows],
        "provider": provider_status(),
    }


@router.get("/billing/invoices")
def list_billing_invoices(
    status: str | None = None,
    limit: int = 50,
    ctx=Depends(current_context),
    db: Session = Depends(get_db),
):
    _billing_viewer(ctx)
    limit = max(1, min(limit, 100))
    query = db.query(BillingInvoice).filter(
        BillingInvoice.tenant_id == ctx["tenant_id"]
    )
    if status:
        query = query.filter(BillingInvoice.status == status)
    rows = (
        query.order_by(BillingInvoice.created_at.desc()).limit(limit).all()
    )
    return {"items": [invoice_data(row) for row in rows], "total": len(rows)}


@router.post("/billing/checkout")
def start_billing_checkout(
    payload: BillingCheckoutRequest,
    ctx=Depends(current_context),
    db: Session = Depends(get_db),
):
    if ctx["membership"].role != "school_admin":
        raise HTTPException(403, "Only school administrators can start checkout")
    ensure_default_plans(db)
    plan = plan_by_code(db, payload.plan_code)
    if not plan or not plan.is_active:
        raise HTTPException(404, "Plan not found")
    status = provider_status()
    if not status["checkout_enabled"]:
        raise HTTPException(503, "Billing provider is not configured")
    event = record_event(
        db,
        ctx["tenant_id"],
        "checkout.session_created",
        provider=status["provider"],
        payload={
            "plan_code": plan.code,
            "requested_by": ctx["user"].id,
        },
    )
    db.add(event)
    db.flush()
    _write_audit(
        db,
        ctx,
        "billing.checkout_started",
        "subscription_plan",
        plan.id,
        {"plan_code": plan.code, "provider": status["provider"], "session_id": event.id},
    )
    db.commit()
    return {
        "status": "mock",
        "plan_code": plan.code,
        "session_id": event.id,
        "checkout_url": f"https://billing.local/mock-checkout/{event.id}",
        "message": (
            "Mock provider: no real payment is taken and the subscription is "
            "not changed automatically."
        ),
    }


@router.get("/platform/plans")
def platform_list_plans(
    user: User = Depends(current_user), db: Session = Depends(get_db)
):
    _require_platform_admin(user)
    ensure_default_plans(db)
    rows = (
        db.query(SubscriptionPlan)
        .order_by(SubscriptionPlan.sort_order, SubscriptionPlan.price_cents)
        .all()
    )
    return {
        "items": [plan_data(row) for row in rows],
        "provider": provider_status(),
        "currency": settings.billing_currency,
    }


@router.post("/platform/plans")
def platform_create_plan(
    payload: SubscriptionPlanCreate,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
):
    _require_platform_admin(user)
    ensure_default_plans(db)
    if plan_by_code(db, payload.code):
        raise HTTPException(409, "A plan with this code already exists")
    row = SubscriptionPlan(**payload.model_dump())
    db.add(row)
    db.commit()
    db.refresh(row)
    return plan_data(row)


@router.patch("/platform/plans/{plan_id}")
def platform_update_plan(
    plan_id: str,
    payload: SubscriptionPlanUpdate,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
):
    _require_platform_admin(user)
    row = (
        db.query(SubscriptionPlan)
        .filter(SubscriptionPlan.id == plan_id)
        .first()
    )
    if not row:
        raise HTTPException(404, "Plan not found")
    for key, value in payload.model_dump(exclude_unset=True).items():
        setattr(row, key, value)
    db.commit()
    db.refresh(row)
    return plan_data(row)


@router.get("/platform/tenants")
def platform_list_tenants(
    q: str | None = None,
    limit: int = 100,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
):
    _require_platform_admin(user)
    ensure_default_plans(db)
    limit = max(1, min(limit, 500))
    query = db.query(Tenant)
    if q:
        term = f"%{q.strip()}%"
        query = query.filter(
            or_(Tenant.name.ilike(term), Tenant.slug.ilike(term))
        )
    rows = query.order_by(Tenant.created_at.desc()).limit(limit).all()
    items = []
    for tenant in rows:
        summary = billing_summary(db, tenant.id)
        items.append(
            {
                "id": tenant.id,
                "name": tenant.name,
                "slug": tenant.slug,
                "status": tenant.status,
                "created_at": tenant.created_at.isoformat()
                if tenant.created_at
                else None,
                "plan": summary["plan"],
                "subscription": summary["subscription"],
                "usage": summary["usage"],
                "limits": summary["limits"],
                "remaining": summary["remaining"],
            }
        )
    return {"items": items, "total": len(items)}


@router.post("/platform/tenants/{tenant_id}/subscription")
def platform_set_subscription(
    tenant_id: str,
    payload: TenantSubscriptionUpdate,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
):
    _require_platform_admin(user)
    tenant_or_404(db, tenant_id)
    ensure_default_plans(db)
    plan = plan_by_code(db, payload.plan_code)
    if not plan or not plan.is_active:
        raise HTTPException(404, "Plan not found")
    subscription = (
        db.query(TenantSubscription)
        .filter(TenantSubscription.tenant_id == tenant_id)
        .first()
    )
    created = subscription is None
    if subscription is None:
        subscription = TenantSubscription(
            tenant_id=tenant_id,
            plan_id=plan.id,
            created_by=user.id,
        )
        db.add(subscription)
    subscription.plan_id = plan.id
    subscription.status = payload.status
    subscription.provider = "manual"
    subscription.current_period_start = payload.current_period_start
    subscription.current_period_end = payload.current_period_end
    subscription.trial_ends_at = payload.trial_ends_at
    subscription.cancel_at_period_end = payload.cancel_at_period_end
    db.flush()
    record_event(
        db,
        tenant_id,
        "subscription.created" if created else "subscription.updated",
        subscription_id=subscription.id,
        provider="manual",
        payload={
            "plan_code": plan.code,
            "status": payload.status,
            "note": payload.note,
            "actor_id": user.id,
        },
    )
    db.commit()
    db.refresh(subscription)
    return {
        "subscription": subscription_data(subscription, plan),
        "summary": billing_summary(db, tenant_id),
    }


@router.get("/platform/invoices")
def platform_list_invoices(
    tenant_id: str | None = None,
    status: str | None = None,
    limit: int = 100,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
):
    _require_platform_admin(user)
    limit = max(1, min(limit, 500))
    query = db.query(BillingInvoice)
    if tenant_id:
        query = query.filter(BillingInvoice.tenant_id == tenant_id)
    if status:
        query = query.filter(BillingInvoice.status == status)
    rows = (
        query.order_by(BillingInvoice.created_at.desc()).limit(limit).all()
    )
    return {"items": [invoice_data(row) for row in rows], "total": len(rows)}


@router.post("/platform/invoices")
def platform_create_invoice(
    payload: BillingInvoiceCreate,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
):
    _require_platform_admin(user)
    tenant_or_404(db, payload.tenant_id)
    subscription = (
        db.query(TenantSubscription)
        .filter(TenantSubscription.tenant_id == payload.tenant_id)
        .first()
    )
    row = BillingInvoice(
        tenant_id=payload.tenant_id,
        subscription_id=subscription.id if subscription else None,
        number=next_invoice_number(),
        amount_cents=payload.amount_cents,
        currency=payload.currency,
        status="open",
        period_start=payload.period_start,
        period_end=payload.period_end,
        due_date=payload.due_date,
        created_by=user.id,
    )
    db.add(row)
    db.flush()
    record_event(
        db,
        payload.tenant_id,
        "invoice.created",
        subscription_id=row.subscription_id,
        provider="manual",
        payload={"invoice_id": row.id, "amount_cents": row.amount_cents},
    )
    db.commit()
    db.refresh(row)
    return invoice_data(row)


def _invoice_for_platform(db: Session, invoice_id: str) -> BillingInvoice:
    row = db.query(BillingInvoice).filter(BillingInvoice.id == invoice_id).first()
    if not row:
        raise HTTPException(404, "Invoice not found")
    return row


@router.post("/platform/invoices/{invoice_id}/mark-paid")
def platform_mark_invoice_paid(
    invoice_id: str,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
):
    _require_platform_admin(user)
    row = _invoice_for_platform(db, invoice_id)
    if row.status != "open":
        raise HTTPException(409, "Only open invoices can be marked paid")
    row.status = "paid"
    row.paid_at = datetime.now(timezone.utc)
    record_event(
        db,
        row.tenant_id,
        "invoice.paid",
        subscription_id=row.subscription_id,
        provider="manual",
        payload={"invoice_id": row.id, "amount_cents": row.amount_cents},
    )
    db.commit()
    db.refresh(row)
    return invoice_data(row)


@router.post("/platform/invoices/{invoice_id}/void")
def platform_void_invoice(
    invoice_id: str,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
):
    _require_platform_admin(user)
    row = _invoice_for_platform(db, invoice_id)
    if row.status != "open":
        raise HTTPException(409, "Only open invoices can be voided")
    row.status = "void"
    record_event(
        db,
        row.tenant_id,
        "invoice.voided",
        subscription_id=row.subscription_id,
        provider="manual",
        payload={"invoice_id": row.id},
    )
    db.commit()
    db.refresh(row)
    return invoice_data(row)


@router.get("/system/version")
def system_version(ctx=Depends(current_context), db: Session = Depends(get_db)):
    return system_metadata(db)


def _require_system_admin(user: User, db: Session) -> None:
    if not is_system_admin(user, db):
        raise HTTPException(403, "System administrator access required")


@router.get("/system/doctor")
def system_doctor(
    user: User = Depends(current_user), db: Session = Depends(get_db)
):
    _require_system_admin(user, db)
    return doctor_report(db)


@router.get("/system/updates")
def system_updates(
    user: User = Depends(current_user), db: Session = Depends(get_db)
):
    _require_system_admin(user, db)
    base = system_metadata(db)
    manifest_url = (settings.update_manifest_url or "").strip()
    if not manifest_url:
        return {
            **base,
            "configured": False,
            "detail": "Update channel is not configured on this installation",
        }
    try:
        manifest = fetch_update_manifest(
            manifest_url, token=settings.update_channel_token or ""
        )
    except UpdateManifestError as exc:
        return {**base, "configured": True, "error": str(exc)}
    return {**base, **evaluate_update(manifest, current=base["version"])}


@router.get("/system/metrics")
def system_metrics(
    user: User = Depends(current_user), db: Session = Depends(get_db)
):
    _require_system_admin(user, db)
    return metrics_snapshot()


@router.get("/analytics/overview")
def analytics_overview(
    days: int = Query(default=30, ge=1, le=365),
    ctx=Depends(current_context),
    db: Session = Depends(get_db),
):
    if ctx["membership"].role not in ANALYTICS_ROLES:
        raise HTTPException(
            403, "Analytics access requires school administration or finance access"
        )
    return tenant_overview(db, ctx["tenant_id"], days)
