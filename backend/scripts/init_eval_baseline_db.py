"""Initialize an isolated SQLite database for real evaluation runs.

This seeds synthetic users only and never connects the evaluation runner to the
application's configured PostgreSQL database. Run from ``backend`` before
``evaluation.runner``; the process-level DATABASE_URL override keeps all writes
inside ``backend/data/r6_eval/baseline_frozen.sqlite3``.
"""

from __future__ import annotations

import asyncio
import argparse
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("--reset", action="store_true", help="重置指定的专用 SQLite 评测库")
parser.add_argument("--database-name", default="baseline_frozen.sqlite3", help="data/r6_eval 下的 SQLite 文件名")
args = parser.parse_args()
if (Path(args.database_name).name != args.database_name
        or "/" in args.database_name or "\\" in args.database_name
        or not args.database_name.endswith(".sqlite3")):
    parser.error("--database-name 必须是以 .sqlite3 结尾的文件名，不允许路径")
DB_PATH = ROOT / "data" / "r6_eval" / args.database_name
DB_PATH.parent.mkdir(parents=True, exist_ok=True)
sys.path.insert(0, str(ROOT))

os.environ["DATABASE_URL"] = f"sqlite+aiosqlite:///{DB_PATH.as_posix()}"
os.environ["CHECKPOINTER_BACKEND"] = "sqlite"

from sqlalchemy import select  # noqa: E402

from app.db.session import Base, SessionLocal, engine  # noqa: E402
from app.models import Agent, School, User  # noqa: E402


async def main(*, reset: bool = False) -> None:
    if reset:
        await engine.dispose()
        DB_PATH.unlink(missing_ok=True)
    async with engine.begin() as connection:
        await connection.run_sync(Base.metadata.create_all)

    async with SessionLocal() as session:
        school = (
            await session.execute(
                select(School).where(School.code == "R6-EVAL-LOCAL")
            )
        ).scalars().first()
        if school is None:
            school = School(name="本地评测隔离环境", code="R6-EVAL-LOCAL")
            session.add(school)
            await session.flush()

        for role, email, name in (
            ("student", "eval-student@example.invalid", "评测学生"),
            ("teacher", "eval-teacher@example.invalid", "评测教师"),
        ):
            user = (
                await session.execute(select(User).where(User.email == email))
            ).scalars().first()
            if user is None:
                session.add(
                    User(
                        school_id=school.id,
                        email=email,
                        name=name,
                        role=role,
                        status="active",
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
        await session.commit()

    await engine.dispose()
    print(f"评测 SQLite 已就绪：{DB_PATH}")


if __name__ == "__main__":
    asyncio.run(main(reset=args.reset))
