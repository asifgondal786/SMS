from datetime import date, datetime
from enum import Enum
import re

from pydantic import BaseModel, EmailStr, Field, field_validator
from typing import Literal

from app.modules.ai_safety import AIReportContent


def _validate_password_strength(value: str) -> str:
    if not re.search(r"[A-Za-z]", value) or not re.search(r"\d", value):
        raise ValueError("Password must contain at least one letter and one digit")
    return value


class RegisterRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=10, max_length=128)
    full_name: str = Field(min_length=2, max_length=180)
    school_name: str = Field(min_length=2, max_length=180)

    _password_strength = field_validator("password")(_validate_password_strength)

class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    tenant_id: str


class EmailActionRequest(BaseModel):
    email: EmailStr


class TokenConfirmRequest(BaseModel):
    token: str = Field(min_length=10, max_length=512)


class PasswordResetConfirmRequest(BaseModel):
    token: str = Field(min_length=10, max_length=512)
    new_password: str = Field(min_length=10, max_length=128)

    _password_strength = field_validator("new_password")(_validate_password_strength)

class StudentCreate(BaseModel):
    admission_number: str = Field(min_length=1, max_length=80)
    full_name: str = Field(min_length=2, max_length=180)
    class_name: str = ""
    class_id: str | None = None
    user_id: str | None = None

class StudentOut(BaseModel):
    id: str
    admission_number: str
    full_name: str
    class_name: str
    class_id: str | None = None
    status: str
    model_config = {"from_attributes": True}

class ClassCreate(BaseModel):
    name: str
    section: str = "A"
    campus_id: str | None = Field(default=None, max_length=36)
    academic_session_id: str | None = Field(default=None, max_length=36)


class CampusCreate(BaseModel):
    name: str = Field(min_length=2, max_length=120)
    code: str = Field(default="", max_length=40)
    address: str = Field(default="", max_length=500)


class AcademicSessionCreate(BaseModel):
    name: str = Field(min_length=2, max_length=80)
    start_date: date
    end_date: date


class EnrollmentCreate(BaseModel):
    student_id: str = Field(min_length=1, max_length=36)
    class_id: str = Field(min_length=1, max_length=36)
    academic_session_id: str = Field(min_length=1, max_length=36)


class EnrollmentBulkCreate(BaseModel):
    class_id: str = Field(min_length=1, max_length=36)
    academic_session_id: str = Field(min_length=1, max_length=36)
    student_ids: list[str] = Field(min_length=1, max_length=500)


class TeacherAssignmentCreate(BaseModel):
    teacher_user_id: str = Field(min_length=1, max_length=36)
    class_id: str = Field(min_length=1, max_length=36)
    subject_id: str | None = Field(default=None, max_length=36)

class SubjectCreate(BaseModel):
    class_id: str = Field(min_length=1, max_length=36)
    name: str = Field(min_length=1, max_length=100)
    code: str = Field(default="", max_length=30)

class HomeworkCreate(BaseModel):
    class_id: str = Field(min_length=1, max_length=36)
    subject_id: str | None = Field(default=None, max_length=36)
    title: str = Field(min_length=1, max_length=180)
    description: str = Field(default="", max_length=5000)
    due_date: date

class HomeworkSubmissionCreate(BaseModel):
    student_id: str = Field(min_length=1, max_length=36)
    content: str = Field(default="", max_length=10000)

class HomeworkGradeRequest(BaseModel):
    grade: str = Field(default="", max_length=20)
    feedback: str = Field(default="", max_length=2000)

class ExamCreate(BaseModel):
    class_id: str = Field(min_length=1, max_length=36)
    subject_id: str | None = Field(default=None, max_length=36)
    title: str = Field(min_length=1, max_length=180)
    exam_date: date
    total_marks: int = Field(default=100, ge=1, le=10000)

class ExamResultEntry(BaseModel):
    student_id: str = Field(min_length=1, max_length=36)
    marks_obtained: int = Field(ge=0, le=10000)
    grade: str = Field(default="", max_length=20)
    remarks: str = Field(default="", max_length=2000)

class ExamResultsRequest(BaseModel):
    records: list[ExamResultEntry] = Field(min_length=1, max_length=500)

class AnnouncementCreate(BaseModel):
    title: str = Field(min_length=2, max_length=180)
    body: str = Field(min_length=1, max_length=5000)
    audience: Literal["school", "class"] = "school"
    class_id: str | None = Field(default=None, max_length=36)
    priority: Literal["normal", "urgent"] = "normal"
    expires_on: date | None = None
    publish: bool = False

class ConversationCreate(BaseModel):
    title: str
    kind: str = "group"

class ConversationMemberCreate(BaseModel):
    user_id: str = Field(min_length=1, max_length=36)

class SchoolUserCreate(BaseModel):
    email: EmailStr
    password: str = Field(min_length=10, max_length=128)
    full_name: str = Field(min_length=2, max_length=180)
    role: Literal["teacher", "parent", "student", "accountant", "receptionist"]

    _password_strength = field_validator("password")(_validate_password_strength)


class SchoolUserUpdate(BaseModel):
    full_name: str | None = Field(default=None, min_length=2, max_length=180)
    role: Literal["teacher", "parent", "student", "accountant", "receptionist"] | None = None
    status: Literal["active", "suspended", "archived"] | None = None


class SchoolUserImportRow(BaseModel):
    email: EmailStr
    full_name: str = Field(min_length=2, max_length=180)
    role: Literal["teacher", "parent", "student", "accountant", "receptionist"]
    password: str = Field(min_length=10, max_length=128)

    _password_strength = field_validator("password")(_validate_password_strength)


class SchoolUserImport(BaseModel):
    rows: list[SchoolUserImportRow] = Field(min_length=1, max_length=500)


class SchoolSettingsUpdate(BaseModel):
    timezone: str | None = Field(default=None, min_length=1, max_length=64)
    default_language: Literal["en", "ur"] | None = None
    attendance_allow_future: bool | None = None
    complaint_sla_hours: int | None = Field(default=None, ge=1, le=720)
    complaint_rejection_enabled: bool | None = None


class IpAllowlistUpdate(BaseModel):
    enabled: bool
    entries: list[str] = Field(default_factory=list, max_length=100)


class SsoConfigUpdate(BaseModel):
    enabled: bool = False
    provider_label: str = Field(default="", max_length=120)
    issuer: str = Field(default="", max_length=500)
    client_id: str = Field(default="", max_length=255)
    # None keeps the stored secret, an empty string clears it, any other value
    # replaces it. The plain secret is never returned by the API.
    client_secret: str | None = Field(default=None, max_length=1024)
    scopes: str = Field(default="openid email profile", max_length=255)
    allowed_domains: list[str] = Field(default_factory=list, max_length=50)
    default_role: Literal[
        "student", "teacher", "parent", "accountant", "receptionist"
    ] = "student"
    jit_provisioning: bool = False


class SsoStartRequest(BaseModel):
    login_hint: str | None = Field(default=None, max_length=255)


class SsoExchangeRequest(BaseModel):
    code: str = Field(min_length=10, max_length=256)


class MfaCodeRequest(BaseModel):
    code: str = Field(min_length=6, max_length=64)


class MfaVerifyRequest(BaseModel):
    mfa_challenge: str = Field(min_length=20, max_length=4096)
    code: str = Field(min_length=6, max_length=64)


class MfaPasswordCodeRequest(BaseModel):
    password: str = Field(min_length=1, max_length=128)
    code: str = Field(min_length=6, max_length=64)


class MfaEnableRequest(BaseModel):
    # Required when the caller is already signed in with an access token. A
    # forced-enrolment challenge (issued only after successful primary
    # authentication) stands in for the password and is single use.
    password: str | None = Field(default=None, max_length=128)
    code: str = Field(min_length=6, max_length=64)


class MfaPolicyUpdate(BaseModel):
    policy: Literal["optional", "required"] = "optional"
    trust_idp_mfa: bool = False


class FeedbackSurveyCreate(BaseModel):
    title: str = Field(min_length=2, max_length=180)
    description: str = Field(default="", max_length=2000)
    anonymous: bool = True
    status: Literal["draft", "open"] = "draft"


class FeedbackSurveyUpdate(BaseModel):
    title: str | None = Field(default=None, min_length=2, max_length=180)
    description: str | None = Field(default=None, max_length=2000)
    anonymous: bool | None = None
    status: Literal["draft", "open", "closed"] | None = None


class FeedbackResponseCreate(BaseModel):
    rating: int = Field(ge=1, le=5)
    comment: str = Field(default="", max_length=1000)


class DelegationCreate(BaseModel):
    grantee_id: str = Field(min_length=1, max_length=36)
    permission_code: str = Field(min_length=1, max_length=120)
    scope_type: Literal["school"] = "school"
    expires_at: datetime | None = None
    reason: str = Field(min_length=3, max_length=500)

class MessageCreate(BaseModel):
    content: str = Field(min_length=1, max_length=10000)
    message_type: str = "text"


class AIReportReviewRequest(BaseModel):
    decision: Literal["approved", "rejected"]
    review_note: str = Field(default="", max_length=2000)
    content: AIReportContent | None = None


class AttendanceStatus(str, Enum):
    present = "present"
    absent = "absent"
    late = "late"
    excused = "excused"


class AttendanceEntry(BaseModel):
    student_id: str = Field(min_length=1, max_length=36)
    status: AttendanceStatus
    note: str = Field(default="", max_length=500)


class AttendanceMarkRequest(BaseModel):
    attendance_date: date
    records: list[AttendanceEntry] = Field(min_length=1, max_length=500)


class AttendanceSingleMarkRequest(AttendanceEntry):
    attendance_date: date
    class_id: str | None = None


class FeeStructureCreate(BaseModel):
    title: str = Field(min_length=1, max_length=180)
    amount: int = Field(ge=1, le=10000000)
    class_id: str | None = Field(default=None, max_length=36)
    currency: str = Field(default="PKR", pattern=r"^[A-Z]{3}$")
    frequency: Literal["one_time", "monthly", "termly", "annual"] = "one_time"


class InvoiceCreate(BaseModel):
    student_id: str = Field(min_length=1, max_length=36)
    title: str = Field(min_length=1, max_length=180)
    amount: int = Field(ge=1, le=10000000)
    due_date: date
    period_label: str = Field(default="", max_length=40)
    fee_structure_id: str | None = Field(default=None, max_length=36)


class InvoiceGenerateRequest(BaseModel):
    period_label: str = Field(min_length=1, max_length=40)
    due_date: date
    class_id: str | None = Field(default=None, max_length=36)


class PaymentCreate(BaseModel):
    amount: int = Field(ge=1, le=10000000)
    method: Literal["cash", "bank", "card", "online", "other"] = "cash"
    reference: str = Field(default="", max_length=120)
    note: str = Field(default="", max_length=1000)
    paid_at: datetime | None = None


class AssistantProposalCreate(BaseModel):
    instruction: str = Field(default="", max_length=2000)
    action_type: str | None = Field(default=None, max_length=60)
    parameters: dict = Field(default_factory=dict)
    conversation_id: str | None = Field(default=None, max_length=36)


class AssistantDecision(BaseModel):
    note: str = Field(default="", max_length=1000)


class SubscriptionPlanCreate(BaseModel):
    code: str = Field(
        min_length=2, max_length=40, pattern=r"^[a-z0-9][a-z0-9_-]*$"
    )
    name: str = Field(min_length=2, max_length=120)
    description: str = Field(default="", max_length=1000)
    price_cents: int = Field(default=0, ge=0, le=100_000_000)
    currency: str = Field(default="USD", min_length=3, max_length=3)
    interval: Literal["month", "year", "none"] = "month"
    max_students: int | None = Field(default=None, ge=0, le=10_000_000)
    max_staff: int | None = Field(default=None, ge=0, le=1_000_000)
    features: list[str] = Field(default_factory=list)
    is_active: bool = True
    sort_order: int = Field(default=0, ge=0, le=10_000)


class SubscriptionPlanUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=120)
    description: str | None = Field(default=None, max_length=1000)
    price_cents: int | None = Field(default=None, ge=0, le=100_000_000)
    currency: str | None = Field(default=None, min_length=3, max_length=3)
    interval: Literal["month", "year", "none"] | None = None
    max_students: int | None = Field(default=None, ge=0, le=10_000_000)
    max_staff: int | None = Field(default=None, ge=0, le=1_000_000)
    features: list[str] | None = None
    is_active: bool | None = None
    sort_order: int | None = Field(default=None, ge=0, le=10_000)


class TenantSubscriptionUpdate(BaseModel):
    plan_code: str = Field(min_length=1, max_length=40)
    status: Literal["trial", "active", "past_due", "cancelled"] = "active"
    current_period_start: datetime | None = None
    current_period_end: datetime | None = None
    trial_ends_at: datetime | None = None
    cancel_at_period_end: bool = False
    note: str = Field(default="", max_length=500)


class BillingInvoiceCreate(BaseModel):
    tenant_id: str = Field(min_length=1, max_length=36)
    amount_cents: int = Field(ge=1, le=100_000_000)
    currency: str = Field(default="USD", min_length=3, max_length=3)
    period_start: datetime | None = None
    period_end: datetime | None = None
    due_date: datetime | None = None


class BillingCheckoutRequest(BaseModel):
    plan_code: str = Field(min_length=1, max_length=40)
