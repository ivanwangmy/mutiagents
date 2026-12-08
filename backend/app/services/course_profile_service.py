"""课程画像：确定性推导、完整性计算与人工维护。

原则：

- 只从培养方案中可推导的字段（课程类别、学时结构）生成初始值；
- 课程目标、重点、难点、评价方式等无法从原件确定的内容保持为空，
  完整性按实际填写比例计算，不用模型补全；
- 自动生成只写 draft，管理员/授课教师确认后才变为 approved。
"""

from __future__ import annotations

from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import (
    Course,
    CourseProfile,
    CurriculumCourse,
    CurriculumPrerequisite,
    CurriculumVersion,
    User,
)
from app.security.timeutil import utcnow

# 完整性维度：9 项必填
PROFILE_FIELDS = (
    "course_type",
    "positioning",
    "objectives",
    "core_domains",
    "key_points",
    "difficult_points",
    "teaching_methods",
    "practice_level",
    "assessment_methods",
)

PRACTICE_CATEGORIES = {"practice"}


class CourseProfileError(ValueError):
    pass


def _has_value(value: Any) -> bool:
    if value is None:
        return False
    if isinstance(value, str):
        return bool(value.strip())
    if isinstance(value, (list, tuple, dict, set)):
        return len(value) > 0
    return True


def compute_completeness(profile: CourseProfile) -> float:
    filled = sum(1 for name in PROFILE_FIELDS if _has_value(getattr(profile, name)))
    return round(filled / len(PROFILE_FIELDS), 3)


def _ratio(part: int | None, total: int | None) -> float:
    if not part or not total or total <= 0:
        return 0.0
    return float(part) / float(total)


def derive_course_fields(course: CurriculumCourse) -> dict[str, Any]:
    """只推导原件可确定的字段，不生成课程目标/难点等主观内容。"""
    practice_hours = int(course.practice_hours or 0)
    lab_hours = int(course.lab_hours or 0)
    computer_hours = int(course.computer_hours or 0)
    total_hours = int(course.total_hours or 0)
    hands_on = practice_hours + lab_hours + computer_hours
    if course.category in PRACTICE_CATEGORIES:
        course_type = "practice"
    elif hands_on > 0:
        course_type = "theory_practice"
    elif total_hours > 0:
        course_type = "theory"
    else:
        course_type = None

    ratio = _ratio(practice_hours, total_hours) if total_hours else 0.0
    if ratio >= 0.3:
        practice_level = "high"
    elif ratio >= 0.15:
        practice_level = "medium"
    elif practice_hours > 0:
        practice_level = "low"
    elif total_hours > 0:
        practice_level = "none"
    else:
        practice_level = None

    return {
        "course_type": course_type,
        "practice_level": practice_level,
        "source_evidence": {
            "derivation": "deterministic_from_curriculum",
            "category": course.category,
            "total_hours": course.total_hours,
            "practice_hours": course.practice_hours,
            "lab_hours": course.lab_hours,
            "computer_hours": course.computer_hours,
            "source_page": course.source_page,
        },
    }


async def _follow_up_course_ids(
    db: AsyncSession, course: CurriculumCourse
) -> list[str]:
    """后续课程：先修关系反向推导（本课程是谁的先修课程）。"""
    rows = (
        await db.execute(
            select(CurriculumPrerequisite.curriculum_course_id).where(
                CurriculumPrerequisite.prerequisite_course_id == course.id
            )
        )
    ).scalars()
    return list(dict.fromkeys(rows))


async def ensure_profile(
    db: AsyncSession, *, course: CurriculumCourse, version: CurriculumVersion
) -> CourseProfile:
    existing = (
        await db.execute(
            select(CourseProfile).where(
                CourseProfile.curriculum_course_id == course.id
            )
        )
    ).scalar_one_or_none()
    if existing is not None:
        return existing
    derived = derive_course_fields(course)
    profile = CourseProfile(
        school_id=version.school_id,
        major_id=version.major_id,
        curriculum_version_id=version.id,
        curriculum_course_id=course.id,
        course_type=derived["course_type"],
        practice_level=derived["practice_level"],
        source_evidence=derived["source_evidence"],
        objectives=[],
        core_domains=[],
        key_points=[],
        difficult_points=[],
        teaching_methods=[],
        assessment_methods=[],
        follow_up_course_ids=await _follow_up_course_ids(db, course),
        completeness=0.0,
        status="draft",
    )
    profile.completeness = compute_completeness(profile)
    db.add(profile)
    await db.flush()
    return profile


async def ensure_profiles_for_version(
    db: AsyncSession, *, version: CurriculumVersion
) -> list[CourseProfile]:
    courses = list(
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
    profiles = [await ensure_profile(db, course=course, version=version) for course in courses]
    await db.commit()
    return profiles


async def find_profile_for_course(
    db: AsyncSession, *, course: Course
) -> CourseProfile | None:
    profile = (
        await db.execute(
            select(CourseProfile).where(
                CourseProfile.curriculum_course_id == course.curriculum_course_id
            )
        )
    ).scalar_one_or_none()
    return profile


def profile_payload(
    profile: CourseProfile,
    *,
    curriculum_course: CurriculumCourse | None = None,
    version: CurriculumVersion | None = None,
    course: Course | None = None,
) -> dict[str, Any]:
    warnings: list[str] = []
    if version is not None and profile.curriculum_version_id != version.id:
        warnings.append("version_mismatch")
    if course is not None:
        if course.curriculum_version_id != profile.curriculum_version_id:
            warnings.append("version_mismatch")
        if course.curriculum_course_id != profile.curriculum_course_id:
            warnings.append("course_mismatch")
    return {
        "id": profile.id,
        "school_id": profile.school_id,
        "major_id": profile.major_id,
        "curriculum_version_id": profile.curriculum_version_id,
        "curriculum_course_id": profile.curriculum_course_id,
        "course_id": profile.course_id,
        "curriculum_course_name": (
            curriculum_course.name if curriculum_course is not None else None
        ),
        "curriculum_version_code": (
            version.version_code if version is not None else None
        ),
        "curriculum_category": (
            curriculum_course.category if curriculum_course is not None else None
        ),
        "curriculum_credits": (
            float(curriculum_course.credits)
            if curriculum_course is not None and curriculum_course.credits is not None
            else None
        ),
        "curriculum_total_hours": (
            curriculum_course.total_hours if curriculum_course is not None else None
        ),
        "curriculum_suggested_term": (
            curriculum_course.suggested_term if curriculum_course is not None else None
        ),
        "course_name": course.name if course is not None else None,
        "course_type": profile.course_type,
        "positioning": profile.positioning,
        "objectives": list(profile.objectives or []),
        "core_domains": list(profile.core_domains or []),
        "key_points": list(profile.key_points or []),
        "difficult_points": list(profile.difficult_points or []),
        "teaching_methods": list(profile.teaching_methods or []),
        "practice_level": profile.practice_level,
        "assessment_methods": list(profile.assessment_methods or []),
        "follow_up_course_ids": list(profile.follow_up_course_ids or []),
        "source_evidence": dict(profile.source_evidence or {}),
        "completeness": profile.completeness,
        "limited_profile": profile.completeness < 0.5,
        "status": profile.status,
        "missing_fields": [
            name for name in PROFILE_FIELDS if not _has_value(getattr(profile, name))
        ],
        "updated_by": profile.updated_by,
        "updated_at": profile.updated_at.isoformat() if profile.updated_at else None,
        "warnings": warnings,
    }


async def build_profile_payload(
    db: AsyncSession, profile: CourseProfile
) -> dict[str, Any]:
    curriculum_course = await db.get(CurriculumCourse, profile.curriculum_course_id)
    version = await db.get(CurriculumVersion, profile.curriculum_version_id)
    course = await db.get(Course, profile.course_id) if profile.course_id else None
    return profile_payload(
        profile,
        curriculum_course=curriculum_course,
        version=version,
        course=course,
    )


async def update_profile(
    db: AsyncSession,
    *,
    profile: CourseProfile,
    payload: dict[str, Any],
    user: User,
) -> CourseProfile:
    allowed = {
        *PROFILE_FIELDS,
        "follow_up_course_ids",
        "source_evidence",
        "status",
    }
    unknown = set(payload) - allowed
    if unknown:
        raise CourseProfileError(f"不支持修改字段：{sorted(unknown)}")
    if payload.get("status") not in {None, "draft", "approved"}:
        raise CourseProfileError("课程画像状态只能是 draft 或 approved")

    for name in PROFILE_FIELDS:
        if name in payload:
            setattr(profile, name, payload[name])
    if "follow_up_course_ids" in payload:
        profile.follow_up_course_ids = list(payload["follow_up_course_ids"] or [])
    if "source_evidence" in payload:
        evidence = dict(payload["source_evidence"] or {})
        evidence.setdefault("manual_entry_by", user.id)
        evidence.setdefault("manual_entry_at", utcnow().isoformat())
        profile.source_evidence = evidence
    if "status" in payload and payload["status"]:
        if payload["status"] == "approved" and profile.completeness <= 0:
            raise CourseProfileError("课程画像为空，不能审核通过")
        profile.status = payload["status"]

    profile.completeness = compute_completeness(profile)
    profile.updated_by = user.id
    db.add(profile)
    await db.commit()
    # updated_at 由数据库 onupdate 生成，刷新后再返回，避免异步惰性加载。
    await db.refresh(profile)
    return profile
