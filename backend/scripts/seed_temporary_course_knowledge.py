"""Seed synthetic course knowledge ONLY into a dedicated evaluation SQLite.

Initialize with init_eval_baseline_db.py first. No model calls, production
connections, real student records, page invention, or answer/score changes.
"""
from __future__ import annotations

import asyncio
import hashlib
import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATABASE_NAME = "round3_temp_knowledge_2026-12-07.sqlite3"
DB = ROOT / "data" / "r6_eval" / DATABASE_NAME
FIXTURE = ROOT / "evaluation" / "fixtures" / "temporary_course_knowledge_v1.json"
if not DB.is_file():
    raise SystemExit(f"先用 init_eval_baseline_db.py --database-name {DATABASE_NAME} 初始化独立评测库")
os.environ["DATABASE_URL"] = f"sqlite+aiosqlite:///{DB.as_posix()}"
os.environ["CHECKPOINTER_BACKEND"] = "sqlite"
sys.path.insert(0, str(ROOT))

from sqlalchemy import func, select
from app.db.session import SessionLocal, engine
from app.models import (College, Conversation, Course, CourseMember, CurriculumCourse,
    CurriculumPrerequisite, CurriculumVersion, KnowledgeChapter, KnowledgeChunk,
    KnowledgeLink, KnowledgePoint, KnowledgeSource, Major, User)
from app.core.agent_context import AgentToolRuntime, agent_tool_runtime
from app.tools.builtin import course_relation_query, exercise_generate, major_knowledge_search
from app.services.knowledge_search import search_knowledge


async def main():
    fixture = json.loads(FIXTURE.read_text(encoding="utf-8"))
    assert fixture["synthetic"] is True
    manifest = {"synthetic": True, "notice": fixture["notice"], "database": DATABASE_NAME,
        "fixture_version": fixture["fixture_version"],
        "fixture_sha256": hashlib.sha256(FIXTURE.read_bytes()).hexdigest(),
        "generated_at": datetime.now(timezone.utc).isoformat(), "sources": []}
    async with SessionLocal() as db:
        if (await db.scalar(select(func.count()).select_from(Course)) or
                await db.scalar(select(func.count()).select_from(KnowledgeSource))):
            raise SystemExit("专用库已有课程或资料；为保留结果，不覆盖或重置")
        student = (await db.execute(select(User).where(User.email == "eval-student@example.invalid"))).scalars().one()
        teacher = (await db.execute(select(User).where(User.email == "eval-teacher@example.invalid"))).scalars().one()
        college = College(id="r3tmp-college", school_id=student.school_id, name="SYNTHETIC 能力测试学院")
        db.add(college)
        await db.flush()
        major = Major(id="r3tmp-major", school_id=student.school_id, college_id=college.id,
                      name="SYNTHETIC 智能商务测试专业", code="R3-TEMP")
        db.add(major)
        await db.flush()
        student.major_id = teacher.major_id = major.id
        version = CurriculumVersion(id="r3tmp-version", school_id=student.school_id,
            major_id=major.id, version_code="SYNTHETIC-v1", title="SYNTHETIC 临时培养方案",
            status="published", parse_status="parsed", created_by=teacher.id,
            objectives="合成能力测试，不是真实学校方案或教师审核结果。")
        db.add(version)
        await db.flush()
        courses = {}
        for item in fixture["courses"]:
            key = item["key"]
            cc = CurriculumCourse(id="r3tmp-cc-" + key, curriculum_version_id=version.id,
                name=item["name"], category="discipline_basic", status="confirmed",
                source_evidence={"synthetic": True, "fixture": FIXTURE.name, "course_key": key})
            db.add(cc)
            await db.flush()
            course = Course(id="r3tmp-course-" + key, school_id=student.school_id, major_id=major.id,
                curriculum_version_id=version.id, curriculum_course_id=cc.id, teacher_id=teacher.id,
                name=item["name"], term="SYNTHETIC-2026", class_name="合成测试班",
                status="active", description=item["description"])
            db.add(course)
            await db.flush()
            db.add(CourseMember(course_id=course.id, user_id=student.id))
            courses[key] = course
        for index, item in enumerate(fixture["prerequisites"]):
            db.add(CurriculumPrerequisite(id=f"r3tmp-prereq-{index}",
                curriculum_course_id=courses[item["course"]].curriculum_course_id,
                prerequisite_course_id=courses[item["prerequisite"]].curriculum_course_id,
                source="manual", status="approved", evidence=item["evidence"],
                note="SYNTHETIC 技术夹具状态，不代表真人审核"))
        points = {}
        for item in fixture["lessons"]:
            key, course = item["key"], courses[item["course"]]
            curriculum = item.get("source_type") == "curriculum"
            source = KnowledgeSource(id="r3tmp-src-" + key, school_id=student.school_id,
                major_id=major.id, course_id=None if curriculum else course.id,
                curriculum_version_id=version.id if curriculum else None,
                title=item["title"], source_type=item.get("source_type", "course_material"),
                source_version="SYNTHETIC-v1", review_status="approved", uploaded_by=teacher.id)
            db.add(source)
            await db.flush()
            chapter = KnowledgeChapter(id="r3tmp-ch-" + key, source_id=source.id,
                course_id=None if curriculum else course.id, title=item["chapter"], ordinal=1)
            db.add(chapter)
            await db.flush()
            point = KnowledgePoint(id="r3tmp-kp-" + key, school_id=student.school_id,
                major_id=major.id, course_id=None if curriculum else course.id,
                curriculum_course_id=course.curriculum_course_id, source_id=source.id,
                chapter_id=chapter.id, name=item["point"], content=item["content"],
                status="approved", created_by=teacher.id)
            db.add(point)
            await db.flush()
            db.add(KnowledgeChunk(id="r3tmp-chunk-" + key, source_id=source.id,
                chapter_id=chapter.id, knowledge_point_id=point.id,
                course_id=None if curriculum else course.id, content=item["content"], chunk_index=0))
            points[key] = point
            manifest["sources"].append({"source_id": source.id, "point_id": point.id,
                "course_id": course.id, "lesson_key": key, "title": source.title, "page": None,
                "fixture_reference": f"{FIXTURE.name}#lessons/{key}",
                "content_sha256": hashlib.sha256(item["content"].encode()).hexdigest()})
        for index, (left, right, kind) in enumerate([
            ("database", "curriculum", "prerequisite"),
            ("prob-review", "curriculum", "prerequisite"),
            ("prob-review", "prob-binomial", "prerequisite"),
            ("elasticity", "elasticity-arc", "related"),
            ("elasticity", "elasticity-point", "related"),
            ("elasticity", "elasticity-revenue", "related"),
        ]):
            db.add(KnowledgeLink(id=f"r3tmp-link-{index}", from_point_id=points[left].id,
                to_point_id=points[right].id, relation_type=kind, status="approved",
                evidence="SYNTHETIC 临时课程资料与培养方案的教学组织关系，仅用于测试。",
                version="SYNTHETIC-v1"))
        await db.commit()

    probes = []
    async with SessionLocal() as db:
        student = await db.get(User, student.id)
        for key, query in [("business", "商务数据分析先修课程"),
                           ("probability", "概率论 随机变量与分布 复习"),
                           ("micro", "需求价格弹性 定义 计算 类型")]:
            course = courses[key]
            data = await search_knowledge(db, user=student, query=query, course_id=course.id)
            sources = await exercise_generate._search_sources(db, user=student, query=query, course_id=course.id)
            probe = {"course_id": course.id, "status": data["retrieval_status"],
                "count": data["count"], "coverage": data["coverage"],
                "source_ids": [hit["source"]["id"] for hit in data["results"]],
                "exercise_grounding_sources": len(sources)}
            assert data["count"] > 0 and sources, f"资料尚不能被实际检索使用：{key}"
            conv = Conversation(title="SYNTHETIC 临时库工具预检", created_by=student.id,
                                course_id=course.id, selected_agent_ids=["mia"])
            db.add(conv)
            await db.commit()
            token = agent_tool_runtime.set(AgentToolRuntime(conversation_id=conv.id, agent_id="mia"))
            try:
                tool_result = await major_knowledge_search._handler({"query": query, "course_id": course.id})
                assert tool_result["count"] > 0
                if key == "business":
                    relations = await course_relation_query._handler({"direction": "prerequisite"})
                    names = {item["name"] for item in relations["prerequisites"]}
                    assert names == {"数字经济数据库原理", "概率论与数理统计 B"}
                    probe["prerequisite_count"] = len(names)
            finally:
                agent_tool_runtime.reset(token)
            probes.append(probe)
    manifest["preflight"] = probes
    manifest["real_model_calls"] = 0
    output = DB.with_suffix(".manifest.json")
    with output.open("x", encoding="utf-8") as stream:
        json.dump(manifest, stream, ensure_ascii=False, indent=2)
    print(json.dumps({"database": DATABASE_NAME, "synthetic": True, "courses": len(courses),
        "sources": len(manifest["sources"]), "preflight": probes}, ensure_ascii=False))
    await engine.dispose()


if __name__ == "__main__":
    asyncio.run(main())
