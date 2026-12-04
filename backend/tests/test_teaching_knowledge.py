"""第三轮：课程知识体系与教学上下文测试。

覆盖任务书要求的 10 个场景：
1. 已修读先修课程且有掌握证据；
2. 已修读但缺少掌握证据；
3. 未修读先修课程；
4. 知识点存在明确困难（重复错误）；
5. 先修关系尚未审核；
6. 多课程关联知识点；
7. 当前课程与培养方案版本不一致；
8. 学生无权读取其他学生学情；
9. PPT 上下文缺失；
10. 课程画像不完整。
"""

from __future__ import annotations

import asyncio
from collections.abc import Iterator
from contextlib import contextmanager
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
    Assessment,
    AssessmentResult,
    College,
    Conversation,
    Course,
    CourseMember,
    CourseProfile,
    CurriculumCourse,
    CurriculumPrerequisite,
    CurriculumVersion,
    KnowledgeChapter,
    KnowledgeChunk,
    KnowledgeLink,
    KnowledgePoint,
    KnowledgeSource,
    LearningAccessLog,
    LearningEvent,
    Major,
    School,
    TeachingExperience,
    User,
)
from app.security.passwords import hash_password
from app.security.timeutil import utcnow
from app.services import (
    learning_evidence_service,
    learning_service,
    teaching_context,
)
from app.tools.builtin import (
    course_profile_query,
    knowledge_graph_query,
    learning_evidence_query,
)

PASSWORD = "Teach#2026"


def _seed(session) -> dict[str, str]:
    school = School(name="教学知识测试大学", code="TEACHING-TEST")
    session.add(school)
    session.flush()
    college = College(school_id=school.id, name="经济学院")
    session.add(college)
    session.flush()
    major = Major(
        school_id=school.id,
        college_id=college.id,
        name="经济学（智能商务）",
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

    admin = user("admin@teach.test", "platform_admin")
    teacher = user("teacher@teach.test", "teacher")
    other_teacher = user("other@teach.test", "teacher")
    student1 = user("student1@teach.test", "student")
    student2 = user("student2@teach.test", "student")

    version = CurriculumVersion(
        school_id=school.id,
        major_id=major.id,
        version_code="2024",
        title="2024 版本科培养方案",
        objectives="培养经济学分析能力。",
        status="published",
        parse_status="parsed",
        created_by=admin.id,
        published_by=admin.id,
        published_at=utcnow(),
    )
    draft_version = CurriculumVersion(
        school_id=school.id,
        major_id=major.id,
        version_code="2025",
        title="2025 版培养方案（未发布）",
        status="draft",
        parse_status="parsed",
        created_by=admin.id,
    )
    import_version = CurriculumVersion(
        school_id=school.id,
        major_id=major.id,
        version_code="2026",
        title="2026 版培养方案",
        status="published",
        parse_status="parsed",
        created_by=admin.id,
        published_by=admin.id,
        published_at=utcnow(),
    )
    session.add_all([version, draft_version, import_version])
    session.flush()

    calculus_cc = CurriculumCourse(
        curriculum_version_id=version.id,
        name="高等数学",
        category="public_basic",
        credits=4,
        total_hours=64,
        status="confirmed",
        source_page=10,
    )
    micro_cc = CurriculumCourse(
        curriculum_version_id=version.id,
        name="微观经济学",
        category="discipline_basic",
        credits=3,
        total_hours=48,
        lab_hours=8,
        status="confirmed",
        source_page=20,
    )
    marketing_cc = CurriculumCourse(
        curriculum_version_id=version.id,
        name="市场营销",
        category="specialty_elective",
        credits=2,
        total_hours=32,
        status="confirmed",
        source_page=30,
    )
    import_a = CurriculumCourse(
        curriculum_version_id=import_version.id,
        name="导入课程甲",
        category="specialty_required",
        credits=2,
        total_hours=32,
        status="confirmed",
        source_page=5,
    )
    import_b = CurriculumCourse(
        curriculum_version_id=import_version.id,
        name="导入课程乙",
        category="practice",
        credits=1,
        total_hours=16,
        practice_hours=16,
        status="confirmed",
        source_page=6,
    )
    session.add_all([calculus_cc, micro_cc, marketing_cc, import_a, import_b])
    session.flush()

    session.add_all(
        [
            CurriculumPrerequisite(
                curriculum_course_id=micro_cc.id,
                prerequisite_course_id=calculus_cc.id,
                source="manual",
                status="approved",
                confidence=0.9,
                evidence="管理员手工建立：微观经济学的先修课程为高等数学",
            ),
            CurriculumPrerequisite(
                curriculum_course_id=marketing_cc.id,
                prerequisite_course_id=micro_cc.id,
                source="parsed",
                status="candidate",
                confidence=0.6,
                evidence="待审核：原件先修列",
            ),
        ]
    )

    micro_course = Course(
        school_id=school.id,
        major_id=major.id,
        curriculum_version_id=version.id,
        curriculum_course_id=micro_cc.id,
        teacher_id=teacher.id,
        name="微观经济学",
        term="2026-2027-1",
        class_name="1 班",
        status="active",
    )
    calculus_course = Course(
        school_id=school.id,
        major_id=major.id,
        curriculum_version_id=version.id,
        curriculum_course_id=calculus_cc.id,
        teacher_id=other_teacher.id,
        name="高等数学",
        term="2025-2026-2",
        class_name="1 班",
        status="active",
    )
    marketing_course = Course(
        school_id=school.id,
        major_id=major.id,
        curriculum_version_id=version.id,
        curriculum_course_id=marketing_cc.id,
        teacher_id=other_teacher.id,
        name="市场营销",
        term="2026-2027-1",
        class_name="1 班",
        status="active",
    )
    mismatch_course = Course(
        school_id=school.id,
        major_id=major.id,
        curriculum_version_id=draft_version.id,
        curriculum_course_id=micro_cc.id,
        teacher_id=teacher.id,
        name="微观经济学",
        term="2027-2028-1",
        class_name="2 班",
        status="active",
    )
    import_offering = Course(
        school_id=school.id,
        major_id=major.id,
        curriculum_version_id=import_version.id,
        curriculum_course_id=import_a.id,
        teacher_id=teacher.id,
        name="导入课程甲",
        term="2026-2027-1",
        class_name="1 班",
        status="active",
    )
    session.add_all(
        [
            micro_course,
            calculus_course,
            marketing_course,
            mismatch_course,
            import_offering,
        ]
    )
    session.flush()
    session.add_all(
        [
            CourseMember(course_id=micro_course.id, user_id=student1.id),
            CourseMember(course_id=micro_course.id, user_id=student2.id),
            CourseMember(course_id=calculus_course.id, user_id=student1.id),
        ]
    )

    source = KnowledgeSource(
        school_id=school.id,
        major_id=major.id,
        curriculum_version_id=version.id,
        title=version.title,
        source_type="curriculum",
        source_version=version.version_code,
        review_status="approved",
        parse_status="parsed",
        uploaded_by=admin.id,
        reviewed_by=admin.id,
        reviewed_at=utcnow(),
    )
    session.add(source)
    session.flush()
    ch_calculus = KnowledgeChapter(source_id=source.id, title="高等数学", ordinal=1)
    ch_micro = KnowledgeChapter(source_id=source.id, title="微观经济学", ordinal=2)
    ch_marketing = KnowledgeChapter(source_id=source.id, title="市场营销", ordinal=3)
    session.add_all([ch_calculus, ch_micro, ch_marketing])
    session.flush()

    def point(
        chapter: KnowledgeChapter,
        name: str,
        *,
        curriculum_course_id: str,
        course_id: str,
        definition: str,
        misconceptions: list[str] | None = None,
    ) -> KnowledgePoint:
        row = KnowledgePoint(
            school_id=school.id,
            major_id=major.id,
            course_id=course_id,
            curriculum_course_id=curriculum_course_id,
            source_id=source.id,
            chapter_id=chapter.id,
            name=name,
            definition=definition,
            misconceptions=misconceptions or [],
            status="approved",
            created_by=admin.id,
            reviewed_by=admin.id,
            reviewed_at=utcnow(),
        )
        session.add(row)
        session.flush()
        session.add(
            KnowledgeChunk(
                source_id=source.id,
                chapter_id=chapter.id,
                knowledge_point_id=row.id,
                course_id=course_id,
                content=f"知识点：{name}\n定义：{definition}",
                page=chapter.ordinal,
                chunk_index=0,
            )
        )
        return row

    p_limit = point(
        ch_calculus,
        "极限",
        curriculum_course_id=calculus_cc.id,
        course_id=calculus_course.id,
        definition="函数值无限接近某一确定值。",
    )
    p_derivative = point(
        ch_micro,
        "导数的几何意义",
        curriculum_course_id=micro_cc.id,
        course_id=micro_course.id,
        definition="函数图像在某点切线的斜率。",
        misconceptions=["把导数当成函数值", "忽略可导与连续的区别"],
    )
    p_derivative.difficulty = 3
    p_derivative.importance = 5
    p_micro = point(
        ch_micro,
        "需求与需求量",
        curriculum_course_id=micro_cc.id,
        course_id=micro_course.id,
        definition="需求是整条曲线，需求量是某一价格下的数量。",
    )
    p_multi = point(
        ch_marketing,
        "消费者行为",
        curriculum_course_id=marketing_cc.id,
        course_id=marketing_course.id,
        definition="消费者在预算约束下的选择行为。",
    )
    session.add_all(
        [
            KnowledgeLink(
                from_point_id=p_limit.id,
                to_point_id=p_derivative.id,
                relation_type="prerequisite",
                evidence="高等数学极限是导数定义的必要基础",
                status="approved",
                confidence=0.9,
                scope="course",
            ),
            KnowledgeLink(
                from_point_id=p_micro.id,
                to_point_id=p_derivative.id,
                relation_type="prerequisite",
                evidence="待审核：原件先修列",
                status="candidate",
                confidence=0.6,
            ),
            KnowledgeLink(
                from_point_id=p_micro.id,
                to_point_id=p_multi.id,
                relation_type="cross_course",
                evidence="微观经济学的需求分析与市场营销的消费者行为相关",
                status="approved",
                confidence=0.8,
            ),
        ]
    )

    profile = CourseProfile(
        school_id=school.id,
        major_id=major.id,
        curriculum_version_id=version.id,
        curriculum_course_id=micro_cc.id,
        course_id=micro_course.id,
        course_type="theory_practice",
        practice_level="low",
        objectives=[],
        core_domains=[],
        key_points=[],
        difficult_points=[],
        teaching_methods=[],
        assessment_methods=[],
        follow_up_course_ids=[],
        source_evidence={"derivation": "deterministic_from_curriculum"},
        completeness=round(2 / 9, 3),
        status="draft",
    )
    session.add(profile)

    quiz1 = Assessment(
        course_id=micro_course.id,
        type="quiz",
        title="第一次测验",
        total_score=100,
        status="published",
        created_by=teacher.id,
        settings={},
    )
    quiz2 = Assessment(
        course_id=micro_course.id,
        type="quiz",
        title="第二次测验",
        total_score=100,
        status="published",
        created_by=teacher.id,
        settings={},
    )
    calculus_quiz = Assessment(
        course_id=calculus_course.id,
        type="quiz",
        title="高数测验",
        total_score=100,
        status="published",
        created_by=other_teacher.id,
        settings={},
    )
    session.add_all([quiz1, quiz2, calculus_quiz])
    session.flush()
    session.add_all(
        [
            AssessmentResult(
                assessment_id=quiz1.id,
                student_id=student1.id,
                score=30,
                max_score=100,
                detail={
                    "knowledge_points": [
                        {"name": "导数的几何意义", "score": 30, "max_score": 100}
                    ],
                    "errors": ["把导数值当成函数值"],
                },
                submitted_at=utcnow(),
            ),
            AssessmentResult(
                assessment_id=quiz2.id,
                student_id=student1.id,
                score=60,
                max_score=100,
                detail={
                    "knowledge_points": [
                        {"name": "导数的几何意义", "score": 40, "max_score": 100}
                    ],
                    "errors": ["切线斜率符号判断错误"],
                },
                submitted_at=utcnow(),
            ),
            AssessmentResult(
                assessment_id=calculus_quiz.id,
                student_id=student1.id,
                score=95,
                max_score=100,
                detail={
                    "knowledge_points": [
                        {"name": "极限", "score": 95, "max_score": 100}
                    ]
                },
                submitted_at=utcnow(),
            ),
        ]
    )
    session.add(
        LearningEvent(
            school_id=school.id,
            student_id=student2.id,
            course_id=micro_course.id,
            knowledge_point_id=p_derivative.id,
            event_type="question",
            source="user",
            occurred_at=utcnow(),
            evidence={
                "question_preview": "导数到底是什么意思？",
                "question_hash": "hash-derivative",
                "knowledge_point_match": "name_contains",
            },
        )
    )
    session.add(
        TeachingExperience(
            school_id=school.id,
            course_id=micro_course.id,
            knowledge_point_id=p_derivative.id,
            agent_id="alex",
            title="用切线斜率讲导数",
            content="先画出割线，再让两点无限接近，得到切线。",
            trigger_conditions=["学生混淆导数与函数值"],
            evidence="课堂验证有效",
            confidence=0.8,
            status="active",
            scope="knowledge_point",
            version="v1",
            validation_count=2,
            created_by=teacher.id,
        )
    )
    conversation = Conversation(
        title="微观经济学问答",
        selected_agent_ids=["alex", "mia", "ethan"],
        status="active",
        created_by=student1.id,
        course_id=micro_course.id,
        purpose="chat",
    )
    mismatch_conversation = Conversation(
        title="版本不一致问答",
        selected_agent_ids=["alex", "mia", "ethan"],
        status="active",
        created_by=student1.id,
        course_id=mismatch_course.id,
        purpose="chat",
    )
    session.add_all([conversation, mismatch_conversation])
    session.commit()
    return {
        "school_id": school.id,
        "major_id": major.id,
        "version_id": version.id,
        "draft_version_id": draft_version.id,
        "import_version_id": import_version.id,
        "calculus_cc_id": calculus_cc.id,
        "micro_cc_id": micro_cc.id,
        "marketing_cc_id": marketing_cc.id,
        "import_a_id": import_a.id,
        "import_b_id": import_b.id,
        "micro_course_id": micro_course.id,
        "calculus_course_id": calculus_course.id,
        "marketing_course_id": marketing_course.id,
        "import_offering_id": import_offering.id,
        "admin_id": admin.id,
        "teacher_id": teacher.id,
        "other_teacher_id": other_teacher.id,
        "student1_id": student1.id,
        "student2_id": student2.id,
        "p_limit_id": p_limit.id,
        "p_derivative_id": p_derivative.id,
        "p_micro_id": p_micro.id,
        "p_multi_id": p_multi.id,
        "conversation_id": conversation.id,
        "mismatch_conversation_id": mismatch_conversation.id,
    }


@pytest.fixture()
def teaching_env(tmp_path: Path, monkeypatch) -> Iterator[dict[str, Any]]:
    path = tmp_path / "teaching.db"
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
    monkeypatch.setattr(course_profile_query, "SessionLocal", session_factory)
    monkeypatch.setattr(knowledge_graph_query, "SessionLocal", session_factory)
    monkeypatch.setattr(learning_evidence_query, "SessionLocal", session_factory)
    client = TestClient(app)
    try:
        yield {"client": client, "session_factory": session_factory, **ids}
    finally:
        app.dependency_overrides.clear()
        asyncio.run(engine.dispose())


def _login(client: TestClient, email: str) -> None:
    response = client.post(
        "/api/auth/login", json={"email": email, "password": PASSWORD}
    )
    assert response.status_code == 200, response.text


def _run(coro):
    return asyncio.run(coro)


@contextmanager
def _runtime(conversation_id: str | None) -> Iterator[None]:
    token = agent_tool_runtime.set(
        AgentToolRuntime(
            conversation_id=conversation_id, task_id="task-teaching", agent_id="mia"
        )
    )
    try:
        yield
    finally:
        agent_tool_runtime.reset(token)


def test_profile_completeness_and_manual_update(teaching_env) -> None:
    client = teaching_env["client"]
    cc_id = teaching_env["micro_cc_id"]
    _login(client, "teacher@teach.test")
    current = client.get(f"/api/course-profiles/by-curriculum-course/{cc_id}")
    assert current.status_code == 200, current.text
    payload = current.json()
    assert payload["completeness"] == round(2 / 9, 3)
    assert payload["limited_profile"] is True
    assert "positioning" in payload["missing_fields"]
    assert payload["warnings"] == []

    updated = client.put(
        f"/api/course-profiles/by-curriculum-course/{cc_id}",
        json={
            "positioning": "经济学入门核心课程",
            "objectives": ["理解需求与供给", "能解释市场均衡"],
            "key_points": ["需求曲线"],
            "difficult_points": ["需求与需求量的区别"],
            "teaching_methods": ["案例教学"],
            "assessment_methods": ["闭卷测验"],
            "status": "approved",
        },
    )
    assert updated.status_code == 200, updated.text
    assert updated.json()["completeness"] > payload["completeness"]
    assert updated.json()["status"] == "approved"

    client.post("/api/auth/logout")
    _login(client, "student1@teach.test")
    forbidden = client.put(
        f"/api/course-profiles/by-curriculum-course/{cc_id}",
        json={"positioning": "学生不应修改"},
    )
    assert forbidden.status_code == 403


def test_import_curriculum_binds_course_and_creates_profiles(teaching_env) -> None:
    client = teaching_env["client"]
    _login(client, "admin@teach.test")
    response = client.post(
        f"/api/admin/knowledge/sources/import-curriculum/{teaching_env['import_version_id']}"
    )
    assert response.status_code == 200, response.text
    source = response.json()
    assert source["point_count"] == 2

    profiles = client.get(
        "/api/course-profiles",
        params={"curriculum_version_id": teaching_env["import_version_id"]},
    )
    assert profiles.status_code == 200, profiles.text
    assert len(profiles.json()) == 2

    async def _check():
        async with teaching_env["session_factory"]() as session:
            rows = list(
                (
                    await session.execute(
                        select(KnowledgePoint).where(
                            KnowledgePoint.name == "导入课程甲"
                        )
                    )
                )
                .scalars()
                .all()
            )
            matched = await learning_service._match_knowledge_point(
                session, teaching_env["import_offering_id"], "老师，导入课程甲讲什么？"
            )
            return rows, matched

    rows, matched = _run(_check())
    assert rows and rows[0].course_id == teaching_env["import_offering_id"]
    assert matched is not None and matched[1] == "导入课程甲"


def test_graph_excludes_candidate_and_supports_cross_course(teaching_env) -> None:
    client = teaching_env["client"]
    _login(client, "student1@teach.test")
    graph = client.get(
        f"/api/knowledge/points/{teaching_env['p_derivative_id']}/graph"
    )
    assert graph.status_code == 200, graph.text
    payload = graph.json()
    names = [item["point"]["name"] for item in payload["prerequisites"]]
    assert "极限" in names
    assert "需求与需求量" not in names
    assert payload["candidates"] == []

    with_candidate = client.get(
        f"/api/knowledge/points/{teaching_env['p_derivative_id']}/graph",
        params={"include_candidate": True},
    )
    assert with_candidate.status_code == 403

    related = client.get(
        f"/api/knowledge/points/{teaching_env['p_micro_id']}/graph"
    )
    assert related.status_code == 200
    assert any(
        item["point"]["name"] == "消费者行为" and item["cross_course"]
        for item in related.json()["related"]
    )


def test_course_prerequisites_hide_unreviewed(teaching_env) -> None:
    client = teaching_env["client"]
    _login(client, "student1@teach.test")
    approved = client.get(
        f"/api/knowledge/course-prerequisites/{teaching_env['micro_cc_id']}"
    )
    assert approved.status_code == 200, approved.text
    payload = approved.json()
    assert [item["name"] for item in payload["prerequisites"]] == ["高等数学"]
    assert payload["prerequisites"][0]["status"] == "approved"

    # 市场营销 → 微观经济学的先修关系仍是 candidate：学生视图不返回
    hidden = client.get(
        f"/api/knowledge/course-prerequisites/{teaching_env['marketing_cc_id']}"
    )
    assert hidden.status_code == 200, hidden.text
    assert hidden.json()["prerequisites"] == []

    client.post("/api/auth/logout")
    _login(client, "admin@teach.test")
    all_rows = client.get(
        f"/api/knowledge/course-prerequisites/{teaching_env['marketing_cc_id']}",
        params={"include_candidate": True},
    )
    assert all_rows.status_code == 200, all_rows.text
    assert [item["name"] for item in all_rows.json()["prerequisites"]] == ["微观经济学"]
    assert all_rows.json()["prerequisites"][0]["status"] == "candidate"


def test_evidence_mastery_contacted_no_evidence_and_struggling(teaching_env) -> None:
    async def _collect(student_id: str, course_id: str, point_id: str):
        async with teaching_env["session_factory"]() as session:
            return await learning_evidence_service.collect_evidence(
                session,
                student_id=student_id,
                course_id=course_id,
                point_ids=[point_id],
            )

    # 1. 已修读先修课程（高数）且有掌握证据
    mastery = _run(
        _collect(
            teaching_env["student1_id"],
            teaching_env["calculus_course_id"],
            teaching_env["p_limit_id"],
        )
    )
    verdict = mastery["summary"]["points"][0]
    assert verdict["verdict"] == "mastery_evidence"
    assert verdict["correct_count"] == 1

    # 2. 已修读微观但第二个学生没有客观证据，只有一次提问
    contacted = _run(
        _collect(
            teaching_env["student2_id"],
            teaching_env["micro_course_id"],
            teaching_env["p_derivative_id"],
        )
    )
    assert contacted["summary"]["points"][0]["verdict"] == "contacted_only"

    # 3. 未修读先修课程（学生2不在高数课程/无事件）→ 无证据
    none = _run(
        _collect(
            teaching_env["student2_id"],
            teaching_env["calculus_course_id"],
            teaching_env["p_limit_id"],
        )
    )
    assert none["summary"]["points"] == []
    assert none["summary"]["overall_verdict"] == "no_evidence"

    # 4. 知识点存在明确困难：两次错误 → struggling
    struggling = _run(
        _collect(
            teaching_env["student1_id"],
            teaching_env["micro_course_id"],
            teaching_env["p_derivative_id"],
        )
    )
    item = struggling["summary"]["points"][0]
    assert item["verdict"] == "struggling"
    assert item["incorrect_count"] == 2


def test_evidence_permission_and_access_log(teaching_env) -> None:
    client = teaching_env["client"]
    _login(client, "student1@teach.test")
    own = client.get(
        "/api/teaching/evidence",
        params={
            "course_id": teaching_env["micro_course_id"],
            "student_id": teaching_env["student1_id"],
        },
    )
    assert own.status_code == 200, own.text
    assert own.json()["scope"] == "self"

    other = client.get(
        "/api/teaching/evidence",
        params={
            "course_id": teaching_env["micro_course_id"],
            "student_id": teaching_env["student2_id"],
        },
    )
    assert other.status_code == 403

    client.post("/api/auth/logout")
    _login(client, "teacher@teach.test")
    teacher_view = client.get(
        "/api/teaching/evidence",
        params={
            "course_id": teaching_env["micro_course_id"],
            "student_id": teaching_env["student2_id"],
        },
    )
    assert teacher_view.status_code == 200, teacher_view.text
    assert teacher_view.json()["scope"] == "class"

    client.post("/api/auth/logout")
    _login(client, "other@teach.test")
    denied = client.get(
        "/api/teaching/evidence",
        params={
            "course_id": teaching_env["micro_course_id"],
            "student_id": teaching_env["student2_id"],
        },
    )
    assert denied.status_code == 403

    async def _audit_count():
        async with teaching_env["session_factory"]() as session:
            rows = list(
                (await session.execute(select(LearningAccessLog))).scalars().all()
            )
            return len(rows)

    assert _run(_audit_count()) >= 2


def test_teaching_context_assembles_with_prerequisite_evidence(teaching_env) -> None:
    async def _build(conversation_id: str):
        async with teaching_env["session_factory"]() as session:
            user = await session.get(User, teaching_env["student1_id"])
            conversation = await session.get(Conversation, conversation_id)
            return await teaching_context.build_teaching_context(
                session,
                user=user,
                conversation=conversation,
                question="导数的几何意义是什么？",
            )

    ctx = _run(_build(teaching_env["conversation_id"]))
    # 9. PPT 上下文缺失：不注入任何课件页码
    assert ctx.ppt is None
    assert any(item["name"] == "导数的几何意义" for item in ctx.knowledge_points)
    assert ctx.profile is not None
    assert ctx.profile["limited_profile"] is True
    # 先修知识点属于高数课程，其掌握证据被合并进当前上下文
    summary = {item["knowledge_point_name"]: item for item in ctx.evidence_summary["points"]}
    assert summary["极限"]["verdict"] == "mastery_evidence"
    assert summary["导数的几何意义"]["verdict"] == "struggling"
    assert ctx.experiences and ctx.experiences[0]["title"] == "用切线斜率讲导数"

    rendered = teaching_context.render_for_agent(ctx, "mia")
    assert "掌握" in rendered or "重复错误" in rendered
    brief = teaching_context.render_context_brief(ctx)
    assert brief["ppt_page"] is None

    # 7. 当前课程与培养方案版本不一致：返回真实警告，不自动修正
    mismatch = _run(_build(teaching_env["mismatch_conversation_id"]))
    assert "version_mismatch" in mismatch.warnings
    assert "curriculum_not_published" in mismatch.warnings


def test_preference_is_explicit_and_default_auto(teaching_env) -> None:
    client = teaching_env["client"]
    _login(client, "student1@teach.test")
    default = client.get(
        "/api/teaching/preferences",
        params={"course_id": teaching_env["micro_course_id"]},
    )
    assert default.status_code == 200
    assert default.json()["style"] == "auto"

    updated = client.put(
        "/api/teaching/preferences",
        json={
            "course_id": teaching_env["micro_course_id"],
            "style": "hint_first",
            "preferences": {"max_hint_lines": 2},
        },
    )
    assert updated.status_code == 200, updated.text
    assert updated.json()["style"] == "hint_first"
    assert updated.json()["label"] == "先给提示"

    saved = client.get(
        "/api/teaching/preferences",
        params={"course_id": teaching_env["micro_course_id"]},
    )
    assert saved.json()["style"] == "hint_first"


def test_mia_knowledge_tools_are_real_and_permission_scoped(teaching_env) -> None:
    with _runtime(teaching_env["conversation_id"]):
        profile = _run(course_profile_query._handler({}))
        assert profile["ok"] is True
        assert profile["completeness"] == round(2 / 9, 3)

        graph = _run(
            knowledge_graph_query._handler({"query": "导数的几何意义"})
        )
        assert graph["ok"] is True
        assert any(
            item.get("name") == "导数的几何意义" for item in graph["points"]
        )

        own = _run(learning_evidence_query._handler({}))
        assert own["ok"] is True
        assert own["summary"]["overall_verdict"] in {
            "struggling",
            "mastery_evidence",
        }

        denied = _run(
            learning_evidence_query._handler(
                {"student_id": teaching_env["student2_id"]}
            )
        )
        assert denied["ok"] is False
        assert denied["reason"] == "forbidden_scope"


def test_render_for_agents_is_differentiated_and_does_not_leak_others(
    teaching_env,
) -> None:
    async def _build():
        async with teaching_env["session_factory"]() as session:
            user = await session.get(User, teaching_env["student1_id"])
            conversation = await session.get(
                Conversation, teaching_env["conversation_id"]
            )
            return await teaching_context.build_teaching_context(
                session,
                user=user,
                conversation=conversation,
                question="导数的几何意义是什么？",
            )

    ctx = _run(_build())
    alex = teaching_context.render_for_agent(ctx, "alex")
    mia = teaching_context.render_for_agent(ctx, "mia")
    ethan = teaching_context.render_for_agent(ctx, "ethan")
    assert "切线的斜率" in alex
    assert "课程画像完整度" in mia
    assert "常见误区" in ethan
    assert teaching_env["student2_id"] not in alex + mia + ethan
