from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field


ProfileStatus = Literal["draft", "approved"]
CourseType = Literal["theory", "practice", "theory_practice", "unlabeled"]
PracticeLevel = Literal["none", "low", "medium", "high"]
PreferenceStyle = Literal[
    "auto",
    "concept_first",
    "with_examples",
    "with_graphs",
    "with_cases",
    "with_code",
    "step_by_step",
    "hint_first",
    "full_answer",
]


class CourseProfileUpdateRequest(BaseModel):
    course_type: CourseType | None = None
    positioning: str | None = Field(default=None, max_length=2000)
    objectives: list[str] | None = Field(default=None, max_length=20)
    core_domains: list[str] | None = Field(default=None, max_length=30)
    key_points: list[str] | None = Field(default=None, max_length=30)
    difficult_points: list[str] | None = Field(default=None, max_length=30)
    teaching_methods: list[str] | None = Field(default=None, max_length=20)
    practice_level: PracticeLevel | None = None
    assessment_methods: list[str] | None = Field(default=None, max_length=20)
    follow_up_course_ids: list[str] | None = Field(default=None, max_length=50)
    source_evidence: dict[str, Any] | None = None
    status: ProfileStatus | None = None


class CourseProfileOut(BaseModel):
    id: str
    school_id: str
    major_id: str
    curriculum_version_id: str
    curriculum_course_id: str
    course_id: str | None = None
    curriculum_course_name: str | None = None
    curriculum_version_code: str | None = None
    course_name: str | None = None
    course_type: str | None = None
    positioning: str | None = None
    objectives: list[Any] = Field(default_factory=list)
    core_domains: list[Any] = Field(default_factory=list)
    key_points: list[Any] = Field(default_factory=list)
    difficult_points: list[Any] = Field(default_factory=list)
    teaching_methods: list[Any] = Field(default_factory=list)
    practice_level: str | None = None
    assessment_methods: list[Any] = Field(default_factory=list)
    follow_up_course_ids: list[Any] = Field(default_factory=list)
    source_evidence: dict[str, Any] = Field(default_factory=dict)
    completeness: float
    limited_profile: bool
    status: str
    missing_fields: list[str] = Field(default_factory=list)
    updated_by: str | None = None
    updated_at: str | None = None
    warnings: list[str] = Field(default_factory=list)


class CourseProfileCompletenessOut(BaseModel):
    curriculum_version_id: str
    total: int
    complete: int
    incomplete: int
    average_completeness: float
    profiles: list[dict[str, Any]] = Field(default_factory=list)


class LearnerPreferenceUpdateRequest(BaseModel):
    style: PreferenceStyle = "auto"
    preferences: dict[str, Any] = Field(default_factory=dict)
    course_id: str | None = None


class LearnerPreferenceOut(BaseModel):
    id: str
    user_id: str
    course_id: str | None = None
    style: str
    label: str
    preferences: dict[str, Any] = Field(default_factory=dict)
