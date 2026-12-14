"""开发环境演示账号初始化（幂等、仅在 development 执行）。

用法（在 backend 目录）：
    .\\.venv\\Scripts\\python.exe scripts\\seed_demo_users.py

设计原则：
- 仅当 APP_ENV=development 时执行；生产环境直接拒绝，不创建任何账号。
- 登录标识使用 email（与 User 模型一致），账号名短且直观；内部 ID 仍为 UUID。
- 复用 identity.create_user + hash_password，遵守同一密码策略，不写明文库。
- 已存在邮箱：覆盖其角色/姓名/状态/密码并清除 must_change_password，保证可复现。
- 可选清理 DEVELOPMENT 遗留的测试账号（--cleanup-legacy）；生产永不清。
- 演示密码从 DEMO_ACCOUNT_PASSWORD 环境变量读取，未配置时使用开发默认值。
  默认值只在本脚本内、且仅 development 生效；生产代码/日志不包含演示密码。
"""
from __future__ import annotations

import argparse
import asyncio
import os
import sys
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND_DIR))

from sqlalchemy import select  # noqa: E402

from app.core.config import settings  # noqa: E402
from app.db.session import SessionLocal  # noqa: E402
from app.models import User  # noqa: E402
from app.security.passwords import hash_password, password_problem  # noqa: E402
from app.security.roles import PLATFORM_ADMIN, STUDENT, TEACHER  # noqa: E402
from app.services.identity import create_user, normalize_email  # noqa: E402

# 开发环境默认演示密码：长度>=8、非纯数字，满足 password_problem。
DEFAULT_DEMO_PASSWORD = "EduMAIS#2026"

EMAIL_DOMAIN = "edumais.test"

# (email 前缀, 姓名, 角色)
DEMO_ACCOUNTS: list[tuple[str, str, str]] = [
    ("admin", "演示管理员", PLATFORM_ADMIN),
    ("teacher01", "演示教师01", TEACHER),
    ("teacher02", "演示教师02", TEACHER),
    ("student01", "演示学生01", STUDENT),
    ("student02", "演示学生02", STUDENT),
    ("test01", "测试用户01", STUDENT),
    ("test02", "测试用户02", STUDENT),
]

# 历史遗留账号（命名不直观），仅在 --cleanup-legacy 时从开发库删除。
LEGACY_EMAILS = (
    "admin.demo@whut.edu.cn",
    "teacher1@whut.edu.cn",
    "student1@whut.edu.cn",
    "teacher@test.edu",
    "teacher2@test.edu",
)


def _demo_password() -> str:
    return os.getenv("DEMO_ACCOUNT_PASSWORD", DEFAULT_DEMO_PASSWORD)


def _guard_environment() -> None:
    if settings.app_env.strip().lower() != "development":
        raise SystemExit(
            "seed_demo_users 仅允许在 APP_ENV=development 下执行；"
            f"当前 APP_ENV={settings.app_env!r}，已拒绝。"
        )


async def seed(*, cleanup_legacy: bool = False) -> dict[str, int]:
    _guard_environment()

    password = _demo_password()
    problem = password_problem(password)
    if problem:
        raise SystemExit(f"演示密码不符合密码策略：{problem}")

    result = {"created": 0, "updated": 0, "legacy_removed": 0}
    async with SessionLocal() as session:
        for prefix, name, role in DEMO_ACCOUNTS:
            email = normalize_email(f"{prefix}@{EMAIL_DOMAIN}")
            existing = (
                await session.execute(select(User).where(User.email == email))
            ).scalar_one_or_none()
            if existing is None:
                await create_user(
                    session,
                    email=email,
                    password=password,
                    name=name,
                    role=role,
                    must_change_password=False,
                )
                result["created"] += 1
            else:
                # 覆盖密码并修正角色/状态：保证重置测试数据后可复现。
                existing.password_hash = hash_password(password)
                existing.name = name
                existing.role = role
                existing.status = "active"
                existing.must_change_password = False
                result["updated"] += 1

        if cleanup_legacy:
            for raw in LEGACY_EMAILS:
                row = (
                    await session.execute(
                        select(User).where(User.email == normalize_email(raw))
                    )
                ).scalar_one_or_none()
                if row is not None:
                    await session.delete(row)
                    result["legacy_removed"] += 1

        await session.commit()
    return result


def main() -> None:
    parser = argparse.ArgumentParser(description="初始化开发演示账号（仅 development）")
    parser.add_argument(
        "--cleanup-legacy",
        action="store_true",
        help="删除历史遗留的演示/测试账号（仅开发环境）",
    )
    args = parser.parse_args()

    if sys.platform == "win32":
        result = asyncio.run(
            seed(cleanup_legacy=args.cleanup_legacy),
            loop_factory=asyncio.SelectorEventLoop,
        )
    else:
        result = asyncio.run(seed(cleanup_legacy=args.cleanup_legacy))

    # 只打印统计与账号名，不打印密码。
    print("demo users seeded:", result)
    print("accounts:", ", ".join(f"{p}@{EMAIL_DOMAIN}" for p, _, _ in DEMO_ACCOUNTS))


if __name__ == "__main__":
    main()
