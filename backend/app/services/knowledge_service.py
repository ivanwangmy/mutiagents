"""专业知识来源、结构、审核与培养方案导入。"""
from __future__ import annotations

import asyncio
import hashlib
import uuid
from pathlib import Path
from typing import Any

from sqlalchemy import delete, func, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.models import (
    Course,
    CurriculumCourse,
    CurriculumPrerequisite,
    CurriculumVersion,
    KnowledgeChapter,
    KnowledgeChunk,
    KnowledgeLink,
    KnowledgePoint,
    KnowledgeSource,
    Major,
    StoredFile,
    User,
)
from app.schemas.knowledge import (
    KnowledgePointCreateRequest,
    KnowledgePointUpdateRequest,
)
from app.security.timeutil import utcnow
from app.services.curriculum_parser import CATEGORY_LABELS, CurriculumParseError
from app.services import course_profile_service
from app.services.knowledge_parser import parse_material, split_chunks


class KnowledgeError(ValueError):
    pass


MIME_BY_EXTENSION = {
    "pdf": "application/pdf",
    "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    "xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    "txt": "text/plain; charset=utf-8",
    "md": "text/markdown; charset=utf-8",
}


def _point_payload(point: KnowledgePoint) -> dict[str, Any]:
    return {
        "id": point.id,
        "source_id": point.source_id,
        "chapter_id": point.chapter_id,
        "course_id": point.course_id,
        "curriculum_course_id": point.curriculum_course_id,
        "name": point.name,
        "definition": point.definition,
        "content": point.content,
        "formulas": point.formulas or [],
        "cases": point.cases or [],
        "misconceptions": point.misconceptions or [],
        "source_page": point.source_page,
        "difficulty": point.difficulty,
        "importance": point.importance,
        "cognitive_level": point.cognitive_level,
        "status": point.status,
    }


def _point_chunk_text(point: KnowledgePoint) -> str:
    parts = [f"知识点：{point.name}"]
    for label, value in (
        ("定义", point.definition),
        ("核心内容", point.content),
    ):
        if value and value.strip():
            parts.append(f"{label}：{value.strip()}")
    for label, values in (
        ("相关公式", point.formulas),
        ("典型案例", point.cases),
        ("常见误区", point.misconceptions),
    ):
        for value in values or []:
            if str(value).strip():
                parts.append(f"{label}：{str(value).strip()}")
    return "\n".join(parts)


def _curriculum_chunk_text(course: CurriculumCourse) -> str:
    parts = [f"课程名称：{course.name}"]
    if course.course_code:
        parts.append(f"课程编号：{course.course_code}")
    if course.category:
        parts.append(
            f"课程类别：{CATEGORY_LABELS.get(course.category, course.category)}"
        )
    if course.credits is not None:
        parts.append(f"学分：{course.credits}")
    if course.total_hours is not None:
        parts.append(f"总学时：{course.total_hours}")
    if course.suggested_term:
        parts.append(f"建议修读学期：{course.suggested_term}")
    if course.description:
        parts.append(f"课程简介：{course.description}")
    return "\n".join(parts)


async def source_payloads(
    db: AsyncSession, sources: list[KnowledgeSource]
) -> list[dict[str, Any]]:
    if not sources:
        return []
    major_ids = {item.major_id for item in sources}
    course_ids = {item.course_id for item in sources if item.course_id}
    file_ids = {item.file_id for item in sources if item.file_id}
    source_ids = [item.id for item in sources]
    majors = dict(
        (
            await db.execute(
                select(Major.id, Major.name).where(Major.id.in_(major_ids))
            )
        ).all()
    )
    courses = (
        dict(
            (
                await db.execute(
                    select(Course.id, Course.name).where(Course.id.in_(course_ids))
                )
            ).all()
        )
        if course_ids
        else {}
    )
    files = (
        dict(
            (
                await db.execute(
                    select(StoredFile.id, StoredFile.original_name).where(
                        StoredFile.id.in_(file_ids)
                    )
                )
            ).all()
        )
        if file_ids
        else {}
    )

    async def counts(model: Any) -> dict[str, int]:
        return {
            key: int(value)
            for key, value in (
                await db.execute(
                    select(model.source_id, func.count())
                    .where(model.source_id.in_(source_ids))
                    .group_by(model.source_id)
                )
            ).all()
        }

    chapter_counts = await counts(KnowledgeChapter)
    point_counts = await counts(KnowledgePoint)
    chunk_counts = await counts(KnowledgeChunk)
    return [
        {
            "id": item.id,
            "school_id": item.school_id,
            "major_id": item.major_id,
            "major_name": majors.get(item.major_id),
            "curriculum_version_id": item.curriculum_version_id,
            "course_id": item.course_id,
            "course_name": courses.get(item.course_id or ""),
            "file_id": item.file_id,
            "original_name": files.get(item.file_id or ""),
            "title": item.title,
            "source_type": item.source_type,
            "source_version": item.source_version,
            "review_status": item.review_status,
            "parse_status": item.parse_status,
            "parse_error": item.parse_error,
            "chapter_count": chapter_counts.get(item.id, 0),
            "point_count": point_counts.get(item.id, 0),
            "chunk_count": chunk_counts.get(item.id, 0),
            "created_at": item.created_at,
            "reviewed_at": item.reviewed_at,
        }
        for item in sources
    ]


async def source_detail(
    db: AsyncSession, source: KnowledgeSource
) -> dict[str, Any]:
    payload = (await source_payloads(db, [source]))[0]
    chapters = list(
        (
            (
                await db.execute(
                    select(KnowledgeChapter)
                    .where(KnowledgeChapter.source_id == source.id)
                    .order_by(KnowledgeChapter.ordinal)
                )
            )
            .scalars()
            .all()
        )
    )
    points = list(
        (
            (
                await db.execute(
                    select(KnowledgePoint)
                    .where(KnowledgePoint.source_id == source.id)
                    .order_by(KnowledgePoint.created_at)
                )
            )
            .scalars()
            .all()
        )
    )
    payload["chapters"] = [
        {
            "id": item.id,
            "source_id": item.source_id,
            "course_id": item.course_id,
            "title": item.title,
            "ordinal": item.ordinal,
            "page_from": item.page_from,
            "page_to": item.page_to,
        }
        for item in chapters
    ]
    payload["points"] = [_point_payload(item) for item in points]
    point_ids = [item.id for item in points]
    links = (
        list(
            (
                (
                    await db.execute(
                        select(KnowledgeLink).where(
                            or_(
                                KnowledgeLink.from_point_id.in_(point_ids),
                                KnowledgeLink.to_point_id.in_(point_ids),
                            )
                        )
                    )
                )
                .scalars()
                .all()
            )
        )
        if point_ids
        else []
    )
    names = {item.id: item.name for item in points}
    missing_ids = {
        value
        for link in links
        for value in (link.from_point_id, link.to_point_id)
        if value not in names
    }
    if missing_ids:
        names.update(
            dict(
                (
                    await db.execute(
                        select(KnowledgePoint.id, KnowledgePoint.name).where(
                            KnowledgePoint.id.in_(missing_ids)
                        )
                    )
                ).all()
            )
        )
    payload["links"] = [
        {
            "id": link.id,
            "from_point_id": link.from_point_id,
            "to_point_id": link.to_point_id,
            "from_point_name": names.get(link.from_point_id),
            "to_point_name": names.get(link.to_point_id),
            "relation_type": link.relation_type,
            "evidence": link.evidence,
            "status": link.status,
        }
        for link in links
    ]
    return payload


async def save_material(
    db: AsyncSession,
    *,
    user: User,
    major_id: str | None,
    course_id: str | None,
    title: str | None,
    source_type: str,
    source_version: str | None,
    filename: str,
    content: bytes,
) -> KnowledgeSource:
    if source_type == "curriculum":
        raise KnowledgeError("培养方案知识请使用已发布版本导入")
    safe_name = Path(filename or "material").name
    suffix = Path(safe_name).suffix.lower().lstrip(".")
    if suffix not in settings.knowledge_allowed_extension_set:
        allowed = "、".join(sorted(settings.knowledge_allowed_extension_set))
        raise KnowledgeError(f"仅支持 {allowed} 文件")
    if len(content) > settings.curriculum_max_upload_bytes:
        limit_mb = settings.curriculum_max_upload_bytes // (1024 * 1024)
        raise KnowledgeError(f"文件超过 {limit_mb} MB 上限")
    sections = parse_material(content, safe_name)

    course: Course | None = None
    if course_id:
        course = await db.get(Course, course_id)
        if course is None or course.deleted_at is not None:
            raise KnowledgeError("课程不存在")
        if user.role == "teacher" and course.teacher_id != user.id:
            raise KnowledgeError("只能给自己的课程上传资料")
        if course.school_id != user.school_id:
            raise KnowledgeError("课程不存在")
        major_id = course.major_id
    elif user.role == "teacher":
        raise KnowledgeError("教师上传资料必须选择自己负责的课程")
    if not major_id:
        raise KnowledgeError("请选择所属专业")
    major = await db.get(Major, major_id)
    if (
        major is None
        or major.deleted_at is not None
        or major.school_id != user.school_id
    ):
        raise KnowledgeError("专业不存在")

    relative_key = (
        f"knowledge/{user.school_id}/{major.id}/{uuid.uuid4().hex}.{suffix}"
    )
    path = settings.upload_root_path / relative_key
    path.parent.mkdir(parents=True, exist_ok=True)
    await asyncio.to_thread(path.write_bytes, content)
    record = StoredFile(
        school_id=user.school_id,
        course_id=course.id if course else None,
        owner_id=user.id,
        purpose="knowledge",
        original_name=safe_name[:255],
        storage_backend="local",
        storage_key=relative_key,
        mime=MIME_BY_EXTENSION.get(suffix, "application/octet-stream"),
        size_bytes=len(content),
        sha256=hashlib.sha256(content).hexdigest(),
        status="stored",
    )
    db.add(record)
    await db.flush()
    source = KnowledgeSource(
        school_id=user.school_id,
        major_id=major.id,
        course_id=course.id if course else None,
        file_id=record.id,
        title=((title or "").strip() or Path(safe_name).stem)[:200],
        source_type=source_type,
        source_version=(source_version or "").strip()[:40] or None,
        review_status="pending",
        parse_status="parsed",
        uploaded_by=user.id,
    )
    db.add(source)
    await db.flush()
    for ordinal, section in enumerate(sections, start=1):
        chapter = KnowledgeChapter(
            source_id=source.id,
            course_id=course.id if course else None,
            title=section.title,
            ordinal=ordinal,
            page_from=section.page_from,
            page_to=section.page_to,
        )
        db.add(chapter)
        await db.flush()
        for index, chunk_text in enumerate(split_chunks(section.text)):
            db.add(
                KnowledgeChunk(
                    source_id=source.id,
                    chapter_id=chapter.id,
                    course_id=course.id if course else None,
                    content=chunk_text,
                    page=section.page_from,
                    chunk_index=index,
                )
            )
    await db.commit()
    return source


async def import_curriculum(
    db: AsyncSession, *, version: CurriculumVersion, admin: User
) -> KnowledgeSource:
    if version.status != "published" or version.deleted_at is not None:
        raise KnowledgeError("只有已发布的培养方案可以导入专业知识中心")
    if version.school_id != admin.school_id:
        raise KnowledgeError("培养方案不存在")
    existing = (
        await db.execute(
            select(KnowledgeSource).where(
                KnowledgeSource.curriculum_version_id == version.id
            )
        )
    ).scalar_one_or_none()
    if existing is not None:
        return existing
    courses = list(
        (
            (
                await db.execute(
                    select(CurriculumCourse)
                    .where(CurriculumCourse.curriculum_version_id == version.id)
                    .order_by(CurriculumCourse.created_at, CurriculumCourse.name)
                )
            )
            .scalars()
            .all()
        )
    )
    if not courses or any(item.status != "confirmed" for item in courses):
        raise KnowledgeError("培养方案课程尚未全部确认，不能导入")
    # 课程知识点优先绑定已开课课程；未开课时保留 curriculum_course_id。
    offering_rows = (
        await db.execute(
            select(Course.curriculum_course_id, Course.id)
            .where(
                Course.curriculum_version_id == version.id,
                Course.curriculum_course_id.is_not(None),
                Course.deleted_at.is_(None),
            )
            .order_by(Course.created_at.asc())
        )
    ).all()
    offering_by_curriculum: dict[str, str] = {}
    for curriculum_course_id, offering_id in offering_rows:
        offering_by_curriculum.setdefault(curriculum_course_id, offering_id)
    now = utcnow()
    source = KnowledgeSource(
        school_id=version.school_id,
        major_id=version.major_id,
        curriculum_version_id=version.id,
        file_id=version.source_file_id,
        title=version.title,
        source_type="curriculum",
        source_version=version.version_code,
        review_status="approved",
        parse_status="parsed",
        reviewed_by=admin.id,
        reviewed_at=now,
        uploaded_by=admin.id,
    )
    db.add(source)
    await db.flush()
    ordinal = 0

    async def add_text_chapter(title: str, text: str) -> None:
        nonlocal ordinal
        ordinal += 1
        chapter = KnowledgeChapter(
            source_id=source.id, title=title, ordinal=ordinal
        )
        db.add(chapter)
        await db.flush()
        for index, chunk_text in enumerate(split_chunks(text)):
            db.add(
                KnowledgeChunk(
                    source_id=source.id,
                    chapter_id=chapter.id,
                    content=chunk_text,
                    chunk_index=index,
                )
            )

    if version.objectives:
        await add_text_chapter("培养目标", version.objectives)
    if version.graduation_requirements:
        await add_text_chapter("毕业要求", version.graduation_requirements)

    point_by_course: dict[str, KnowledgePoint] = {}
    for course in courses:
        ordinal += 1
        chapter = KnowledgeChapter(
            source_id=source.id, title=course.name, ordinal=ordinal
        )
        db.add(chapter)
        await db.flush()
        point = KnowledgePoint(
            school_id=version.school_id,
            major_id=version.major_id,
            course_id=offering_by_curriculum.get(course.id),
            curriculum_course_id=course.id,
            source_id=source.id,
            chapter_id=chapter.id,
            name=course.name,
            content=course.description,
            source_page=course.source_page,
            status="approved",
            created_by=admin.id,
            reviewed_by=admin.id,
            reviewed_at=now,
        )
        db.add(point)
        await db.flush()
        point_by_course[course.id] = point
        db.add(
            KnowledgeChunk(
                source_id=source.id,
                chapter_id=chapter.id,
                knowledge_point_id=point.id,
                content=_curriculum_chunk_text(course),
                page=course.source_page,
                chunk_index=0,
            )
        )

    course_ids = list(point_by_course)
    prerequisites = list(
        (
            (
                await db.execute(
                    select(CurriculumPrerequisite).where(
                        CurriculumPrerequisite.curriculum_course_id.in_(course_ids)
                    )
                )
            )
            .scalars()
            .all()
        )
    )
    for prerequisite in prerequisites:
        target = point_by_course.get(prerequisite.curriculum_course_id)
        foundation = point_by_course.get(prerequisite.prerequisite_course_id)
        if target is None or foundation is None:
            continue
        page = next(
            (
                item.source_page
                for item in courses
                if item.id == prerequisite.curriculum_course_id
            ),
            None,
        )
        location = f"，原件第 {page} 页" if page else ""
        evidence = (
            f"已发布培养方案《{version.title}》{location}："
            f"{prerequisite.note or '课程先修关系'}（{prerequisite.source}）"
        )
        # 已审核课程级先修才直接发布；未审核关系保持 candidate，不进入 Agent 事实上下文。
        approved = prerequisite.status == "approved"
        db.add(
            KnowledgeLink(
                from_point_id=foundation.id,
                to_point_id=target.id,
                relation_type="prerequisite",
                evidence=evidence,
                confidence=(
                    prerequisite.confidence
                    if prerequisite.confidence is not None
                    else (0.9 if prerequisite.source == "manual" else 0.6)
                ),
                scope="course",
                version=version.version_code,
                status="approved" if approved else "candidate",
                created_by=admin.id,
                reviewed_by=admin.id if approved else None,
                reviewed_at=now if approved else None,
            )
        )

    # 历史知识点回填：同一培养方案课程下未绑定开课的知识点补齐 course_id。
    for curriculum_course_id, offering_id in offering_by_curriculum.items():
        await db.execute(
            update(KnowledgePoint)
            .where(
                KnowledgePoint.curriculum_course_id == curriculum_course_id,
                KnowledgePoint.course_id.is_(None),
            )
            .values(course_id=offering_id)
        )

    # 为每门课程建立草稿画像：只写确定性推导字段，其余等待人工维护。
    for course in courses:
        await course_profile_service.ensure_profile(
            db, course=course, version=version
        )

    await db.commit()
    return source


async def review_source(
    db: AsyncSession, *, source: KnowledgeSource, status: str, admin: User
) -> KnowledgeSource:
    if status == "approved" and source.parse_status != "parsed":
        raise KnowledgeError("资料解析失败，不能审核通过")
    source.review_status = status
    source.reviewed_by = admin.id
    source.reviewed_at = utcnow()
    db.add(source)
    await db.commit()
    return source


async def create_point(
    db: AsyncSession, *, payload: KnowledgePointCreateRequest, user: User
) -> KnowledgePoint:
    source = await db.get(KnowledgeSource, payload.source_id)
    chapter = await db.get(KnowledgeChapter, payload.chapter_id)
    if (
        source is None
        or source.deleted_at is not None
        or source.school_id != user.school_id
        or chapter is None
        or chapter.source_id != source.id
    ):
        raise KnowledgeError("知识来源或章节不存在")
    point = KnowledgePoint(
        school_id=source.school_id,
        major_id=source.major_id,
        course_id=source.course_id,
        source_id=source.id,
        chapter_id=chapter.id,
        name=payload.name.strip(),
        definition=(payload.definition or "").strip() or None,
        content=(payload.content or "").strip() or None,
        formulas=payload.formulas,
        cases=payload.cases,
        misconceptions=payload.misconceptions,
        source_page=payload.source_page or chapter.page_from,
        difficulty=payload.difficulty,
        importance=payload.importance,
        cognitive_level=payload.cognitive_level,
        status="draft",
        created_by=user.id,
    )
    db.add(point)
    await db.commit()
    return point


async def update_point(
    db: AsyncSession,
    *,
    point: KnowledgePoint,
    payload: KnowledgePointUpdateRequest,
) -> KnowledgePoint:
    data = payload.model_dump(exclude_unset=True)
    for key, value in data.items():
        if key in {"name", "definition", "content"} and isinstance(value, str):
            value = value.strip() or None
        setattr(point, key, value)
    if not point.name:
        raise KnowledgeError("知识点名称不能为空")
    point.status = "draft"
    point.reviewed_by = None
    point.reviewed_at = None
    db.add(point)
    await db.commit()
    return point


async def review_point(
    db: AsyncSession, *, point: KnowledgePoint, status: str, admin: User
) -> KnowledgePoint:
    source = await db.get(KnowledgeSource, point.source_id)
    if source is None or source.school_id != admin.school_id:
        raise KnowledgeError("知识点不存在")
    if status == "approved":
        if source.review_status != "approved":
            raise KnowledgeError("请先审核通过知识来源")
        if len(_point_chunk_text(point).splitlines()) <= 1:
            raise KnowledgeError("知识点缺少定义、核心内容或其他实质内容，不能发布")
    point.status = status
    point.reviewed_by = admin.id
    point.reviewed_at = utcnow()
    db.add(point)
    await db.flush()
    await db.execute(
        delete(KnowledgeChunk).where(KnowledgeChunk.knowledge_point_id == point.id)
    )
    if status == "approved":
        db.add(
            KnowledgeChunk(
                source_id=point.source_id,
                chapter_id=point.chapter_id,
                knowledge_point_id=point.id,
                course_id=point.course_id,
                content=_point_chunk_text(point),
                page=point.source_page,
                chunk_index=0,
            )
        )
    await db.commit()
    return point


async def create_link(
    db: AsyncSession,
    *,
    from_point_id: str,
    to_point_id: str,
    relation_type: str,
    evidence: str | None,
    user: User,
) -> KnowledgeLink:
    if from_point_id == to_point_id:
        raise KnowledgeError("知识点不能与自身建立关联")
    points = list(
        (
            (
                await db.execute(
                    select(KnowledgePoint).where(
                        KnowledgePoint.id.in_([from_point_id, to_point_id])
                    )
                )
            )
            .scalars()
            .all()
        )
    )
    if len(points) != 2 or any(item.school_id != user.school_id for item in points):
        raise KnowledgeError("关联知识点不存在")
    link = KnowledgeLink(
        from_point_id=from_point_id,
        to_point_id=to_point_id,
        relation_type=relation_type,
        evidence=(evidence or "").strip() or None,
        status="candidate",
        created_by=user.id,
    )
    db.add(link)
    await db.commit()
    return link


async def review_link(
    db: AsyncSession, *, link: KnowledgeLink, status: str, admin: User
) -> KnowledgeLink:
    points = list(
        (
            (
                await db.execute(
                    select(KnowledgePoint).where(
                        KnowledgePoint.id.in_([link.from_point_id, link.to_point_id])
                    )
                )
            )
            .scalars()
            .all()
        )
    )
    if len(points) != 2 or any(item.school_id != admin.school_id for item in points):
        raise KnowledgeError("知识关联不存在")
    if status == "approved":
        if not link.evidence or not link.evidence.strip():
            raise KnowledgeError("没有证据的知识关联不能正式发布")
        if any(item.status != "approved" for item in points):
            raise KnowledgeError("关联两端知识点必须先审核通过")
        sources = list(
            (
                (
                    await db.execute(
                        select(KnowledgeSource).where(
                            KnowledgeSource.id.in_([item.source_id for item in points])
                        )
                    )
                )
                .scalars()
                .all()
            )
        )
        if len(sources) != len({item.source_id for item in points}) or any(
            item.review_status != "approved" for item in sources
        ):
            raise KnowledgeError("关联两端知识来源必须先审核通过")
    link.status = status
    link.reviewed_by = admin.id
    link.reviewed_at = utcnow()
    db.add(link)
    await db.commit()
    return link
