"""第七轮真实库侦察：只读统计，不写入任何数据。

在 backend 目录运行：
    .\.venv\Scripts\python.exe scripts\r7_recon.py
"""

from __future__ import annotations

import asyncio
import json
import os
import sys

sys.path.insert(0, os.getcwd())

from sqlalchemy import func, select

from app.db.session import SessionLocal
from app.models import (
    AgentMemory,
    Assessment,
    AssessmentResult,
    ClassroomSession,
    Conversation,
    Course,
    CourseMember,
    CourseProfile,
    CurriculumCourse,
    CurriculumPrerequisite,
    CurriculumVersion,
    EvaluationRecord,
    KnowledgeChapter,
    KnowledgeChunk,
    KnowledgeEvidence,
    KnowledgeLink,
    KnowledgePoint,
    KnowledgeSource,
    LearnerPreference,
    LearningEvent,
    Message,
    Presentation,
    School,
    Slide,
    TaskEvent,
    TaskExecution,
    TeachingExperience,
    User,
)


async def count(db, model, *where):
    stmt = select(func.count()).select_from(model)
    for clause in where:
        stmt = stmt.where(clause)
    return int((await db.execute(stmt)).scalar_one())


async def main() -> None:
    out: dict = {}
    async with SessionLocal() as db:
        users = (
            await db.execute(select(User.id, User.role, User.email, User.name, User.status))
        ).all()
        out["users"] = [
            {"id": r[0], "role": r[1], "email": r[2], "name": r[3], "status": r[4]}
            for r in users
        ]
        out["schools"] = [
            {"id": r[0], "name": r[1]}
            for r in (await db.execute(select(School.id, School.name))).all()
        ]
        courses = (
            await db.execute(
                select(Course.id, Course.name, Course.code, Course.status).order_by(Course.created_at)
            )
        ).all()
        out["courses"] = [
            {"id": r[0], "name": r[1], "code": r[2], "status": r[3]} for r in courses
        ]

        cid = courses[0][0] if courses else None
        out["counts"] = {
            "curriculum_versions": await count(db, CurriculumVersion),
            "curriculum_courses": await count(db, CurriculumCourse),
            "curriculum_prerequisites": await count(db, CurriculumPrerequisite),
            "knowledge_sources": await count(db, KnowledgeSource),
            "knowledge_sources_approved": await count(
                db, KnowledgeSource, KnowledgeSource.review_status == "approved"
            ),
            "knowledge_chapters": await count(db, KnowledgeChapter),
            "knowledge_points": await count(db, KnowledgePoint),
            "knowledge_points_published": await count(
                db, KnowledgePoint, KnowledgePoint.status.in_(["approved", "published"])
            ),
            "knowledge_links": await count(db, KnowledgeLink),
            "knowledge_chunks": await count(db, KnowledgeChunk),
            "course_profiles": await count(db, CourseProfile),
            "learner_preferences": await count(db, LearnerPreference),
            "knowledge_evidence": await count(db, KnowledgeEvidence),
            "learning_events": await count(db, LearningEvent),
            "assessments": await count(db, Assessment),
            "assessment_results": await count(db, AssessmentResult),
            "classroom_sessions": await count(db, ClassroomSession),
            "presentations": await count(db, Presentation),
            "slides": await count(db, Slide),
            "conversations": await count(db, Conversation),
            "messages": await count(db, Message),
            "task_executions": await count(db, TaskExecution),
            "task_events": await count(db, TaskEvent),
            "teaching_experiences": await count(db, TeachingExperience),
            "agent_memories": await count(db, AgentMemory),
            "evaluation_records": await count(db, EvaluationRecord),
            "course_members": await count(db, CourseMember),
        }
        if cid:
            out["counts"]["course_knowledge_points"] = await count(
                db, KnowledgePoint, KnowledgePoint.course_id == cid
            )
            out["counts"]["course_knowledge_sources"] = await count(
                db, KnowledgeSource, KnowledgeSource.course_id == cid
            )
            out["counts"]["course_presentations"] = await count(
                db, Presentation, Presentation.course_id == cid
            )
            out["counts"]["course_evidence"] = await count(
                db, KnowledgeEvidence, KnowledgeEvidence.course_id == cid
            )
            out["counts"]["course_learning_events"] = await count(
                db, LearningEvent, LearningEvent.course_id == cid
            )
            out["counts"]["course_members"] = await count(
                db, CourseMember, CourseMember.course_id == cid
            )
            profiles = (
                await db.execute(
                    select(
                        CourseProfile.status,
                        CourseProfile.completeness,
                        CourseProfile.course_type,
                    ).where(CourseProfile.course_id == cid)
                )
            ).all()
            out["course_profiles"] = [
                {"status": r[0], "completeness": r[1], "course_type": r[2]} for r in profiles
            ]
        # 知识点样例
        kps = (
            await db.execute(
                select(KnowledgePoint.name, KnowledgePoint.status, KnowledgePoint.course_id).limit(20)
            )
        ).all()
        out["knowledge_point_samples"] = [
            {"name": r[0], "status": r[1], "course_id": r[2]} for r in kps
        ]
        # 经验状态分布
        exp_status = (
            await db.execute(
                select(TeachingExperience.status, func.count()).group_by(TeachingExperience.status)
            )
        ).all()
        out["experience_status"] = {r[0]: int(r[1]) for r in exp_status}

    print(json.dumps(out, ensure_ascii=False, indent=2, default=str))


if __name__ == "__main__":
    if sys.platform == "win32":
        asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())
    asyncio.run(main())
