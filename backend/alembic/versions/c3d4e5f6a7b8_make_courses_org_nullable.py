"""make courses.school_id/major_id nullable for independent courses

Revision ID: c3d4e5f6a7b8
Revises: b2c3d4e5f6a7
Create Date: 2026-12-08 17:40:00.000000

## 背景

上一迁移 b2c3d4e5f6a7 已让 curriculum_course_id / curriculum_version_id
变 nullable，支持教师独立建课。但 courses.school_id / major_id 仍为 NOT NULL，
独立课程未绑定培养方案时 major_id 取 user.major_id —— 若 user 也未绑定 major
(或 user.school_id 为空)，会触发数据库 NOT NULL 约束。

本迁移把 school_id / major_id 一并开放 nullable。已有历史课程数据都带完整
school_id / major_id，迁移只改约束，不影响现存行。

ix_courses_major 索引在 major_id 为 NULL 时仍可用 (PostgreSQL/SQLite 均支持
nullable 列索引，NULL 值查询不会走到这个索引而已)。
"""

from alembic import op
import sqlalchemy as sa


revision = "c3d4e5f6a7b8"
down_revision = "b2c3d4e5f6a7"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.alter_column(
        "courses", "school_id",
        existing_type=sa.String(length=36),
        existing_nullable=False,
        nullable=True,
    )
    op.alter_column(
        "courses", "major_id",
        existing_type=sa.String(length=36),
        existing_nullable=False,
        nullable=True,
    )


def downgrade() -> None:
    # 先把任何现存 NULL 补齐
    op.execute(
        "UPDATE courses SET school_id = "
        "(SELECT school_id FROM users WHERE users.id = courses.teacher_id) "
        "WHERE school_id IS NULL"
    )
    op.execute(
        "UPDATE courses SET major_id = "
        "(SELECT major_id FROM users WHERE users.id = courses.teacher_id) "
        "WHERE major_id IS NULL"
    )
    op.alter_column(
        "courses", "school_id",
        existing_type=sa.String(length=36),
        existing_nullable=True,
        nullable=False,
    )
    op.alter_column(
        "courses", "major_id",
        existing_type=sa.String(length=36),
        existing_nullable=True,
        nullable=False,
    )
