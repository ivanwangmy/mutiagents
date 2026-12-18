"""Initialize or reset the isolated Benchmark SQLite database.

The process-level environment override happens before importing any app module,
so the module-level ``settings`` singleton can never bind to the production URL.
Reset deletes only a Benchmark-dedicated SQLite file after two safety checks.

Usage:
    python scripts/init_benchmark_eval_db.py
    python scripts/init_benchmark_eval_db.py --reset
"""

from __future__ import annotations

import argparse
import asyncio
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BENCH_ROOT = ROOT / "data" / "benchmark_eval"

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("--reset", action="store_true", help="删除并重建 Benchmark 专用 SQLite")
parser.add_argument(
    "--database-name",
    default="bench_classroom.sqlite3",
    help="benchmark_eval 目录下以 bench_ 开头的 .sqlite3 文件名",
)
parser.add_argument(
    "--marker",
    default="BENCH-EVAL-LOCAL",
    help="Benchmark 环境标记（学校 code 与库内标记）",
)
args = parser.parse_args()

name = args.database_name
if (
    Path(name).name != name
    or "/" in name
    or "\\" in name
    or not name.startswith("bench_")
    or not name.endswith(".sqlite3")
):
    parser.error("--database-name 必须是 bench_ 开头、.sqlite3 结尾的文件名，不允许路径")

DB_PATH = BENCH_ROOT / name
DATABASE_URL = f"sqlite+aiosqlite:///{DB_PATH.resolve().as_posix()}"

sys.path.insert(0, str(ROOT))
os.environ["DATABASE_URL"] = DATABASE_URL
os.environ["CHECKPOINTER_BACKEND"] = "sqlite"
os.environ["BENCHMARK_EVAL_MODE"] = "true"
os.environ["BENCHMARK_ENV_MARKER"] = args.marker

from sqlalchemy import select  # noqa: E402

from app.db.session import Base, SessionLocal, engine  # noqa: E402
from app.models import Agent, BenchmarkEnvironment, School, User  # noqa: E402
from app.security.benchmark_guard import (  # noqa: E402
    assert_benchmark_marker,
    validate_benchmark_database_url,
)
from app.security.benchmark_reset import reset_benchmark_sqlite  # noqa: E402
from app.security.passwords import hash_password  # noqa: E402


async def main() -> None:
    BENCH_ROOT.mkdir(parents=True, exist_ok=True)
    validate_benchmark_database_url(DATABASE_URL, mode=True, marker=args.marker)

    if args.reset:
        result = await reset_benchmark_sqlite(DB_PATH, args.marker)
        print(
            "BENCHMARK_RESET_OK "
            f"instance={result['instance']} name={result['name']} "
            f"marker={result['marker']} checks={result['checks']}"
        )

    async with engine.begin() as connection:
        await connection.run_sync(Base.metadata.create_all)

    synthetic_password = hash_password("Benchmark-Only-2026!")
    async with SessionLocal() as session:
        school = (
            await session.execute(
                select(School).where(School.code == args.marker)
            )
        ).scalars().first()
        if school is None:
            school = School(name="Benchmark 独立评测环境", code=args.marker)
            session.add(school)
            await session.flush()

        for role, email, display_name in (
            ("student", "bench-student@example.invalid", "Benchmark 合成学生"),
            ("teacher", "bench-teacher@example.invalid", "Benchmark 合成教师"),
        ):
            user = (
                await session.execute(select(User).where(User.email == email))
            ).scalars().first()
            if user is None:
                session.add(
                    User(
                        school_id=school.id,
                        email=email,
                        name=display_name,
                        role=role,
                        status="active",
                        password_hash=synthetic_password,
                        must_change_password=False,
                    )
                )

        for agent_id, name, role, color, description in (
            ("alex", "Alex", "teacher", "#5B6ABF", "专业讲解与推理"),
            ("mia", "Mia", "assistant", "#55A88B", "课程知识与学习支持"),
            ("ethan", "Ethan", "student", "#C98A3C", "学生视角与理解检查"),
        ):
            agent = await session.get(Agent, agent_id)
            if agent is None:
                session.add(
                    Agent(
                        id=agent_id,
                        name=name,
                        role=role,
                        avatar_url=f"/agents/{agent_id}.png",
                        theme_color=color,
                        short_description=description,
                        introduction=description,
                        personality_tags=[],
                    )
                )

        env_row = await session.get(BenchmarkEnvironment, args.marker)
        if env_row is None:
            session.add(
                BenchmarkEnvironment(
                    marker=args.marker,
                    school_id=school.id,
                    enabled=True,
                    description="Benchmark isolated evaluation environment",
                )
            )
        else:
            env_row.enabled = True
            env_row.school_id = school.id
        await session.commit()
        await assert_benchmark_marker(session, expected_marker=args.marker)

    await engine.dispose()
    print(
        "BENCHMARK_DB_READY "
        f"instance={DB_PATH.resolve()} marker={args.marker} mode=enabled"
    )


if __name__ == "__main__":
    asyncio.run(main())
