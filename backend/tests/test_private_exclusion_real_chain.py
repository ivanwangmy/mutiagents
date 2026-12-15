"""P0 隐私回归：私聊排除必须走生产真实链路。

修复前：message_learning_context 生产零写入，_visible_evidence_ids 对 NULL 放行，
且测试靠手工 add(MessageLearningContext) 才通过，掩盖断链。
本测试：
- 通过生产 create_task_and_message 写入消息与归属快照（不手工塞快照）；
- 经 refresh_evidence 派生确定性问题证据，验证 source_message_id 被带上；
- 验证私聊来源证据不进入教师视图，课程来源证据进入教师视图；
- 验证缺少快照的历史来源证据 fail-closed 排除。
"""

from __future__ import annotations

import uuid
from datetime import datetime, timezone

import pytest
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

import app.models  # noqa: F401
from app.db.base import Base
from app.models import (
    College, Course, CourseMember, KnowledgeChapter, KnowledgeEvidence,
    KnowledgePoint, KnowledgeSource, Major, Message, MessageLearningContext,
    School, User,
)
from app.models.conversation import Conversation
from app.security.passwords import hash_password
from app.security.roles import STUDENT, TEACHER
from app.services import learning_data_service as svc
from app.services import learning_evidence_service as evidence_svc
from app.services import learning_service
from app.services import task_service


def _uid() -> str:
    return str(uuid.uuid4())


@pytest.fixture()
def env(monkeypatch):
    async def _setup():
        engine = create_async_engine("sqlite+aiosqlite:///:memory:")
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
        maker = async_sessionmaker(engine, expire_on_commit=False)
        # 让 task_service 的生产写到测试库
        monkeypatch.setattr(task_service, "SessionLocal", maker)
        async with maker() as s:
            school = School(name="链路校", code="CH-" + _uid()[:6]); s.add(school); await s.flush()
            college = College(school_id=school.id, name="学院"); s.add(college); await s.flush()
            major = Major(school_id=school.id, college_id=college.id, name="专业", duration_years=4); s.add(major); await s.flush()
            pwd = hash_password("Test@12345")
            teacher = User(school_id=school.id, email=f"t_{_uid()[:6]}@x.com", password_hash=pwd, name="t", role=TEACHER, status="active")
            stu = User(school_id=school.id, email=f"s_{_uid()[:6]}@x.com", password_hash=pwd, name="s", role=STUDENT, status="active")
            s.add_all([teacher, stu]); await s.flush()
            course = Course(school_id=school.id, teacher_id=teacher.id, name="课程", term="2026-1", status="active"); s.add(course); await s.flush()
            s.add(CourseMember(course_id=course.id, user_id=stu.id, member_role=STUDENT)); await s.flush()
            src = KnowledgeSource(school_id=school.id, major_id=major.id, course_id=course.id, title="源", source_type="text", uploaded_by=teacher.id); s.add(src); await s.flush()
            ch = KnowledgeChapter(source_id=src.id, course_id=course.id, title="章", ordinal=1); s.add(ch); await s.flush()
            kp = KnowledgePoint(school_id=school.id, major_id=major.id, course_id=course.id, source_id=src.id, chapter_id=ch.id,
                                 name="知识点", status="approved", created_by=teacher.id); s.add(kp); await s.flush()
            await s.commit()
            yield maker, dict(school=school, teacher=teacher, student=stu, course=course, kp=kp)
        await engine.dispose()
    return _setup


async def _post_question(maker, d, visibility):
    """走生产链路：创建会话 → create_task_and_message（内部写归属快照）。"""
    async with maker() as s:
        conv = Conversation(title="t", selected_agent_ids=["mia"], course_id=d["course"].id, visibility=visibility)
        s.add(conv); await s.flush()
        await s.commit()
    task, msg = await task_service.create_task_and_message(conv, "这个知识点我还是不太懂", context_user_id=d["student"].id)
    return msg


@pytest.mark.asyncio
async def test_real_chain_snapshot_written_and_private_excluded(env):
    async for maker, d in env():
        private_msg = await _post_question(maker, d, "private")
        course_msg = await _post_question(maker, d, "course")

        # 生产链路已写入快照（不手工塞）
        async with maker() as s:
            from sqlalchemy import select
            contexts = (await s.execute(select(MessageLearningContext))).scalars().all()
            assert {c.message_id for c in contexts} == {private_msg.id, course_msg.id}
            by_msg = {c.message_id: c.conversation_visibility for c in contexts}
            assert by_msg[private_msg.id] == "private"
            assert by_msg[course_msg.id] == "course"

            # 走 send_message 的真实步骤：记录问题事件（命中知识点），再派生证据
            for msg in (private_msg, course_msg):
                conv = await s.get(Conversation, msg.conversation_id)
                await learning_service.record_question_event(
                    s, conversation=conv, student=d["student"], message=msg,
                    content="知识点 知识点",  # 命中知识点名"知识点"
                )
            await s.flush()
            for _ in range(2):
                ev = await evidence_svc.refresh_evidence(s, student_id=d["student"].id, course_id=d["course"].id)
                assert isinstance(ev, int)
            evidences = (await s.execute(select(KnowledgeEvidence))).scalars().all()
            assert evidences, "应派生出确定性证据"

            allowed = await svc._visible_evidence_ids(s, student_id=d["student"].id, course_id=d["course"].id)
            # 私聊来源证据必须被排除；课程来源证据保留
            for ev in evidences:
                if ev.source_message_id == private_msg.id:
                    assert ev.id not in allowed, "私聊证据不得进入教师视图"
                if ev.source_message_id == course_msg.id:
                    assert ev.id in allowed, "课程证据应进入教师视图"


@pytest.mark.asyncio
async def test_missing_snapshot_fail_closed(env):
    async for maker, d in env():
        async with maker() as s:
            from sqlalchemy import select
            # 构造一条带有来源消息、但没有归属快照的历史证据
            conv = Conversation(title="历史", selected_agent_ids=[], course_id=d["course"].id, visibility=None)
            s.add(conv); await s.flush()
            msg = Message(conversation_id=conv.id, sender_type="user", content="历史发言")
            s.add(msg); await s.flush()
            ev = KnowledgeEvidence(
                school_id=d["school"].id, student_id=d["student"].id, course_id=d["course"].id,
                knowledge_point_id=d["kp"].id, evidence_type="question", confidence=0.2,
                source_table="learning_events", source_id=_uid(), source_message_id=msg.id,
                occurred_at=datetime.now(timezone.utc), detail={},
            )
            s.add(ev); await s.flush()
            allowed = await svc._visible_evidence_ids(s, student_id=d["student"].id, course_id=d["course"].id)
            assert ev.id not in allowed, "缺快照的历史来源证据必须 fail-closed 排除"
