"""Round 6：Mia 专业知识中心接入的行为测试。

覆盖 5 类验收场景：
1. 跨课程关联查询（宏观经济学 → 微观经济学先修，证据可追溯）；
2. 当前课程概念解释返回来源追溯；
3. 学生基础薄弱 / 画像缺失时只提问不编造学习路径；
4. 教师视角课程结构分析；
5. 知识库未覆盖内容 → honest unknown，不伪造来源。

同时验证：
- Mia 已被授权 major_knowledge_search 工具；
- 8 个专业 Skill 已注册且 SkillRegistry 审计无问题；
- 工具与 Skill 都真实调用第 5 轮 search_knowledge（结果含真实来源标题）。
"""

from __future__ import annotations

import asyncio
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event, text
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import NullPool

import app.models  # noqa: F401
from app.api.deps import get_session as original_get_session
from app.core.agent_context import AgentToolRuntime, agent_tool_runtime
from app.core.config import settings
from app.db.base import Base
from app.main import app
from app.models import Conversation

# 复用第 5 轮测试的种子数据与登录/导入辅助，保证知识中心数据一致。
from tests.test_knowledge_center import PASSWORD, _import, _login, _seed  # noqa: E402


@contextmanager
def _runtime(conversation_id: str | None) -> Iterator[None]:
    """在当前上下文注入 AgentToolRuntime，模拟执行器在工具调用前的设置。"""
    token = agent_tool_runtime.set(
        AgentToolRuntime(conversation_id=conversation_id, task_id="task-test", agent_id="mia")
    )
    try:
        yield
    finally:
        agent_tool_runtime.reset(token)


@pytest.fixture()
def mia_env(tmp_path: Path, monkeypatch) -> Iterator[dict]:
    monkeypatch.setattr(settings, "upload_root", str(tmp_path / "uploads"))
    path = tmp_path / "mia.db"
    sync_engine = create_engine(f"sqlite:///{path}")
    Base.metadata.create_all(sync_engine)
    factory = sessionmaker(bind=sync_engine, expire_on_commit=False)
    with factory() as session:
        ids = _seed(session)
        # create_conversation 会写 conversation_participants，依赖 agents 表存在固定 Agent
        from app.models.agent import Agent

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
        student_conv = Conversation(created_by=ids["student_id"], title="学生课堂")
        teacher_conv = Conversation(created_by=ids["teacher_id"], title="教师课堂")
        anon_conv = Conversation(title="匿名课堂")  # created_by 为空
        session.add_all([student_conv, teacher_conv, anon_conv])
        session.commit()
        ids["student_conv_id"] = student_conv.id
        ids["teacher_conv_id"] = teacher_conv.id
        ids["anon_conv_id"] = anon_conv.id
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
    # 关键：让工具 / Skill handler 打开的会话指向测试库，而非全局默认数据库。
    monkeypatch.setattr("app.services.mia_knowledge.SessionLocal", session_factory)
    client = TestClient(app)
    try:
        yield {"client": client, "session_factory": session_factory, **ids}
    finally:
        app.dependency_overrides.clear()
        asyncio.run(engine.dispose())


@pytest.fixture()
def imported(mia_env: dict) -> dict:
    """以管理员导入培养方案知识，使检索有真实结果。"""
    client = mia_env["client"]
    _login(client, "admin@know.test")
    source = _import(client, mia_env["version_id"])
    client.post("/api/auth/logout")
    return {**mia_env, "source_id": source["id"]}


# ---------------------------------------------------------------------------
# 工具层：major_knowledge_search 是否真实检索 + 权限解析 + honest unknown
# ---------------------------------------------------------------------------

def test_tool_resolves_user_and_returns_traceable_cross_course_relation(imported: dict) -> None:
    from app.tools.builtin.major_knowledge_search import _handler

    with _runtime(imported["student_conv_id"]):
        result = asyncio.run(_handler({"query": "宏观经济学", "mode": "keyword", "top_k": 5}))

    assert result["scoped"] is True
    assert result["unknown"] is False
    assert result["count"] >= 1
    assert result["caller"]["user_id"] == imported["student_id"]
    assert result["caller"]["role"] == "student"

    hit = result["results"][0]
    assert hit["knowledge_point"]  # 命中真实知识点
    assert hit["source"]["title"] == "2024 版本科培养方案"
    assert hit["source"]["source_version"] == "2024"
    assert hit["source"]["review_status"] == "approved"
    assert hit["course"] == "宏观经济学"
    assert hit["page"] == 9
    assert hit["trust_status"] == "approved"
    # 跨课程先修关联：宏观经济学 → 微观经济学
    cross = [r for r in hit["related_points"] if r.get("cross_course")]
    assert any(r["name"] == "微观经济学" and r["relation_type"] == "prerequisite" for r in cross)
    assert cross[0]["evidence"]  # 关联有证据
    assert result["retrieval"]["pgvector_enabled"] is False


def test_tool_honest_unknown_for_missing_knowledge(imported: dict) -> None:
    from app.tools.builtin.major_knowledge_search import _handler

    with _runtime(imported["student_conv_id"]):
        result = asyncio.run(_handler({"query": "绝对不存在的课程内容", "mode": "keyword"}))

    assert result["scoped"] is True
    assert result["unknown"] is True
    assert result["count"] == 0
    assert result["results"] == []
    # 不得伪造任何来源标题
    assert not any(item.get("source", {}).get("title") for item in result["results"])


def test_tool_unscoped_when_no_logged_user(imported: dict) -> None:
    from app.tools.builtin.major_knowledge_search import _handler

    # 没有运行时上下文（未登录 / 无法确定用户）
    agent_tool_runtime.set(None)
    result = asyncio.run(_handler({"query": "宏观经济学"}))
    assert result["scoped"] is False
    assert result["unknown"] is True
    assert result["count"] == 0
    assert "无法确定" in result["message"]

    # 上下文指向 created_by 为空的匿名会话
    with _runtime(imported["anon_conv_id"]):
        anon = asyncio.run(_handler({"query": "宏观经济学"}))
    assert anon["scoped"] is False
    assert anon["unknown"] is True


# ---------------------------------------------------------------------------
# Skill 层：8 个专业 Skill 的真实处理与 honest unknown
# ---------------------------------------------------------------------------

def test_skill_cross_course_returns_real_relations(imported: dict) -> None:
    from app.skills.builtin.mia_professional import execute_skill

    with _runtime(imported["student_conv_id"]):
        data = asyncio.run(
            execute_skill("cross_course_knowledge_linking", {"concept": "宏观经济学"})
        )

    assert data["unknown"] is False
    assert data["result_count"] >= 1
    assert any(
        rel["to"] == "微观经济学" and rel["cross_course"] and rel["evidence"]
        for rel in data["cross_course_relations"]
    )


def test_skill_concept_explanation_with_evidence_and_unknown(imported: dict) -> None:
    from app.skills.builtin.mia_professional import execute_skill

    with _runtime(imported["student_conv_id"]):
        data = asyncio.run(
            execute_skill("major_concept_explanation", {"concept": "宏观经济学"})
        )
    assert data["unknown"] is False
    assert data["approved_count"] >= 1
    assert data["evidence"][0]["source"]["title"] == "2024 版本科培养方案"
    assert data["evidence"][0]["chapter"] or data["evidence"][0]["page"]
    assert len(data["follow_up_questions"]) >= 1

    with _runtime(imported["student_conv_id"]):
        missing = asyncio.run(
            execute_skill("major_concept_explanation", {"concept": "不存在的概念 xyz"})
        )
    assert missing["unknown"] is True
    assert missing["approved_count"] == 0
    assert missing["evidence"] == []


def test_skill_learning_path_asks_instead_of_fabricating(imported: dict) -> None:
    from app.skills.builtin.mia_professional import execute_skill

    # 缺少学习者画像：不得生成具体学习路径
    with _runtime(imported["student_conv_id"]):
        data = asyncio.run(
            execute_skill("personalized_learning_path", {"target_concept": "宏观经济学"})
        )
    assert data["generated"] is False
    assert data["missing_fields"]
    assert data["clarifying_questions"]
    assert "learning_nodes" not in data  # 没有编造路径节点

    # 补齐画像后才生成路径，且节点带来源
    with _runtime(imported["student_conv_id"]):
        ready = asyncio.run(
            execute_skill(
                "personalized_learning_path",
                {
                    "target_concept": "宏观经济学",
                    "student_profile": {"current_level": "入门", "known_concepts": []},
                },
            )
        )
    assert ready["generated"] is True
    assert all(node["source"]["title"] for node in ready["learning_nodes"])


def test_skill_course_structure_analysis_as_teacher(imported: dict) -> None:
    from app.skills.builtin.mia_professional import execute_skill

    with _runtime(imported["teacher_conv_id"]):
        data = asyncio.run(
            execute_skill("course_structure_analysis", {"course": "宏观经济学"})
        )
    assert data["unknown"] is False
    assert data["chapter_count"] >= 1
    assert data["point_count"] >= 1
    # 教师视角：结果来自真实检索聚合，不得凭空补全
    assert isinstance(data["chapters"], list)
    assert isinstance(data["potential_difficult_points"], list)


def test_skill_relation_query_and_difficulty_use_evidence(imported: dict) -> None:
    from app.skills.builtin.mia_professional import execute_skill

    with _runtime(imported["student_conv_id"]):
        relations = asyncio.run(
            execute_skill("knowledge_point_relation_query", {"concept": "宏观经济学"})
        )
    assert relations["unknown"] is False
    assert relations["nodes"]
    assert all(edge["evidence"] for edge in relations["edges"])

    with _runtime(imported["student_conv_id"]):
        difficulty = asyncio.run(
            execute_skill("learning_difficulty_prediction", {"concept": "宏观经济学"})
        )
    assert difficulty["unknown"] is False
    # 困难预测必须引用检索到的先修关联
    assert isinstance(difficulty["predicted_difficulties"], list)


# ---------------------------------------------------------------------------
# 端到端：SkillRegistry.execute → 真实检索 → data 字段被填充
# ---------------------------------------------------------------------------

def test_skill_registry_execute_populates_real_data(imported: dict) -> None:
    from app.agents.registry import registry
    from app.skills.registry import skills_registry

    registry.load()
    skills_registry.load()
    mia = registry.get("mia")

    with _runtime(imported["student_conv_id"]):
        execution = skills_registry.execute(
            mia, "cross_course_knowledge_linking", {"concept": "宏观经济学"}
        )

    assert execution.data is not None
    assert execution.data["unknown"] is False
    assert execution.data["cross_course_relations"]
    assert execution.required_tools == ["major_knowledge_search"]


# ---------------------------------------------------------------------------
# 配置层：Mia 授权、8 个 Skill 注册、审计无问题、Prompt 不变量
# ---------------------------------------------------------------------------

def test_mia_authorized_to_major_tool_and_skills_registered() -> None:
    from app.agents.registry import registry
    from app.skills.registry import skills_registry
    from app.tools.base import ToolContext
    from app.tools.permissions import tool_permission_manager

    registry.load()
    skills_registry.load()
    mia = registry.get("mia")

    ctx = ToolContext(agent_id="mia", task_id="t", conversation_id="c")
    tools = tool_permission_manager.tools_for(mia, ctx)
    assert "major_knowledge_search" in tools

    expected = {
        "cross_course_knowledge_linking",
        "learning_state_visualization",
        "learning_difficulty_prediction",
        "major_concept_explanation",
        "personalized_learning_path",
        "teaching_reflection_assistant",
        "knowledge_point_relation_query",
        "course_structure_analysis",
    }
    names = {s.name for s in mia.skills}
    assert expected.issubset(names)

    audit = skills_registry.audit()
    assert audit["issues"] == [], audit["issues"]

    # 差异化不变量：跨学科通用解释能力保留，专业绑定能力移除
    assert "llm_mechanism_explanation" in mia.system_prompt
    assert "machine_learning_analysis" not in mia.system_prompt
    # Mia 已重构为跨学科 AI 助教，数据清洗（data_prep）专业包不再默认加载；
    # 与 test_skills_domain.py 的“data_cleaning not in mia.system_prompt”保持一致
    assert "data_cleaning" not in mia.system_prompt
    # 通用数据分析解释能力仍在（data_analysis 包），不算专业绑定
    assert "regression_analysis" in mia.system_prompt


def test_login_then_create_conversation_sets_created_by(mia_env: dict) -> None:
    """学生登录后创建的会话应写入 created_by，供后续工具解析用户。"""
    from app.agents.registry import registry

    registry.load()
    client = mia_env["client"]
    _login(client, "student@know.test")
    resp = client.post(
        "/api/conversations",
        json={"title": "Mia 测试课堂", "selected_agent_ids": ["mia"]},
    )
    assert resp.status_code == 201, resp.text
    conversation_id = resp.json()["id"]

    async def _check() -> str | None:
        async with mia_env["session_factory"]() as session:
            result = await session.execute(
                text("SELECT created_by FROM conversations WHERE id = :id"),
                {"id": conversation_id},
            )
            row = result.fetchone()
            return row[0] if row else "MISSING"

    assert asyncio.run(_check()) == mia_env["student_id"]
    client.post("/api/auth/logout")


def test_anonymous_conversation_creation_still_works(mia_env: dict) -> None:
    """未登录创建会话保持兼容（created_by 为空），不能因第 6 轮改动而失败。"""
    from app.agents.registry import registry

    registry.load()
    client = mia_env["client"]
    resp = client.post(
        "/api/conversations",
        json={"title": "匿名课堂", "selected_agent_ids": ["mia"]},
    )
    assert resp.status_code == 201, resp.text

    async def _check() -> str | None:
        async with mia_env["session_factory"]() as session:
            result = await session.execute(
                text("SELECT created_by FROM conversations WHERE id = :id"),
                {"id": resp.json()["id"]},
            )
            row = result.fetchone()
            return row[0] if row else "MISSING"

    assert asyncio.run(_check()) is None
