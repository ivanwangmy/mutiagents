from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field


class RegisterRequest(BaseModel):
    email: str = Field(min_length=3, max_length=160)
    password: str = Field(min_length=1, max_length=128)
    name: str = Field(min_length=1, max_length=80)
    student_no: str | None = Field(default=None, max_length=40)
    major_id: str | None = Field(default=None, max_length=36)


class LoginRequest(BaseModel):
    email: str = Field(min_length=3, max_length=160)
    password: str = Field(min_length=1, max_length=128)


class UserOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    email: str
    name: str
    role: str
    status: str
    school_id: str
    major_id: str | None = None
    # 归属信息（由 /api/auth/me 补充，登录响应可为空）
    school_name: str | None = None
    college_name: str | None = None
    major_name: str | None = None
    student_no: str | None = None
    employee_no: str | None = None
    must_change_password: bool = False
    last_login_at: datetime | None = None
    created_at: datetime | None = None


class LoginResponse(BaseModel):
    user: UserOut
    must_change_password: bool = False


class UserUpdateRequest(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=80)
    student_no: str | None = Field(default=None, max_length=40)


class ChangePasswordRequest(BaseModel):
    current_password: str = Field(min_length=1, max_length=128)
    new_password: str = Field(min_length=1, max_length=128)


class RoleUpdateRequest(BaseModel):
    role: str = Field(pattern="^(teacher|student)$")
    reason: str | None = Field(default=None, max_length=200)
