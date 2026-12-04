from __future__ import annotations

import asyncio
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
from app.models import (
    College,
    Course,
    CourseMember,
    CurriculumCourse,
    CurriculumPrerequisite,
    CurriculumVersion,
    Major,
    School,
    User,
)
from app.security.passwords import hash_password

PASSWORD = "Know1edge!"


def _seed(session) -> dict[str, str]:
    school = School(name="知识测试大学", code="KNOWLEDGE-TEST")
    session.add(school)
    session.flush()
    college = College(school_id=school.id, name="经济学院")
    session.add(college)
    session.flush()
    major = Major(
        school_id=school.id,
        college_id=college.id,
        name="经济学（智能商务）",
        duration_years=4,
    )
    session.add(major)
    session.flush()

    def user(email: str, role: str) -> User:
        row = User(
            school_id=school.id,
            major_id=major.id,
            email=email,
            password_hash=hash_password(PASSWORD),
            name=email.split("@")[0],
            role=role,
            status="active",
        )
        session.add(row)
        session.flush()
        return row

    admin = user("admin@know.test", "platform_admin")
    teacher = user("teacher@know.test", "teacher")
    other_teacher = user("other@know.test", "teacher")
    student = user("student@know.test", "student")
    version = CurriculumVersion(
        school_id=school.id,
        major_id=major.id,
        version_code="2024",
        title="2024 版本科培养方案",
        objectives="培养具备经济学分析能力的人才。",
        status="published",
        parse_status="parsed",
        created_by=admin.id,
    )
    session.add(version)
    session.flush()
    micro = CurriculumCourse(
        curriculum_version_id=version.id,
        name="微观经济学",
        category="discipline_basic",
        credits=3,
        total_hours=48,
        status="confirmed",
        source_page=8,
        source_evidence={"page": 8},
    )
    macro = CurriculumCourse(
        curriculum_version_id=version.id,
        name="宏观经济学",
        category="discipline_basic",
        credits=3,
        total_hours=48,
        status="confirmed",
        source_page=9,
        source_evidence={"page": 9},
    )
    session.add_all([micro, macro])
    session.flush()
    session.add(
        CurriculumPrerequisite(
            curriculum_course_id=macro.id,
            prerequisite_course_id=micro.id,
            source="parsed",
            note="原件“先修课程”列：微观经济学",
            status="approved",
            confidence=0.6,
        )
    )
    course = Course(
        school_id=school.id,
        major_id=major.id,
        curriculum_version_id=version.id,
        curriculum_course_id=macro.id,
        teacher_id=teacher.id,
        name="宏观经济学",
        term="2026-2027-1",
        class_name="1 班",
        status="active",
    )
    other_course = Course(
        school_id=school.id,
        major_id=major.id,
        curriculum_version_id=version.id,
        curriculum_course_id=micro.id,
        teacher_id=other_teacher.id,
        name="微观经济学",
        term="2026-2027-1",
        class_name="2 班",
        status="active",
    )
    session.add_all([course, other_course])
    session.flush()
    session.add(CourseMember(course_id=course.id, user_id=student.id))
    session.commit()
    return {
        "school_id": school.id,
        "major_id": major.id,
        "version_id": version.id,
        "micro_id": micro.id,
        "macro_id": macro.id,
        "course_id": course.id,
        "other_course_id": other_course.id,
        "admin_id": admin.id,
        "teacher_id": teacher.id,
        "student_id": student.id,
    }


@pytest.fixture()
def knowledge_env(tmp_path: Path, monkeypatch) -> Iterator[dict]:
    monkeypatch.setattr(settings, "upload_root", str(tmp_path / "uploads"))
    path = tmp_path / "knowledge.db"
    sync_engine = create_engine(f"sqlite:///{path}")
    Base.metadata.create_all(sync_engine)
    factory = sessionmaker(bind=sync_engine, expire_on_commit=False)
    with factory() as session:
        ids = _seed(session)
    sync_engine.dispose()
    engine = create_async_engine(
        f"sqlite+aiosqlite:///{path}",
        poolclass=NullPool,
        connect_args={"check_same_thread": False},
    )

    @event.listens_for(engine.sync_engine, "connect")
    def _fk(connection, _record):  # pragma: no cover
        cursor = connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()

    session_factory = async_sessionmaker(engine, expire_on_commit=False, autoflush=False)

    async def override():
        async with session_factory() as session:
            yield session

    app.dependency_overrides[original_get_session] = override
    client = TestClient(app)
    try:
        yield {"client": client, "session_factory": session_factory, **ids}
    finally:
        app.dependency_overrides.clear()
        asyncio.run(engine.dispose())


def _login(client: TestClient, email: str) -> None:
    response = client.post(
        "/api/auth/login", json={"email": email, "password": PASSWORD}
    )
    assert response.status_code == 200, response.text


def _import(client: TestClient, version_id: str) -> dict:
    response = client.post(
        f"/api/admin/knowledge/sources/import-curriculum/{version_id}"
    )
    assert response.status_code == 200, response.text
    return response.json()


def test_curriculum_search_source_and_cross_course_links(knowledge_env) -> None:
    client = knowledge_env["client"]
    _login(client, "admin@know.test")
    source = _import(client, knowledge_env["version_id"])
    assert source["review_status"] == "approved"
    assert source["point_count"] == 2
    assert source["chunk_count"] >= 3

    detail = client.get(f"/api/admin/knowledge/sources/{source['id']}")
    assert detail.status_code == 200, detail.text
    assert len(detail.json()["links"]) == 1
    assert detail.json()["links"][0]["status"] == "approved"
    assert "先修课程" in detail.json()["links"][0]["evidence"]

    found = client.get(
        "/api/knowledge/search",
        params={"q": "宏观经济学", "mode": "keyword", "course_id": knowledge_env["course_id"]},
    )
    assert found.status_code == 200, found.text
    payload = found.json()
    assert payload["unknown"] is False
    hit = payload["results"][0]
    assert hit["course"]["name"] == "宏观经济学"
    assert hit["source"]["title"] == "2024 版本科培养方案"
    assert hit["source"]["source_version"] == "2024"
    assert hit["location"]["page"] == 9
    assert hit["trust_status"] == "approved"
    assert any(
        item["name"] == "微观经济学" and item["cross_course"]
        for item in hit["related_points"]
    )
    assert payload["retrieval"]["pgvector_enabled"] is False

    filtered = client.get(
        "/api/knowledge/search",
        params={
            "q": "宏观经济学",
            "mode": "keyword",
            "school_id": knowledge_env["school_id"],
            "major_id": knowledge_env["major_id"],
            "source_id": source["id"],
            "source_type": "curriculum",
            "review_status": "approved",
            "sort": "newest",
        },
    )
    assert filtered.status_code == 200
    assert filtered.json()["count"] == 1
    assert filtered.json()["sort"] == "newest"
    sorted_results = client.get(
        "/api/knowledge/search",
        params={"q": "经济学", "mode": "keyword", "sort": "course", "limit": 10},
    )
    course_names = [
        item["course"]["name"]
        for item in sorted_results.json()["results"]
        if item["course"]
    ]
    assert course_names == sorted(course_names)

    semantic = client.get(
        "/api/knowledge/search", params={"q": "宏观经济学", "mode": "semantic"}
    )
    assert semantic.status_code == 200
    assert semantic.json()["count"] >= 1
    assert semantic.json()["retrieval"]["semantic_backend"] == "tfidf_char_ngram"
    assert semantic.json()["retrieval"]["semantic_degraded"] is True

    unknown = client.get(
        "/api/knowledge/search", params={"q": "绝对不存在的课程内容", "mode": "keyword"}
    )
    assert unknown.status_code == 200
    assert unknown.json()["unknown"] is True
    assert unknown.json()["results"] == []
    assert "不能编造" in unknown.json()["message"]
    hybrid_unknown = client.get(
        "/api/knowledge/search", params={"q": "绝对不存在的课程内容"}
    )
    assert hybrid_unknown.json()["unknown"] is True, hybrid_unknown.text
    other_school = client.get(
        "/api/knowledge/search",
        params={"q": "宏观经济学", "school_id": "another-school"},
    )
    assert other_school.status_code == 403


def test_material_review_and_course_permissions(knowledge_env) -> None:
    client = knowledge_env["client"]
    _login(client, "teacher@know.test")
    uploaded = client.post(
        "/api/knowledge/sources/upload",
        data={"course_id": knowledge_env["course_id"], "source_type": "lecture_notes"},
        files={
            "file": (
                "讲义.md",
                "# 边际效用\n边际效用是增加一单位消费带来的总效用变化。\n常见误区：把总效用当作边际效用。".encode(),
                "text/markdown",
            )
        },
    )
    assert uploaded.status_code == 201, uploaded.text
    source = uploaded.json()
    assert source["review_status"] == "pending"
    assert source["course_id"] == knowledge_env["course_id"]

    forbidden = client.post(
        "/api/knowledge/sources/upload",
        data={"course_id": knowledge_env["other_course_id"]},
        files={"file": ("越权.md", "不应写入".encode(), "text/markdown")},
    )
    assert forbidden.status_code == 400

    client.post("/api/auth/logout")
    _login(client, "student@know.test")
    pending = client.get("/api/knowledge/search", params={"q": "边际效用"})
    assert pending.status_code == 200
    assert pending.json()["unknown"] is True
    assert client.get(
        "/api/knowledge/search", params={"q": "边际效用", "review_status": "pending"}
    ).status_code == 403

    client.post("/api/auth/logout")
    _login(client, "admin@know.test")
    admin_pending = client.get(
        "/api/knowledge/search",
        params={"q": "边际效用", "review_status": "pending"},
    )
    assert admin_pending.json()["unknown"] is False
    assert admin_pending.json()["results"][0]["trust_status"] == "pending_review"
    reviewed = client.post(
        f"/api/admin/knowledge/sources/{source['id']}/review",
        json={"status": "approved"},
    )
    assert reviewed.status_code == 200, reviewed.text

    client.post("/api/auth/logout")
    _login(client, "student@know.test")
    visible = client.get("/api/knowledge/search", params={"q": "边际效用"})
    assert visible.status_code == 200, visible.text
    assert visible.json()["unknown"] is False
    hit = visible.json()["results"][0]
    assert hit["source"]["original_name"] == "讲义.md"
    assert hit["chapter"]["title"] == "边际效用"
    assert hit["course"]["id"] == knowledge_env["course_id"]
    assert visible.json()["retrieval"]["full_text_available"] is False
    assert "降级" in visible.json()["retrieval"]["fallback_reason"]

    client.post("/api/auth/logout")
    _login(client, "other@know.test")
    denied = client.get(f"/api/knowledge/sources/{source['id']}")
    assert denied.status_code == 404
    hidden = client.get("/api/knowledge/search", params={"q": "边际效用"})
    assert hidden.status_code == 200
    assert hidden.json()["unknown"] is True


def test_manual_point_and_link_require_content_and_evidence(knowledge_env) -> None:
    client = knowledge_env["client"]
    _login(client, "teacher@know.test")
    source = client.post(
        "/api/knowledge/sources/upload",
        data={"course_id": knowledge_env["course_id"]},
        files={"file": ("资料.md", "# 第一章\n需求与供给。".encode(), "text/markdown")},
    ).json()
    client.post("/api/auth/logout")
    _login(client, "admin@know.test")
    client.post(f"/api/admin/knowledge/sources/{source['id']}/review", json={"status": "approved"})
    detail = client.get(f"/api/admin/knowledge/sources/{source['id']}").json()
    chapter_id = detail["chapters"][0]["id"]

    empty = client.post(
        "/api/admin/knowledge/points",
        json={"source_id": source["id"], "chapter_id": chapter_id, "name": "空知识点"},
    )
    assert empty.status_code == 201
    blocked = client.post(
        f"/api/admin/knowledge/points/{empty.json()['id']}/review",
        json={"status": "approved"},
    )
    assert blocked.status_code == 409

    point_ids = []
    for name, definition in (
        ("需求", "在其他条件不变时，消费者愿意且能够购买的数量。"),
        ("供给", "在其他条件不变时，生产者愿意且能够提供的数量。"),
    ):
        created = client.post(
            "/api/admin/knowledge/points",
            json={
                "source_id": source["id"],
                "chapter_id": chapter_id,
                "name": name,
                "definition": definition,
                "source_page": 1,
            },
        )
        assert created.status_code == 201, created.text
        point_id = created.json()["id"]
        point_ids.append(point_id)
        approved = client.post(
            f"/api/admin/knowledge/points/{point_id}/review",
            json={"status": "approved"},
        )
        assert approved.status_code == 200, approved.text

    candidate = client.post(
        "/api/admin/knowledge/links",
        json={
            "from_point_id": point_ids[0],
            "to_point_id": point_ids[1],
            "relation_type": "related",
        },
    )
    assert candidate.status_code == 201
    assert candidate.json()["status"] == "candidate"
    no_evidence = client.post(
        f"/api/admin/knowledge/links/{candidate.json()['id']}/review",
        json={"status": "approved"},
    )
    assert no_evidence.status_code == 409
    assert "没有证据" in no_evidence.json()["detail"]

    found = client.get("/api/knowledge/search", params={"q": "需求", "mode": "keyword"})
    assert found.status_code == 200, found.text
    point_hits = [item for item in found.json()["results"] if item["knowledge_point"]]
    assert point_hits
    assert point_hits[0]["knowledge_point"]["name"] == "需求"
    assert point_hits[0]["related_points"] == []
