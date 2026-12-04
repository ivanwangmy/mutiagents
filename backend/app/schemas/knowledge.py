from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field


SourceType = Literal[
    "curriculum", "course_material", "textbook", "lecture_notes", "reference"
]
ReviewStatus = Literal["pending", "approved", "rejected"]
PointStatus = Literal["draft", "approved", "archived"]
RelationType = Literal[
    "prerequisite", "successor", "contains", "related", "cross_course"
]


class KnowledgeReviewRequest(BaseModel):
    status: ReviewStatus
    note: str | None = Field(default=None, max_length=500)


class KnowledgePointReviewRequest(BaseModel):
    status: PointStatus
    note: str | None = Field(default=None, max_length=500)


class KnowledgeLinkReviewRequest(BaseModel):
    status: Literal["candidate", "approved", "rejected"]
    note: str | None = Field(default=None, max_length=500)


class KnowledgeChapterOut(BaseModel):
    id: str
    source_id: str
    course_id: str | None = None
    title: str
    ordinal: int
    page_from: int | None = None
    page_to: int | None = None


class KnowledgePointCreateRequest(BaseModel):
    source_id: str = Field(min_length=1, max_length=36)
    chapter_id: str = Field(min_length=1, max_length=36)
    name: str = Field(min_length=1, max_length=200)
    definition: str | None = Field(default=None, max_length=10000)
    content: str | None = Field(default=None, max_length=20000)
    formulas: list[str] = Field(default_factory=list, max_length=30)
    cases: list[str] = Field(default_factory=list, max_length=30)
    misconceptions: list[str] = Field(default_factory=list, max_length=30)
    source_page: int | None = Field(default=None, ge=1, le=10000)
    difficulty: int | None = Field(default=None, ge=1, le=5)
    importance: int | None = Field(default=None, ge=1, le=5)
    cognitive_level: Literal[
        "remember", "understand", "apply", "analyze", "evaluate", "create"
    ] | None = None


class KnowledgePointUpdateRequest(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=200)
    definition: str | None = Field(default=None, max_length=10000)
    content: str | None = Field(default=None, max_length=20000)
    formulas: list[str] | None = Field(default=None, max_length=30)
    cases: list[str] | None = Field(default=None, max_length=30)
    misconceptions: list[str] | None = Field(default=None, max_length=30)
    source_page: int | None = Field(default=None, ge=1, le=10000)
    difficulty: int | None = Field(default=None, ge=1, le=5)
    importance: int | None = Field(default=None, ge=1, le=5)
    cognitive_level: Literal[
        "remember", "understand", "apply", "analyze", "evaluate", "create"
    ] | None = None


class KnowledgePointOut(BaseModel):
    id: str
    source_id: str
    chapter_id: str
    course_id: str | None = None
    curriculum_course_id: str | None = None
    name: str
    definition: str | None = None
    content: str | None = None
    formulas: list[Any] = Field(default_factory=list)
    cases: list[Any] = Field(default_factory=list)
    misconceptions: list[Any] = Field(default_factory=list)
    source_page: int | None = None
    difficulty: int | None = None
    importance: int | None = None
    cognitive_level: str | None = None
    status: str


class KnowledgeLinkCreateRequest(BaseModel):
    from_point_id: str = Field(min_length=1, max_length=36)
    to_point_id: str = Field(min_length=1, max_length=36)
    relation_type: RelationType
    evidence: str | None = Field(default=None, max_length=5000)


class KnowledgeLinkOut(BaseModel):
    id: str
    from_point_id: str
    to_point_id: str
    from_point_name: str | None = None
    to_point_name: str | None = None
    relation_type: str
    evidence: str | None = None
    confidence: float | None = None
    scope: str = "knowledge_point"
    version: str | None = None
    status: str


class KnowledgeSourceOut(BaseModel):
    id: str
    school_id: str
    major_id: str
    major_name: str | None = None
    curriculum_version_id: str | None = None
    course_id: str | None = None
    course_name: str | None = None
    file_id: str | None = None
    original_name: str | None = None
    title: str
    source_type: str
    source_version: str | None = None
    review_status: str
    parse_status: str
    parse_error: str | None = None
    chapter_count: int = 0
    point_count: int = 0
    chunk_count: int = 0
    created_at: datetime | None = None
    reviewed_at: datetime | None = None


class KnowledgeSourceDetailOut(KnowledgeSourceOut):
    chapters: list[KnowledgeChapterOut] = Field(default_factory=list)
    points: list[KnowledgePointOut] = Field(default_factory=list)
    links: list[KnowledgeLinkOut] = Field(default_factory=list)


class RelatedKnowledgePointOut(BaseModel):
    id: str
    name: str
    relation_type: str
    direction: Literal["outgoing", "incoming"]
    evidence: str
    course_id: str | None = None
    course_name: str | None = None
    cross_course: bool


class KnowledgeSearchHit(BaseModel):
    chunk_id: str
    content: str
    score: float
    keyword_score: float
    semantic_score: float
    source: dict[str, Any]
    course: dict[str, Any] | None = None
    chapter: dict[str, Any] | None = None
    location: dict[str, Any]
    knowledge_point: dict[str, Any] | None = None
    related_points: list[RelatedKnowledgePointOut] = Field(default_factory=list)
    trust_status: str


class KnowledgeSearchResponse(BaseModel):
    query: str
    mode: str
    sort: str
    count: int
    no_results: bool
    unknown: bool
    message: str
    retrieval: dict[str, Any]
    results: list[KnowledgeSearchHit] = Field(default_factory=list)
