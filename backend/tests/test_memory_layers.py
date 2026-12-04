"""第五轮 S3：五层记忆的分层、隔离与证据约束测试。"""

from __future__ import annotations

import asyncio
import json
from datetime import datetime, timezone
from pathlib import Path

import pytest
from langgraph.store.memory import InMemoryStore
from sqlalchemy import create_engine
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import NullPool

import app.models  # noqa: F401
from app.db.base import Base
from app.memory import layers
from app.memory.student import StudentMemoryManager, student_namespace
from app.models import (
    Course,
    CourseProfile,
    KnowledgeChapter,
    KnowledgeEvidence,
    KnowledgeLink,
    KnowledgePoint,
    KnowledgeSource,
    LearnerPreference,
    TeachingExperience,
    User,
)
from app.security.roles import STUDENT

from tests.test_knowledge_center import _seed


def _run(coro):
    return asyncio.run(coro)


def _manager() -> StudentMemoryManager:
    return StudentMemoryManager(InMemoryStore())


def _evidence(ref: str = "msg-1") -> list[dict]:
    return [{"type": "self_report", "ref": ref, "quote": "学生本人说明"}]


def test_student_memory_requires_evidence() -> None:
    manager = _manager()
    with pytest.raises(ValueError):
        _run(
            manager.add(
                school_id="school-1",
                course_id="course-1",
                student_id="student-1",
                content="该学生喜欢先看例题",
                memory_type="preference",
                evidence=[],
            )
        )
    created = _run(
        manager.add(
            school_id="school-1",
            course_id="course-1",
            student_id="student-1",
            content="该学生喜欢先看例题再看定义",
            memory_type="preference",
            confidence=0.9,
            evidence=_evidence(),
        )
    )
    assert created is not None
    assert created["status"] == "active"
    assert created["evidence"][0]["ref"] == "msg-1"


def test_student_memory_isolated_by_school_course_student() -> None:
    manager = _manager()
    _run(
        manager.add(
            school_id="school-1",
            course_id="course-1",
            student_id="student-1",
            content="该学生在需求价格弹性上反复出错",
            memory_type="difficulty",
            confidence=0.9,
            evidence=_evidence("quiz-1"),
        )
    )
    kwargs = {"query": "需求价格弹性为什么总是错"}
    assert _run(
        manager.retrieve(
            school_id="school-1", course_id="course-1", student_id="student-1", **kwargs
        )
    )
    assert not _run(
        manager.retrieve(
            school_id="school-1", course_id="course-1", student_id="student-2", **kwargs
        )
    )
    assert not _run(
        manager.retrieve(
            school_id="school-1", course_id="course-2", student_id="student-1", **kwargs
        )
    )
    assert not _run(
        manager.retrieve(
            school_id="school-2", course_id="course-1", student_id="student-1", **kwargs
        )
    )
    assert student_namespace(
        school_id="school-1", course_id="course-1", student_id="student-1"
    ) != student_namespace(
        school_id="school-1", course_id="course-1", student_id="student-2"
    )


def test_low_confidence_student_memory_not_injected() -> None:
    manager = _manager()
    _run(
        manager.add(
            school_id="school-1",
            course_id="course-1",
            student_id="student-1",
            content="该学生可能对图形讲解感兴趣",
            memory_type="preference",
            confidence=0.5,
            evidence=_evidence(),
        )
    )
    rows = _run(
        manager.retrieve(
            school_id="school-1",
            course_id="course-1",
            student_id="student-1",
            query="图形讲解是否适合该学生",
        )
    )
    assert rows == []
    listed = _run(
        manager.list(
            school_id="school-1", course_id="course-1", student_id="student-1"
        )
    )
    assert listed[0]["status"] == "candidate"


def test_student_memory_deduplicates_without_losing_evidence_rule() -> None:
    manager = _manager()
    first = _run(
        manager.add(
            school_id="school-1",
            course_id="course-1",
            student_id="student-1",
            content="该学生希望先给提示再公布完整答案",
            memory_type="preference",
            confidence=0.9,
            evidence=_evidence("pref-1"),
        )
    )
    second = _run(
        manager.add(
            school_id="school-1",
            course_id="course-1",
            student_id="student-1",
            content="该学生希望先给提示再公布完整答案。",
            memory_type="preference",
            confidence=0.9,
            evidence=_evidence("pref-2"),
        )
    )
    assert first is not None
    assert second is None


@pytest.fixture()
def layer_env(tmp_path: Path):
    path = tmp_path / "memory_layers.db"
    sync_engine = create_engine(f"sqlite:///{path}")
    Base.metadata.create_all(sync_engine)
    factory = sessionmaker(bind=sync_engine, expire_on_commit=False)
    with factory() as session:
        ids = _seed(session)
        course = session.get(Course, ids["course_id"])
        source = KnowledgeSource(
            school_id=ids["school_id"],
            major_id=ids["major_id"],
            course_id=ids["course_id"],
            curriculum_version_id=ids["version_id"],
            title="宏观经济学课程讲义",
            source_type="course_material",
            review_status="approved",
            parse_status="parsed",
            uploaded_by=ids["teacher_id"],
        )
        session.add(source)
        session.flush()
        chapter = KnowledgeChapter(
            source_id=source.id,
            course_id=ids["course_id"],
            title="第一章 总需求与总供给",
            ordinal=1,
            page_from=1,
            page_to=12,
        )
        session.add(chapter)
        session.flush()
        points = {
            "p1": KnowledgePoint(
                school_id=ids["school_id"],
                major_id=ids["major_id"],
                course_id=ids["course_id"],
                curriculum_course_id=course.curriculum_course_id,
                source_id=source.id,
                chapter_id=chapter.id,
                name="总需求",
                definition="总需求是价格水平与总支出之间的关系。",
                source_page=1,
                status="approved",
            ),
            "p2": KnowledgePoint(
                school_id=ids["school_id"],
                major_id=ids["major_id"],
                course_id=ids["course_id"],
                curriculum_course_id=course.curriculum_course_id,
                source_id=source.id,
                chapter_id=chapter.id,
                name="总供给",
                definition="总供给是价格水平与产出之间的关系。",
                source_page=3,
                status="approved",
            ),
            "p3": KnowledgePoint(
                school_id=ids["school_id"],
                major_id=ids["major_id"],
                course_id=ids["course_id"],
                curriculum_course_id=course.curriculum_course_id,
                source_id=source.id,
                chapter_id=chapter.id,
                name="价格水平",
                definition="尚未审核的知识点。",
                source_page=5,
                status="candidate",
            ),
        }
        session.add_all(points.values())
        session.flush()
        session.add(
            KnowledgeLink(
                from_point_id=points["p1"].id,
                to_point_id=points["p2"].id,
                relation_type="prerequisite",
                evidence="讲义第 2 页说明总需求与总供给的关系",
                confidence=0.8,
                scope="knowledge_point",
                status="approved",
            )
        )
        session.add(
            CourseProfile(
                school_id=ids["school_id"],
                major_id=ids["major_id"],
                curriculum_version_id=course.curriculum_version_id,
                curriculum_course_id=course.curriculum_course_id,
                course_id=course.id,
                positioning="面向经管专业的基础课程",
                key_points=["总需求", "总供给"],
                difficult_points=["总需求曲线"],
                status="approved",
                completeness=0.8,
            )
        )
        other_student = User(
            school_id=ids["school_id"],
            email="other-student@know.test",
            password_hash="x",
            name="其他学生",
            role=STUDENT,
            major_id=ids["major_id"],
            status="active",
        )
        session.add(other_student)
        session.flush()
        now = datetime.now(timezone.utc)
        for index in range(2):
            session.add(
                KnowledgeEvidence(
                    school_id=ids["school_id"],
                    student_id=ids["student_id"],
                    course_id=ids["course_id"],
                    knowledge_point_id=points["p1"].id,
                    evidence_type="quiz",
                    correct=False,
                    confidence=0.8,
                    source_table="quiz_results",
                    source_id=f"quiz-{index}",
                    occurred_at=now,
                    detail={"title": "随堂测验"},
                )
            )
        session.add(
            KnowledgeEvidence(
                school_id=ids["school_id"],
                student_id=other_student.id,
                course_id=ids["course_id"],
                knowledge_point_id=points["p1"].id,
                evidence_type="quiz",
                correct=False,
                confidence=0.8,
                source_table="quiz_results",
                source_id="quiz-other",
                occurred_at=now,
                detail={"title": "随堂测验"},
            )
        )
        session.add(
            LearnerPreference(
                school_id=ids["school_id"],
                user_id=ids["student_id"],
                course_id=ids["course_id"],
                style="with_examples",
                preferences={},
            )
        )
        session.add(
            TeachingExperience(
                school_id=ids["school_id"],
                course_id=ids["course_id"],
                knowledge_point_id=points["p1"].id,
                agent_id="alex",
                title="先给图形再推导",
                content="先画出总需求曲线，再解释移动原因。",
                trigger_conditions=["推导", "图形"],
                evidence="R4 实测有效",
                confidence=0.9,
                status="active",
                scope="knowledge_point",
                version="v1",
                validation_count=2,
            )
        )
        session.add(
            TeachingExperience(
                school_id=ids["school_id"],
                course_id=ids["course_id"],
                knowledge_point_id=points["p2"].id,
                agent_id="mia",
                title="候选经验",
                content="尚未验证。",
                confidence=0.5,
                status="candidate",
            )
        )
        session.add(
            TeachingExperience(
                school_id=ids["school_id"],
                course_id=ids["other_course_id"],
                knowledge_point_id=points["p1"].id,
                agent_id="alex",
                title="其他课程经验",
                content="不应混入当前课程。",
                confidence=0.95,
                status="active",
                scope="knowledge_point",
                version="v1",
                validation_count=2,
            )
        )
        session.commit()
        ids.update(
            {
                "source_id": source.id,
                "p1": points["p1"].id,
                "p2": points["p2"].id,
                "p3": points["p3"].id,
                "other_student_id": other_student.id,
            }
        )
    sync_engine.dispose()

    engine = create_async_engine(f"sqlite+aiosqlite:///{path}", poolclass=NullPool)
    session_factory = async_sessionmaker(engine, expire_on_commit=False)
    yield {**ids, "session_factory": session_factory}
    asyncio.run(engine.dispose())


def test_sync_student_memory_uses_only_own_evidence(layer_env: dict) -> None:
    manager = _manager()
    factory = layer_env["session_factory"]

    async def _sync():
        async with factory() as session:
            return await manager.sync_from_evidence(
                session,
                school_id=layer_env["school_id"],
                student_id=layer_env["student_id"],
                course_id=layer_env["course_id"],
            )

    assert _run(_sync())["created"] == 2
    rows = _run(
        manager.list(
            school_id=layer_env["school_id"],
            course_id=layer_env["course_id"],
            student_id=layer_env["student_id"],
        )
    )
    by_type = {row["memory_type"]: row for row in rows}
    assert "结合例题" in by_type["preference"]["content"]
    assert "2 次" in by_type["difficulty"]["content"]
    assert all(row["evidence"] for row in rows)
    # 其他学生的证据不会被计入
    assert all("3 次" not in row["content"] for row in rows)


def test_student_memory_prompt_block_is_scoped_to_current_student() -> None:
    from app.agents.discussion import DiscussionRunner
    from app.agents.registry import registry

    runner = DiscussionRunner(
        conversation_id="conv-1",
        task_id="task-1",
        question="需求价格弹性为什么总是错？",
        participants=["mia"],
    )
    prompt = runner._system_prompt(
        registry.get("mia"),
        student_memories=[
            {
                "memory_type": "difficulty",
                "content": "该学生在需求价格弹性上反复出错",
            }
        ],
    )
    assert "当前学生个体记忆（仅本人，均有学习证据支持）" in prompt
    assert "需求价格弹性上反复出错" in prompt
    assert "不得推断或引用其他学生的学情" in prompt


def test_course_layer_reads_only_approved_knowledge_and_aggregates_errors(
    layer_env: dict,
) -> None:
    factory = layer_env["session_factory"]

    async def _read():
        async with factory() as session:
            return await layers.course_layer(
                session,
                school_id=layer_env["school_id"],
                course_id=layer_env["course_id"],
            )

    result = _run(_read())
    assert result["available"] is True
    names = {item["name"] for item in result["points"]}
    assert {"总需求", "总供给"} <= names
    assert "价格水平" not in names
    assert len(result["links"]) == 1
    assert result["links"][0]["from_point"] == "总需求"
    assert result["resources"]
    assert result["profile"]["difficult_points"] == ["总需求曲线"]
    assert result["misconceptions"][0]["name"] == "总需求"
    assert result["misconceptions"][0]["error_count"] == 3
    assert "student_id" not in json.dumps(result["misconceptions"], ensure_ascii=False)


def test_experience_layer_enforces_course_and_status_isolation(
    layer_env: dict,
) -> None:
    factory = layer_env["session_factory"]

    async def _read():
        async with factory() as session:
            return await layers.experience_layer(
                session,
                school_id=layer_env["school_id"],
                course_id=layer_env["course_id"],
                point_ids=[layer_env["p1"], layer_env["p2"]],
            )

    result = _run(_read())
    assert result["count"] == 1
    assert result["items"][0]["status"] == "active"
    assert result["items"][0]["title"] == "先给图形再推导"


def test_memory_snapshot_keeps_layers_separate(
    layer_env: dict, monkeypatch
) -> None:
    manager = _manager()
    _run(
        manager.add(
            school_id=layer_env["school_id"],
            course_id=layer_env["course_id"],
            student_id=layer_env["student_id"],
            content="该学生在总需求曲线上反复出错",
            memory_type="difficulty",
            confidence=0.9,
            evidence=_evidence("quiz-1"),
        )
    )
    monkeypatch.setattr(layers, "student_memory_manager", manager)
    factory = layer_env["session_factory"]

    async def _snapshot():
        async with factory() as session:
            return await layers.memory_snapshot(
                session,
                school_id=layer_env["school_id"],
                course_id=layer_env["course_id"],
                student_id=layer_env["student_id"],
                point_ids=[layer_env["p1"]],
                query="总需求曲线为什么总是错",
                conversation_id="conv-1",
                task_id="task-1",
                agent_id="mia",
            )

    snapshot = _run(_snapshot())
    assert set(snapshot["layers"]) == set(layers.MEMORY_LAYERS)
    assert snapshot["layers"]["student"]["items"]
    assert snapshot["layers"]["course"]["available"] is True
    assert snapshot["layers"]["experience"]["count"] == 1
    assert snapshot["layers"]["evaluation"]["available"] is True
    assert snapshot["layers"]["evaluation"]["count"] == 0
    assert "伪造" in snapshot["layers"]["evaluation"]["message"]
    assert snapshot["layers"]["session"]["thread_id"] == "task:task-1:mia"
