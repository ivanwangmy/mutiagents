from __future__ import annotations

import asyncio
import io
from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import NullPool

import app.models  # noqa: F401
from app.api.deps import get_session as original_get_session
from app.core.config import settings
from app.db.base import Base
from app.main import app
from app.models import College, Major, School, User
from app.security.passwords import hash_password

PASSWORD = "Passw0rd!"
NEW_PASSWORD = "Passw0rd!2026"


def _seed(sync_session) -> dict[str, str]:
    school = School(name="测试大学", code="TEST-SCHOOL")
    sync_session.add(school)
    sync_session.flush()
    college = College(school_id=school.id, name="测试学院")
    sync_session.add(college)
    sync_session.flush()
    major = Major(
        school_id=school.id,
        college_id=college.id,
        name="测试专业",
        degree="经济学学士",
        duration_years=4,
    )
    sync_session.add(major)

    def add_user(email: str, role: str, must_change: bool = False) -> User:
        user = User(
            school_id=school.id,
            email=email,
            password_hash=hash_password(PASSWORD),
            name=email.split("@")[0],
            role=role,
            status="active",
            must_change_password=must_change,
        )
        sync_session.add(user)
        sync_session.flush()
        return user

    admin = add_user("admin@test.edu", "platform_admin", must_change=True)
    teacher = add_user("teacher@test.edu", "teacher")
    student = add_user("student@test.edu", "student")
    sync_session.commit()
    return {
        "school_id": school.id,
        "college_id": college.id,
        "major_id": major.id,
        "admin_id": admin.id,
        "teacher_id": teacher.id,
        "student_id": student.id,
    }


@pytest.fixture()
def env(tmp_path: Path, monkeypatch) -> Iterator[dict]:
    monkeypatch.setattr(settings, "upload_root", str(tmp_path / "uploads"))
    db_path = tmp_path / "round4.db"
    sync_engine = create_engine(f"sqlite:///{db_path}")
    Base.metadata.create_all(sync_engine)
    factory = sessionmaker(bind=sync_engine, expire_on_commit=False)
    with factory() as seed_session:
        ids = _seed(seed_session)
    sync_engine.dispose()

    async_engine = create_async_engine(
        f"sqlite+aiosqlite:///{db_path}",
        poolclass=NullPool,
        connect_args={"check_same_thread": False},
    )

    @event.listens_for(async_engine.sync_engine, "connect")
    def _fk(dbapi_connection, _record):  # pragma: no cover
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()

    test_session_factory = async_sessionmaker(
        async_engine, expire_on_commit=False, autoflush=False
    )

    async def _override():
        async with test_session_factory() as session:
            yield session

    app.dependency_overrides[original_get_session] = _override
    client = TestClient(app)
    try:
        yield {
            "client": client,
            "session_factory": test_session_factory,
            **ids,
        }
    finally:
        app.dependency_overrides.clear()
        asyncio.run(async_engine.dispose())


def _admin_login(client: TestClient) -> None:
    response = client.post(
        "/api/auth/login", json={"email": "admin@test.edu", "password": PASSWORD}
    )
    assert response.status_code == 200, response.text
    changed = client.post(
        "/api/auth/change-password",
        json={"current_password": PASSWORD, "new_password": NEW_PASSWORD},
    )
    assert changed.status_code == 200, changed.text
    again = client.post(
        "/api/auth/login",
        json={"email": "admin@test.edu", "password": NEW_PASSWORD},
    )
    assert again.status_code == 200, again.text


def _login(client: TestClient, email: str, password: str = PASSWORD) -> None:
    response = client.post(
        "/api/auth/login", json={"email": email, "password": password}
    )
    assert response.status_code == 200, response.text


def _docx_bytes() -> bytes:
    from docx import Document

    document = Document()
    for line in (
        "专业名称 测试专业",
        "计划学制 四年",
        "授予学位 经济学学士",
        "二、培养目标与毕业要求",
        "（一）培养目标",
        "培养具备数据分析与智能商务能力的复合型人才。",
        "（二）毕业要求",
        "掌握经济学基础、数据分析方法和工程实践能力。",
    ):
        document.add_paragraph(line)
    table = document.add_table(rows=1, cols=10)
    headers = [
        "课程名称",
        "课程性质",
        "学分",
        "总学时",
        "理论学时",
        "实验学时",
        "上机学时",
        "实践学时",
        "建议修读学期",
        "先修课程",
    ]
    for index, text in enumerate(headers):
        table.rows[0].cells[index].text = text
    rows = [
        ["高等数学 B 上", "公共基础", "4.5", "72", "72", "0", "0", "0", "1", ""],
        ["高等数学 B 下", "公共基础", "5.5", "88", "88", "0", "0", "0", "2", "高等数学 B 上"],
        ["数据库原理", "专业核心", "3", "48", "40", "8", "0", "0", "3", ""],
        ["数据结构", "专业核心", "3", "48", "40", "8", "0", "0", "4", "数据库原理"],
        ["专业导论", "专业选修", "", "0", "0", "0", "0", "0", "", ""],
    ]
    for row in rows:
        cells = table.add_row().cells
        for index, text in enumerate(row):
            cells[index].text = text
    buffer = io.BytesIO()
    document.save(buffer)
    return buffer.getvalue()


def _xlsx_bytes() -> bytes:
    from openpyxl import Workbook

    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "学科基础课程"
    sheet.append(
        [
            "课程名称",
            "学分",
            "总学时",
            "建议修读学期",
            "先修课程",
        ]
    )
    sheet.append(["政治经济学", 2.5, 40, 1, ""])
    sheet.append(["微观经济学", None, None, None, "政治经济学"])
    buffer = io.BytesIO()
    workbook.save(buffer)
    return buffer.getvalue()


def _create_version(client: TestClient, major_id: str, code: str = "2024") -> dict:
    response = client.post(
        f"/api/admin/majors/{major_id}/curriculum-versions",
        json={"version_code": code, "title": f"测试培养方案 {code}"},
    )
    assert response.status_code == 201, response.text
    return response.json()


def _upload(client: TestClient, version_id: str, filename: str, data: bytes) -> dict:
    response = client.post(
        f"/api/admin/curriculum-versions/{version_id}/upload",
        files={
            "file": (
                filename,
                data,
                "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
            )
        },
    )
    assert response.status_code == 200, response.text
    return response.json()


def test_admin_curriculum_requires_admin(env) -> None:
    client = env["client"]
    _login(client, "teacher@test.edu")
    for path in (
        f"/api/admin/majors",
        f"/api/admin/majors/{env['major_id']}/curriculum-versions",
        "/api/admin/curriculum-versions/not-exist",
    ):
        response = client.get(path)
        assert response.status_code == 403, (path, response.status_code)


def test_upload_docx_parses_and_stays_pending_review(env) -> None:
    client = env["client"]
    _admin_login(client)
    version = _create_version(client, env["major_id"])
    detail = _upload(client, version["id"], "plan.docx", _docx_bytes())

    assert detail["status"] == "pending_review"
    assert detail["parse_status"] == "parsed"
    assert detail["major_name"] == "测试专业"
    assert detail["objectives"] and "复合型人才" in detail["objectives"]
    assert detail["graduation_requirements"]
    assert detail["total_credits"] is None
    names = [course["name"] for course in detail["courses"]]
    assert names == ["高等数学 B 上", "高等数学 B 下", "数据库原理", "数据结构", "专业导论"]
    assert all(course["status"] == "pending" for course in detail["courses"])

    by_name = {course["name"]: course for course in detail["courses"]}
    assert by_name["高等数学 B 下"]["credits"] == 5.5
    assert by_name["高等数学 B 下"]["suggested_term"] == "2"
    assert (
        by_name["高等数学 B 下"]["prerequisites"][0]["prerequisite_name"]
        == "高等数学 B 上"
    )
    assert by_name["数据结构"]["prerequisites"][0]["source"] == "parsed"
    # 原件未给学分/学期，必须标记待确认而不是编造
    assert by_name["专业导论"]["credits"] is None
    assert "credits" in by_name["专业导论"]["uncertain_fields"]
    assert "suggested_term" in by_name["专业导论"]["uncertain_fields"]

    assert detail["source_file"]["original_name"] == "plan.docx"
    download = client.get(f"/api/admin/files/{detail['source_file']['id']}/download")
    assert download.status_code == 200
    assert download.content == _docx_bytes()


def test_xlsx_uncertain_fields_and_no_fabrication(env) -> None:
    client = env["client"]
    _admin_login(client)
    version = _create_version(client, env["major_id"], "2025")
    detail = _upload(client, version["id"], "plan.xlsx", _xlsx_bytes())
    by_name = {course["name"]: course for course in detail["courses"]}
    assert by_name["政治经济学"]["credits"] == 2.5
    assert by_name["微观经济学"]["credits"] is None
    assert "credits" in by_name["微观经济学"]["uncertain_fields"]
    assert "suggested_term" in by_name["微观经济学"]["uncertain_fields"]
    assert (
        by_name["微观经济学"]["prerequisites"][0]["prerequisite_name"]
        == "政治经济学"
    )


def test_publish_requires_human_confirmation(env) -> None:
    client = env["client"]
    _admin_login(client)
    version = _create_version(client, env["major_id"])
    detail = _upload(client, version["id"], "plan.docx", _docx_bytes())

    blocked = client.post(
        f"/api/admin/curriculum-versions/{version['id']}/publish", json={}
    )
    assert blocked.status_code == 409
    assert "未完成人工确认" in blocked.json()["detail"]

    first_course = detail["courses"][0]
    confirmed = client.patch(
        f"/api/admin/curriculum-courses/{first_course['id']}",
        json={"status": "confirmed"},
    )
    assert confirmed.status_code == 200, confirmed.text
    assert confirmed.json()["status"] == "confirmed"

    still_blocked = client.post(
        f"/api/admin/curriculum-versions/{version['id']}/publish", json={}
    )
    assert still_blocked.status_code == 409

    all_confirmed = client.post(
        f"/api/admin/curriculum-versions/{version['id']}/confirm-all"
    )
    assert all_confirmed.status_code == 200
    published = client.post(
        f"/api/admin/curriculum-versions/{version['id']}/publish", json={}
    )
    assert published.status_code == 200, published.text
    assert published.json()["status"] == "published"
    assert published.json()["published_at"] is not None


def test_published_version_is_read_only(env) -> None:
    client = env["client"]
    _admin_login(client)
    version = _create_version(client, env["major_id"])
    detail = _upload(client, version["id"], "plan.docx", _docx_bytes())
    client.post(f"/api/admin/curriculum-versions/{version['id']}/confirm-all")
    published = client.post(
        f"/api/admin/curriculum-versions/{version['id']}/publish", json={}
    )
    assert published.status_code == 200

    course_id = detail["courses"][0]["id"]
    update = client.patch(
        f"/api/admin/curriculum-courses/{course_id}",
        json={"credits": 3.0},
    )
    assert update.status_code == 409
    reupload = client.post(
        f"/api/admin/curriculum-versions/{version['id']}/upload",
        files={"file": ("plan.docx", _docx_bytes(), "application/octet-stream")},
    )
    assert reupload.status_code == 409


def test_teacher_can_only_use_published_curriculum(env) -> None:
    client = env["client"]
    _admin_login(client)
    version = _create_version(client, env["major_id"])
    detail = _upload(client, version["id"], "plan.docx", _docx_bytes())
    course_id = detail["courses"][0]["id"]

    client.post("/api/auth/logout")
    _login(client, "teacher@test.edu")
    options = client.get("/api/curriculum/options")
    assert options.status_code == 200
    assert options.json() == []

    blocked = client.post(
        "/api/courses",
        json={
            "name": "高等数学 B 上",
            "term": "2024-2025-1",
            "class_name": "1 班",
            "curriculum_course_id": course_id,
        },
    )
    assert blocked.status_code == 400
    assert "尚未发布" in blocked.json()["detail"]

    client.post("/api/auth/logout")
    _login(client, "admin@test.edu", NEW_PASSWORD)
    client.post(f"/api/admin/curriculum-versions/{version['id']}/confirm-all")
    assert (
        client.post(
            f"/api/admin/curriculum-versions/{version['id']}/publish", json={}
        ).status_code
        == 200
    )

    client.post("/api/auth/logout")
    _login(client, "teacher@test.edu")
    options = client.get("/api/curriculum/options")
    assert options.status_code == 200
    assert len(options.json()) == 5
    created = client.post(
        "/api/courses",
        json={
            "name": "高等数学 B 上",
            "term": "2024-2025-1",
            "class_name": "1 班",
            "curriculum_course_id": course_id,
        },
    )
    assert created.status_code == 201, created.text


def test_manual_prerequisite_requires_same_version_and_evidence(env) -> None:
    client = env["client"]
    _admin_login(client)
    version = _create_version(client, env["major_id"])
    detail = _upload(client, version["id"], "plan.docx", _docx_bytes())
    by_name = {course["name"]: course for course in detail["courses"]}
    other = _create_version(client, env["major_id"], "2026")
    other_detail = _upload(client, other["id"], "plan.docx", _docx_bytes())
    other_course = other_detail["courses"][0]

    cross = client.post(
        f"/api/admin/curriculum-courses/{by_name['数据结构']['id']}/prerequisites",
        json={"prerequisite_course_id": other_course["id"]},
    )
    assert cross.status_code == 409
    assert "同一培养方案版本" in cross.json()["detail"]

    duplicate = client.post(
        f"/api/admin/curriculum-courses/{by_name['数据结构']['id']}/prerequisites",
        json={"prerequisite_course_id": by_name["数据库原理"]["id"]},
    )
    assert duplicate.status_code == 409

    self_ref = client.post(
        f"/api/admin/curriculum-courses/{by_name['数据结构']['id']}/prerequisites",
        json={"prerequisite_course_id": by_name["数据结构"]["id"]},
    )
    assert self_ref.status_code == 409

    manual = client.post(
        f"/api/admin/curriculum-courses/{by_name['数据结构']['id']}/prerequisites",
        json={"prerequisite_course_id": by_name["高等数学 B 下"]["id"], "note": "教务确认"},
    )
    assert manual.status_code == 200, manual.text
    target = next(
        course
        for course in manual.json()["courses"]
        if course["id"] == by_name["数据结构"]["id"]
    )
    sources = {item["prerequisite_name"]: item["source"] for item in target["prerequisites"]}
    assert sources["数据库原理"] == "parsed"
    assert sources["高等数学 B 下"] == "manual"


def test_duplicate_version_and_major_are_rejected(env) -> None:
    client = env["client"]
    _admin_login(client)
    _create_version(client, env["major_id"], "2024")
    duplicate = client.post(
        f"/api/admin/majors/{env['major_id']}/curriculum-versions",
        json={"version_code": "2024", "title": "重复版本"},
    )
    assert duplicate.status_code == 409

    duplicate_major = client.post(
        "/api/admin/majors",
        json={"name": "测试专业", "college_id": env["college_id"]},
    )
    assert duplicate_major.status_code == 409


def test_reparse_keeps_courses_referenced_by_open_courses(env) -> None:
    from app.models import Course

    client = env["client"]
    _admin_login(client)
    version = _create_version(client, env["major_id"])
    detail = _upload(client, version["id"], "plan.docx", _docx_bytes())
    course = next(item for item in detail["courses"] if item["name"] == "高等数学 B 上")

    async def _insert_course() -> None:
        async with env["session_factory"]() as session:
            session.add(
                Course(
                    school_id=env["school_id"],
                    major_id=env["major_id"],
                    curriculum_version_id=version["id"],
                    curriculum_course_id=course["id"],
                    teacher_id=env["teacher_id"],
                    name=course["name"],
                    term="2024-2025-1",
                    class_name="1 班",
                    status="active",
                )
            )
            await session.commit()

    asyncio.run(_insert_course())

    again = _upload(client, version["id"], "plan.docx", _docx_bytes())
    assert any("已被开课引用" in warning for warning in again["parse_warnings"])
    names = [item["name"] for item in again["courses"]]
    assert names.count("高等数学 B 上") == 1
    kept = next(item for item in again["courses"] if item["name"] == "高等数学 B 上")
    assert kept["id"] == course["id"]


def test_profile_affiliation_and_curriculum_catalog(env) -> None:
    """个人归属与培养方案目录：教师/学生均可只读访问本人专业数据。"""
    from app.models import CurriculumCourse, CurriculumVersion, User

    async def _seed() -> None:
        async with env["session_factory"]() as session:
            teacher = await session.get(User, env["teacher_id"])
            teacher.major_id = env["major_id"]
            version = CurriculumVersion(
                school_id=env["school_id"],
                major_id=env["major_id"],
                version_code="2024",
                title="2024 版培养方案",
                status="published",
                created_by=env["admin_id"],
            )
            session.add(version)
            await session.flush()
            session.add(
                CurriculumCourse(
                    curriculum_version_id=version.id,
                    name="微观经济学",
                    category="discipline_basic",
                    credits=3,
                    suggested_term="第 1 学期",
                )
            )
            session.add(
                CurriculumCourse(
                    curriculum_version_id=version.id,
                    name="高等数学",
                    category="general",
                    credits=4,
                    suggested_term="第 1 学期",
                )
            )
            await session.commit()

    asyncio.run(_seed())

    client = env["client"]
    _login(client, "teacher@test.edu")
    me = client.get("/api/auth/me")
    assert me.status_code == 200
    assert me.json()["school_name"] == "测试大学"
    assert me.json()["college_name"] == "测试学院"
    assert me.json()["major_name"] == "测试专业"

    catalog = client.get("/api/curriculum/catalog")
    assert catalog.status_code == 200, catalog.text
    payload = catalog.json()
    assert payload["school_name"] == "测试大学"
    assert payload["major_name"] == "测试专业"
    assert len(payload["versions"]) == 1
    assert len(payload["versions"][0]["courses"]) == 2

    student = TestClient(app)
    try:
        _login(student, "student@test.edu")
        student_catalog = student.get("/api/curriculum/catalog")
        assert student_catalog.status_code == 200
        assert student_catalog.json()["major_id"] is None
        assert student_catalog.json()["versions"] == []
    finally:
        student.close()

