from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field


class CourseCreateRequest(BaseModel):
    name: str = Field(min_length=1, max_length=160)
    term: str = Field(min_length=1, max_length=24)
    class_name: str | None = Field(default=None, max_length=80)
    curriculum_course_id: str | None = Field(default=None, max_length=36)
    description: str | None = Field(default=None, max_length=2000)
    code: str | None = Field(default=None, max_length=40)


class CourseUpdateRequest(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=160)
    term: str | None = Field(default=None, min_length=1, max_length=24)
    class_name: str | None = Field(default=None, max_length=80)
    description: str | None = Field(default=None, max_length=2000)
    status: str | None = Field(default=None, pattern="^(active|archived)$")


class CourseOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    name: str
    term: str
    class_name: str | None = None
    status: str
    description: str | None = None
    teacher_id: str
    teacher_name: str | None = None
    curriculum_course_id: str | None = None
    major_id: str | None = None
    member_count: int = 0
    joined_at: datetime | None = None
    invitation_active: bool = False
    created_at: datetime | None = None


class MemberOut(BaseModel):
    user_id: str
    name: str
    email: str | None = None
    student_no: str | None = None
    member_role: str
    joined_at: datetime


class InvitationCreateRequest(BaseModel):
    valid_days: int | None = None
    max_uses: int | None = None


class InvitationOut(BaseModel):
    id: str
    code: str | None = None
    code_prefix: str
    valid_days: int
    max_uses: int
    used_count: int
    expires_at: datetime
    status: str
    created_at: datetime | None = None


class JoinCourseRequest(BaseModel):
    code: str = Field(min_length=4, max_length=32)


class JoinCourseResponse(BaseModel):
    course: CourseOut
    already_member: bool


class CurriculumOptionOut(BaseModel):
    id: str
    name: str
    category: str
    credits: float | None = None
    suggested_term: str | None = None
    version_code: str
    major_name: str


class CurriculumCatalogCourseOut(BaseModel):
    id: str
    course_code: str | None = None
    name: str
    category: str
    credits: float | None = None
    total_hours: int | None = None
    suggested_term: str | None = None


class CurriculumCatalogVersionOut(BaseModel):
    id: str
    version_code: str
    title: str
    status: str
    total_credits: float | None = None
    duration_years: int | None = None
    degree: str | None = None
    published_at: datetime | None = None
    courses: list[CurriculumCatalogCourseOut] = []


class CurriculumCatalogOut(BaseModel):
    school_id: str
    school_name: str
    college_name: str | None = None
    major_id: str | None = None
    major_name: str | None = None
    versions: list[CurriculumCatalogVersionOut] = []
