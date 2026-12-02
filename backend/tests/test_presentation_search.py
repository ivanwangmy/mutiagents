from __future__ import annotations

import asyncio
from collections.abc import Iterator
from pathlib import Path

import pytest
from sqlalchemy import create_engine, event
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.orm import sessionmaker

import app.models  # noqa: F401  确保模型注册到 Base.metadata
from app.db.base import Base
from app.models import (
    College,
    Course,
    CurriculumCourse,
    CurriculumVersion,
    Major,
    Presentation,
    School,
    Slide,
    StoredFile,
    User,
)
from app.security.passwords import hash_password
from app.services.presentation_search import search_slides

PASSWORD = "Search#2026"
PPTX_MIME = (
    "application/vnd.openxmlformats-officedocument.presentationml.presentation"
)

pytestmark = pytest.mark.asyncio


def _seed(session) -> dict[str, str]:
    school = School(name="检索测试大学", code="SEARCH-TEST")
    session.add(school)
    session.flush()
    college = College(school_id=school.id, name="经济学院")
    session.add(college)
    session.flush()
    major = Major(school_id=school.id, college_id=college.id, name="经济学")
    session.add(major)
    session.flush()
    teacher = User(
        school_id=school.id,
        major_id=major.id,
        email="t@search.test",
        password_hash=hash_password(PASSWORD),
        name="t",
        role="teacher",
        status="active",
    )
    session.add(teacher)
    session.flush()
    version = CurriculumVersion(
        school_id=school.id,
        major_id=major.id,
        version_code="2024",
        title="2024",
        status="published",
        created_by=teacher.id,
    )
    session.add(version)
    session.flush()
    cc = CurriculumCourse(
        curriculum_version_id=version.id,
        name="微观",
        category="discipline_basic",
        status="confirmed",
    )
    session.add(cc)
    session.flush()
    course = Course(
        school_id=school.id,
        major_id=major.id,
        curriculum_version_id=version.id,
        curriculum_course_id=cc.id,
        teacher_id=teacher.id,
        name="微观",
        term="2026-2027-1",
        class_name="班",
        status="active",
    )
    session.add(course)
    session.flush()
    stored = StoredFile(
        school_id=school.id,
        course_id=course.id,
        owner_id=teacher.id,
        purpose="presentation",
        original_name="a.pptx",
        storage_key="k/a.pptx",
        mime=PPTX_MIME,
        size_bytes=10,
        sha256="b" * 64,
        status="uploaded",
    )
    stored_b = StoredFile(
        school_id=school.id,
        course_id=course.id,
        owner_id=teacher.id,
        purpose="presentation",
        original_name="b.pptx",
        storage_key="k/b.pptx",
        mime=PPTX_MIME,
        size_bytes=10,
        sha256="c" * 64,
        status="uploaded",
    )
    session.add_all([stored, stored_b])
    session.flush()
    pres_a = Presentation(
        school_id=school.id,
        course_id=course.id,
        file_id=stored.id,
        title="课件A",
        slide_count=3,
        status="ready",
        render_status="done",
        uploaded_by=teacher.id,
    )
    pres_b = Presentation(
        school_id=school.id,
        course_id=course.id,
        file_id=stored_b.id,
        title="课件B",
        slide_count=1,
        status="ready",
        render_status="done",
        uploaded_by=teacher.id,
    )
    session.add_all([pres_a, pres_b])
    session.flush()
    slides_a = [
        Slide(
            presentation_id=pres_a.id,
            slide_index=1,
            title="需求与供给",
            text_content="需求曲线与供给曲线的基本概念，市场价格由供求决定。",
        ),
        Slide(
            presentation_id=pres_a.id,
            slide_index=2,
            title="弹性",
            text_content=(
                "需求价格弹性衡量需求量对价格变动的敏感程度。"
                "弹性系数 = 需求量变动率 / 价格变动率。富有弹性、缺乏弹性、单位弹性。"
            ),
        ),
        Slide(
            presentation_id=pres_a.id,
            slide_index=3,
            title="市场均衡",
            text_content="供给等于需求时达到均衡价格与均衡数量。",
        ),
    ]
    slide_b = Slide(
        presentation_id=pres_b.id,
        slide_index=1,
        title="另一个课件的弹性页",
        text_content="弹性在另一个课件里也出现，用于证明检索范围隔离。",
    )
    session.add_all([*slides_a, slide_b])
    session.commit()
    return {"pres_a": pres_a.id, "pres_b": pres_b.id}


@pytest.fixture
def env(tmp_path: Path) -> Iterator[dict]:
    path = tmp_path / "search.db"
    sync_engine = create_engine(f"sqlite:///{path}")

    @event.listens_for(sync_engine, "connect")
    def _fk(connection, _record):
        cursor = connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()

    Base.metadata.create_all(sync_engine)
    with sessionmaker(bind=sync_engine, expire_on_commit=False)() as session:
        ids = _seed(session)
    sync_engine.dispose()

    engine = create_async_engine(f"sqlite+aiosqlite:///{path}")
    factory = async_sessionmaker(engine, expire_on_commit=False, class_=AsyncSession)
    yield {**ids, "factory": factory}
    asyncio.run(engine.dispose())


async def test_search_ranks_relevant_slide(env: dict) -> None:
    async with env["factory"]() as db:
        hits = await search_slides(db, env["pres_a"], "需求价格弹性")
    assert hits
    assert hits[0].slide_index == 2
    assert all(h.label == f"[p{h.slide_index}]" for h in hits)
    assert all(h.score > 0 for h in hits)


async def test_search_scoped_to_presentation(env: dict) -> None:
    async with env["factory"]() as db:
        hits = await search_slides(db, env["pres_a"], "弹性")
        hits_b = await search_slides(db, env["pres_b"], "弹性")
    assert [h.slide_index for h in hits] == [2]
    assert [h.slide_index for h in hits_b] == [1]


async def test_search_excludes_current_page(env: dict) -> None:
    async with env["factory"]() as db:
        hits = await search_slides(
            db, env["pres_a"], "弹性", current_slide_index=2
        )
    assert all(h.slide_index != 2 for h in hits)


async def test_search_empty_query_returns_empty(env: dict) -> None:
    async with env["factory"]() as db:
        assert await search_slides(db, env["pres_a"], "   ") == []
