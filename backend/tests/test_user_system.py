from __future__ import annotations

import asyncio
from collections.abc import Iterator
from datetime import timedelta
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
from app.main import app
from app.models import (
    College,
    CurriculumCourse,
    CurriculumVersion,
    Major,
    School,
    User,
    UserSession,
)
from app.security.passwords import hash_password
from app.security.sessions import hash_token

PASSWORD = "Passw0rd!"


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
    sync_session.flush()
    version = CurriculumVersion(
        school_id=school.id,
        major_id=major.id,
        version_code="2024",
        title="测试培养方案",
        status="published",
    )
    sync_session.add(version)
    sync_session.flush()
    course = CurriculumCourse(
        curriculum_version_id=version.id,
        name="微观经济学",
        category="discipline_basic",
    )
    sync_session.add(course)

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
    teacher2 = add_user("teacher2@test.edu", "teacher")
    student = add_user("student@test.edu", "student")
    sync_session.commit()
    return {
        "school_id": school.id,
        "curriculum_course_id": course.id,
        "admin_id": admin.id,
        "teacher_id": teacher.id,
        "teacher2_id": teacher2.id,
        "student_id": student.id,
    }


@pytest.fixture()
def env(tmp_path: Path) -> Iterator[dict]:
    db_path = tmp_path / "round3.db"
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
    def _fk(dbapi_connection, _record):  # pragma: no cover - sqlite 测试开关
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
            "db_path": db_path,
            **ids,
        }
    finally:
        app.dependency_overrides.clear()
        asyncio.run(async_engine.dispose())


def _login(client: TestClient, email: str, password: str = PASSWORD):
    return client.post("/api/auth/login", json={"email": email, "password": password})


def _run(coro):
    return asyncio.run(coro)


def _set_session_expired(session_factory, token: str, *, idle_delta: int) -> None:
    async def _inner():
        async with session_factory() as session:
            row = await session.get(UserSession, hash_token(token))
            assert row is not None
            now = row.last_seen_at
            row.idle_expires_at = now + timedelta(seconds=idle_delta)
            session.add(row)
            await session.commit()

    _run(_inner())


def test_unauthenticated_requests_are_rejected(env) -> None:
    client: TestClient = env["client"]
    for method, path in [
        ("get", "/api/auth/me"),
        ("get", "/api/courses"),
        ("get", "/api/admin/users"),
        ("post", "/api/courses/join"),
    ]:
        response = getattr(client, method)(path)
        assert response.status_code == 401, path


def test_register_login_logout_and_password_change(env) -> None:
    client: TestClient = env["client"]
    response = client.post(
        "/api/auth/register",
        json={
            "email": "New.Student@Test.edu",
            "password": PASSWORD,
            "name": "新同学",
            "role": "teacher",
        },
    )
    assert response.status_code == 201
    body = response.json()
    # 注册忽略客户端 role，强制学生并小写邮箱
    assert body["user"]["role"] == "student"
    assert body["user"]["email"] == "new.student@test.edu"
    assert client.cookies.get(settings.session_cookie_name)

    assert client.get("/api/auth/me").status_code == 200
    assert client.post("/api/auth/logout").status_code == 204
    assert client.get("/api/auth/me").status_code == 401

    assert _login(client, "new.student@test.edu", "wrong-password").status_code == 401
    assert _login(client, "new.student@test.edu").status_code == 200

    changed = client.post(
        "/api/auth/change-password",
        json={"current_password": PASSWORD, "new_password": "NewPassw0rd!"},
    )
    assert changed.status_code == 200
    assert changed.json()["relogin_required"] is True
    # 改密后全部会话失效，需要重新登录
    assert client.get("/api/auth/me").status_code == 401
    assert _login(client, "new.student@test.edu", "NewPassw0rd!").status_code == 200


def test_register_validation_and_duplicate(env) -> None:
    client: TestClient = env["client"]
    assert (
        client.post(
            "/api/auth/register",
            json={"email": "bad-email", "password": PASSWORD, "name": "甲"},
        ).status_code
        == 400
    )
    assert (
        client.post(
            "/api/auth/register",
            json={"email": "weak@test.edu", "password": "123", "name": "乙"},
        ).status_code
        == 400
    )
    assert (
        client.post(
            "/api/auth/register",
            json={"email": "student@test.edu", "password": PASSWORD, "name": "丙"},
        ).status_code
        == 409
    )


def test_session_token_stored_as_hash_only(env) -> None:
    client: TestClient = env["client"]
    assert _login(client, "student@test.edu").status_code == 200
    raw_token = client.cookies.get(settings.session_cookie_name)
    assert raw_token

    async def _inner():
        async with env["session_factory"]() as session:
            rows = (await session.execute(select(UserSession))).scalars().all()
            return rows

    rows = _run(_inner())
    assert rows
    assert all(row.token_hash != raw_token for row in rows)
    assert any(row.token_hash == hash_token(raw_token) for row in rows)


def test_expired_session_is_rejected(env) -> None:
    client: TestClient = env["client"]
    assert _login(client, "student@test.edu").status_code == 200
    raw_token = client.cookies.get(settings.session_cookie_name)
    _set_session_expired(env["session_factory"], raw_token, idle_delta=-1)
    assert client.get("/api/auth/me").status_code == 401


def test_must_change_password_gate(env) -> None:
    client: TestClient = env["client"]
    login = _login(client, "admin@test.edu")
    assert login.status_code == 200
    assert login.json()["must_change_password"] is True

    blocked = client.get("/api/admin/users")
    assert blocked.status_code == 403
    assert "修改初始密码" in blocked.json()["detail"]

    changed = client.post(
        "/api/auth/change-password",
        json={"current_password": PASSWORD, "new_password": "AdminPassw0rd!"},
    )
    assert changed.status_code == 200
    assert _login(client, "admin@test.edu", "AdminPassw0rd!").status_code == 200
    assert client.get("/api/admin/users").status_code == 200


def test_student_cannot_use_teacher_or_admin_endpoints(env) -> None:
    client: TestClient = env["client"]
    assert _login(client, "student@test.edu").status_code == 200
    assert client.get("/api/admin/users").status_code == 403
    assert client.get("/api/curriculum/options").status_code == 403
    created = client.post(
        "/api/courses",
        json={
            "name": "越权课程",
            "term": "2024-2025-1",
            "class_name": "1 班",
            "curriculum_course_id": env["curriculum_course_id"],
        },
    )
    assert created.status_code == 403
    # 学生不能给自己授予教师角色
    assert (
        client.post(
            f"/api/admin/users/{env['student_id']}/role", json={"role": "teacher"}
        ).status_code
        == 403
    )


def _create_course(client: TestClient, curriculum_course_id: str, name: str = "微观经济学") -> dict:
    response = client.post(
        "/api/courses",
        json={
            "name": name,
            "term": "2024-2025-1",
            "class_name": "智能商务 1 班",
            "curriculum_course_id": curriculum_course_id,
        },
    )
    assert response.status_code == 201, response.text
    return response.json()


def test_teacher_course_invitation_and_student_join(env) -> None:
    client: TestClient = env["client"]
    assert _login(client, "teacher@test.edu").status_code == 200
    course = _create_course(client, env["curriculum_course_id"])
    assert course["teacher_id"] == env["teacher_id"]

    # 邀请码参数后端强校验
    assert (
        client.post(
            f"/api/courses/{course['id']}/invitations",
            json={"valid_days": 0, "max_uses": 10},
        ).status_code
        == 400
    )
    assert (
        client.post(
            f"/api/courses/{course['id']}/invitations",
            json={"valid_days": 31, "max_uses": 10},
        ).status_code
        == 400
    )
    assert (
        client.post(
            f"/api/courses/{course['id']}/invitations",
            json={"valid_days": 7, "max_uses": 501},
        ).status_code
        == 400
    )

    created = client.post(
        f"/api/courses/{course['id']}/invitations",
        json={"valid_days": 3, "max_uses": 5},
    )
    assert created.status_code == 201, created.text
    invitation = created.json()
    assert invitation["valid_days"] == 3
    assert invitation["max_uses"] == 5
    code = invitation["code"]
    assert code and len(code) == 10

    # 列表不再返回明文邀请码
    listed = client.get(f"/api/courses/{course['id']}/invitations").json()
    assert listed[0]["code"] is None
    assert listed[0]["code_prefix"] == code[:4]

    assert client.post("/api/auth/logout").status_code == 204
    assert _login(client, "student@test.edu").status_code == 200
    joined = client.post("/api/courses/join", json={"code": code})
    assert joined.status_code == 200, joined.text
    assert joined.json()["already_member"] is False
    assert joined.json()["course"]["member_count"] == 1

    again = client.post("/api/courses/join", json={"code": code})
    assert again.status_code == 200
    assert again.json()["already_member"] is True

    mine = client.get("/api/courses").json()
    assert [item["id"] for item in mine] == [course["id"]]

    # 学生只能看到同课成员姓名，看不到账号信息
    members = client.get(f"/api/courses/{course['id']}/members")
    assert members.status_code == 200
    assert members.json()[0]["email"] is None

    # 邀请码次数只扣一次
    assert client.post("/api/auth/logout").status_code == 204
    assert _login(client, "teacher@test.edu").status_code == 200
    invitations = client.get(f"/api/courses/{course['id']}/invitations").json()
    assert invitations[0]["used_count"] == 1


def test_invalid_and_revoked_invitation_rejected(env) -> None:
    client: TestClient = env["client"]
    assert _login(client, "teacher@test.edu").status_code == 200
    course = _create_course(client, env["curriculum_course_id"])
    invitation = client.post(
        f"/api/courses/{course['id']}/invitations", json={}
    ).json()
    assert invitation["valid_days"] == settings.invitation_default_valid_days
    assert invitation["max_uses"] == settings.invitation_default_max_uses

    assert client.post("/api/auth/logout").status_code == 204
    assert _login(client, "student@test.edu").status_code == 200
    assert client.post("/api/courses/join", json={"code": "NOT-A-CODE"}).status_code == 400

    assert client.post("/api/auth/logout").status_code == 204
    assert _login(client, "teacher@test.edu").status_code == 200
    revoked = client.post(
        f"/api/courses/{course['id']}/invitations/{invitation['id']}/revoke"
    )
    assert revoked.status_code == 200
    assert revoked.json()["status"] == "revoked"

    assert client.post("/api/auth/logout").status_code == 204
    assert _login(client, "student@test.edu").status_code == 200
    assert (
        client.post("/api/courses/join", json={"code": invitation["code"]}).status_code
        == 400
    )


def test_invitation_use_limit_is_enforced(env) -> None:
    client: TestClient = env["client"]
    assert _login(client, "teacher@test.edu").status_code == 200
    course = _create_course(client, env["curriculum_course_id"])
    invitation = client.post(
        f"/api/courses/{course['id']}/invitations",
        json={"valid_days": 1, "max_uses": 1},
    ).json()

    assert client.post("/api/auth/logout").status_code == 204
    assert _login(client, "student@test.edu").status_code == 200
    assert client.post("/api/courses/join", json={"code": invitation["code"]}).status_code == 200

    assert client.post("/api/auth/logout").status_code == 204
    assert (
        client.post(
            "/api/auth/register",
            json={"email": "second@test.edu", "password": PASSWORD, "name": "第二位"},
        ).status_code
        == 201
    )
    exceeded = client.post("/api/courses/join", json={"code": invitation["code"]})
    assert exceeded.status_code == 400

    assert client.post("/api/auth/logout").status_code == 204
    assert _login(client, "teacher@test.edu").status_code == 200
    members = client.get(f"/api/courses/{course['id']}/members").json()
    assert len(members) == 1


def test_teacher_cannot_touch_other_teacher_course(env) -> None:
    client: TestClient = env["client"]
    assert _login(client, "teacher@test.edu").status_code == 200
    course = _create_course(client, env["curriculum_course_id"])
    assert client.post("/api/auth/logout").status_code == 204

    assert _login(client, "teacher2@test.edu").status_code == 200
    assert (
        client.patch(
            f"/api/courses/{course['id']}", json={"name": "被篡改的课程"}
        ).status_code
        == 403
    )
    # 非课程成员看不到成员名单（用 404 避免探测）
    assert client.get(f"/api/courses/{course['id']}/members").status_code in {403, 404}
    assert (
        client.post(f"/api/courses/{course['id']}/invitations", json={}).status_code
        == 403
    )
    assert client.get("/api/courses").json() == []


def test_teacher_can_remove_member_and_student_can_leave(env) -> None:
    client: TestClient = env["client"]
    assert _login(client, "teacher@test.edu").status_code == 200
    course = _create_course(client, env["curriculum_course_id"])
    invitation = client.post(f"/api/courses/{course['id']}/invitations", json={}).json()

    assert client.post("/api/auth/logout").status_code == 204
    assert _login(client, "student@test.edu").status_code == 200
    assert client.post("/api/courses/join", json={"code": invitation["code"]}).status_code == 200
    assert client.post(f"/api/courses/{course['id']}/leave").status_code == 200
    assert client.get("/api/courses").json() == []
    # 退出后可重新加入
    assert client.post("/api/courses/join", json={"code": invitation["code"]}).status_code == 200

    assert client.post("/api/auth/logout").status_code == 204
    assert _login(client, "teacher@test.edu").status_code == 200
    removed = client.delete(
        f"/api/courses/{course['id']}/members/{env['student_id']}"
    )
    assert removed.status_code == 200
    assert client.get(f"/api/courses/{course['id']}/members").json() == []


def test_admin_can_grant_teacher_role(env) -> None:
    client: TestClient = env["client"]
    assert _login(client, "admin@test.edu").status_code == 200
    # 首次登录必须先改密
    client.post(
        "/api/auth/change-password",
        json={"current_password": PASSWORD, "new_password": "AdminPassw0rd!"},
    )
    assert _login(client, "admin@test.edu", "AdminPassw0rd!").status_code == 200

    granted = client.post(
        f"/api/admin/users/{env['student_id']}/role",
        json={"role": "teacher", "reason": "课程负责人"},
    )
    assert granted.status_code == 200, granted.text
    assert granted.json()["role"] == "teacher"

    # 管理员不能修改自己的角色
    assert (
        client.post(
            f"/api/admin/users/{env['admin_id']}/role", json={"role": "student"}
        ).status_code
        == 400
    )
    # 管理员不浏览课程内容
    assert client.get("/api/courses").json() == []


def test_join_requires_student_role(env) -> None:
    client: TestClient = env["client"]
    assert _login(client, "teacher@test.edu").status_code == 200
    course = _create_course(client, env["curriculum_course_id"])
    invitation = client.post(f"/api/courses/{course['id']}/invitations", json={}).json()
    # 教师身份不能通过邀请码入课
    assert (
        client.post("/api/courses/join", json={"code": invitation["code"]}).status_code
        == 403
    )


def test_course_requires_class_name(env) -> None:
    """取消班级绑定后，不传 class_name 也能建课（独立课程）。"""
    client: TestClient = env["client"]
    assert _login(client, "teacher@test.edu").status_code == 200
    response = client.post(
        "/api/courses",
        json={
            "name": "测试独立课程",
            "term": "2099-2100-9",
        },
    )
    assert response.status_code == 201, f"expected 201, got {response.status_code}: {response.text}"


def _bootstrap_env(tmp_path: Path, monkeypatch, *, email: str, password: str):
    from app.services import bootstrap as bootstrap_module

    db_path = tmp_path / "bootstrap.db"
    sync_engine = create_engine(f"sqlite:///{db_path}")
    Base.metadata.create_all(sync_engine)
    sync_engine.dispose()

    async_engine = create_async_engine(
        f"sqlite+aiosqlite:///{db_path}",
        poolclass=NullPool,
        connect_args={"check_same_thread": False},
    )
    factory = async_sessionmaker(async_engine, expire_on_commit=False, autoflush=False)
    monkeypatch.setattr(bootstrap_module, "SessionLocal", factory)
    monkeypatch.setattr(settings, "admin_bootstrap_email", email)
    monkeypatch.setattr(settings, "admin_bootstrap_password", password)
    monkeypatch.setattr(settings, "admin_bootstrap_name", "初始管理员")
    return factory, async_engine


def test_bootstrap_creates_admin_only_once(tmp_path: Path, monkeypatch) -> None:
    from app.services.bootstrap import initialize_admin_from_env

    factory, async_engine = _bootstrap_env(
        tmp_path, monkeypatch, email="Root@Test.edu", password=PASSWORD
    )
    try:
        first = _run(initialize_admin_from_env())
        assert first["created"] is True

        second = _run(initialize_admin_from_env())
        assert second["created"] is False
        assert second["reason"] == "already_initialized"

        async def _inspect():
            async with factory() as session:
                admins = (
                    await session.execute(select(User).where(User.role == "platform_admin"))
                ).scalars().all()
                return admins

        admins = _run(_inspect())
        assert len(admins) == 1
        assert admins[0].email == "root@test.edu"
        assert admins[0].must_change_password is True

        # 删除管理员后，保留环境变量也不能再次创建
        async def _delete_admin():
            async with factory() as session:
                admin = await session.get(User, admins[0].id)
                await session.delete(admin)
                await session.commit()

        _run(_delete_admin())
        third = _run(initialize_admin_from_env())
        assert third["created"] is False
        assert third["reason"] == "already_initialized"
    finally:
        _run(async_engine.dispose())


def test_bootstrap_does_not_hijack_existing_email(tmp_path: Path, monkeypatch) -> None:
    from app.services.bootstrap import initialize_admin_from_env

    factory, async_engine = _bootstrap_env(
        tmp_path, monkeypatch, email="student@test.edu", password=PASSWORD
    )
    try:
        async def _seed_student():
            async with factory() as session:
                from app.services.identity import create_user

                await create_user(
                    session,
                    email="student@test.edu",
                    password=PASSWORD,
                    name="已有学生",
                )
                await session.commit()

        _run(_seed_student())
        result = _run(initialize_admin_from_env())
        assert result["created"] is False
        assert result["reason"] == "email_taken"

        async def _roles():
            async with factory() as session:
                rows = (await session.execute(select(User))).scalars().all()
                return [(row.email, row.role) for row in rows]

        assert _run(_roles()) == [("student@test.edu", "student")]
    finally:
        _run(async_engine.dispose())

