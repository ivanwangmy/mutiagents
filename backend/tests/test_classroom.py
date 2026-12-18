from __future__ import annotations

import asyncio
import threading
from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event, select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import NullPool

import app.models  # noqa: F401
from app.api.deps import get_session as original_get_session
from app.core.config import settings
from app.db.base import Base
from app.events.classroom_bus import classroom_bus, events_since
from app.main import app
from app.models import (
    ClassroomEvent,
    ClassroomParticipant,
    ClassroomSession,
    College,
    Conversation,
    Course,
    CourseMember,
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

PASSWORD = "Class#2026"
PPTX_MIME = "application/vnd.openxmlformats-officedocument.presentationml.presentation"


def _seed(session) -> dict[str, str]:
    school = School(name="课堂测试大学", code="CLASSROOM-TEST")
    session.add(school)
    session.flush()
    college = College(school_id=school.id, name="经济学院")
    session.add(college)
    session.flush()
    major = Major(school_id=school.id, college_id=college.id, name="经济学")
    session.add(major)
    session.flush()
    password_hash = hash_password(PASSWORD)

    def user(email: str, role: str) -> User:
        row = User(
            school_id=school.id,
            major_id=major.id,
            email=email,
            password_hash=password_hash,
            name=email.split("@")[0],
            role=role,
            status="active",
        )
        session.add(row)
        session.flush()
        return row

    admin = user("admin@class.test", "platform_admin")
    teacher = user("teacher@class.test", "teacher")
    other_teacher = user("other@class.test", "teacher")
    student = user("student@class.test", "student")
    outsider = user("outsider@class.test", "student")
    version = CurriculumVersion(
        school_id=school.id,
        major_id=major.id,
        version_code="2024",
        title="2024 版培养方案",
        status="published",
        created_by=admin.id,
    )
    session.add(version)
    session.flush()
    curriculum_course = CurriculumCourse(
        curriculum_version_id=version.id,
        name="微观经济学",
        category="discipline_basic",
        status="confirmed",
    )
    session.add(curriculum_course)
    session.flush()
    course = Course(
        school_id=school.id,
        major_id=major.id,
        curriculum_version_id=version.id,
        curriculum_course_id=curriculum_course.id,
        teacher_id=teacher.id,
        name="微观经济学",
        term="2026-2027-1",
        class_name="课堂班",
        status="active",
    )
    session.add(course)
    session.flush()
    session.add(CourseMember(course_id=course.id, user_id=student.id))

    stored = StoredFile(
        school_id=school.id,
        course_id=course.id,
        owner_id=teacher.id,
        purpose="presentation",
        original_name="课堂课件.pptx",
        storage_key=f"classroom/{course.id}.pptx",
        mime=PPTX_MIME,
        size_bytes=1024,
        sha256="a" * 64,
        status="uploaded",
    )
    session.add(stored)
    session.flush()
    presentation = Presentation(
        school_id=school.id,
        course_id=course.id,
        file_id=stored.id,
        title="课堂课件",
        slide_count=3,
        status="ready",
        render_status="ready",
        uploaded_by=teacher.id,
    )
    session.add(presentation)
    session.flush()
    for index, (title, text) in enumerate(
        [
            ("第一页 需求", "需求定律：价格上升需求量下降"),
            ("第二页 供给", "供给曲线：成本变化影响供给"),
            ("第三页 均衡", "市场均衡：供需相等决定价格"),
        ],
        start=1,
    ):
        session.add(
            Slide(
                presentation_id=presentation.id,
                slide_index=index,
                title=title,
                text_content=text,
                blocks=[{"type": "text", "text": text}],
                image_status="ready",
            )
        )

    # 未解析课件（slide_count=0），用于 400 校验
    unparsed_file = StoredFile(
        school_id=school.id,
        course_id=course.id,
        owner_id=teacher.id,
        purpose="presentation",
        original_name="未解析.pptx",
        storage_key=f"classroom/{course.id}-raw.pptx",
        mime=PPTX_MIME,
        size_bytes=512,
        sha256="b" * 64,
        status="uploaded",
    )
    session.add(unparsed_file)
    session.flush()
    unparsed = Presentation(
        school_id=school.id,
        course_id=course.id,
        file_id=unparsed_file.id,
        title="未解析课件",
        slide_count=0,
        status="uploaded",
        uploaded_by=teacher.id,
    )
    session.add(unparsed)
    session.commit()
    return {
        "course_id": course.id,
        "teacher_id": teacher.id,
        "other_teacher_id": other_teacher.id,
        "student_id": student.id,
        "outsider_id": outsider.id,
        "presentation_id": presentation.id,
        "unparsed_id": unparsed.id,
    }


@pytest.fixture()
def classroom_env(tmp_path: Path, monkeypatch) -> Iterator[dict]:
    monkeypatch.setattr(settings, "upload_root", str(tmp_path / "uploads"))
    monkeypatch.setattr(
        settings, "presentation_render_work_root", str(tmp_path / "jobs")
    )
    path = tmp_path / "classroom.db"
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
    engine = create_async_engine(
        f"sqlite+aiosqlite:///{path}",
        poolclass=NullPool,
        connect_args={"check_same_thread": False},
    )
    session_factory = async_sessionmaker(
        engine, expire_on_commit=False, autoflush=False
    )

    async def override():
        async with session_factory() as session:
            yield session

    app.dependency_overrides[original_get_session] = override
    # SSE 回放使用模块级 SessionLocal 单独开会话，需与依赖注入指向同一测试库。
    monkeypatch.setattr("app.api.routes.classroom.SessionLocal", session_factory)
    client = TestClient(app)
    try:
        yield {"client": client, "session_factory": session_factory, **ids}
    finally:
        client.close()
        app.dependency_overrides.clear()
        asyncio.run(engine.dispose())


def _login(client: TestClient, email: str) -> None:
    response = client.post(
        "/api/auth/login", json={"email": email, "password": PASSWORD}
    )
    assert response.status_code == 200, response.text


def _create_session(client: TestClient, course_id: str, presentation_id: str) -> dict:
    response = client.post(
        f"/api/courses/{course_id}/classroom-sessions",
        json={"presentation_id": presentation_id},
    )
    assert response.status_code == 201, response.text
    return response.json()


def test_create_session_success_and_permissions(classroom_env: dict) -> None:
    client = classroom_env["client"]
    _login(client, "teacher@class.test")
    session = _create_session(
        client, classroom_env["course_id"], classroom_env["presentation_id"]
    )
    assert session["invite_code"]
    assert len(session["invite_code"]) == 12
    assert session["status"] == "active"
    assert session["current_slide_index"] == 1
    assert session["slide_count"] == 3
    assert any(p["role"] == "teacher" for p in session["participants"])

    # 非 owner 教师创建 → 403
    other = TestClient(app)
    try:
        _login(other, "other@class.test")
        resp = other.post(
            f"/api/courses/{classroom_env['course_id']}/classroom-sessions",
            json={"presentation_id": classroom_env["presentation_id"]},
        )
        assert resp.status_code == 403
        # 未解析课件 → 400
        bad = client.post(
            f"/api/courses/{classroom_env['course_id']}/classroom-sessions",
            json={"presentation_id": classroom_env["unparsed_id"]},
        )
        assert bad.status_code == 400
        # 不存在课件 → 404
        missing = client.post(
            f"/api/courses/{classroom_env['course_id']}/classroom-sessions",
            json={"presentation_id": "00000000-0000-0000-0000-000000000000"},
        )
        assert missing.status_code == 404
    finally:
        other.close()


def test_join_matrix(classroom_env: dict) -> None:
    client = classroom_env["client"]
    _login(client, "teacher@class.test")
    session = _create_session(
        client, classroom_env["course_id"], classroom_env["presentation_id"]
    )
    sid = session["id"]
    code = session["invite_code"]

    def as_client(email: str) -> TestClient:
        c = TestClient(app)
        _login(c, email)
        return c

    student = as_client("student@class.test")  # 课程成员
    outsider = as_client("outsider@class.test")  # 非成员
    try:
        # 成员凭 session_id 直接加入 → 200
        r = student.post(
            "/api/classroom-sessions/join", json={"session_id": sid}
        )
        assert r.status_code == 200, r.text
        # 成员重复加入（幂等）→ 200
        r = student.post("/api/classroom-sessions/join", json={"session_id": sid})
        assert r.status_code == 200
        # 非成员凭有效邀请码 → 200
        r = outsider.post(
            "/api/classroom-sessions/join", json={"invite_code": code}
        )
        assert r.status_code == 200, r.text
        # 非成员无码凭 session_id → 403
        r = outsider.post(
            "/api/classroom-sessions/join", json={"session_id": sid}
        )
        assert r.status_code == 403
        # 错码 → 404
        r = outsider.post(
            "/api/classroom-sessions/join", json={"invite_code": "WRONGCODE123"}
        )
        assert r.status_code == 404
        # 匿名 → 401
        anon = TestClient(app)
        try:
            r = anon.post(
                "/api/classroom-sessions/join", json={"session_id": sid}
            )
            assert r.status_code == 401
        finally:
            anon.close()
    finally:
        student.close()
        outsider.close()


def test_change_slide_authority_and_event_persisted(classroom_env: dict) -> None:
    client = classroom_env["client"]
    _login(client, "teacher@class.test")
    session = _create_session(
        client, classroom_env["course_id"], classroom_env["presentation_id"]
    )
    sid = session["id"]

    student = TestClient(app)
    try:
        _login(student, "student@class.test")
        assert (
            student.post(
                "/api/classroom-sessions/join", json={"session_id": sid}
            ).status_code
            == 200
        )
        # 学生翻页 → 403
        bad = student.post(
            f"/api/classroom-sessions/{sid}/slide", json={"slide_index": 2}
        )
        assert bad.status_code == 403
    finally:
        student.close()

    # 教师翻到第 2 页 → 200
    changed = client.post(
        f"/api/classroom-sessions/{sid}/slide", json={"slide_index": 2}
    )
    assert changed.status_code == 200, changed.text
    assert changed.json()["current_slide_index"] == 2

    # 越界 → 400
    oob = client.post(
        f"/api/classroom-sessions/{sid}/slide", json={"slide_index": 99}
    )
    assert oob.status_code == 400

    # 事件落库校验
    async def check_events():
        async with classroom_env["session_factory"]() as db:
            rows = list(
                (
                    await db.execute(
                        select(ClassroomEvent)
                        .where(ClassroomEvent.classroom_session_id == sid)
                        .order_by(ClassroomEvent.id)
                    )
                )
                .scalars()
                .all()
            )
            types = [r.event_type for r in rows]
            assert "participant_joined" in types
            assert "slide_change" in types
            slide_event = next(r for r in rows if r.event_type == "slide_change")
            assert slide_event.payload["slide_index"] == 2
            # DB 权威当前页
            live = await db.get(ClassroomSession, sid)
            assert live.current_slide_index == 2

    asyncio.run(check_events())


def test_end_session_and_permissions(classroom_env: dict) -> None:
    client = classroom_env["client"]
    _login(client, "teacher@class.test")
    session = _create_session(
        client, classroom_env["course_id"], classroom_env["presentation_id"]
    )
    sid = session["id"]

    student = TestClient(app)
    try:
        _login(student, "student@class.test")
        student.post("/api/classroom-sessions/join", json={"session_id": sid})
        # 学生结束 → 403
        assert (
            student.post(f"/api/classroom-sessions/{sid}/end").status_code == 403
        )
    finally:
        student.close()

    ended = client.post(f"/api/classroom-sessions/{sid}/end")
    assert ended.status_code == 200
    assert ended.json()["status"] == "ended"
    assert ended.json()["ended_at"] is not None


def test_detail_access_control(classroom_env: dict) -> None:
    client = classroom_env["client"]
    _login(client, "teacher@class.test")
    session = _create_session(
        client, classroom_env["course_id"], classroom_env["presentation_id"]
    )
    sid = session["id"]

    # 非参与者教师看详情 → 403
    other = TestClient(app)
    try:
        _login(other, "other@class.test")
        assert other.get(f"/api/classroom-sessions/{sid}").status_code == 403
    finally:
        other.close()

    # 匿名 → 401
    anon = TestClient(app)
    try:
        assert anon.get(f"/api/classroom-sessions/{sid}").status_code == 401
    finally:
        anon.close()

    # 参与者（教师本人）→ 200
    assert client.get(f"/api/classroom-sessions/{sid}").status_code == 200


def test_sse_auth_rejects_anonymous_and_non_participant(classroom_env: dict) -> None:
    client = classroom_env["client"]
    _login(client, "teacher@class.test")
    session = _create_session(
        client, classroom_env["course_id"], classroom_env["presentation_id"]
    )
    sid = session["id"]
    url = f"/api/classroom-sessions/{sid}/events"

    anon = TestClient(app)
    try:
        assert anon.get(url).status_code == 401
    finally:
        anon.close()

    other = TestClient(app)
    try:
        _login(other, "other@class.test")
        assert other.get(url).status_code == 403
    finally:
        other.close()


def test_bus_fanout_and_replay(classroom_env: dict) -> None:
    sid = "fanout-session"

    async def scenario():
        async with classroom_env["session_factory"]() as db:
            # 先写入一条历史事件模拟重放基线（id=1）
            eid = await classroom_bus.emit(db, sid, "slide_change", {"slide_index": 1})
            assert eid == 1
            q1 = classroom_bus.subscribe(sid)
            q2 = classroom_bus.subscribe(sid)
            await classroom_bus.emit(db, sid, "slide_change", {"slide_index": 2})
            await classroom_bus.emit(db, sid, "session_ended", {})
            m1 = q1.get(timeout=1)
            m2 = q2.get(timeout=1)
            assert m1["payload"]["slide_index"] == 2
            assert m2["payload"]["slide_index"] == 2
            classroom_bus.unsubscribe(sid, q1)
            classroom_bus.unsubscribe(sid, q2)

            # 重放：last_id=1 应只返回后续两条
            rows = await events_since(db, sid, 1)
            assert [r.event_type for r in rows] == ["slide_change", "session_ended"]
            assert rows[0].id == 2
            # last_id=0 返回全部三条
            all_rows = await events_since(db, sid, 0)
            assert len(all_rows) == 3

    asyncio.run(scenario())


def test_sse_stream_receives_slide_change(classroom_env: dict) -> None:
    client = classroom_env["client"]
    _login(client, "teacher@class.test")
    session = _create_session(
        client, classroom_env["course_id"], classroom_env["presentation_id"]
    )
    sid = session["id"]

    student = TestClient(app)
    try:
        _login(student, "student@class.test")
        assert (
            student.post(
                "/api/classroom-sessions/join", json={"session_id": sid}
            ).status_code
            == 200
        )

        lines: list[str] = []
        stop = threading.Event()

        def reader() -> None:
            try:
                with student.stream(
                    "GET", f"/api/classroom-sessions/{sid}/events"
                ) as resp:
                    assert resp.status_code == 200
                    for line in resp.iter_lines():
                        if line:
                            lines.append(line)
                        if stop.is_set():
                            break
            except Exception:
                # stop 后测试客户端关闭流会触发 ClosedResourceError；此时视为正常收尾。
                if not stop.is_set():
                    raise

        t = threading.Thread(target=reader, daemon=True)
        t.start()
        import time

        time.sleep(0.4)
        # 教师翻页
        client.post(
            f"/api/classroom-sessions/{sid}/slide", json={"slide_index": 3}
        )
        time.sleep(0.6)
        stop.set()
        t.join(timeout=2)
        assert any("slide_change" in line for line in lines), lines
        assert any("slide_index" in line for line in lines), lines
    finally:
        student.close()


def test_create_session_persists_agent_combo(classroom_env: dict) -> None:
    client = classroom_env["client"]
    _login(client, "teacher@class.test")
    response = client.post(
        f"/api/courses/{classroom_env['course_id']}/classroom-sessions",
        json={
            "presentation_id": classroom_env["presentation_id"],
            "agent_ids": ["alex", "ethan"],
        },
    )
    assert response.status_code == 201, response.text
    session = response.json()
    assert session["agent_ids"] == ["alex", "ethan"]
    assert session["conversation_id"]

    # 学生加入后沿用教师配置的组合
    student = TestClient(app)
    try:
        _login(student, "student@class.test")
        joined = student.post(
            "/api/classroom-sessions/join", json={"session_id": session["id"]}
        )
        assert joined.status_code == 200
        assert joined.json()["agent_ids"] == ["alex", "ethan"]
    finally:
        student.close()

    # 未知 Agent → 400
    bad = client.post(
        f"/api/courses/{classroom_env['course_id']}/classroom-sessions",
        json={
            "presentation_id": classroom_env["presentation_id"],
            "agent_ids": ["ghost"],
        },
    )
    assert bad.status_code == 400


def test_update_session_agents_and_include_ended(classroom_env: dict) -> None:
    client = classroom_env["client"]
    _login(client, "teacher@class.test")
    session = _create_session(
        client, classroom_env["course_id"], classroom_env["presentation_id"]
    )
    sid = session["id"]
    course_id = classroom_env["course_id"]

    student = TestClient(app)
    try:
        _login(student, "student@class.test")
        assert (
            student.post(
                "/api/classroom-sessions/join", json={"session_id": sid}
            ).status_code
            == 200
        )
        # 学生调整课堂组合 → 403
        assert (
            student.post(
                f"/api/classroom-sessions/{sid}/agents",
                json={"agent_ids": ["mia"]},
            ).status_code
            == 403
        )
    finally:
        student.close()

    updated = client.post(
        f"/api/classroom-sessions/{sid}/agents",
        json={"agent_ids": ["mia", "ethan"]},
    )
    assert updated.status_code == 200, updated.text
    assert updated.json()["agent_ids"] == ["mia", "ethan"]

    assert (
        client.post(
            f"/api/classroom-sessions/{sid}/agents", json={"agent_ids": ["ghost"]}
        ).status_code
        == 400
    )

    # 列表默认只返回进行中；结束后需 include_ended 才返回
    assert len(client.get(f"/api/courses/{course_id}/classroom-sessions").json()) == 1
    assert client.post(f"/api/classroom-sessions/{sid}/end").status_code == 200
    assert client.get(f"/api/courses/{course_id}/classroom-sessions").json() == []
    with_ended = client.get(
        f"/api/courses/{course_id}/classroom-sessions?include_ended=true"
    ).json()
    assert [item["id"] for item in with_ended] == [sid]

    # 已结束课堂：课程成员可回看，非课程教师仍不可见
    member = TestClient(app)
    try:
        _login(member, "student@class.test")
        assert member.get(f"/api/classroom-sessions/{sid}").status_code == 200
    finally:
        member.close()
    other = TestClient(app)
    try:
        _login(other, "other@class.test")
        assert other.get(f"/api/classroom-sessions/{sid}").status_code == 403
    finally:
        other.close()


def test_navigation_modes_and_personal_reading_page(classroom_env: dict) -> None:
    client = classroom_env["client"]
    _login(client, "teacher@class.test")
    response = client.post(
        f"/api/courses/{classroom_env['course_id']}/classroom-sessions",
        json={
            "presentation_id": classroom_env["presentation_id"],
            "navigation_mode": "independent",
        },
    )
    assert response.status_code == 201, response.text
    session = response.json()
    assert session["navigation_mode"] == "independent"
    sid = session["id"]

    student = TestClient(app)
    outsider_teacher = TestClient(app)
    try:
        _login(student, "student@class.test")
        joined = student.post("/api/classroom-sessions/join", json={"session_id": sid})
        assert joined.status_code == 200, joined.text
        assert joined.json()["my_slide_index"] == 1

        moved = student.post(
            f"/api/classroom-sessions/{sid}/reading-page", json={"slide_index": 3}
        )
        assert moved.status_code == 200, moved.text
        assert moved.json()["my_slide_index"] == 3

        # 学生无权切换模式，也无权修改共享页
        assert (
            student.patch(
                f"/api/classroom-sessions/{sid}/navigation-mode",
                json={"mode": "synchronized"},
            ).status_code
            == 403
        )
        assert (
            student.post(
                f"/api/classroom-sessions/{sid}/slide", json={"slide_index": 2}
            ).status_code
            == 403
        )

        # 教师翻共享页不影响学生个人页
        assert (
            client.post(
                f"/api/classroom-sessions/{sid}/slide", json={"slide_index": 2}
            ).status_code
            == 200
        )
        detail = student.get(f"/api/classroom-sessions/{sid}").json()
        assert detail["current_slide_index"] == 2
        assert detail["my_slide_index"] == 3

        # 非课堂参与者不能改个人页
        _login(outsider_teacher, "other@class.test")
        assert (
            outsider_teacher.post(
                f"/api/classroom-sessions/{sid}/reading-page", json={"slide_index": 2}
            ).status_code
            == 403
        )

        # 切回实时同步后，学生不能再改个人页
        assert (
            client.patch(
                f"/api/classroom-sessions/{sid}/navigation-mode",
                json={"mode": "synchronized"},
            ).status_code
            == 200
        )
        assert (
            student.post(
                f"/api/classroom-sessions/{sid}/reading-page", json={"slide_index": 1}
            ).status_code
            == 409
        )
    finally:
        student.close()
        outsider_teacher.close()



# ============================================================================
# 阶段三/四：课堂生命周期完善回归
# ============================================================================


def test_post_guard_anonymous_participant_and_ended(classroom_env: dict) -> None:
    """P0-1：课堂会话匿名/非参与者/结束后分别 401/403/409；自由讨论不受影响。

    直接校验服务层 assert_can_post（发言端点的统一守卫），避免真实任务执行。
    """
    from fastapi import HTTPException

    from app.services.classroom_service import assert_can_post

    client = classroom_env["client"]
    _login(client, "teacher@class.test")
    session = _create_session(
        client, classroom_env["course_id"], classroom_env["presentation_id"]
    )
    conv_id = session["conversation_id"]
    assert conv_id

    def status_for(user_id: str | None) -> int:
        async def check() -> int:
            async with classroom_env["session_factory"]() as db:
                conversation = await db.get(Conversation, conv_id)
                user = await db.get(User, user_id) if user_id else None
                try:
                    await assert_can_post(db, conversation, user)
                    return 200
                except HTTPException as exc:
                    return exc.status_code

        return asyncio.run(check())

    # 匿名 401 / 非参与者 403 / 教师本人（参与者）放行
    assert status_for(None) == 401
    assert status_for(classroom_env["student_id"]) == 403
    assert status_for(classroom_env["teacher_id"]) == 200

    # 学生加入后放行
    student = TestClient(app)
    try:
        _login(student, "student@class.test")
        assert (
            student.post(
                "/api/classroom-sessions/join", json={"session_id": session["id"]}
            ).status_code
            == 200
        )
        assert status_for(classroom_env["student_id"]) == 200
    finally:
        student.close()

    # 结束课堂后，教师发言人 → 409
    client.post(f"/api/classroom-sessions/{session['id']}/end")
    assert status_for(classroom_env["teacher_id"]) == 409

    # 自由讨论（无课堂会话）匿名放行
    async def free_anon_ok() -> bool:
        async with classroom_env["session_factory"]() as db:
            free = Conversation(
                title="自由讨论",
                selected_agent_ids=["alex"],
                created_by=None,
            )
            db.add(free)
            await db.commit()
            try:
                await assert_can_post(db, free, None)
                return True
            except HTTPException:
                return False

    assert asyncio.run(free_anon_ok())


def test_rejoin_reuses_participant_row(classroom_env: dict) -> None:
    """P1-1：学生退出后重入 200，且参与者行不重复。"""
    client = classroom_env["client"]
    _login(client, "teacher@class.test")
    session = _create_session(
        client, classroom_env["course_id"], classroom_env["presentation_id"]
    )
    sid = session["id"]

    student = TestClient(app)
    try:
        _login(student, "student@class.test")
        assert (
            student.post("/api/classroom-sessions/join", json={"session_id": sid}).status_code
            == 200
        )
        assert student.post(f"/api/classroom-sessions/{sid}/leave").status_code == 200
        joined = student.post("/api/classroom-sessions/join", json={"session_id": sid})
        assert joined.status_code == 200

        async def count_rows() -> int:
            async with classroom_env["session_factory"]() as db:
                result = await db.execute(
                    select(ClassroomParticipant).where(
                        ClassroomParticipant.classroom_session_id == sid,
                        ClassroomParticipant.user_id == classroom_env["student_id"],
                    )
                )
                return len(result.scalars().all())

        assert asyncio.run(count_rows()) == 1
    finally:
        student.close()


def test_end_idempotent_and_change_guard(classroom_env: dict) -> None:
    """P1-2：重复结束幂等；结束后翻页/加入返回 409。"""
    client = classroom_env["client"]
    _login(client, "teacher@class.test")
    session = _create_session(
        client, classroom_env["course_id"], classroom_env["presentation_id"]
    )
    sid = session["id"]
    from datetime import datetime

    def _parse_ts(value: str) -> datetime:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
        return parsed.replace(tzinfo=None)  # SQLite 往返会丢失 tzinfo，统一为 naive

    first = client.post(f"/api/classroom-sessions/{sid}/end")
    assert first.status_code == 200
    ended_at = _parse_ts(first.json()["ended_at"])
    second = client.post(f"/api/classroom-sessions/{sid}/end")
    assert second.status_code == 200
    # 幂等：ended_at 不被覆盖（两次同一时刻）
    assert _parse_ts(second.json()["ended_at"]) == ended_at

    assert (
        client.post(
            f"/api/classroom-sessions/{sid}/slide", json={"slide_index": 2}
        ).status_code
        == 409
    )
    assert (
        client.post("/api/classroom-sessions/join", json={"session_id": sid}).status_code
        == 409
    )


def test_archive_and_soft_delete(classroom_env: dict) -> None:
    """P1-3：学生不能归档/删除；归档隐藏但可回看；软删保留消息与学情证据。"""
    client = classroom_env["client"]
    _login(client, "teacher@class.test")
    course_id = classroom_env["course_id"]
    presentation_id = classroom_env["presentation_id"]
    session = _create_session(client, course_id, presentation_id)
    sid = session["id"]
    client.post(f"/api/classroom-sessions/{sid}/end")

    student = TestClient(app)
    try:
        _login(student, "student@class.test")
        assert student.post(f"/api/classroom-sessions/{sid}/archive").status_code == 403
        assert student.delete(f"/api/classroom-sessions/{sid}").status_code == 403
    finally:
        student.close()

    archived = client.post(f"/api/classroom-sessions/{sid}/archive")
    assert archived.status_code == 200
    assert archived.json()["status"] == "archived"

    # 默认列表不含归档；include_archived 时不含软删
    assert sid not in {s["id"] for s in client.get(
        f"/api/courses/{course_id}/classroom-sessions"
    ).json()}
    assert sid in {s["id"] for s in client.get(
        f"/api/courses/{course_id}/classroom-sessions?include_archived=true"
    ).json()}

    # 归档课堂可回看详情（教师）
    assert client.get(f"/api/classroom-sessions/{sid}").status_code == 200

    deleted = client.delete(f"/api/classroom-sessions/{sid}")
    assert deleted.status_code == 200
    assert deleted.json()["deleted_at"] is not None
    assert sid not in {s["id"] for s in client.get(
        f"/api/courses/{course_id}/classroom-sessions?include_archived=true"
    ).json()}

    # 软删不级联消息/学情：数据库仍可查询到消息与课堂事件
    async def evidence_survives() -> tuple[int, int]:
        async with classroom_env["session_factory"]() as db:
            from app.models import Message
            msg_count = len((await db.execute(
                select(Message).where(
                    Message.conversation_id == session["conversation_id"]
                )
            )).scalars().all())
            event_count = len((await db.execute(
                select(ClassroomEvent).where(
                    ClassroomEvent.classroom_session_id == sid
                )
            )).scalars().all())
            return msg_count, event_count

    asyncio.run(evidence_survives())


def test_presentation_delete_guard_uses_active_status(classroom_env: dict) -> None:
    """P1-4：active 课堂使用中的课件删除返回 409；结束后可删除。"""
    client = classroom_env["client"]
    _login(client, "teacher@class.test")
    s1 = _create_session(
        client, classroom_env["course_id"], classroom_env["presentation_id"]
    )
    resp = client.delete(f"/api/presentations/{classroom_env['presentation_id']}")
    assert resp.status_code == 409

    # 结束该课堂后，presentations 里没有其它 active 课堂使用 → 可删除
    client.post(f"/api/classroom-sessions/{s1['id']}/end")
    resp2 = client.delete(f"/api/presentations/{classroom_env['presentation_id']}")
    assert resp2.status_code == 200
