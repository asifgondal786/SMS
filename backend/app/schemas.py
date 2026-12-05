from datetime import date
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
