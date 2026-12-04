"""培养方案版本、课程审核与原件存储的业务逻辑。"""
from __future__ import annotations

import asyncio
import hashlib
import uuid
from datetime import datetime
from decimal import Decimal
from pathlib import Path

from sqlalchemy import delete, func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.logging import get_logger
from app.models import (
    Course,
    CurriculumCourse,
    CurriculumPrerequisite,
    CurriculumVersion,
    Major,
    StoredFile,
    User,
)
from app.security.timeutil import utcnow
from app.services.curriculum_parser import (
    CATEGORY_LABELS,
    ParsedCurriculum,
    normalize_name,
    parse_curriculum_file,
)

logger = get_logger(__name__)

EDITABLE_STATUSES = frozenset({"draft", "pending_review"})
CATEGORY_ORDER = [
    "public_basic",
    "discipline_basic",
    "specialty_required",
    "specialty_elective",
    "practice",
    "personalized",
    "unclassified",
]

MIME_BY_EXTENSION = {
    "pdf": "application/pdf",
    "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    "xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
}


class CurriculumStateError(ValueError):
    """培养方案状态不允许当前操作。"""


def ensure_editable(version: CurriculumVersion) -> None:
    if version.deleted_at is not None or version.status not in EDITABLE_STATUSES:
        raise CurriculumStateError("当前培养方案版本不可修改，请新建版本")


def _decimal_to_float(value: Decimal | None) -> float | None:
    return float(value) if value is not None else None


async def save_source_file(
    db: AsyncSession,
    *,
    version: CurriculumVersion,
    admin: User,
    filename: str,
    content: bytes,
) -> StoredFile:
    """保存培养方案原件。原件永久保留，不做物理删除。"""
    safe_name = Path(filename or "curriculum").name
    suffix = Path(safe_name).suffix.lower().lstrip(".")
    if suffix not in settings.curriculum_allowed_extension_set:
        allowed = "、".join(sorted(settings.curriculum_allowed_extension_set))
        raise CurriculumStateError(f"仅支持 {allowed} 文件")
    if not content:
        raise CurriculumStateError("上传文件为空")
    if len(content) > settings.curriculum_max_upload_bytes:
        limit_mb = settings.curriculum_max_upload_bytes // (1024 * 1024)
        raise CurriculumStateError(f"文件超过 {limit_mb} MB 上限")

    relative_key = (
        f"curriculum/{version.school_id}/{version.id}/{uuid.uuid4().hex}.{suffix}"
    )
    absolute_path = settings.upload_root_path / relative_key
    absolute_path.parent.mkdir(parents=True, exist_ok=True)
    await asyncio.to_thread(absolute_path.write_bytes, content)

    record = StoredFile(
        school_id=version.school_id,
        owner_id=admin.id,
        purpose="curriculum",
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
    version.source_file_id = record.id
    return record


async def read_source_file(db: AsyncSession, file_id: str) -> tuple[StoredFile, Path]:
    record = await db.get(StoredFile, file_id)
    if record is None or record.deleted_at is not None:
        raise CurriculumStateError("原件不存在")
    path = (settings.upload_root_path / record.storage_key).resolve()
    root = settings.upload_root_path
    if not str(path).startswith(str(root)):
        raise CurriculumStateError("原件路径非法")
    if not path.exists():
        raise CurriculumStateError("原件文件已丢失，请重新上传")
    return record, path


async def parse_version_with_file(
    db: AsyncSession, *, version: CurriculumVersion, file: StoredFile, path: Path
) -> ParsedCurriculum:
    ensure_editable(version)
    confirmed = int(
        (
            await db.execute(
                select(func.count())
                .select_from(CurriculumCourse)
                .where(
                    CurriculumCourse.curriculum_version_id == version.id,
                    CurriculumCourse.status == "confirmed",
                )
            )
        ).scalar_one()
    )
    if confirmed > 0:
        raise CurriculumStateError(
            "该版本已有人工确认的课程，重新解析会覆盖审核结果，请新建版本后再上传"
        )

    data = await asyncio.to_thread(path.read_bytes)
    parsed = parse_curriculum_file(data, file.original_name)
    await apply_parsed(db, version=version, parsed=parsed, file=file)
    return parsed


async def apply_parsed(
    db: AsyncSession,
    *,
    version: CurriculumVersion,
    parsed: ParsedCurriculum,
    file: StoredFile,
) -> None:
    """用解析结果替换未审核课程；已确认课程在入口处已拒绝。"""
    existing = (
        (
            await db.execute(
                select(CurriculumCourse).where(
                    CurriculumCourse.curriculum_version_id == version.id
                )
            )
        )
        .scalars()
        .all()
    )
    existing_ids = [course.id for course in existing]
    referenced_ids: set[str] = set()
    if existing_ids:
        referenced_ids = set(
            (
                await db.execute(
                    select(Course.curriculum_course_id).where(
                        Course.curriculum_course_id.in_(existing_ids)
                    )
                )
            )
            .scalars()
            .all()
        )
    deletable_ids = [
        course.id
        for course in existing
        if course.status != "confirmed" and course.id not in referenced_ids
    ]
    if deletable_ids:
        await db.execute(
            delete(CurriculumCourse).where(CurriculumCourse.id.in_(deletable_ids))
        )
    kept = [course for course in existing if course.id in referenced_ids]
    kept_by_name = {normalize_name(course.name): course for course in kept}

    if parsed.objectives:
        version.objectives = parsed.objectives
    if parsed.graduation_requirements:
        version.graduation_requirements = parsed.graduation_requirements
    if parsed.total_credits is not None:
        version.total_credits = parsed.total_credits
    if parsed.duration_years is not None:
        version.duration_years = parsed.duration_years
    if parsed.degree:
        version.degree = parsed.degree

    warnings = list(parsed.warnings)
    if parsed.major_name:
        major = await db.get(Major, version.major_id)
        if major is not None and normalize_name(parsed.major_name) != normalize_name(
            major.name
        ):
            warnings.append(
                f"原件专业名称为「{parsed.major_name}」，与当前专业「{major.name}」不一致，请核对"
            )
    created: list[CurriculumCourse] = []
    parsed_course_pairs: list[tuple] = []
    name_map: dict[str, CurriculumCourse] = dict(kept_by_name)
    for item in parsed.courses[: settings.curriculum_max_courses]:
        key = normalize_name(item.name)
        if key in kept_by_name:
            warnings.append(
                f"课程「{item.name}」已被开课引用，保留原记录，本次未覆盖"
            )
            parsed_course_pairs.append((item, kept_by_name[key]))
            continue
        course = CurriculumCourse(
            curriculum_version_id=version.id,
            course_code=item.course_code,
            name=item.name[:160],
            category=item.category,
            credits=item.credits,
            total_hours=item.total_hours,
            theory_hours=item.theory_hours,
            lab_hours=item.lab_hours,
            computer_hours=item.computer_hours,
            practice_hours=item.practice_hours,
            suggested_term=item.suggested_term,
            description=item.description,
            status="pending",
            uncertain_fields=list(dict.fromkeys(item.uncertain_fields)),
            source_evidence=item.source_evidence or {},
            source_page=item.source_page,
        )
        db.add(course)
        created.append(course)
        parsed_course_pairs.append((item, course))
        name_map.setdefault(key, course)
    await db.flush()

    prerequisite_count = 0
    for item, course in parsed_course_pairs:
        for prereq_name in item.prerequisites:
            target = name_map.get(normalize_name(prereq_name))
            if target is None or target.id == course.id:
                continue
            db.add(
                CurriculumPrerequisite(
                    curriculum_course_id=course.id,
                    prerequisite_course_id=target.id,
                    source="parsed",
                    note="原件“先修课程”列",
                    status="candidate",
                    confidence=0.6,
                    evidence=(
                        f"原件“先修课程”列：{course.name} 的先修课程为 {prereq_name}"
                    ),
                )
            )
            prerequisite_count += 1

    if len(parsed.courses) > settings.curriculum_max_courses:
        warnings.append(
            f"课程数量超过 {settings.curriculum_max_courses} 条，已截断，请人工核对"
        )
    if prerequisite_count == 0 and any(item.prerequisites for item in parsed.courses):
        warnings.append("原件中的先修课程未能匹配到本版本课程，未建立先修关系")

    version.parse_status = "parsed"
    version.parse_error = None
    version.parse_warnings = warnings
    version.status = "pending_review"
    logger.info(
        "培养方案解析完成 version=%s file=%s courses=%s prereq=%s",
        version.id,
        file.original_name,
        len(created),
        prerequisite_count,
    )
    await db.commit()


async def mark_parse_failed(
    db: AsyncSession, *, version: CurriculumVersion, message: str
) -> None:
    version.parse_status = "failed"
    version.parse_error = message[:2000]
    if version.status == "draft":
        version.status = "pending_review"
    await db.commit()


async def publish_version(
    db: AsyncSession, *, version: CurriculumVersion, admin: User
) -> None:
    if version.deleted_at is not None:
        raise CurriculumStateError("培养方案版本不存在")
    if version.status == "published":
        raise CurriculumStateError("该版本已发布")
    if version.status == "archived":
        raise CurriculumStateError("已归档版本不能发布")
    courses = (
        (
            await db.execute(
                select(CurriculumCourse).where(
                    CurriculumCourse.curriculum_version_id == version.id
                )
            )
        )
        .scalars()
        .all()
    )
    if not courses:
        raise CurriculumStateError("培养方案还没有课程，不能发布")
    pending = [course for course in courses if course.status != "confirmed"]
    if pending:
        raise CurriculumStateError(
            f"还有 {len(pending)} 门课程未完成人工确认，不能发布"
        )
    version.status = "published"
    version.published_at = utcnow()
    version.published_by = admin.id
    # 发布代表管理员已逐门确认课程，课程级先修关系随之转为 approved；
    # 解析可信度保留 0.6，手工关系保留 0.9，便于后续追溯。
    course_ids = [course.id for course in courses]
    await db.execute(
        update(CurriculumPrerequisite)
        .where(
            CurriculumPrerequisite.curriculum_course_id.in_(course_ids),
            CurriculumPrerequisite.status == "candidate",
        )
        .values(
            status="approved",
            reviewed_by=admin.id,
            reviewed_at=version.published_at,
        )
    )
    await db.commit()
    logger.info(
        "培养方案发布 version=%s operator=%s courses=%s",
        version.id,
        admin.email,
        len(courses),
    )


async def build_version_summaries(
    db: AsyncSession, versions: list[CurriculumVersion]
) -> list[dict]:
    if not versions:
        return []
    ids = [version.id for version in versions]
    counts = dict(
        (
            await db.execute(
                select(CurriculumCourse.curriculum_version_id, func.count())
                .where(CurriculumCourse.curriculum_version_id.in_(ids))
                .group_by(CurriculumCourse.curriculum_version_id)
            )
        ).all()
    )
    confirmed = dict(
        (
            await db.execute(
                select(CurriculumCourse.curriculum_version_id, func.count())
                .where(
                    CurriculumCourse.curriculum_version_id.in_(ids),
                    CurriculumCourse.status == "confirmed",
                )
                .group_by(CurriculumCourse.curriculum_version_id)
            )
        ).all()
    )
    file_ids = [version.source_file_id for version in versions if version.source_file_id]
    file_names: dict[str, str] = {}
    if file_ids:
        file_names = dict(
            (
                await db.execute(
                    select(StoredFile.id, StoredFile.original_name).where(
                        StoredFile.id.in_(file_ids)
                    )
                )
            ).all()
        )
    return [
        {
            "id": version.id,
            "major_id": version.major_id,
            "version_code": version.version_code,
            "title": version.title,
            "total_credits": _decimal_to_float(version.total_credits),
            "duration_years": version.duration_years,
            "degree": version.degree,
            "status": version.status,
            "parse_status": version.parse_status,
            "course_count": int(counts.get(version.id, 0)),
            "confirmed_count": int(confirmed.get(version.id, 0)),
            "source_file_name": file_names.get(version.source_file_id or ""),
            "published_at": version.published_at,
            "created_at": version.created_at,
        }
        for version in versions
    ]


async def build_version_detail(
    db: AsyncSession, *, version: CurriculumVersion, major_name: str
) -> dict:
    summaries = await build_version_summaries(db, [version])
    payload = summaries[0]
    payload["major_name"] = major_name

    courses = (
        (
            await db.execute(
                select(CurriculumCourse)
                .where(CurriculumCourse.curriculum_version_id == version.id)
                .order_by(CurriculumCourse.category, CurriculumCourse.suggested_term)
            )
        )
        .scalars()
        .all()
    )
    course_ids = [course.id for course in courses]
    prerequisites: dict[str, list[CurriculumPrerequisite]] = {}
    if course_ids:
        rows = (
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
        for row in rows:
            prerequisites.setdefault(row.curriculum_course_id, []).append(row)

    name_by_id = {course.id: course.name for course in courses}
    course_payloads = [
        {
            "id": course.id,
            "curriculum_version_id": course.curriculum_version_id,
            "name": course.name,
            "course_code": course.course_code,
            "category": course.category,
            "credits": _decimal_to_float(course.credits),
            "total_hours": course.total_hours,
            "theory_hours": course.theory_hours,
            "lab_hours": course.lab_hours,
            "computer_hours": course.computer_hours,
            "practice_hours": course.practice_hours,
            "suggested_term": course.suggested_term,
            "description": course.description,
            "status": course.status,
            "uncertain_fields": course.uncertain_fields or [],
            "source_page": course.source_page,
            "source_evidence": course.source_evidence or {},
            "prerequisites": [
                {
                    "id": row.id,
                    "curriculum_course_id": row.curriculum_course_id,
                    "prerequisite_course_id": row.prerequisite_course_id,
                    "prerequisite_name": name_by_id.get(
                        row.prerequisite_course_id, "未知课程"
                    ),
                    "source": row.source,
                    "note": row.note,
                }
                for row in prerequisites.get(course.id, [])
            ],
        }
        for course in sorted(
            courses,
            key=lambda item: (
                CATEGORY_ORDER.index(item.category)
                if item.category in CATEGORY_ORDER
                else len(CATEGORY_ORDER),
                item.suggested_term or "",
                item.name,
            ),
        )
    ]
    category_counts: dict[str, int] = {}
    for course in courses:
        category_counts[course.category] = category_counts.get(course.category, 0) + 1

    source_file = None
    if version.source_file_id:
        record = await db.get(StoredFile, version.source_file_id)
        if record is not None:
            source_file = {
                "id": record.id,
                "original_name": record.original_name,
                "mime": record.mime,
                "size_bytes": record.size_bytes,
                "sha256": record.sha256,
                "created_at": record.created_at,
            }

    published_by_name = None
    if version.published_by:
        publisher = await db.get(User, version.published_by)
        published_by_name = publisher.name if publisher else None

    payload.update(
        {
            "objectives": version.objectives,
            "graduation_requirements": version.graduation_requirements,
            "parse_error": version.parse_error,
            "parse_warnings": version.parse_warnings or [],
            "published_by_name": published_by_name,
            "source_file": source_file,
            "courses": course_payloads,
            "category_counts": category_counts,
            "category_labels": CATEGORY_LABELS,
        }
    )
    return payload


async def create_prerequisite(
    db: AsyncSession,
    *,
    course: CurriculumCourse,
    prerequisite_course_id: str,
    note: str | None,
) -> CurriculumPrerequisite:
    if prerequisite_course_id == course.id:
        raise CurriculumStateError("课程不能以自己作为先修课程")
    target = await db.get(CurriculumCourse, prerequisite_course_id)
    if (
        target is None
        or target.curriculum_version_id != course.curriculum_version_id
    ):
        raise CurriculumStateError("先修课程必须属于同一培养方案版本")
    exists = (
        await db.execute(
            select(CurriculumPrerequisite).where(
                CurriculumPrerequisite.curriculum_course_id == course.id,
                CurriculumPrerequisite.prerequisite_course_id == target.id,
            )
        )
    ).scalar_one_or_none()
    if exists is not None:
        raise CurriculumStateError("先修关系已存在")

    row = CurriculumPrerequisite(
        curriculum_course_id=course.id,
        prerequisite_course_id=target.id,
        source="manual",
        note=(note or "管理员手工建立")[:255],
        status="approved",
        confidence=0.9,
        evidence=f"管理员手工建立：{course.name} 的先修课程为 {target.name}",
    )
    db.add(row)
    try:
        await db.commit()
    except IntegrityError as exc:
        await db.rollback()
        raise CurriculumStateError("先修关系已存在") from exc
    return row


def term_sort_key(value: str | None) -> tuple[int, str]:
    if not value:
        return (99, "")
    digits = "".join(char for char in value if char.isdigit())
    return (int(digits) if digits else 99, value)


def format_datetime(value: datetime | None) -> str | None:
    return value.isoformat() if value else None
