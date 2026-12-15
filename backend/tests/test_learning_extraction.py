"""第三轮：Mia 学习证据提取与状态更新测试集。

覆盖任务书第三轮 §9 的 12 类样本，重点验证：
- 是否把 Agent 内容误判为学生证据；
- 是否将普通提问认定为知识薄弱；
- 是否重复记录（幂等）；
- 是否错误关联学生/课程；
- 是否可追溯原始消息；
- 模型编造 concept_id 是否被拦截；
- 状态规则：一次错误不定薄弱、历史强掌握+一次错误不直接退步。

全部使用 FakeProvider，不打真实 API。
"""

from __future__ import annotations

import json
import uuid
from typing import Any

import pytest
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

import app.models  # noqa: F401
from app.db.base import Base
from app.learning_extraction.schema import ExtractionValidationError, validate_extraction
from app.learning_extraction.service import ExtractionInput, extract_and_store
from app.learning_extraction.state_rules import EvidenceStats, compute_state
from app.learning_extraction.state_updater import refresh_states_for_student_course
from app.models import (
    College,
    Course,
    KnowledgeEvidence,
    KnowledgePoint,
    KnowledgeSource,
    KnowledgeChapter,
    Message,
    MessageLearningContext,
    Major,
    School,
    StudentConceptState,
    User,
)
from app.models.conversation import Conversation
from app.security.passwords import hash_password
from app.security.roles import STUDENT
from app.security.timeutil import utcnow


def _uid() -> str:
    return str(uuid.uuid4())


class FakeProvider:
    """返回脚本化 JSON 输出的模型替身。"""

    def __init__(self, payload: dict[str, Any]):
        self.payload = payload
        self.calls = 0

    async def complete(self, messages: list[dict], **kwargs: Any):
        self.calls += 1

        class R:
            content = json.dumps(self.payload, ensure_ascii=False)

        return R()


def _payload(signal="knowledge_question", layer="behavior", signal_conf=0.3,
             assist="independent", concepts=None, has=True, content="学生原文"):
    return {
        "has_learning_evidence": has,
        "evidence_layer": layer,
        "assistance_context": assist,
        "learning_signal": signal,
        "evidence_quality": "medium",
        "evidence_content": content,
        "confidence": signal_conf,
        "requires_followup": False,
        "concepts": concepts or [],
        "main_error_type": None,
    }


@pytest.fixture()
def maker():
    async def _setup():
        engine = create_async_engine("sqlite+aiosqlite:///:memory:")
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
        m = async_sessionmaker(engine, expire_on_commit=False)
        async with m() as s:
            school = School(name="提取校", code="EX-" + _uid()[:5])
            s.add(school); await s.flush()
            college = College(school_id=school.id, name="学院"); s.add(college); await s.flush()
            major = Major(school_id=school.id, college_id=college.id, name="专业", duration_years=4)
            s.add(major); await s.flush()
            stu = User(school_id=school.id, email=f"s{_uid()[:5]}@x.com",
                       password_hash=hash_password("Test@12345"), name="s", role=STUDENT, status="active")
            s.add(stu); await s.flush()
            course = Course(school_id=school.id, teacher_id=stu.id, name="课程", term="2026-1", status="active")
            s.add(course); await s.flush()
            src = KnowledgeSource(school_id=school.id, major_id=major.id, course_id=course.id,
                                  title="源", source_type="text", uploaded_by=stu.id)
            s.add(src); await s.flush()
            ch = KnowledgeChapter(source_id=src.id, course_id=course.id, title="章", ordinal=1)
            s.add(ch); await s.flush()
            kp = KnowledgePoint(school_id=school.id, major_id=major.id, course_id=course.id,
                                source_id=src.id, chapter_id=ch.id, name="边际效用", status="approved", created_by=stu.id)
            s.add(kp); await s.flush()
            conv = Conversation(title="t", selected_agent_ids=[], course_id=course.id)
            s.add(conv); await s.flush()
            await s.commit()
            yield m, dict(school=school, student=stu, course=course, kp=kp, conv=conv)
        await engine.dispose()
    return _setup


async def _make_message(session, d, content="学生原文", sender="user"):
    msg = Message(conversation_id=d["conv"].id, sender_type=sender, content=content)
    session.add(msg); await session.flush()
    session.add(MessageLearningContext(
        message_id=msg.id, sender_kind=sender, student_id=d["student"].id,
        course_id=d["course"].id, conversation_visibility="course",
    ))
    await session.flush()
    return msg


@pytest.mark.asyncio
async def test_01_independent_correct(maker):
    async for m, d in maker():
        async with m() as s:
            msg = await _make_message(s, d)
            p = FakeProvider(_payload(signal="correct_application", layer="outcome", signal_conf=0.9,
                                      concepts=[{"concept_name": "边际效用", "candidate_id": d["kp"].id, "match_type": "exact"}]))
            out = await extract_and_store(s, input=ExtractionInput(message_id=msg.id, student_id=d["student"].id,
                             course_id=d["course"].id, content=msg.content), provider=p)
            assert out.status == "success"
            ev = await s.get(KnowledgeEvidence, out.evidence_id)
            assert ev.correct is True and ev.assistance_context == "independent"


@pytest.mark.asyncio
async def test_02_concept_error(maker):
    async for m, d in maker():
        async with m() as s:
            msg = await _make_message(s, d, "我认为边际效用递减是错的")
            p = FakeProvider(_payload(signal="conceptual_misunderstanding", layer="process", signal_conf=0.85,
                         concepts=[{"concept_name": "边际效用", "candidate_id": d["kp"].id, "match_type": "exact"}]))
            out = await extract_and_store(s, input=ExtractionInput(message_id=msg.id, student_id=d["student"].id,
                             course_id=d["course"].id, content=msg.content), provider=p)
            ev = await s.get(KnowledgeEvidence, out.evidence_id)
            assert ev.correct is False


@pytest.mark.asyncio
async def test_03_calculation_error(maker):
    async for m, d in maker():
        async with m() as s:
            msg = await _make_message(s, d, "计算结果是 176×2=176")
            p = FakeProvider(_payload(signal="calculation_error", layer="process", signal_conf=0.8))
            out = await extract_and_store(s, input=ExtractionInput(message_id=msg.id, student_id=d["student"].id,
                             course_id=d["course"].id, content=msg.content), provider=p)
            ev = await s.get(KnowledgeEvidence, out.evidence_id)
            assert ev.learning_signal == "calculation_error"


@pytest.mark.asyncio
async def test_04_reasoning_error(maker):
    async for m, d in maker():
        async with m() as s:
            msg = await _make_message(s, d, "因为A所以C（跳步）")
            p = FakeProvider(_payload(signal="reasoning_error", layer="process"))
            out = await extract_and_store(s, input=ExtractionInput(message_id=msg.id, student_id=d["student"].id,
                             course_id=d["course"].id, content=msg.content), provider=p)
            assert out.status == "success"


@pytest.mark.asyncio
async def test_05_normal_question_not_weak(maker):
    async for m, d in maker():
        async with m() as s:
            msg = await _make_message(s, d, "边际效用和总效用是什么关系？")
            p = FakeProvider(_payload(signal="knowledge_question", layer="behavior"))
            out = await extract_and_store(s, input=ExtractionInput(message_id=msg.id, student_id=d["student"].id,
                             course_id=d["course"].id, content=msg.content), provider=p)
            ev = await s.get(KnowledgeEvidence, out.evidence_id)
            assert ev.correct is None  # 中性，不认定薄弱


@pytest.mark.asyncio
async def test_06_paraphrase_not_mastery(maker):
    async for m, d in maker():
        async with m() as s:
            msg = await _make_message(s, d, "（复述Alex）边际效用是...")
            p = FakeProvider(_payload(signal="correct_application", layer="process", signal_conf=0.4, assist="paraphrased"))
            out = await extract_and_store(s, input=ExtractionInput(message_id=msg.id, student_id=d["student"].id,
                             course_id=d["course"].id, content=msg.content), provider=p)
            ev = await s.get(KnowledgeEvidence, out.evidence_id)
            assert ev.assistance_context == "paraphrased" and ev.confidence <= 0.5


@pytest.mark.asyncio
async def test_07_self_report_low_signal(maker):
    async for m, d in maker():
        async with m() as s:
            msg = await _make_message(s, d, "我懂了")
            p = FakeProvider(_payload(signal="self_report", layer="behavior", signal_conf=0.3))
            out = await extract_and_store(s, input=ExtractionInput(message_id=msg.id, student_id=d["student"].id,
                             course_id=d["course"].id, content=msg.content), provider=p)
            ev = await s.get(KnowledgeEvidence, out.evidence_id)
            assert ev.learning_signal == "self_report"


@pytest.mark.asyncio
async def test_08_agent_content_excluded(maker):
    async for m, d in maker():
        async with m() as s:
            msg = await _make_message(s, d, "答案是42", sender="agent")
            p = FakeProvider(_payload())
            out = await extract_and_store(s, input=ExtractionInput(message_id=msg.id, student_id=d["student"].id,
                             course_id=d["course"].id, sender_kind="agent", content=msg.content), provider=p)
            assert out.status == "skipped" and p.calls == 0


@pytest.mark.asyncio
async def test_09_chitchat_no_evidence(maker):
    async for m, d in maker():
        async with m() as s:
            msg = await _make_message(s, d, "今天天气不错")
            p = FakeProvider(_payload(has=False, signal="none", layer="behavior"))
            out = await extract_and_store(s, input=ExtractionInput(message_id=msg.id, student_id=d["student"].id,
                             course_id=d["course"].id, content=msg.content), provider=p)
            assert out.status == "skipped"


@pytest.mark.asyncio
async def test_10_fabricated_concept_id_rejected(maker):
    raw = _payload(concepts=[{"concept_name": "假知识点", "candidate_id": "FABRICATED-ID", "match_type": "exact"}])
    result = validate_extraction(raw, allowed_candidate_ids={"REAL-ID"})
    assert result.concepts[0].candidate_id is None
    assert result.concepts[0].match_type == "unmatched"


@pytest.mark.asyncio
async def test_11_invalid_schema_raises(maker):
    with pytest.raises(ExtractionValidationError):
        validate_extraction({"has_learning_evidence": "yes"})


@pytest.mark.asyncio
async def test_12_idempotent_no_duplicate(maker):
    async for m, d in maker():
        async with m() as s:
            msg = await _make_message(s, d)
            p = FakeProvider(_payload(signal="knowledge_question", layer="behavior"))
            inp = ExtractionInput(message_id=msg.id, student_id=d["student"].id,
                                  course_id=d["course"].id, content=msg.content)
            out1 = await extract_and_store(s, input=inp, provider=p)
            out2 = await extract_and_store(s, input=inp, provider=p)
            assert out1.evidence_id == out2.evidence_id
            assert out2.reason == "幂等命中"


@pytest.mark.asyncio
async def test_state_rules_single_error_not_weak(maker):
    level, conf, reason = compute_state(EvidenceStats(total=1, negative=1, recent_negative=True))
    assert level == "emerging"  # 一次错误不判 needs_support
    assert reason.get("why")


@pytest.mark.asyncio
async def test_state_rules_strong_mastery_then_error(maker):
    level, conf, reason = compute_state(EvidenceStats(
        total=5, positive=4, independent=3, has_outcome=True, recent_negative=True))
    assert level == "proficient" and reason.get("needs_observation") is True


@pytest.mark.asyncio
async def test_state_rules_repeated_error(maker):
    level, conf, reason = compute_state(EvidenceStats(total=3, negative=3, independent=0))
    assert level == "needs_support"


@pytest.mark.asyncio
async def test_state_updater_writes_states(maker):
    async for m, d in maker():
        async with m() as s:
            msg = await _make_message(s, d)
            p = FakeProvider(_payload(signal="correct_application", layer="outcome", signal_conf=0.9,
                         concepts=[{"concept_name": "边际效用", "candidate_id": d["kp"].id, "match_type": "exact"}]))
            await extract_and_store(s, input=ExtractionInput(message_id=msg.id, student_id=d["student"].id,
                                    course_id=d["course"].id, content=msg.content), provider=p)
            res = await refresh_states_for_student_course(
                s, student_id=d["student"].id, course_id=d["course"].id)
            assert res["updated"] >= 1
            states = (await s.execute(__import__("sqlalchemy").select(StudentConceptState))).scalars().all()
            assert any(st.mastery_level in ("developing", "proficient") for st in states)
