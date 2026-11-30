from pydantic import BaseModel, EmailStr, Field
from typing import Literal, Optional

class RegisterRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=10, max_length=128)
    full_name: str = Field(min_length=2, max_length=180)
    school_name: str = Field(min_length=2, max_length=180)

class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    tenant_id: str

class StudentCreate(BaseModel):
    admission_number: str = Field(min_length=1, max_length=80)
    full_name: str = Field(min_length=2, max_length=180)
    class_name: str = ""

class StudentOut(BaseModel):
    id: str
    admission_number: str
    full_name: str
    class_name: str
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

class MessageCreate(BaseModel):
    content: str = Field(min_length=1, max_length=10000)
    message_type: str = "text"
