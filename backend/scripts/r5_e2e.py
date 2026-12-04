"""第五轮真实端到端验证脚本。

运行前确保 PostgreSQL / Redis 已启动，且 backend/.env 配置了真实 DeepSeek key。
脚本只使用真实数据库、真实 Store / Checkpointer 与真实模型，不注入伪造状态。
所有测试数据使用 ``R5E2E-`` 前缀，运行结束后清理。
"""

from __future__ import annotations

import asyncio
import json
import os
import sys
import time
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, os.getcwd())

from sqlalchemy import delete, select

from app.agents.registry import registry
from app.core.agent_context import AgentToolRuntime, agent_tool_runtime
from app.core.config import settings
from app.db.session import SessionLocal
from app.memory.runtime import memory_runtime
from app.memory.student import student_memory_manager
from app.models import (
    CapabilityVersionSnapshot,
    Conversation,
    Course,
    EvaluationRecord,
    KnowledgePoint,
    Message,
    TaskEvent,
    TaskExecution,
    TeachingExperience,
    TeachingExperienceValidation,
    User,
)
from app.security.roles import STUDENT
from app.services import evaluation_service
from app.services import teaching_experience_service as experience_service
from app.services.task_service import create_task_and_message, run_task
from app.tools.builtin.answer_quality_check import _handler as answer_quality_check
from app.tools.builtin.course_relation_query import _handler as course_relation_query
from app.tools.builtin.exercise_generate import _handler as exercise_generate
from app.tools.builtin.learning_resource_query import _handler as learning_resource_query

PREFIX = "R5E2E-"
OUTPUT = Path("data/r5_e2e/summary.json")


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


async def _cleanup(conversation_id: str | None, memory_keys: list[str], student: dict | None):
    async with SessionLocal() as db:
        if conversation_id:
            await db.execute(delete(Conversation).where(Conversation.id == conversation_id))
        await db.execute(
            delete(EvaluationRecord).where(EvaluationRecord.case_id.like(f"{PREFIX}%"))
        )
        await db.execute(
            delete(CapabilityVersionSnapshot).where(
                CapabilityVersionSnapshot.label.like(f"{PREFIX}%")
            )
        )
        await db.execute(
            delete(TeachingExperienceValidation).where(
                TeachingExperienceValidation.case_id.like(f"{PREFIX}%")
            )
        )
        await db.execute(
            delete(TeachingExperience).where(TeachingExperience.title.like(f"{PREFIX}%"))
        )
        await db.commit()
    for key in memory_keys:
        try:
            await student_memory_manager.delete(
                school_id=student["school_id"],
                course_id=student["course_id"],
                student_id=student["student_id"],
                key=key,
            )
        except Exception:  # noqa: BLE001
            pass


async def main() -> None:
    started = time.perf_counter()
    registry.load()
    summary: dict = {
        "generated_at": _now(),
        "environment": {
            "database": "postgres" if not settings.is_sqlite else "sqlite",
            "model": settings.deepseek_model,
            "checkpointer_backend": settings.checkpointer_backend,
        },
        "prefix": PREFIX,
    }
    await memory_runtime.start()
    summary["memory_runtime"] = {
        "checkpointer": memory_runtime.checkpointer is not None,
        "store": memory_runtime.store is not None,
    }

    conversation = None
    context = None
    memory_keys: list[str] = []
    try:
        async with SessionLocal() as db:
            student = (
                await db.execute(
                    select(User)
                    .where(User.role == STUDENT, User.status == "active")
                    .order_by(User.created_at)
                )
            ).scalars().first()
            teacher = (
                await db.execute(
                    select(User)
                    .where(User.role == "teacher", User.status == "active")
                    .order_by(User.created_at)
                )
            ).scalars().first()
            if student is None or teacher is None:
                raise RuntimeError("真实库缺少学生或教师账号")
            course = (
                await db.execute(
                    select(Course)
                    .where(
                        Course.school_id == student.school_id,
                        Course.deleted_at.is_(None),
                    )
                    .order_by(Course.created_at)
                )
            ).scalars().first()
            if course is None:
                raise RuntimeError("真实库缺少可用课程")
            point = (
                await db.execute(
                    select(KnowledgePoint)
                    .where(
                        KnowledgePoint.curriculum_course_id
                        == course.curriculum_course_id,
                        KnowledgePoint.status == "approved",
                    )
                    .order_by(KnowledgePoint.name)
                )
            ).scalars().first()
            context = {
                "school_id": student.school_id,
                "course_id": course.id,
                "course_name": course.name,
                "student_id": student.id,
                "student_name": student.name,
                "teacher_id": teacher.id,
                "knowledge_point_id": point.id if point else None,
                "knowledge_point_name": point.name if point else None,
            }
            summary["context"] = context

            conversation = Conversation(
                title=f"{PREFIX}课堂-{int(time.time())}",
                course_id=course.id,
                created_by=student.id,
                selected_agent_ids=["alex", "mia", "ethan"],
                purpose="chat",
                topic=f"{PREFIX}topic",
            )
            db.add(conversation)
            await db.commit()
            await db.refresh(conversation)

        conversation_id = conversation.id
        runtime_token = agent_tool_runtime.set(
            AgentToolRuntime(
                conversation_id=conversation_id,
                task_id=f"{PREFIX}tools",
                agent_id="mia",
            )
        )
        try:
            summary["knowledge_tools"] = {
                "course_relation": await course_relation_query({"direction": "all"}),
                "resource_catalog": await learning_resource_query({"mode": "catalog"}),
                "resource_search": await learning_resource_query(
                    {"mode": "search", "query": "数据分析能力", "limit": 5}
                ),
            }
            if context["knowledge_point_id"]:
                summary["knowledge_tools"]["resource_point"] = await learning_resource_query(
                    {
                        "mode": "knowledge_point",
                        "knowledge_point_id": context["knowledge_point_id"],
                    }
                )

            exercise = await exercise_generate(
                {
                    "kind": "practice",
                    "topic": "数据分析能力",
                    "count": 1,
                    "include_answer": True,
                }
            )
            summary["exercise_generate"] = exercise

            answer_text = (
                exercise["items"][0]["question"]
                + "\n参考答案："
                + (exercise["items"][0].get("answer") or "")
                if exercise.get("items")
                else "数据分析能力是本专业的核心能力之一，需要掌握统计分析与建模方法。"
            )
            summary["quality_check_generated"] = await answer_quality_check(
                {"answer": answer_text, "checks": ["knowledge_citation", "artifact_required"]}
            )
            summary["quality_check_control_failure"] = await answer_quality_check(
                {
                    "answer": (
                        "数据分析能力主要依靠记忆软件按钮，不需要理解统计口径，"
                        "也不需要说明任何出处。"
                    ),
                    "checks": ["knowledge_citation"],
                }
            )
        finally:
            agent_tool_runtime.reset(runtime_token)

        # 学生个体记忆：真实 Store 写入、检索与跨学生隔离
        baseline = await student_memory_manager.list(
            school_id=context["school_id"],
            course_id=context["course_id"],
            student_id=context["student_id"],
        )
        baseline_keys = {row["key"] for row in baseline}
        memory = await student_memory_manager.add(
            school_id=context["school_id"],
            course_id=context["course_id"],
            student_id=context["student_id"],
            content=f"{PREFIX}该学生希望先看例题，再听定义讲解。",
            memory_type="preference",
            confidence=0.9,
            evidence=[{"type": "self_report", "ref": f"{PREFIX}msg-1", "quote": "真实测试记忆"}],
            source_conversation_id=conversation_id,
        )
        if memory:
            memory_keys.append(memory["key"])
        retrieved = await student_memory_manager.retrieve(
            school_id=context["school_id"],
            course_id=context["course_id"],
            student_id=context["student_id"],
            query="例题和定义应该先讲哪个",
        )
        isolated = await student_memory_manager.retrieve(
            school_id=context["school_id"],
            course_id=context["course_id"],
            student_id=context["teacher_id"],
            query="例题和定义应该先讲哪个",
        )
        after_memories = await student_memory_manager.list(
            school_id=context["school_id"],
            course_id=context["course_id"],
            student_id=context["student_id"],
        )
        memory_keys.extend(
            row["key"] for row in after_memories if row["key"] not in baseline_keys
        )
        summary["student_memory"] = {
            "created": bool(memory),
            "retrieved": [
                {"content": item["content"], "type": item["memory_type"]} for item in retrieved
            ],
            "isolated_other_user_count": len(isolated),
        }

        # 教学经验生命周期：candidate → validated → active → deprecated
        async with SessionLocal() as db:
            title = f"{PREFIX}经验-{int(time.time())}"
            experience = await experience_service.create_candidate(
                db,
                school_id=context["school_id"],
                course_id=context["course_id"],
                knowledge_point_id=context["knowledge_point_id"],
                title=title,
                content="先给真实课程资源，再让 Agent 解释；避免在没有资料时编造。",
                problem_pattern="资料不足但仍要求具体结论",
                possible_cause="课程资料未审核或检索未命中",
                trigger_conditions=[f"{PREFIX}资料不足"],
                recommended_strategies=["conceptual_explanation", "worked_example"],
                recommended_agents=["alex", "mia"],
                verification_method=f"{PREFIX}两个不同用例验证",
                evidence=f"{PREFIX}真实运行证据",
                confidence=0.8,
                created_by=context["teacher_id"],
                scope="knowledge_point",
                version="v1",
            )
            candidate_status = experience.status
            validated = await experience_service.validate_experience(
                db,
                experience_id=experience.id,
                reviewer_id=context["teacher_id"],
            )
            validated_status = validated.status
            first = await experience_service.record_validation(
                db,
                experience_id=experience.id,
                case_id=f"{PREFIX}case-1",
                passed=True,
                verified_by=context["teacher_id"],
            )
            duplicate = await experience_service.record_validation(
                db,
                experience_id=experience.id,
                case_id=f"{PREFIX}case-1",
                passed=True,
                verified_by=context["teacher_id"],
            )
            second = await experience_service.record_validation(
                db,
                experience_id=experience.id,
                case_id=f"{PREFIX}case-2",
                passed=True,
                verified_by=context["teacher_id"],
            )
            active = await experience_service.promote_to_active(
                db,
                experience_id=experience.id,
                reviewer_id=context["teacher_id"],
            )
            active_status = active.status
            retrieved_experiences = await experience_service.retrieve_for_context(
                db,
                school_id=context["school_id"],
                course_id=context["course_id"],
                point_ids=[context["knowledge_point_id"]]
                if context["knowledge_point_id"]
                else None,
            )
            deprecated = await experience_service.deprecate_experience(
                db,
                experience_id=experience.id,
                reason=f"{PREFIX}验证完成",
                reviewer_id=context["teacher_id"],
            )
            deprecated_status = deprecated.status
            after_deprecation = await experience_service.retrieve_for_context(
                db,
                school_id=context["school_id"],
                course_id=context["course_id"],
                point_ids=[context["knowledge_point_id"]]
                if context["knowledge_point_id"]
                else None,
            )
            summary["experience_lifecycle"] = {
                "id": experience.id,
                "candidate_status": candidate_status,
                "validated_status": validated_status,
                "first_validation_count": first["experience"]["validation_count"],
                "duplicate_created": duplicate["created"],
                "second_validation_count": second["experience"]["validation_count"],
                "active_status": active_status,
                "retrieved_before_deprecation": any(
                    item["id"] == experience.id for item in retrieved_experiences
                ),
                "deprecated_status": deprecated_status,
                "retrieved_after_deprecation": any(
                    item["id"] == experience.id for item in after_deprecation
                ),
            }

        # 版本快照 + 真实 Agent 任务 + 评估记录
        async with SessionLocal() as db:
            snapshot = await evaluation_service.create_version_snapshot(
                db,
                school_id=context["school_id"],
                label=f"{PREFIX}baseline-{int(time.time())}",
                test_set_version=f"{PREFIX}set-v1",
                created_by=context["teacher_id"],
            )
            summary["version_snapshot"] = {
                "id": snapshot.id,
                "hash": snapshot.snapshot_hash,
                "components": sorted((snapshot.payload or {}).get("component_hashes", {})),
                "prompt_versions": {
                    key: value["version"]
                    for key, value in (snapshot.payload or {}).get("prompts", {}).items()
                },
                "tool_count": len((snapshot.payload or {}).get("tools", {})),
            }

        question = (
            "请结合本课程的真实资料，说明商务数据分析中“数据分析能力”包含什么，"
            "并给出一个可执行的学习建议；如果使用工具，请说明来源。"
        )
        task_started = time.perf_counter()
        task, _user_message = await create_task_and_message(
            conversation, question, context_user_id=context["student_id"]
        )
        try:
            await asyncio.wait_for(run_task(task.id), timeout=240)
        except asyncio.TimeoutError:
            summary.setdefault("agent_task", {})["timeout"] = True
        task_elapsed = round(time.perf_counter() - task_started, 2)

        async with SessionLocal() as db:
            task = await db.get(TaskExecution, task.id)
            messages = list(
                (
                    await db.execute(
                        select(Message)
                        .where(Message.conversation_id == conversation_id)
                        .order_by(Message.created_at)
                    )
                )
                .scalars()
                .all()
            )
            agent_messages = [
                {
                    "agent_id": message.sender_agent_id,
                    "message_type": message.message_type,
                    "content": message.content,
                }
                for message in messages
                if message.sender_type == "agent"
            ]
            events = list(
                (
                    await db.execute(
                        select(TaskEvent).where(TaskEvent.task_id == task.id)
                    )
                )
                .scalars()
                .all()
            )
            event_counts = Counter(event.event_type for event in events)
            tool_names = []
            for event in events:
                payload = event.payload or {}
                if event.event_type.startswith("tool") or event.event_type == "agent_tool_call":
                    name = payload.get("tool") or payload.get("tool_name") or payload.get("name")
                    if name:
                        tool_names.append(str(name))
            final_answer = "\n".join(
                message["content"] for message in agent_messages if message["content"]
            )
            task_quality = await answer_quality_check(
                {"answer": final_answer or "无回答", "checks": ["knowledge_citation"]}
            )
            evaluation = await evaluation_service.create_evaluation(
                db,
                school_id=context["school_id"],
                course_id=context["course_id"],
                case_id=f"{PREFIX}task-{int(time.time())}",
                case_title=question[:80],
                source="e2e",
                task_id=task.id,
                conversation_id=conversation_id,
                status=task.status,
                quality_report=task.quality_report or task_quality["report"],
                plan=task.teaching_plan or {},
                messages=agent_messages,
                tool_calls=[],
                stop_reason=task.stop_reason,
                metrics={
                    "elapsed_seconds": task_elapsed,
                    "messages": len(agent_messages),
                    "model_calls": task.model_calls,
                    "prompt_tokens": task.prompt_tokens,
                    "completion_tokens": task.completion_tokens,
                },
                version_snapshot_id=snapshot.id,
                created_by=context["teacher_id"],
            )
            summary["agent_task"] = {
                "task_id": task.id,
                "status": task.status,
                "stop_reason": task.stop_reason,
                "elapsed_seconds": task_elapsed,
                "message_count": len(agent_messages),
                "agents": sorted(
                    {message["agent_id"] for message in agent_messages if message["agent_id"]}
                ),
                "event_counts": dict(sorted(event_counts.items())),
                "tool_names": sorted(set(tool_names)),
                "teaching_plan": {
                    "type": (task.teaching_plan or {}).get("problem_type"),
                    "depth": (task.teaching_plan or {}).get("depth"),
                    "agents": [
                        item.get("agent_id")
                        for item in (task.teaching_plan or {}).get("agents", [])
                    ],
                    "warnings": (task.teaching_plan or {}).get("warnings"),
                },
                "quality_issue_count": task_quality["issue_count"],
                "evaluation": evaluation_service.serialize_evaluation(evaluation),
            }

            failed_eval = await evaluation_service.create_evaluation(
                db,
                school_id=context["school_id"],
                course_id=context["course_id"],
                case_id=f"{PREFIX}failure-{int(time.time())}",
                case_title="受控失败样本：缺少来源",
                source="e2e",
                status="failed",
                quality_report=summary["quality_check_control_failure"]["report"],
                plan={"strategies": ["conceptual_explanation"], "agents": [{"agent_id": "mia"}]},
                messages=[
                    {
                        "agent_id": "mia",
                        "content": (
                            "数据分析能力主要依靠记忆软件按钮，不需要理解统计口径，"
                            "也不需要说明任何出处。"
                        ),
                    }
                ],
                version_snapshot_id=snapshot.id,
                created_by=context["teacher_id"],
            )
            candidate = await evaluation_service.create_candidate_from_evaluation(
                db, failed_eval, created_by=context["teacher_id"]
            )
            summary["failure_evaluation"] = {
                "evaluation": evaluation_service.serialize_evaluation(failed_eval),
                "candidate_experience_id": candidate.id if candidate else None,
                "candidate_status": candidate.status if candidate else None,
            }

            rollback = await evaluation_service.rollback_plan(
                db, snapshot_id=snapshot.id
            )
            summary["rollback_plan"] = {
                "auto_apply": rollback["auto_apply"],
                "requires_human_review": rollback["requires_human_review"],
                "has_prompt_content": bool(
                    rollback["components"]["prompts"]["alex"]["content"]
                ),
            }

            from app.memory.layers import evaluation_layer

            layer = await evaluation_layer(
                db, school_id=context["school_id"], course_id=context["course_id"]
            )
            summary["evaluation_layer"] = {
                "available": layer["available"],
                "count": layer["count"],
            }

        summary["elapsed_seconds"] = round(time.perf_counter() - started, 2)
        OUTPUT.parent.mkdir(parents=True, exist_ok=True)
        OUTPUT.write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
        print(json.dumps(summary, ensure_ascii=False, indent=2))
    finally:
        await _cleanup(
            conversation.id if conversation is not None else None,
            memory_keys,
            context
            if context
            else None,
        )
        await memory_runtime.stop()


if __name__ == "__main__":
    if sys.platform == "win32":
        asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())
    asyncio.run(main())
