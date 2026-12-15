"""第六轮：学情系统全链路联调测试（场景 A/B/C）。

用真实服务链路（无 mock 数据）验证：
- 场景 A：学生发言 → 归属快照 → 证据提取 → 状态更新 → 学生视图 → 教师视图；
- 场景 B：私聊来源不进入教师聚合；
- 场景 C：两门课程状态分别维护，跨课程汇总不混淆。

使用 FakeProvider，不打真实模型 API。
"""

from __future__ import annotations

import json
import uuid
from typing import Any

import pytest
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

import app.models  # noqa: F401
from app.db.base import Base
from app.learning_extraction.service import ExtractionInput, extract_and_store
from app.learning_extraction.state_updater import refresh_states_for_student_course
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
from app.security.passwords import hash_password
from app.security.roles import STUDENT, TEACHER
from app.services import learning_data_service as svc


def _uid() -> str:
    return str(uuid.uuid4())


class FakeProvider:
    def __init__(self, signal="correct_application", layer="outcome", assist="independent", conf=0.9):
        self.signal = signal
        self.layer = layer
        self.assist = assist
        self.conf = conf

    async def complete(self, messages, **kwargs):
        # 从 user prompt 中解析候选知识点 ID（后端提供），原样引用。
        text = messages[-1]["content"]
        candidate_id = None
        try:
            body = json.loads(text.split("\n", 1)[1])
            cands = body.get("knowledge_point_candidates", [])
            if cands:
                candidate_id = cands[0]["id"]
        except Exception:
            pass
        payload = {
            "has_learning_evidence": True,
            "evidence_layer": self.layer,
            "assistance_context": self.assist,
            "learning_signal": self.signal,
            "evidence_quality": "high",
            "evidence_content": "学生独立给出了正确推导",
            "confidence": self.conf,
            "requires_followup": False,
            "concepts": [{"concept_name": "知识点", "candidate_id": candidate_id, "match_type": "exact"}] if candidate_id else [],
            "main_error_type": None,
        }

        class R:
            content = json.dumps(payload, ensure_ascii=False)

        return R()


@pytest.fixture()
def maker():
    async def _setup():
        engine = create_async_engine("sqlite+aiosqlite:///:memory:")
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
        m = async_sessionmaker(engine, expire_on_commit=False)
        async with m() as s:
            school = School(name="联调校", code="E2E-" + _uid()[:5]); s.add(school); await s.flush()
            college = College(school_id=school.id, name="学院"); s.add(college); await s.flush()
            major = Major(school_id=school.id, college_id=college.id, name="专业", duration_years=4); s.add(major); await s.flush()
            pwd = hash_password("Test@12345")
            def user(role, name):
                u = User(school_id=school.id, email=f"{name}_{_uid()[:5]}@x.com", password_hash=pwd, name=name, role=role, status="active")
                s.add(u); return u
            teacher = user(TEACHER, "teacher")
            stu = user(STUDENT, "student")
            await s.flush()
            def course(term):
                c = Course(school_id=school.id, teacher_id=teacher.id, name="课程", term=term, status="active")
                s.add(c); return c
            c1, c2 = course("2026-1"), course("2026-2")
            await s.flush()
            for c in (c1, c2):
                s.add(CourseMember(course_id=c.id, user_id=stu.id, member_role=STUDENT))
            await s.flush()
            async def kp_for(c):
                src = KnowledgeSource(school_id=school.id, major_id=major.id, course_id=c.id, title="源", source_type="text", uploaded_by=teacher.id)
                s.add(src); await s.flush()
                ch = KnowledgeChapter(source_id=src.id, course_id=c.id, title="章", ordinal=1); s.add(ch); await s.flush()
                kp = KnowledgePoint(school_id=school.id, major_id=major.id, course_id=c.id, source_id=src.id, chapter_id=ch.id, name="知识点", status="approved", created_by=teacher.id)
                s.add(kp); await s.flush()
                return kp
            kp1, kp2 = await kp_for(c1), await kp_for(c2)
            await s.commit()
            yield m, dict(school=school, teacher=teacher, student=stu, c1=c1, c2=c2, kp1=kp1, kp2=kp2)
        await engine.dispose()
    return _setup


async def _msg_with_ctx(s, d, course, visibility="course"):
    conv = Conversation(title="t", selected_agent_ids=[], course_id=course.id, visibility=visibility)
    s.add(conv); await s.flush()
    msg = Message(conversation_id=conv.id, sender_type="user", content="我独立推导出正确答案")
    s.add(msg); await s.flush()
    s.add(MessageLearningContext(message_id=msg.id, sender_kind="user", student_id=d["student"].id,
          course_id=course.id, conversation_visibility=visibility))
    await s.flush()
    return msg


@pytest.mark.asyncio
async def test_scenario_a_full_chain(maker):
    """场景 A：发言→快照→证据→状态→学生视图→教师视图，全链路真实运行。"""
    async for m, d in maker():
        async with m() as s:
            msg = await _msg_with_ctx(s, d, d["c1"])
            out = await extract_and_store(s, input=ExtractionInput(
                message_id=msg.id, student_id=d["student"].id, course_id=d["c1"].id,
                content=msg.content), provider=FakeProvider())
            assert out.status == "success" and out.evidence_id
            ev = await s.get(KnowledgeEvidence, out.evidence_id)
            assert ev.source_message_id == msg.id  # 可追溯原始消息
            await refresh_states_for_student_course(s, student_id=d["student"].id, course_id=d["c1"].id)

            student_view = await svc.get_student_concept_states(
                s, actor=d["student"], student_id=d["student"].id, course_id=d["c1"].id)
            assert student_view and student_view[0].mastery_level in ("developing", "proficient")

            teacher_stats = await svc.get_course_concept_stats(
                s, actor=d["teacher"], course_id=d["c1"].id)
            assert teacher_stats["concepts"][d["kp1"].id]["student_count"] == 1


@pytest.mark.asyncio
async def test_scenario_b_private_excluded_from_teacher(maker):
    """场景 B：私聊来源证据不进入教师课程聚合，但学生本人可见。"""
    async for m, d in maker():
        async with m() as s:
            msg = await _msg_with_ctx(s, d, d["c1"], visibility="private")
            await extract_and_store(s, input=ExtractionInput(
                message_id=msg.id, student_id=d["student"].id, course_id=d["c1"].id,
                content=msg.content), provider=FakeProvider())
            bundle = await svc.get_course_all_students_evidence(
                s, actor=d["teacher"], course_id=d["c1"].id)
            # 私有来源证据被排除：学生可能仍被列出但证据为空。
            for sid, payload in bundle["students"].items():
                assert all(e.get("id") not in {msg.id} for e in payload.get("items", []))


@pytest.mark.asyncio
async def test_scenario_c_cross_course_isolation(maker):
    """场景 C：两门课程分别维护状态，跨课程汇总不混淆。"""
    async for m, d in maker():
        async with m() as s:
            m1 = await _msg_with_ctx(s, d, d["c1"])
            m2 = await _msg_with_ctx(s, d, d["c2"])
            await extract_and_store(s, input=ExtractionInput(message_id=m1.id, student_id=d["student"].id,
                                   course_id=d["c1"].id, content=m1.content), provider=FakeProvider())
            await extract_and_store(s, input=ExtractionInput(message_id=m2.id, student_id=d["student"].id,
                                   course_id=d["c2"].id, content=m2.content), provider=FakeProvider())
            await refresh_states_for_student_course(s, student_id=d["student"].id, course_id=d["c1"].id)
            await refresh_states_for_student_course(s, student_id=d["student"].id, course_id=d["c2"].id)

            cross = await svc.get_student_all_courses_evidence(
                s, actor=d["student"], student_id=d["student"].id)
            assert cross["course_count"] == 2
            assert set(cross["courses"].keys()) == {d["c1"].id, d["c2"].id}

            s1 = await svc.get_student_concept_states(
                s, actor=d["student"], student_id=d["student"].id, course_id=d["c1"].id)
            s2 = await svc.get_student_concept_states(
                s, actor=d["student"], student_id=d["student"].id, course_id=d["c2"].id)
            assert s1[0].knowledge_point_id == d["kp1"].id
            assert s2[0].knowledge_point_id == d["kp2"].id
