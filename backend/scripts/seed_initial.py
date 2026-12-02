"""初始化 2.0 首个真实数据集（幂等）。

用法（在 backend 目录）：
    .\\.venv\\Scripts\\python.exe scripts\\seed_initial.py

数据来源：武汉理工大学 经济学院 经济学（智能商务）2024 版本科培养方案。
本脚本只写学校/学院/专业/培养方案/课程/先修关系，不创建管理员与用户。
"""
from __future__ import annotations

import asyncio
import sys
from decimal import Decimal
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND_DIR))

from sqlalchemy import select  # noqa: E402

from app.db.session import SessionLocal  # noqa: E402
from app.models import (  # noqa: E402
    College,
    CurriculumCourse,
    CurriculumPrerequisite,
    CurriculumVersion,
    Major,
    School,
)

SCHOOL_NAME = "武汉理工大学"
COLLEGE_NAME = "经济学院"
MAJOR_NAME = "经济学（智能商务）"
VERSION_CODE = "2024"
VERSION_TITLE = "经济学（智能商务）2024 版本科培养方案"

# (课程名, 类别, 学分, 建议学期, 来源页码)
COURSES: list[tuple[str, str, Decimal | None, str | None, int | None]] = [
    ("高等数学 B 上", "public_basic", Decimal("4.5"), "1", None),
    ("高等数学 B 下", "public_basic", Decimal("5.5"), "2", None),
    ("线性代数", "public_basic", Decimal("2.5"), "2", None),
    ("概率论与数理统计 B", "public_basic", Decimal("3.0"), "4", None),
    ("政治经济学", "discipline_basic", Decimal("2.5"), "1", None),
    ("微观经济学", "discipline_basic", Decimal("2.5"), "2", None),
    ("宏观经济学", "discipline_basic", Decimal("2.5"), "3", None),
    ("统计学 B", "discipline_basic", Decimal("3.0"), "4", None),
    ("会计学", "discipline_basic", Decimal("2.5"), "3", None),
    ("财政学", "discipline_basic", Decimal("2.0"), "5", None),
    ("货币金融学", "discipline_basic", Decimal("2.5"), "5", None),
    ("数智经济原理", "specialty_required", Decimal("2.5"), "3", None),
    ("人工智能导论", "specialty_required", Decimal("2.0"), "4", None),
    ("数字经济治理", "specialty_required", Decimal("2.5"), "5", None),
    ("数字经济数据库原理", "specialty_required", Decimal("3.0"), "4", None),
    ("数智编程技术基础及应用", "specialty_required", Decimal("3.0"), "3", None),
    ("数据结构", "specialty_required", Decimal("3.0"), "5", None),
    ("计量经济学", "specialty_required", Decimal("3.5"), "5", None),
    ("商务数据分析（Python）", "specialty_required", Decimal("3.0"), "6", None),
    ("智能供应链管理", "specialty_required", Decimal("3.0"), "6", None),
    ("产业数字化解决方案", "specialty_required", Decimal("2.0"), "7", None),
    ("商务智能与应用", "specialty_required", Decimal("2.5"), "7", None),
    ("数字商务安全管理", "specialty_required", Decimal("2.5"), "6", None),
    ("经济优化理论", "specialty_required", Decimal("2.0"), "6", None),
    ("习近平经济思想专题", "specialty_required", Decimal("1.5"), "7", None),
]

# (后续课程, [先修课程])，均来自培养方案“先修课程”列
PREREQUISITES: list[tuple[str, list[str]]] = [
    ("高等数学 B 下", ["高等数学 B 上"]),
    ("线性代数", ["高等数学 B 上"]),
    ("宏观经济学", ["微观经济学"]),
    ("概率论与数理统计 B", ["线性代数"]),
    ("计量经济学", ["宏观经济学", "统计学 B"]),
    ("数据结构", ["数字经济数据库原理"]),
    ("商务数据分析（Python）", ["数字经济数据库原理", "概率论与数理统计 B"]),
]


async def _get_or_create(session, model, defaults: dict | None = None, **filters):
    stmt = select(model).filter_by(**filters)
    found = (await session.execute(stmt)).scalar_one_or_none()
    if found is not None:
        return found, False
    obj = model(**filters, **(defaults or {}))
    session.add(obj)
    await session.flush()
    return obj, True


async def seed() -> dict[str, int]:
    created = {"school": 0, "college": 0, "major": 0, "version": 0, "courses": 0, "prereq": 0}
    async with SessionLocal() as session:
        school, new = await _get_or_create(
            session, School, {"city": "武汉"}, name=SCHOOL_NAME
        )
        created["school"] += int(new)

        college, new = await _get_or_create(
            session, College, {"status": "active"}, school_id=school.id, name=COLLEGE_NAME
        )
        created["college"] += int(new)

        major, new = await _get_or_create(
            session,
            Major,
            {"degree": "经济学学士", "duration_years": 4, "status": "active"},
            school_id=school.id,
            college_id=college.id,
            name=MAJOR_NAME,
        )
        created["major"] += int(new)

        version, new = await _get_or_create(
            session,
            CurriculumVersion,
            {
                "title": VERSION_TITLE,
                "total_credits": Decimal("175.0"),
                "duration_years": 4,
                "degree": "经济学学士",
                "status": "pending_review",
            },
            school_id=school.id,
            major_id=major.id,
            version_code=VERSION_CODE,
        )
        created["version"] += int(new)
        if not new:
            # 版本已存在时不再补写课程，避免污染已审核/已发布的方案
            await session.commit()
            return created

        course_map: dict[str, CurriculumCourse] = {}
        for name, category, credits, term, page in COURSES:
            course, new = await _get_or_create(
                session,
                CurriculumCourse,
                {
                    "category": category,
                    "credits": credits,
                    "suggested_term": term,
                    "source_page": page,
                    "status": "parsed",
                },
                curriculum_version_id=version.id,
                name=name,
            )
            course_map[name] = course
            created["courses"] += int(new)

        for target, prereqs in PREREQUISITES:
            target_course = course_map[target]
            for prereq in prereqs:
                prereq_course = course_map[prereq]
                _, new = await _get_or_create(
                    session,
                    CurriculumPrerequisite,
                    {"source": "parsed", "note": "培养方案先修课程列"},
                    curriculum_course_id=target_course.id,
                    prerequisite_course_id=prereq_course.id,
                )
                created["prereq"] += int(new)

        await session.commit()
    return created


def main() -> None:
    if sys.platform == "win32":
        # psycopg 3 异步模式需要 SelectorEventLoop
        result = asyncio.run(seed(), loop_factory=asyncio.SelectorEventLoop)
    else:
        result = asyncio.run(seed())
    print("seed completed:", result)


if __name__ == "__main__":
    main()
