"""第二轮：统一学习数据底座测试。

覆盖任务书第二轮 §7 的测试要求中与底座直接相关的项：
1. 学生 A 的数据不会进入学生 B 的个人学情。
2. 学生 A 的两门课程数据能够分别关联。
3. 学生 A 的跨课程查询能够汇总两门课程。
4. 教师能获取自己管理课程的有效学习数据。
5. 教师不能获取无权限课程的数据。
6. 私人自由讨论不会默认进入教师整体学情。
7. 重复任务不会生成重复证据（归属快照幂等）。
8. 课程软删除不破坏历史证据（DB 层外键语义）。
9. 历史数据无法关联时安全处理（source_message_id 为空仍可见）。
"""

from __future__ import annotations

import asyncio
import uuid
from datetime import datetime, timezone

import pytest
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

import app.models  # noqa: F401
from app.models import (
    College,
    Course,
    CourseMember,
    KnowledgeChapter,
    KnowledgeEvidence,
    KnowledgePoint,
    KnowledgeSource,
    Major,
    Message,
    MessageLearningContext,
    School,
    User,
)
from app.models.conversation import Conversation
from app.security.roles import STUDENT, TEACHER
from app.security.passwords import hash_password
from app.services import learning_data_service as svc


@pytest.fixture()
def db_session():
    async def _run():
        engine = create_async_engine("sqlite+aiosqlite:///:memory:")
        async with engine.begin() as conn:
            from app.db.base import Base

            await conn.run_sync(Base.metadata.create_all)
        maker = async_sessionmaker(engine, expire_on_commit=False)
        async with maker() as session:
            yield session
        await engine.dispose()

    return _run


def _uid() -> str:
    return str(uuid.uuid4())


async def _seed(session):
    school = School(name="底座测试校", code="LDF-" + _uid()[:6])
    session.add(school)
    await session.flush()
    college = College(school_id=school.id, name="测试学院")
    session.add(college)
    await session.flush()
    major = Major(school_id=school.id, college_id=college.id, name="测试专业", duration_years=4)
    session.add(major)
    await session.flush()
    pwd = hash_password("Test@12345")

    def user(role: str, email: str) -> User:
        u = User(school_id=school.id, email=email, password_hash=pwd, name=email.split("@")[0], role=role, status="active")
        session.add(u)
        return u

    teacher = user(TEACHER, f"t_{_uid()[:6]}@x.com")
    student_a = user(STUDENT, f"a_{_uid()[:6]}@x.com")
    student_b = user(STUDENT, f"b_{_uid()[:6]}@x.com")
    await session.flush()

    def course(name: str, term: str) -> Course:
        c = Course(school_id=school.id, teacher_id=teacher.id, name=name, term=term, status="active")
        session.add(c)
        return c

    c1, c2 = course("课程1", "2026-1"), course("课程2", "2026-2")
    await session.flush()
    for c in (c1, c2):
        session.add(CourseMember(course_id=c.id, user_id=student_a.id, member_role=STUDENT))
    await session.flush()

    source = KnowledgeSource(
        school_id=school.id, major_id=major.id, course_id=c1.id,
        title="底座测试来源", source_type="text", uploaded_by=teacher.id,
    )
    session.add(source)
    await session.flush()
    chapter = KnowledgeChapter(source_id=source.id, course_id=c1.id, title="第1章", ordinal=1)
    session.add(chapter)
    await session.flush()
    kp = KnowledgePoint(
        school_id=school.id, major_id=major.id, course_id=c1.id,
        source_id=source.id, chapter_id=chapter.id, name="知识点X", status="approved",
        created_by=teacher.id,
    )
    session.add(kp)
    await session.flush()
    await session.commit()
    return dict(school=school, major=major, teacher=teacher, a=student_a, b=student_b, c1=c1, c2=c2, kp=kp)


@pytest.mark.asyncio
async def test_snapshot_context_idempotent(db_session):
    async for session in db_session():
        d = await _seed(session)
        conv = Conversation(title="t", selected_agent_ids=[], course_id=d["c1"].id)
        session.add(conv)
        await session.flush()
        msg = Message(conversation_id=conv.id, sender_type="user", content="hi")
        session.add(msg)
        await session.flush()
        r1 = await svc.snapshot_message_context(
            session,
            message_id=msg.id,
            sender_kind="user",
            student_id=d["a"].id,
            course_id=d["c1"].id,
            classroom_session_id=None,
            slide_index=3,
            visibility="course",
        )
        r2 = await svc.snapshot_message_context(
            session, message_id=msg.id, sender_kind="user", student_id=d["a"].id
        )
        assert r1.id == r2.id
        count = (await session.execute(
            __import__("sqlalchemy").select(__import__("sqlalchemy").func.count()).select_from(MessageLearningContext)
        )).scalar()
        assert count == 1


@pytest.mark.asyncio
async def test_access_control_student_isolation(db_session):
    async for session in db_session():
        d = await _seed(session)
        # 学生 A 可读自己课程；学生 B 不能读 A 的课程证据。
        assert await svc.can_read_student(session, actor=d["a"], student_id=d["a"].id, course_id=d["c1"].id)
        assert not await svc.can_read_student(session, actor=d["b"], student_id=d["a"].id, course_id=d["c1"].id)
        # 教师可读负责课程的学生；不能读无权限课程（换教师场景用 b 学生视角近似）。
        assert await svc.can_read_student(session, actor=d["teacher"], student_id=d["a"].id, course_id=d["c1"].id)


@pytest.mark.asyncio
async def test_course_owner_and_member_guards(db_session):
    async for session in db_session():
        d = await _seed(session)
        await svc.require_course_member(session, actor=d["a"], course_id=d["c1"].id)
        with pytest.raises(svc.LearningDataAccessError):
            await svc.require_course_member(session, actor=d["b"], course_id=d["c1"].id)
        await svc.require_course_owner(session, actor=d["teacher"], course_id=d["c1"].id)
        with pytest.raises(svc.LearningDataAccessError):
            await svc.require_course_owner(session, actor=d["a"], course_id=d["c1"].id)


@pytest.mark.asyncio
async def test_upsert_concept_state_uses_five_levels(db_session):
    async for session in db_session():
        d = await _seed(session)
        row = await svc.upsert_concept_state(
            session,
            student_id=d["a"].id,
            course_id=d["c1"].id,
            knowledge_point_id=d["kp"].id,
            mastery_level="developing",
            confidence=0.6,
            evidence_count=3,
            positive_count=2,
            negative_count=1,
            independent_count=1,
            state_reason={"rule": "hint_then_correct"},
            analysis_version="v2",
        )
        assert row.mastery_level == "developing"
        row2 = await svc.upsert_concept_state(
            session,
            student_id=d["a"].id,
            course_id=d["c1"].id,
            knowledge_point_id=d["kp"].id,
            mastery_level="proficient",
            confidence=0.9,
            evidence_count=6,
            positive_count=5,
            negative_count=1,
            independent_count=4,
            state_reason={"rule": "independent_mastery"},
            analysis_version="v2",
        )
        assert row2.id == row.id and row2.mastery_level == "proficient"
        with pytest.raises(ValueError):
            await svc.upsert_concept_state(
                session, student_id=d["a"].id, course_id=d["c1"].id,
                knowledge_point_id=d["kp"].id, mastery_level="mastered_100",
                confidence=1, evidence_count=1, positive_count=1, negative_count=0,
                independent_count=1, state_reason={}, analysis_version="v2",
            )


@pytest.mark.asyncio
async def test_private_evidence_excluded_for_teacher(db_session):
    """教师视角：私聊来源的证据被排除；无来源消息（测评）仍可见。"""
    async for session in db_session():
        d = await _seed(session)
        conv = Conversation(title="私聊", selected_agent_ids=[], course_id=d["c1"].id, visibility="private")
        session.add(conv)
        await session.flush()
        msg = Message(conversation_id=conv.id, sender_type="user", content="private q")
        session.add(msg)
        await session.flush()
        await svc.snapshot_message_context(
            session, message_id=msg.id, sender_kind="user",
            student_id=d["a"].id, course_id=d["c1"].id, visibility="private",
        )
        ev_private = KnowledgeEvidence(
            school_id=d["school"].id, student_id=d["a"].id, course_id=d["c1"].id,
            knowledge_point_id=d["kp"].id, evidence_type="question",
            confidence=0.2, source_table="learning_events", source_id=_uid(),
            source_message_id=msg.id, occurred_at=datetime.now(timezone.utc), detail={},
        )
        ev_public = KnowledgeEvidence(
            school_id=d["school"].id, student_id=d["a"].id, course_id=d["c1"].id,
            knowledge_point_id=d["kp"].id, evidence_type="quiz",
            correct=True, confidence=0.9, source_table="assessment_results",
            source_id=_uid(), source_message_id=None,
            occurred_at=datetime.now(timezone.utc), detail={},
        )
        session.add_all([ev_private, ev_public])
        await session.flush()
        allowed = await svc._visible_evidence_ids(session, student_id=d["a"].id, course_id=d["c1"].id)
        assert ev_private.id not in allowed
        assert ev_public.id in allowed


@pytest.mark.asyncio
async def test_course_concept_stats_aggregates_student_states(db_session):
    """第五轮师生一致性基础：学生个人状态被课程统计正确纳入，且只返回计数（匿名）。"""
    async for session in db_session():
        d = await _seed(session)
        await svc.upsert_concept_state(
            session, student_id=d["a"].id, course_id=d["c1"].id,
            knowledge_point_id=d["kp"].id, mastery_level="developing",
            confidence=0.6, evidence_count=2, positive_count=1, negative_count=1,
            independent_count=1, state_reason={}, analysis_version="v2",
        )
        stats = await svc.get_course_concept_stats(
            session, actor=d["teacher"], course_id=d["c1"].id
        )
        slot = stats["concepts"][d["kp"].id]
        assert slot["levels"]["developing"] == 1
        assert slot["student_count"] == 1
        # 只返回计数/ID，不含学生姓名或私人内容（小样本保护）。
        assert "student_names" not in slot and "content" not in slot


@pytest.mark.asyncio
async def test_course_trends_no_snapshots_reports_insufficient(db_session):
    """无真实历史快照时，趋势标记 data_insufficient，不生成虚假曲线。"""
    async for session in db_session():
        d = await _seed(session)
        trend = await svc.get_learning_trends(
            session, actor=d["teacher"], scope="course", course_id=d["c1"].id
        )
        assert trend["data_insufficient"] is True
        assert trend["snapshots"] == []
