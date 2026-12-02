from __future__ import annotations

from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class CollegeOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    name: str
    code: str | None = None


class SchoolOut(BaseModel):
    id: str
    name: str
    code: str | None = None
    city: str | None = None
    colleges: list[CollegeOut] = []


class MajorOut(BaseModel):
    id: str
    name: str
    code: str | None = None
    college_id: str
    college_name: str
    degree: str | None = None
    duration_years: int | None = None
    status: str
    version_count: int = 0
    published_count: int = 0


class MajorCreateRequest(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    college_id: str | None = Field(default=None, max_length=36)
    college_name: str | None = Field(default=None, max_length=120)
    code: str | None = Field(default=None, max_length=40)
    degree: str | None = Field(default=None, max_length=40)
    duration_years: int | None = Field(default=None, ge=1, le=10)


class MajorUpdateRequest(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=120)
    code: str | None = Field(default=None, max_length=40)
    degree: str | None = Field(default=None, max_length=40)
    duration_years: int | None = Field(default=None, ge=1, le=10)
    status: str | None = Field(default=None, pattern="^(active|archived)$")


class CollegeCreateRequest(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    code: str | None = Field(default=None, max_length=40)


class StoredFileOut(BaseModel):
    id: str
    original_name: str
    mime: str
    size_bytes: int
    sha256: str
    created_at: datetime | None = None


class CurriculumVersionSummaryOut(BaseModel):
    id: str
    major_id: str
    version_code: str
    title: str
    total_credits: float | None = None
    duration_years: int | None = None
    degree: str | None = None
    status: str
    parse_status: str
    course_count: int = 0
    confirmed_count: int = 0
    source_file_name: str | None = None
    published_at: datetime | None = None
    created_at: datetime | None = None


class CurriculumVersionCreateRequest(BaseModel):
    version_code: str = Field(min_length=1, max_length=40)
    title: str = Field(min_length=1, max_length=200)
    total_credits: float | None = Field(default=None, ge=0, le=400)
    duration_years: int | None = Field(default=None, ge=1, le=10)
    degree: str | None = Field(default=None, max_length=40)


class CurriculumVersionUpdateRequest(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=200)
    objectives: str | None = Field(default=None, max_length=20000)
    graduation_requirements: str | None = Field(default=None, max_length=20000)
    total_credits: float | None = Field(default=None, ge=0, le=400)
    duration_years: int | None = Field(default=None, ge=1, le=10)
    degree: str | None = Field(default=None, max_length=40)


class PrerequisiteOut(BaseModel):
    id: str
    curriculum_course_id: str
    prerequisite_course_id: str
    prerequisite_name: str
    source: str
    note: str | None = None


class CurriculumCourseOut(BaseModel):
    id: str
    curriculum_version_id: str
    name: str
    course_code: str | None = None
    category: str
    credits: float | None = None
    total_hours: int | None = None
    theory_hours: int | None = None
    lab_hours: int | None = None
    computer_hours: int | None = None
    practice_hours: int | None = None
    suggested_term: str | None = None
    description: str | None = None
    status: str
    uncertain_fields: list[Any] = []
    source_page: int | None = None
    source_evidence: dict[str, Any] = {}
    prerequisites: list[PrerequisiteOut] = []


class CurriculumVersionDetailOut(CurriculumVersionSummaryOut):
    major_name: str | None = None
    objectives: str | None = None
    graduation_requirements: str | None = None
    parse_error: str | None = None
    parse_warnings: list[Any] = []
    published_by_name: str | None = None
    source_file: StoredFileOut | None = None
    courses: list[CurriculumCourseOut] = []
    category_counts: dict[str, int] = {}
    category_labels: dict[str, str] = {}


class CurriculumCourseCreateRequest(BaseModel):
    name: str = Field(min_length=1, max_length=160)
    category: str = Field(
        pattern="^(public_basic|discipline_basic|specialty_required|specialty_elective|personalized|practice|unclassified)$"
    )
    course_code: str | None = Field(default=None, max_length=40)
    credits: float | None = Field(default=None, ge=0, le=60)
    total_hours: int | None = Field(default=None, ge=0, le=2000)
    theory_hours: int | None = Field(default=None, ge=0, le=2000)
    lab_hours: int | None = Field(default=None, ge=0, le=2000)
    computer_hours: int | None = Field(default=None, ge=0, le=2000)
    practice_hours: int | None = Field(default=None, ge=0, le=2000)
    suggested_term: str | None = Field(default=None, max_length=16)
    description: str | None = Field(default=None, max_length=5000)


class CurriculumCourseUpdateRequest(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=160)
    category: str | None = Field(
        default=None,
        pattern="^(public_basic|discipline_basic|specialty_required|specialty_elective|personalized|practice|unclassified)$",
    )
    course_code: str | None = Field(default=None, max_length=40)
    credits: float | None = Field(default=None, ge=0, le=60)
    total_hours: int | None = Field(default=None, ge=0, le=2000)
    theory_hours: int | None = Field(default=None, ge=0, le=2000)
    lab_hours: int | None = Field(default=None, ge=0, le=2000)
    computer_hours: int | None = Field(default=None, ge=0, le=2000)
    practice_hours: int | None = Field(default=None, ge=0, le=2000)
    suggested_term: str | None = Field(default=None, max_length=16)
    description: str | None = Field(default=None, max_length=5000)
    # confirmed=人工确认；pending=重新标记待确认
    status: str | None = Field(default=None, pattern="^(confirmed|pending)$")


class PrerequisiteCreateRequest(BaseModel):
    prerequisite_course_id: str = Field(min_length=1, max_length=36)
    note: str | None = Field(default=None, max_length=255)


class PublishRequest(BaseModel):
    note: str | None = Field(default=None, max_length=255)
