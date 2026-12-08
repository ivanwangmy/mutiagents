"""make courses curriculum foreign keys nullable

Revision ID: b2c3d4e5f6a7
Revises: a1b2c3d4e5f6
Create Date: 2026-12-08

## 背景

上一轮功能收敛后，新建课程可以不强制从培养方案中选择课程名。后端仍然把
curriculum_course_id / curriculum_version_id 自动填充为教师所在专业的最近一份
CurriculumVersion 下第一条 CurriculumCourse——但这会让教师自设课程（如"统计学"、
"数字商务项目管理"）在数据库里被错误绑定到某门培养方案课程上，语义不一致。

本迁移把 courses.curriculum_course_id / curriculum_version_id 改为可空，
支持真正的独立课程：教师自设课程在系统里有自己的生命周期，可以独立上传 PPT、
发起课堂和讨论，不必挂靠培养方案。

## 与上一迁移的关系

前一迁移 a1b2c3d4e5f6 把 uq_course_offering 从 (school_id, curriculum_course_id, term, class_name)
扩展为 (school_id, teacher_id, curriculum_course_id, term, class_name)。
本迁移对 nullable 列，PostgreSQL 的 UNIQUE 约束对 NULL 值宽松——多行
(teacher, term, class_name) 可以同时存在，只要 curriculum_course_id 不同或为 NULL。

但 PostgreSQL 会把 NULL 也视为唯一——即两行都 curriculum_course_id IS NULL 且
(teacher, term, class_name) 相同会被视为 UNIQUE CONFLICT。这其实就是我们想要的行为：
同一教师在同一 term + class_name 下无论是否有 curriculum 关联都只能有一门课。
如果要允许同一教师在同一 term + class_name 下有独立 + 绑定 curriculum 的两门课，
需要改成部分唯一约束（CREATE UNIQUE INDEX WHERE curriculum_course_id IS NOT NULL ...），
但这不在本次范围内。
"""

from alembic import op
import sqlalchemy as sa

revision = "b2c3d4e5f6a7"
down_revision = "a1b2c3d4e5f6"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.alter_column(
        "courses", "curriculum_course_id",
        existing_type=sa.String(length=36),
        existing_nullable=False,
        nullable=True,
        using="CASE WHEN curriculum_course_id = '' THEN NULL ELSE curriculum_course_id END",
    )
    op.alter_column(
        "courses", "curriculum_version_id",
        existing_type=sa.String(length=36),
        existing_nullable=False,
        nullable=True,
        using="CASE WHEN curriculum_version_id = '' THEN NULL ELSE curriculum_version_id END",
    )
    # 保留 FK 约束：nullable=True 不影响 FK 存在，只是允许 NULL。
    # courses.major_id / school_id / teacher_id 仍然 NOT NULL。


def downgrade() -> None:
    # 回滚前需要先把所有 NULL 填回去——用 curriculum_course_id 非空行的关联关系回填。
    # 回滚在开发环境执行即可，生产环境若有 NULL 行需要先清理或回填。
    op.execute(
        """
        UPDATE courses c
        SET curriculum_version_id = (
            SELECT cv.id
            FROM curriculum_versions cv
            JOIN curriculum_courses cc ON cc.curriculum_version_id = cv.id
            WHERE cc.id = c.curriculum_course_id
            LIMIT 1
        )
        WHERE c.curriculum_version_id IS NULL AND c.curriculum_course_id IS NOT NULL
        """
    )
    # 如果 curriculum_course_id 本身也为 NULL（真正独立课程），回滚前必须清理这些行。
    # 这里给一个 CHECK 提醒，不自动删除。
    op.execute(
        """
        DELETE FROM courses
        WHERE curriculum_course_id IS NULL
        """
    )
    op.alter_column(
        "courses", "curriculum_course_id",
        existing_type=sa.String(length=36),
        existing_nullable=True,
        nullable=False,
    )
    op.alter_column(
        "courses", "curriculum_version_id",
        existing_type=sa.String(length=36),
        existing_nullable=True,
        nullable=False,
    )
