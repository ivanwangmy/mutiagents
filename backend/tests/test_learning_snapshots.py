"""P1 回归：趋势/结论快照链路有真实生产者，且幂等、可追溯、不编造。"""

from __future__ import annotations

import uuid
from datetime import datetime, timezone

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

import app.models  # noqa: F401
from app.db.base import Base
from app.models import (
    AnalyticsSnapshot, College, Course, CourseMember, KnowledgeChapter,
    KnowledgeEvidence, KnowledgePoint, KnowledgeSource, Major, School, User,
)
from app.security.passwords import hash_password
from app.security.roles import STUDENT, TEACHER
from app.services import learning_data_service as svc


def _uid() -> str:
    return str(uuid.uuid4())


@pytest.fixture()
def maker():
    async def _setup():
        engine = create_async_engine("sqlite+aiosqlite:///:memory:")
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
        m = async_sessionmaker(engine, expire_on_commit=False)
        async with m() as s:
            school = School(name="快照校", code="SP-" + _uid()[:6]); s.add(school); await s.flush()
            college = College(school_id=school.id, name="学院"); s.add(college); await s.flush()
            major = Major(school_id=school.id, college_id=college.id, name="专业", duration_years=4); s.add(major); await s.flush()
            pwd = hash_password("Test@12345")
            teacher = User(school_id=school.id, email=f"t_{_uid()[:6]}@x.com", password_hash=pwd, name="t", role=TEACHER, status="active")
            stu = User(school_id=school.id, email=f"s_{_uid()[:6]}@x.com", password_hash=pwd, name="s", role=STUDENT, status="active")
            s.add_all([teacher, stu]); await s.flush()
            course = Course(school_id=school.id, teacher_id=teacher.id, name="课程", term="1", status="active"); s.add(course); await s.flush()
            s.add(CourseMember(course_id=course.id, user_id=stu.id)); await s.flush()
            src = KnowledgeSource(school_id=school.id, major_id=major.id, course_id=course.id, title="源", source_type="text", uploaded_by=teacher.id); s.add(src); await s.flush()
            ch = KnowledgeChapter(source_id=src.id, course_id=course.id, title="章", ordinal=1); s.add(ch); await s.flush()
            kp = KnowledgePoint(school_id=school.id, major_id=major.id, course_id=course.id, source_id=src.id, chapter_id=ch.id,
                                 name="知识点", status="approved", created_by=teacher.id); s.add(kp); await s.flush()
            await s.commit()
            yield m, dict(school=school, teacher=teacher, student=stu, course=course, kp=kp)
        await engine.dispose()
    return _setup


def _add_evidence(s, d, correct, error=None):
    ev = KnowledgeEvidence(
        school_id=d["school"].id, student_id=d["student"].id, course_id=d["course"].id,
        knowledge_point_id=d["kp"].id, evidence_type="quiz", correct=correct, score_ratio=0.9 if correct else 0.3,
        confidence=0.9, source_table="assessment_results", source_id=_uid(),
        occurred_at=datetime.now(timezone.utc),
        detail={"error_preview": error} if error else {},
    )
    s.add(ev)
    return ev


@pytest.mark.asyncio
async def test_no_evidence_no_snapshot(maker):
    async for m, d in maker():
        async with m() as s:
            snap = await svc.refresh_student_snapshot(s, student_id=d["student"].id, course_id=d["course"].id)
            assert snap is None


@pytest.mark.asyncio
async def test_student_snapshot_generated_and_idempotent(maker):
    async for m, d in maker():
        async with m() as s:
            _add_evidence(s, d, correct=False, error="概念误解")
            await s.flush()
            snap1 = await svc.refresh_student_snapshot(s, student_id=d["student"].id, course_id=d["course"].id)
            assert snap1 is not None
            assert snap1.scope == "student" and snap1.student_id == d["student"].id
            assert snap1.evidence_ids and snap1.conclusion_text
            assert "确定性规则" in snap1.conclusion_text
            assert "概念误解" in (snap1.main_error_types or [])
            assert snap1.coverage_rate == 1.0
            count1 = len((await s.execute(select(AnalyticsSnapshot))).scalars().all())
            # 相同证据再刷新：复用，不新增
            snap2 = await svc.refresh_student_snapshot(s, student_id=d["student"].id, course_id=d["course"].id)
            assert snap2.id == snap1.id
            count2 = len((await s.execute(select(AnalyticsSnapshot))).scalars().all())
            assert count1 == count2 == 1


@pytest.mark.asyncio
async def test_trends_generate_snapshot_on_read(maker):
    async for m, d in maker():
        async with m() as s:
            _add_evidence(s, d, correct=True)
            await s.flush()
            trend = await svc.get_learning_trends(
                s, actor=d["teacher"], scope="course", course_id=d["course"].id)
            assert trend["data_insufficient"] is False
            assert trend["snapshots"] and trend["snapshots"][0]["evidence_ids"]
            assert trend["snapshots"][0]["analysis_version"] == "snapshot-v1"


@pytest.mark.asyncio
async def test_course_snapshot_reflects_new_evidence(maker):
    async for m, d in maker():
        async with m() as s:
            ev1 = _add_evidence(s, d, correct=False)
            await s.flush()
            c1 = await svc.refresh_course_snapshot(s, course_id=d["course"].id)
            _add_evidence(s, d, correct=True)
            await s.flush()
            c2 = await svc.refresh_course_snapshot(s, course_id=d["course"].id)
            assert c2.id != c1.id  # 证据变化后生成新快照
            assert c2.evidence_count == c1.evidence_count + 1
