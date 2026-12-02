from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field

AssessmentType = Literal["quiz", "homework"]
AssessmentStatus = Literal["draft", "published", "closed"]


class SelfReportRequest(BaseModel):
    course_id: str = Field(min_length=1, max_length=36)
    rating: int = Field(ge=1, le=5, description="1–5 自评，仅代表主观感受")
    comment: str = Field(default="", max_length=800)


class AssessmentCreateRequest(BaseModel):
    type: AssessmentType
    title: str = Field(min_length=1, max_length=200)
    total_score: float = Field(default=100, gt=0, le=1000)
    status: AssessmentStatus = "published"


class AssessmentResultItem(BaseModel):
    student_id: str = Field(min_length=1, max_length=36)
    score: float = Field(ge=0)
    max_score: float | None = Field(default=None, gt=0, le=1000)
    feedback: str | None = Field(default=None, max_length=2000)
    detail: dict[str, Any] = Field(default_factory=dict)
    submitted_at: datetime | None = None


class AssessmentResultsRequest(BaseModel):
    results: list[AssessmentResultItem] = Field(min_length=1, max_length=200)


class PurgeRequest(BaseModel):
    before: datetime | None = None
