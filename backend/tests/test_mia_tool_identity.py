"""P1 回归：Mia 工具按当前发言用户取数，且学生只能查在课课程。"""

from __future__ import annotations

import uuid
from types import SimpleNamespace

import pytest
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

import app.models  # noqa: F401
from app.core.agent_context import AgentToolRuntime, agent_tool_runtime
from app.db.base import Base
from app.models import College, Course, CourseMember, Major, MessageLearningContext, School, TaskExecution, User
from app.models.conversation import Conversation
from app.security.passwords import hash_password
from app.security.roles import STUDENT, TEACHER
from app.tools.builtin import learning_evidence_query  # 先初始化 tools registry，避免循环导入
from app.services import mia_knowledge


def _uid() -> str:
    return str(uuid.uuid4())


@pytest.fixture()
def env(monkeypatch):
    async def _setup():
        engine = create_async_engine("sqlite+aiosqlite:///:memory:")
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
        maker = async_sessionmaker(engine, expire_on_commit=False)
        monkeypatch.setattr(learning_evidence_query, "SessionLocal", maker)
        async with maker() as s:
            school = School(name="身份校", code="ID-" + _uid()[:6]); s.add(school); await s.flush()
            college = College(school_id=school.id, name="学院"); s.add(college); await s.flush()
            major = Major(school_id=school.id, college_id=college.id, name="专业", duration_years=4); s.add(major); await s.flush()
            pwd = hash_password("Test@12345")
            def user(role, name):
                u = User(school_id=school.id, email=f"{name}_{_uid()[:6]}@x.com", password_hash=pwd, name=name, role=role, status="active")
                s.add(u); return u
            a, b, teacher = user(STUDENT, "a"), user(STUDENT, "b"), user(TEACHER, "t")
            await s.flush()
            c1 = Course(school_id=school.id, teacher_id=teacher.id, name="课程1", term="1", status="active"); s.add(c1); await s.flush()
            c2 = Course(school_id=school.id, teacher_id=teacher.id, name="课程2", term="2", status="active"); s.add(c2); await s.flush()
            # A 在 c1/c2 都在课；B 仅在 c1
            s.add_all([
                CourseMember(course_id=c1.id, user_id=a.id),
                CourseMember(course_id=c2.id, user_id=a.id),
                CourseMember(course_id=c1.id, user_id=b.id),
            ])
            await s.flush()
            # 会话创建者为 A，但当前发言任务属于 B
            conv = Conversation(title="共享会话", selected_agent_ids=["mia"], course_id=c1.id, created_by=a.id)
            s.add(conv); await s.flush()
            task = TaskExecution(conversation_id=conv.id, user_message_id=None,
                                 participating_agent_ids=["mia"], context_user_id=b.id, status="pending")
            s.add(task); await s.flush()
            await s.commit()
            yield maker, dict(school=school, a=a, b=b, teacher=teacher, c1=c1, c2=c2, conv=conv, task=task)
        await engine.dispose()
    return _setup


def _runtime(conversation_id, task_id):
    token = agent_tool_runtime.set(AgentToolRuntime(conversation_id=conversation_id, task_id=task_id, agent_id="mia"))
    return token


def _run(coro):
    import asyncio
    return asyncio.run(coro)


@pytest.mark.asyncio
async def test_resolve_current_user_prefers_task_speaker(env):
    async for maker, d in env():
        async with maker() as s:
            tok = _runtime(d["conv"].id, d["task"].id)
            try:
                user = await mia_knowledge.resolve_current_user(s, d["conv"].id)
                assert user.id == d["b"].id, "应按当前发言用户(B)取数，而非会话创建者(A)"
            finally:
                agent_tool_runtime.reset(tok)


@pytest.mark.asyncio
async def test_student_cannot_query_non_member_course(env):
    async for maker, d in env():
        # 当前发言用户 B，查询 c2（B 非成员）
        tok = _runtime(d["conv"].id, d["task"].id)
        try:
            out = await learning_evidence_query._handler({"course_id": d["c2"].id})
            assert out["ok"] is False
            assert out["reason"] == "not_member"
        finally:
            agent_tool_runtime.reset(tok)


@pytest.mark.asyncio
async def test_student_can_query_member_course(env):
    async for maker, d in env():
        tok = _runtime(d["conv"].id, d["task"].id)
        try:
            out = await learning_evidence_query._handler({"course_id": d["c1"].id})
            assert out["ok"] is True
            assert out["caller"]["user_id"] == d["b"].id
        finally:
            agent_tool_runtime.reset(tok)
