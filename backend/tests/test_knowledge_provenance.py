"""Round 3: synthetic SQLite evidence and mocked Provider only; no paid calls."""
from __future__ import annotations

import asyncio
import json
from contextlib import contextmanager
from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import NullPool

from app.core.agent_context import AgentToolRuntime, agent_tool_runtime
from app.core.knowledge_trace import capture_knowledge_calls, record_retrieval, observe_model_input
from app.db.base import Base
from app.models import (Agent, College, Conversation, Course, CurriculumCourse, CurriculumVersion, EvaluationRecord, KnowledgeChapter,
    KnowledgeChunk, KnowledgeLink, KnowledgePoint, KnowledgeSource, Major, Message, School,
    TaskEvent, TaskExecution, ToolCall, User)
from app.models import CourseMember
from app.tools.base import ToolContext, ToolResult
from app.tools.builtin import knowledge_graph_query, major_knowledge_search
from app.tools.executor import ToolExecutor
from evaluation.provenance import audit_citations, inspect_citations
from tests.test_knowledge_center import _seed
from tests.test_model_deepseek_diagnostics import _provider, _response


@contextmanager
def runtime(conversation_id):
    token = agent_tool_runtime.set(AgentToolRuntime(conversation_id=conversation_id, agent_id="mia", task_id="r3-task"))
    try:
        yield
    finally:
        agent_tool_runtime.reset(token)


@pytest.fixture()
def evidence_env(tmp_path, monkeypatch):
    """All rows are synthetic; never import test answers into production knowledge."""
    path = tmp_path / "round3_synthetic.sqlite3"
    engine = create_engine(f"sqlite:///{path}")
    Base.metadata.create_all(engine)
    with sessionmaker(engine, expire_on_commit=False)() as db:
        ids = _seed(db)
        foreign_school = School(name="SYNTHETIC foreign school", code="R3-FOREIGN")
        db.add(foreign_school); db.flush()
        college = College(school_id=foreign_school.id, name="SYNTHETIC college")
        db.add(college); db.flush()
        major = Major(school_id=foreign_school.id, college_id=college.id, name="SYNTHETIC major")
        db.add(major); db.flush()
        teacher = User(school_id=foreign_school.id, major_id=major.id, name="SYNTHETIC teacher",
            email="r3-foreign@example.invalid", role="teacher", status="active")
        db.add(teacher); db.flush()
        version = CurriculumVersion(school_id=foreign_school.id, major_id=major.id,
            title="SYNTHETIC foreign curriculum", version_code="r3", status="published", created_by=teacher.id)
        db.add(version); db.flush()
        cc = CurriculumCourse(curriculum_version_id=version.id, name="SYNTHETIC foreign course", category="discipline_basic")
        db.add(cc); db.flush()
        foreign_course = Course(school_id=foreign_school.id, major_id=major.id,
            teacher_id=teacher.id, name="SYNTHETIC foreign course", curriculum_version_id=version.id,
            curriculum_course_id=cc.id, term="SYNTHETIC", class_name="SYNTHETIC")
        db.add(foreign_course); db.flush()
        for agent_id in ("alex", "mia", "ethan"):
            db.add(Agent(id=agent_id, name=agent_id, role="assistant", avatar_url="/synthetic.png",
                theme_color="#000000", short_description="SYNTHETIC"))
        for label, course_id, school_id, major_id, uploader in (
            ("visible", ids["course_id"], ids["school_id"], ids["major_id"], ids["teacher_id"]),
            ("unjoined", ids["other_course_id"], ids["school_id"], ids["major_id"], ids["teacher_id"]),
            ("foreign", foreign_course.id, foreign_school.id, major.id, teacher.id),
        ):
            source = KnowledgeSource(school_id=school_id, major_id=major_id, course_id=course_id,
                title="SYNTHETIC 教学资料 " + label, source_type="course_material", source_version="v1",
                review_status="approved", uploaded_by=uploader)
            db.add(source); db.flush()
            chapter = KnowledgeChapter(source_id=source.id, course_id=course_id, title="SYNTHETIC 弹性", ordinal=1)
            db.add(chapter); db.flush()
            point = KnowledgePoint(school_id=school_id, major_id=major_id, course_id=course_id,
                source_id=source.id, chapter_id=chapter.id, name="需求价格弹性", status="approved", source_page=5)
            db.add(point); db.flush()
            chunk = KnowledgeChunk(source_id=source.id, chapter_id=chapter.id, knowledge_point_id=point.id,
                course_id=course_id, content="SYNTHETIC 需求价格弹性描述价格变化与需求量变化的关系。", page=5)
            db.add(chunk); db.flush()
            ids[label + "_source"] = source.id
            ids[label + "_point"] = point.id
            ids[label + "_chunk"] = chunk.id
        for label in ("unjoined", "foreign"):
            db.add(KnowledgeLink(from_point_id=ids["visible_point"], to_point_id=ids[label + "_point"],
                relation_type="related", evidence="SYNTHETIC intentionally out-of-scope link", status="approved"))
        conv = Conversation(title="SYNTHETIC retrieval test", created_by=ids["student_id"],
            course_id=ids["course_id"], selected_agent_ids=["mia"])
        db.add(conv); db.flush()
        ids["conversation_id"] = conv.id
        db.commit()
    engine.dispose()
    async_engine = create_async_engine(f"sqlite+aiosqlite:///{path}", poolclass=NullPool)
    factory = async_sessionmaker(async_engine, expire_on_commit=False)
    monkeypatch.setattr("app.services.mia_knowledge.SessionLocal", factory)
    monkeypatch.setattr(knowledge_graph_query, "SessionLocal", factory)
    try:
        yield {**ids, "factory": factory}
    finally:
        asyncio.run(async_engine.dispose())


def run(coro):
    return asyncio.run(coro)


def test_visible_hit_preserves_ids_and_scope_counts(evidence_env):
    with runtime(evidence_env["conversation_id"]):
        result = run(major_knowledge_search._handler({"query": "需求价格弹性", "mode": "keyword"}))
    assert result["retrieval_status"] == "hit"
    assert result["coverage"]["eligible_sources_with_chunks"] == 1
    assert {h["source"]["id"] for h in result["results"]} == {evidence_env["visible_source"]}
    hit = result["results"][0]
    assert hit["chunk_id"] == evidence_env["visible_chunk"]
    assert hit["chapter_id"] and hit["knowledge_point_id"] == evidence_env["visible_point"]


def test_no_match_and_forbidden_course_are_distinct(evidence_env):
    with runtime(evidence_env["conversation_id"]):
        absent = run(major_knowledge_search._handler({"query": "绝对不存在的量子金融特殊术语", "mode": "keyword"}))
        denied = run(major_knowledge_search._handler({"query": "需求价格弹性", "course_id": evidence_env["other_course_id"]}))
        recovered = run(major_knowledge_search._handler({"query": "需求价格弹性", "course_id": evidence_env["course_id"]}))
    assert absent["retrieval_status"] == "no_match" and absent["coverage"]["eligible_chunks"] == 1
    assert denied["retrieval_status"] == "access_denied"
    assert recovered["retrieval_status"] == "hit"
    assert "foreign" not in json.dumps(recovered)


def test_graph_neighbor_scope_is_enforced(evidence_env):
    with runtime(evidence_env["conversation_id"]):
        result = run(knowledge_graph_query._handler({"point_id": evidence_env["visible_point"]}))
    assert result["unknown"] is False
    assert result["related"] == []
    assert evidence_env["foreign_point"] not in json.dumps(result)


def test_graph_explicit_course_must_match_point(evidence_env):
    with runtime(evidence_env["conversation_id"]):
        result = run(knowledge_graph_query._handler({"point_id": evidence_env["visible_point"],
            "course_id": evidence_env["other_course_id"]}))
    assert result["ok"] is False
    assert result["reason"] in {"course_forbidden", "point_course_mismatch"}


def test_visible_cross_course_relation_is_preserved_but_root_filter_is_enforced(evidence_env):
    async def enroll():
        async with evidence_env["factory"]() as db:
            db.add(CourseMember(course_id=evidence_env["other_course_id"], user_id=evidence_env["student_id"]))
            await db.commit()
    run(enroll())
    with runtime(evidence_env["conversation_id"]):
        graph = run(knowledge_graph_query._handler({"point_id": evidence_env["visible_point"]}))
        mismatch = run(knowledge_graph_query._handler({"point_id": evidence_env["visible_point"],
            "course_id": evidence_env["other_course_id"]}))
    assert len(graph["related"]) == 1
    assert graph["related"][0]["point"]["id"] == evidence_env["unjoined_point"]
    assert graph["related"][0]["cross_course"] is True
    assert mismatch["reason"] == "point_course_mismatch"


def test_threshold_miss_keeps_candidate_count_and_backend(evidence_env):
    with runtime(evidence_env["conversation_id"]):
        result = run(major_knowledge_search._handler({"query": "SYNTHETIC", "min_score": 1.0}))
    assert result["retrieval_status"] == "no_match"
    assert result["retrieval"]["candidate_count"] == 1
    assert result["retrieval"]["keyword_backend"] == "ilike+python_bm25_fallback"
    assert result["retrieval"]["candidates_truncated"] is False


def trace_for(data, *, name="major_knowledge_search", ok=True, error_type=None):
    return record_retrieval(name=name, arguments={"query": "private query"}, result=ToolResult(ok=ok,
        result=data, error_type=error_type, duration_ms=3), task_id="r3-task", call_id="tool-1", agent_id="mia")


def hit(source="s1", chunk="c1", **kwargs):
    return {"chunk_id": chunk, "source": {"id": source, "title": "SYNTHETIC material", **kwargs},
            "snippet": "private teaching content", "page": 5}


def test_mock_provider_observes_actual_input_without_changing_payload():
    async def exercise():
        provider = _provider()
        create = AsyncMock(return_value=_response())
        provider.client.chat.completions.create = create
        result = ToolResult(ok=True, result={"results": [hit()]})
        messages = [{"role": "tool", "tool_call_id": "tool-1", "content": json.dumps(result.to_payload(), ensure_ascii=False)}]
        with capture_knowledge_calls() as capture:
            trace_for(result.result)
            await provider.complete(messages)
            assert create.await_args.kwargs["messages"] == messages
            return capture.calls
    traces = run(exercise())
    assert traces[0]["model_inputs"][0]["complete_evidence_ids"] == ["chunk:c1"]
    audit = audit_citations([{"content": "答案见 [source:s1] 第5页"}], traces,
        source_existence={"s1": "exists_in_visible_scope"})
    assert audit["citations"][0]["issues"] == []
    assert audit["verification_status"] == "not_established"


def test_truncated_result_identifier_does_not_prove_complete_delivery():
    with capture_knowledge_calls() as capture:
        trace_for({"results": [hit()]})
        observe_model_input([{"role": "tool", "tool_call_id": "tool-1", "content": '{"chunk_id": "c1", "snippet":'}], call_id="model-1")
    observed = capture.calls[0]["model_inputs"][0]
    assert observed["complete_evidence_ids"] == []
    assert observed["identifier_only_evidence_ids"] == ["chunk:c1"]
    audit = audit_citations([{"content": "见 [chunk:c1]"}], capture.calls)
    assert "complete_evidence_delivery_unconfirmed" in audit["citations"][0]["issues"]


def test_no_explicit_citation_is_unknown_adoption():
    trace = trace_for({"results": [hit()]})
    audit = audit_citations([{"content": "弹性描述变化关系。"}], [trace])
    assert audit["citation_presence"] == "none_detected"
    assert audit["adoption"] == "无法确认"


def test_nonexistent_source_and_page_mismatch_require_review():
    trace = trace_for({"results": [hit()]})
    audit = audit_citations([{"content": "见 [source:invented]，另见 [source:s1] 第99页"}], [trace],
        source_existence={"invented": "not_found_in_visible_scope", "s1": "exists_in_visible_scope"})
    assert "source_not_found_in_visible_scope" in audit["citations"][0]["issues"]
    assert "not_in_returned_evidence" in audit["citations"][0]["issues"]
    assert "page_mismatch" in audit["citations"][1]["issues"]
    assert audit["content_alignment"] == "待专业人员复核"


def test_reported_conflicts_and_versions_never_become_verified():
    for data, expected in [({"results": [hit()], "conflicts": ["SYNTHETIC opposing conclusions"]}, "reported_conflict"),
        ({"results": [hit(source_version="v1"), hit("s2", "c2", source_version="v2")]}, "multiple_versions_requires_review")]:
        trace = trace_for(data)
        audit = audit_citations([{"content": "知识库已核实，见 [source:s1]"}], [trace])
        assert audit["conflict_status"] == expected
        assert audit["verification_status"] == "not_established"


def test_missing_source_attributes_are_not_invented():
    trace = trace_for({"results": [{"chunk_id": "c1", "source": {"id": "s1"}, "snippet": "SYNTHETIC"}]})
    evidence = trace["evidence"][0]
    assert evidence["page"] is None and evidence["source_version"] is None and evidence["review_status"] is None
    assert set(evidence["missing_attributes"]) == {"source_version", "review_status", "page"}


def test_tool_failure_is_not_no_match_and_diagnostics_have_no_raw_text():
    failed = trace_for({}, ok=False, error_type="timeout")
    empty = trace_for({"unknown": True, "results": []})
    assert failed["status"] == "tool_failed" and empty["status"] == "no_match"
    trace = trace_for({"query": "student@example.com sk-secret", "caller": {"user_id": "private-user"},
        "results": [hit()], "message": "Authorization: Bearer secret"})
    serialized = json.dumps(trace)
    for private in ("student@example.com", "sk-secret", "private-user", "Authorization", "private teaching content", "private query"):
        assert private not in serialized


def test_existing_source_not_returned_and_foreign_source_not_disclosed(evidence_env):
    async def exercise():
        async with evidence_env["factory"]() as db:
            user = await db.get(User, evidence_env["student_id"])
            return await inspect_citations(db, user=user, traces=[], messages=[{"content":
                "[source:" + evidence_env["visible_source"] + "] [source:" + evidence_env["foreign_source"] + "]"}])
    refs = run(exercise())["citations"]
    assert refs[0]["source_existence"] == "exists_in_visible_scope"
    assert "not_in_returned_evidence" in refs[0]["issues"]
    assert refs[1]["source_existence"] == "not_found_in_visible_scope"


def test_executor_failure_logs_and_events_are_redacted(evidence_env, monkeypatch, caplog):
    from app.events import broker
    import app.tools.executor as executor_module
    factory = evidence_env["factory"]
    monkeypatch.setattr(executor_module, "SessionLocal", factory)
    monkeypatch.setattr(broker, "SessionLocal", factory)
    monkeypatch.setattr(broker.event_broker, "_backend", broker.InProcessEventBackend())
    secret = "sk-SYNTHETIC-secret-student@example.invalid"
    async def fail(arguments):
        raise RuntimeError("Authorization: Bearer " + secret)
    tool = major_knowledge_search.build_tool()
    tool.handler = fail
    tool.max_retries = 0
    async def exercise():
        with capture_knowledge_calls() as capture:
            result = await ToolExecutor().execute(name=tool.name, arguments={"query": secret}, tool=tool,
                context=ToolContext(agent_id="mia", task_id=None, conversation_id=evidence_env["conversation_id"],
                                    max_calls={tool.name: 1}), task_id=None,
                conversation_id=evidence_env["conversation_id"], call_id="tool-sensitive")
        async with factory() as db:
            logs = list((await db.execute(select(ToolCall))).scalars())
            events = list((await db.execute(select(TaskEvent))).scalars())
        return result, capture.calls, logs, events
    result, traces, logs, events = run(exercise())
    assert not result.ok and traces[0]["status"] == "tool_failed"
    persisted = json.dumps([[(log.arguments, log.result, log.error) for log in logs],
                            [event.payload for event in events]], ensure_ascii=False)
    assert secret not in persisted and "Authorization" not in persisted
    assert secret not in caplog.text


def test_harness_persists_chain_and_citation_audit_without_paid_calls(evidence_env, monkeypatch):
    from app.events import broker
    from app.services import task_service
    from evaluation import runner
    from evaluation.loader import load_all_cases
    factory = evidence_env["factory"]
    for module in (runner, task_service, broker, __import__("app.tools.executor", fromlist=["SessionLocal"])):
        monkeypatch.setattr(module, "SessionLocal", factory)
    monkeypatch.setattr(broker.event_broker, "_backend", broker.InProcessEventBackend())
    monkeypatch.setattr(runner, "blocked_reason", lambda *args: None)
    monkeypatch.setattr(runner, "run_rules", Mock(return_value={"total_score": 100, "passed": True, "failure_labels": []}))
    monkeypatch.setattr(runner, "_load_context", AsyncMock(return_value=runner.HarnessContext(
        evidence_env["school_id"], evidence_env["student_id"], evidence_env["teacher_id"], evidence_env["course_id"], "宏观经济学")))

    async def inner(task_id, resume=False):
        async with factory() as db:
            task = await db.get(TaskExecution, task_id)
            conv_id = task.conversation_id
        tool = major_knowledge_search.build_tool()
        context = ToolContext(agent_id="mia", task_id=task_id, conversation_id=conv_id, max_calls={tool.name: 2})
        result = await ToolExecutor().execute(name=tool.name, arguments={"query": "需求价格弹性"}, tool=tool,
            context=context, task_id=task_id, conversation_id=conv_id, call_id="tool-1")
        provider = _provider()
        provider.client.chat.completions.create = AsyncMock(return_value=_response())
        await provider.complete([{"role": "tool", "tool_call_id": "tool-1", "content": json.dumps(result.to_payload(), ensure_ascii=False)}])
        async with factory() as db:
            task = await db.get(TaskExecution, task_id)
            task.status = "completed"
            task.finished_at = datetime.now(timezone.utc)
            db.add(Message(conversation_id=conv_id, sender_type="agent", sender_agent_id="mia",
                content="SYNTHETIC 示例引用 [source:" + evidence_env["visible_source"] + "] 第5页"))
            await db.commit()
    monkeypatch.setattr(task_service, "_run_task_with_diagnostics", inner)
    case = next(c for c in load_all_cases() if c["case_id"] == "PK-002")
    async def exercise():
        result = await runner.run_case(case, runner.RunOptions(mode="real", judge=False, keep_data=True))
        async with factory() as db:
            row = await db.get(EvaluationRecord, result["evaluation_id"])
            logs = list((await db.execute(select(ToolCall))).scalars())
            events = list((await db.execute(select(TaskEvent))).scalars())
        return result, row, logs, events
    result, row, logs, events = run(exercise())
    assert result["status"] == "completed"
    assert row.metrics["knowledge_trace"] == result["knowledge_trace"]
    assert row.metrics["citation_audit"] == result["citation_audit"]
    assert result["knowledge_trace"][0]["model_inputs"][0]["complete_evidence_ids"]
    assert result["citation_audit"]["citations"][0]["source_existence"] == "exists_in_visible_scope"
    assert "需求价格弹性" not in json.dumps([log.arguments for log in logs], ensure_ascii=False)
    assert "private teaching content" not in json.dumps([event.payload for event in events])
