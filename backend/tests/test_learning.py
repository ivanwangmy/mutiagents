"""Round 7：学习事件采集与学情统计测试。

覆盖：
- 只有课程对话才记录事件，且 evidence 不保存提问全文；
- 测评录入产生的事件与原始记录一致；
- 重复提问检测、个人/班级统计与原始行一致；
- 无数据时 data_insufficient，不生成虚构统计；
- 越权矩阵（学生/非 owner 教师/管理员/跨课程）；
- 学生删除自己的数据、访问审计、保留期清理；
- Mia learning_analytics_query 的 student/class 模式与越权拒绝。
"""

from __future__ import annotations

import asyncio
import json
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import timedelta
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event, select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import NullPool

import app.models  # noqa: F401
from app.api.deps import get_session as original_get_session
from app.core.agent_context import AgentToolRuntime, agent_tool_runtime
from app.db.base import Base
from app.main import app
from app.models import (
    Agent,
    AssessmentResult,
    College,
    Conversation,
    Course,
    CourseMember,
    CurriculumCourse,
    CurriculumVersion,
    KnowledgeChapter,
    KnowledgePoint,
    KnowledgeSource,
    LearningAccessLog,
    LearningEvent,
    Major,
    School,
    User,
)
from app.security.passwords import hash_password
from app.security.timeutil import utcnow
from app.services import learning_service
from tests.test_knowledge_center import PASSWORD, _login

from app.tools.builtin import learning_analytics


def _seed(session) -> dict[str, str]:
    school = School(name="学情测试大学", code="LEARNING-TEST")
    session.add(school)
    session.flush()
    college = College(school_id=school.id, name="经济学院")
    session.add(college)
    session.flush()
    major = Major(
        school_id=school.id,
        college_id=college.id,
        name="经济学（学情）",
        duration_years=4,
    )
    session.add(major)
    session.flush()

    def user(email: str, role: str) -> User:
        row = User(
            school_id=school.id,
            major_id=major.id,
            email=email,
            password_hash=hash_password(PASSWORD),
            name=email.split("@")[0],
            role=role,
            status="active",
        )
        session.add(row)
        session.flush()
        return row

    admin = user("admin@learn.test", "platform_admin")
    teacher = user("teacher@learn.test", "teacher")
    other_teacher = user("other@learn.test", "teacher")
    student1 = user("student1@learn.test", "student")
    student2 = user("student2@learn.test", "student")

    version = CurriculumVersion(
        school_id=school.id,
        major_id=major.id,
        version_code="2024",
        title="2024 版本科培养方案",
        objectives="培养经济学分析能力。",
        status="published",
        parse_status="parsed",
        created_by=admin.id,
    )
    session.add(version)
    session.flush()
    curriculum_course = CurriculumCourse(
        curriculum_version_id=version.id,
        name="宏观经济学",
        category="discipline_basic",
        credits=3,
        total_hours=48,
        status="confirmed",
    )
    session.add(curriculum_course)
    session.flush()

    course = Course(
        school_id=school.id,
        major_id=major.id,
        curriculum_version_id=version.id,
        curriculum_course_id=curriculum_course.id,
        teacher_id=teacher.id,
        name="宏观经济学",
        term="2026-2027-1",
        class_name="1 班",
        status="active",
    )
    other_course = Course(
        school_id=school.id,
        major_id=major.id,
        curriculum_version_id=version.id,
        curriculum_course_id=curriculum_course.id,
        teacher_id=other_teacher.id,
        name="宏观经济学",
        term="2026-2027-1",
        class_name="2 班",
        status="active",
    )
    session.add_all([course, other_course])
    session.flush()
    session.add_all(
        [
            CourseMember(course_id=course.id, user_id=student1.id),
            CourseMember(course_id=course.id, user_id=student2.id),
        ]
    )

    source = KnowledgeSource(
        school_id=school.id,
        major_id=major.id,
        course_id=course.id,
        title="宏观经济学讲义",
        source_type="course_material",
        review_status="approved",
        parse_status="parsed",
        reviewed_by=teacher.id,
        uploaded_by=teacher.id,
    )
    session.add(source)
    session.flush()
    chapter = KnowledgeChapter(
        source_id=source.id, course_id=course.id, title="第一章 成本", ordinal=1
    )
    session.add(chapter)
    session.flush()
    point = KnowledgePoint(
        school_id=school.id,
        major_id=major.id,
        course_id=course.id,
        source_id=source.id,
        chapter_id=chapter.id,
        name="机会成本",
        status="approved",
        created_by=teacher.id,
    )
    session.add(point)
    session.flush()

    for agent_id in ("alex", "mia", "ethan"):
        session.add(
            Agent(
                id=agent_id,
                name=agent_id,
                role="assistant",
                avatar_url=f"/agents/{agent_id}.png",
                theme_color="#000000",
                short_description=agent_id,
            )
        )

    course_conv = Conversation(
        title="课程问答", selected_agent_ids=["mia"], created_by=student1.id, course_id=course.id
    )
    plain_conv = Conversation(
        title="通用课堂", selected_agent_ids=["mia"], created_by=student1.id
    )
    student2_conv = Conversation(
        title="课程问答", selected_agent_ids=["mia"], created_by=student2.id, course_id=course.id
    )
    teacher_conv = Conversation(
        title="教师课程", selected_agent_ids=["mia"], created_by=teacher.id, course_id=course.id
    )
    session.add_all([course_conv, plain_conv, student2_conv, teacher_conv])
    session.commit()
    return {
        "school_id": school.id,
        "major_id": major.id,
        "course_id": course.id,
        "other_course_id": other_course.id,
        "admin_id": admin.id,
        "teacher_id": teacher.id,
        "other_teacher_id": other_teacher.id,
        "student1_id": student1.id,
        "student2_id": student2.id,
        "knowledge_point_id": point.id,
        "course_conv_id": course_conv.id,
        "plain_conv_id": plain_conv.id,
        "student2_conv_id": student2_conv.id,
        "teacher_conv_id": teacher_conv.id,
    }


@pytest.fixture()
def learning_env(tmp_path: Path, monkeypatch) -> Iterator[dict[str, Any]]:
    from app.agents.registry import registry

    if not registry.is_loaded():
        registry.load()
    path = tmp_path / "learning.db"
    sync_engine = create_engine(f"sqlite:///{path}")
    Base.metadata.create_all(sync_engine)
    factory = sessionmaker(bind=sync_engine, expire_on_commit=False)
    with factory() as session:
        ids = _seed(session)
    sync_engine.dispose()

    engine = create_async_engine(
        f"sqlite+aiosqlite:///{path}",
        poolclass=NullPool,
        connect_args={"check_same_thread": False},
    )

    @event.listens_for(engine.sync_engine, "connect")
    def _fk(connection, _record):  # pragma: no cover
        cursor = connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()

    session_factory = async_sessionmaker(engine, expire_on_commit=False, autoflush=False)

    async def override():
        async with session_factory() as session:
            yield session

    app.dependency_overrides[original_get_session] = override
    # 工具与任务服务会自行打开会话，统一切到测试库
    monkeypatch.setattr(learning_analytics, "SessionLocal", session_factory)
    monkeypatch.setattr("app.services.task_service.SessionLocal", session_factory)
    client = TestClient(app)
    try:
        yield {
            "client": client,
            "session_factory": session_factory,
            "engine": engine,
            **ids,
        }
    finally:
        app.dependency_overrides.clear()
        asyncio.run(engine.dispose())


@contextmanager
def _runtime(conversation_id: str | None) -> Iterator[None]:
    token = agent_tool_runtime.set(
        AgentToolRuntime(conversation_id=conversation_id, task_id="task-learning", agent_id="mia")
    )
    try:
        yield
    finally:
        agent_tool_runtime.reset(token)


def _run(coro):
    return asyncio.run(coro)


def _fetch(env: dict[str, Any], statement):
    async def _inner():
        async with env["session_factory"]() as session:
            return list((await session.execute(statement)).scalars().all())

    return _run(_inner())


def _add_events(env: dict[str, Any], rows: list[dict[str, Any]]) -> None:
    async def _inner():
        async with env["session_factory"]() as session:
            for row in rows:
                session.add(LearningEvent(**row))
            await session.commit()

    _run(_inner())


def _question(
    env: dict[str, Any],
    *,
    student_id: str,
    text: str,
    course_id: str | None = None,
    knowledge_point_id: str | None = None,
    occurred_at=None,
) -> dict[str, Any]:
    return {
        "school_id": env["school_id"],
        "student_id": student_id,
        "course_id": course_id or env["course_id"],
        "knowledge_point_id": knowledge_point_id,
        "event_type": "question",
        "source": "user",
        "occurred_at": occurred_at or utcnow(),
        "evidence": {
            "question_preview": text[:200],
            "question_hash": learning_service.question_hash(text),
        },
    }


def _create_assessment(env: dict[str, Any], *, title: str = "第一次测验") -> str:
    _login(env["client"], "teacher@learn.test")
    response = env["client"].post(
        f"/api/courses/{env['course_id']}/assessments",
        json={"type": "quiz", "title": title, "total_score": 100},
    )
    assert response.status_code == 201, response.text
    return response.json()["id"]


# ---------------------------------------------------------------------------
# 采集
# ---------------------------------------------------------------------------


def test_message_wiring_records_question_event_without_full_text(
    learning_env, monkeypatch
) -> None:
    from app.services import task_service

    monkeypatch.setattr(task_service, "start_task", lambda task_id: None)
    client = learning_env["client"]
    _login(client, "student1@learn.test")

    long_question = "机会成本是什么？" + "啊" * 300 + "TAILMARKER"
    response = client.post(
        f"/api/conversations/{learning_env['course_conv_id']}/messages",
        json={"content": long_question},
    )
    assert response.status_code == 202, response.text

    events = _fetch(
        learning_env,
        select(LearningEvent).where(
            LearningEvent.student_id == learning_env["student1_id"]
        ),
    )
    assert len(events) == 1
    event = events[0]
    assert event.event_type == "question"
    assert event.course_id == learning_env["course_id"]
    assert event.discussion_id == learning_env["course_conv_id"]
    assert event.knowledge_point_id == learning_env["knowledge_point_id"]
    assert event.evidence["knowledge_point_name"] == "机会成本"
    assert len(event.evidence["question_preview"]) <= learning_service.PREVIEW_CHARS
    serialized = json.dumps(event.evidence, ensure_ascii=False)
    assert "TAILMARKER" not in serialized
    assert "question_text" not in event.evidence

    # 无课程关联的通用对话不记录学习事件
    response = client.post(
        f"/api/conversations/{learning_env['plain_conv_id']}/messages",
        json={"content": "机会成本是什么？"},
    )
    assert response.status_code == 202, response.text
    events = _fetch(
        learning_env,
        select(LearningEvent).where(
            LearningEvent.student_id == learning_env["student1_id"]
        ),
    )
    assert len(events) == 1


def test_assessment_entry_creates_matching_events(learning_env) -> None:
    assessment_id = _create_assessment(learning_env)
    client = learning_env["client"]
    response = client.post(
        f"/api/assessments/{assessment_id}/results",
        json={
            "results": [
                {
                    "student_id": learning_env["student1_id"],
                    "score": 40,
                    "detail": {
                        "errors": ["混淆沉没成本", "忽略机会成本"],
                        "knowledge_points": [
                            {"name": "机会成本", "score": 1, "max_score": 5}
                        ],
                    },
                },
                {
                    "student_id": learning_env["student2_id"],
                    "score": 90,
                },
            ]
        },
    )
    assert response.status_code == 200, response.text
    assert response.json()["saved"] == 2

    events = _fetch(
        learning_env,
        select(LearningEvent).where(
            LearningEvent.event_type == "quiz_result"
        ).order_by(LearningEvent.student_id),
    )
    assert len(events) == 2
    by_student = {event.student_id: event for event in events}
    first = by_student[learning_env["student1_id"]]
    assert first.assessment_id == assessment_id
    assert first.evidence["score"] == 40
    assert first.evidence["ratio"] == 0.4
    assert first.evidence["errors"] == ["混淆沉没成本", "忽略机会成本"]

    # 重复录入更新原记录，不产生重复行，但事件按追加写保留历史
    response = client.post(
        f"/api/assessments/{assessment_id}/results",
        json={
            "results": [
                {"student_id": learning_env["student1_id"], "score": 70},
            ]
        },
    )
    assert response.status_code == 200, response.text
    results = _fetch(
        learning_env, select(AssessmentResult).where(AssessmentResult.assessment_id == assessment_id)
    )
    assert len(results) == 2
    latest = next(
        item for item in results if item.student_id == learning_env["student1_id"]
    )
    assert latest.score == 70
    events = _fetch(
        learning_env,
        select(LearningEvent).where(
            LearningEvent.event_type == "quiz_result",
            LearningEvent.student_id == learning_env["student1_id"],
        ),
    )
    assert len(events) == 2


def test_student_overview_counts_match_raw_rows(learning_env) -> None:
    assessment_id = _create_assessment(learning_env)
    learning_env["client"].post(
        f"/api/assessments/{assessment_id}/results",
        json={
            "results": [
                {"student_id": learning_env["student1_id"], "score": 55},
            ]
        },
    )
    _login(learning_env["client"], "student1@learn.test")
    _add_events(
        learning_env,
        [
            _question(
                learning_env,
                student_id=learning_env["student1_id"],
                text="机会成本是什么？",
                knowledge_point_id=learning_env["knowledge_point_id"],
            ),
            _question(
                learning_env,
                student_id=learning_env["student1_id"],
                text="机会成本和沉没成本有什么区别？",
                knowledge_point_id=learning_env["knowledge_point_id"],
            ),
            {
                "school_id": learning_env["school_id"],
                "student_id": learning_env["student1_id"],
                "course_id": learning_env["course_id"],
                "event_type": "feedback",
                "source": "user",
                "occurred_at": utcnow(),
                "evidence": {"rating": 1, "comment_preview": "有帮助"},
            },
        ],
    )

    response = learning_env["client"].get("/api/learning/me/overview?days=30")
    assert response.status_code == 200, response.text
    data = response.json()
    assert data["total_events"] == 4
    assert data["event_counts"] == {
        "feedback": 1,
        "question": 2,
        "quiz_result": 1,
    }
    assert data["feedback_ratings"]["up"] == 1
    assert data["assessments"][0]["score"] == 55
    assert [item["title"] for item in data["review_points"]] == ["第一次测验"]
    assert data["data_insufficient"] is False
    assert data["metric_labels"]["model_inference"].startswith("模型推断：本轮未使用")

    raw = _fetch(
        learning_env,
        select(LearningEvent).where(
            LearningEvent.student_id == learning_env["student1_id"]
        ),
    )
    assert len(raw) == data["total_events"]


def test_repeated_questions_are_detected(learning_env) -> None:
    _add_events(
        learning_env,
        [
            _question(
                learning_env,
                student_id=learning_env["student1_id"],
                text="机会成本是什么？",
            ),
            _question(
                learning_env,
                student_id=learning_env["student1_id"],
                text="机会成本 是什么?",
            ),
            _question(
                learning_env,
                student_id=learning_env["student1_id"],
                text="沉没成本是什么？",
            ),
        ],
    )
    _login(learning_env["client"], "student1@learn.test")
    data = learning_env["client"].get("/api/learning/me/overview").json()
    assert len(data["repeated_questions"]) == 1
    assert data["repeated_questions"][0]["count"] == 2
    assert "机会成本" in data["repeated_questions"][0]["question_preview"]


def test_course_overview_matches_raw_records(learning_env) -> None:
    assessment_id = _create_assessment(learning_env)
    client = learning_env["client"]
    client.post(
        f"/api/assessments/{assessment_id}/results",
        json={
            "results": [
                {
                    "student_id": learning_env["student1_id"],
                    "score": 40,
                    "detail": {
                        "errors": ["混淆沉没成本", "忽略机会成本"],
                        "knowledge_points": [
                            {"name": "机会成本", "score": 1, "max_score": 5}
                        ],
                    },
                },
                {
                    "student_id": learning_env["student2_id"],
                    "score": 90,
                    "detail": {"errors": ["忽略机会成本"]},
                },
            ]
        },
    )
    _add_events(
        learning_env,
        [
            _question(
                learning_env,
                student_id=learning_env["student1_id"],
                text="机会成本是什么？",
                knowledge_point_id=learning_env["knowledge_point_id"],
            ),
            _question(
                learning_env,
                student_id=learning_env["student1_id"],
                text="沉没成本与机会成本？",
                knowledge_point_id=learning_env["knowledge_point_id"],
            ),
            _question(
                learning_env,
                student_id=learning_env["student2_id"],
                text="机会成本怎么算？",
                knowledge_point_id=learning_env["knowledge_point_id"],
            ),
            _question(
                learning_env,
                student_id=learning_env["student2_id"],
                text="边际效用是什么？",
            ),
            {
                "school_id": learning_env["school_id"],
                "student_id": learning_env["student2_id"],
                "course_id": learning_env["course_id"],
                "event_type": "self_report",
                "source": "user",
                "occurred_at": utcnow(),
                "evidence": {"rating": 4, "comment_preview": "希望多讲例题"},
            },
        ],
    )

    response = client.get(f"/api/courses/{learning_env['course_id']}/learning/overview?days=30")
    assert response.status_code == 200, response.text
    data = response.json()
    assert data["member_count"] == 2
    assert data["active_student_count"] == 2
    assert data["event_counts"]["question"] == 4
    assert data["event_counts"]["quiz_result"] == 2
    assert data["unlabeled_question_count"] == 1
    assert data["knowledge_point_distribution"] == [
        {
            "knowledge_point_id": learning_env["knowledge_point_id"],
            "name": "机会成本",
            "question_count": 3,
            "student_count": 2,
        }
    ]
    assert {item["error"] for item in data["common_errors"]} == {
        "混淆沉没成本",
        "忽略机会成本",
    }
    assert data["weak_knowledge_points"][0]["name"] == "机会成本"
    assert data["weak_knowledge_points"][0]["attempts"] == 1
    assessment = next(
        item for item in data["assessments"] if item["assessment_id"] == assessment_id
    )
    assert assessment["submitted_count"] == 2
    assert assessment["avg_ratio"] == 0.65
    assert data["sources"]["objective_assessment"]["count"] == 2
    assert data["sources"]["dialogue_difficulty"]["question_count"] == 4
    assert data["sources"]["self_report"]["count"] == 1
    assert data["sources"]["model_inference"]["used"] is False
    assert data["trend"]
    assert data["data_insufficient"] is False


# ---------------------------------------------------------------------------
# 数据不足与权限
# ---------------------------------------------------------------------------


def test_data_insufficient_is_explicit(learning_env) -> None:
    client = learning_env["client"]
    _login(client, "student2@learn.test")
    data = client.get("/api/learning/me/overview").json()
    assert data["total_events"] == 0
    assert data["data_insufficient"] is True
    assert data["assessments"] == []
    assert data["repeated_questions"] == []

    _login(client, "teacher@learn.test")
    overview = client.get(
        f"/api/courses/{learning_env['course_id']}/learning/overview"
    ).json()
    assert overview["data_insufficient"] is True
    assert overview["knowledge_point_distribution"] == []
    assert overview["weak_knowledge_points"] == []


def test_permission_matrix(learning_env) -> None:
    client = learning_env["client"]
    assessment_id = _create_assessment(learning_env)

    _login(client, "student1@learn.test")
    assert (
        client.get(
            f"/api/courses/{learning_env['course_id']}/learning/overview"
        ).status_code
        == 403
    )
    assert (
        client.get(
            f"/api/learning/me/overview?course_id={learning_env['other_course_id']}"
        ).status_code
        == 403
    )
    assert (
        client.post(
            f"/api/courses/{learning_env['course_id']}/assessments",
            json={"type": "quiz", "title": "越权测验"},
        ).status_code
        == 403
    )
    assert client.get(f"/api/assessments/{assessment_id}/results").status_code == 403
    assert client.get("/api/admin/learning/access-logs").status_code == 403

    _login(client, "other@learn.test")
    assert (
        client.get(
            f"/api/courses/{learning_env['course_id']}/learning/overview"
        ).status_code
        == 403
    )
    assert (
        client.post(
            f"/api/assessments/{assessment_id}/results",
            json={
                "results": [
                    {"student_id": learning_env["student1_id"], "score": 10}
                ]
            },
        ).status_code
        == 403
    )
    assert client.get("/api/admin/learning/access-logs").status_code == 403

    _login(client, "admin@learn.test")
    assert (
        client.get(
            f"/api/courses/{learning_env['course_id']}/learning/overview"
        ).status_code
        == 403
    )
    logs = client.get("/api/admin/learning/access-logs")
    assert logs.status_code == 200, logs.text
    assert logs.json()["note"].startswith("管理员可查看访问审计元数据")


def test_student_cannot_read_another_students_events(learning_env) -> None:
    _add_events(
        learning_env,
        [
            _question(
                learning_env,
                student_id=learning_env["student1_id"],
                text="机会成本是什么？",
            )
        ],
    )
    _login(learning_env["client"], "student2@learn.test")
    data = learning_env["client"].get("/api/learning/me/events").json()
    assert data["count"] == 0
    assert data["events"] == []


# ---------------------------------------------------------------------------
# 删除、审计与保留期
# ---------------------------------------------------------------------------


def test_student_delete_own_events_and_access_is_audited(learning_env) -> None:
    _add_events(
        learning_env,
        [
            _question(
                learning_env,
                student_id=learning_env["student1_id"],
                text="机会成本是什么？",
            ),
            {
                "school_id": learning_env["school_id"],
                "student_id": learning_env["student1_id"],
                "course_id": learning_env["course_id"],
                "event_type": "self_report",
                "source": "user",
                "occurred_at": utcnow(),
                "evidence": {"rating": 3, "comment_preview": "一般"},
            },
        ],
    )
    client = learning_env["client"]
    _login(client, "student1@learn.test")
    response = client.delete("/api/learning/me")
    assert response.status_code == 200, response.text
    assert response.json()["deleted_events"] == 2

    data = client.get("/api/learning/me/overview").json()
    assert data["total_events"] == 0
    assert data["data_insufficient"] is True

    logs = _fetch(
        learning_env,
        select(LearningAccessLog)
        .where(LearningAccessLog.actor_id == learning_env["student1_id"])
        .order_by(LearningAccessLog.id.asc()),
    )
    purposes = [log.purpose for log in logs]
    assert "self_delete" in purposes
    assert "self_view" in purposes
    delete_log = next(log for log in logs if log.purpose == "self_delete")
    assert delete_log.result_count == 2
    assert delete_log.scope == "personal"


def test_admin_purge_only_removes_expired_events(learning_env) -> None:
    _add_events(
        learning_env,
        [
            _question(
                learning_env,
                student_id=learning_env["student1_id"],
                text="很久以前的问题",
                occurred_at=utcnow() - timedelta(days=900),
            ),
            _question(
                learning_env,
                student_id=learning_env["student1_id"],
                text="最近的问题",
                occurred_at=utcnow(),
            ),
        ],
    )
    client = learning_env["client"]
    _login(client, "admin@learn.test")
    response = client.post("/api/admin/learning/purge", json={})
    assert response.status_code == 200, response.text
    assert response.json()["deleted_events"] == 1
    assert response.json()["retention_days"] == 730

    remaining = _fetch(learning_env, select(LearningEvent))
    assert len(remaining) == 1
    assert remaining[0].evidence["question_preview"] == "最近的问题"


# ---------------------------------------------------------------------------
# Mia 工具
# ---------------------------------------------------------------------------


def test_mia_tool_student_and_class_modes(learning_env) -> None:
    _add_events(
        learning_env,
        [
            _question(
                learning_env,
                student_id=learning_env["student1_id"],
                text="机会成本是什么？",
            ),
            _question(
                learning_env,
                student_id=learning_env["student1_id"],
                text="机会成本怎么算？",
            ),
        ],
    )

    with _runtime(learning_env["course_conv_id"]):
        student = _run(learning_analytics._handler({"mode": "auto", "days": 30}))
    assert student["ok"] is True
    assert student["scope"] == "student"
    assert student["total_events"] == 2
    assert student["guidance"]

    with _runtime(learning_env["course_conv_id"]):
        denied = _run(learning_analytics._handler({"mode": "class"}))
    assert denied["ok"] is False
    assert denied["reason"] == "forbidden_scope"

    with _runtime(learning_env["teacher_conv_id"]):
        class_data = _run(
            learning_analytics._handler(
                {"mode": "class", "course_id": learning_env["course_id"], "days": 30}
            )
        )
    assert class_data["ok"] is True
    assert class_data["scope"] == "class"
    assert class_data["member_count"] == 2
    assert class_data["event_counts"]["question"] == 2

    # 教师未显式传 course_id 时，默认使用当前对话绑定的课程（教师模式）
    with _runtime(learning_env["teacher_conv_id"]):
        defaulted = _run(learning_analytics._handler({"mode": "class", "days": 30}))
    assert defaulted["ok"] is True
    assert defaulted["scope"] == "class"
    assert defaulted["member_count"] == 2

    with _runtime(learning_env["teacher_conv_id"]):
        not_owner = _run(
            learning_analytics._handler(
                {"mode": "class", "course_id": learning_env["other_course_id"]}
            )
        )
    assert not_owner["ok"] is False
    assert not_owner["reason"] == "not_course_owner"

    with _runtime(None):
        anonymous = _run(learning_analytics._handler({"mode": "auto"}))
    assert anonymous["ok"] is False
    assert anonymous["reason"] == "unauthenticated"

    logs = _fetch(
        learning_env,
        select(LearningAccessLog).where(
            LearningAccessLog.purpose == "agent_query"
        ),
    )
    assert len(logs) == 3
    assert {log.scope for log in logs} == {"personal", "class"}
