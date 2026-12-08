"""add teacher_id to uq_course_offering

Revision ID: a1b2c3d4e5f6
Revises: f6a7b8c9d0e1
Create Date: 2026-12-08

## 背景

在简化新建课程流程（允许教师独立输入课程名称而不强制选培养方案课程）后，
后端会在 curriculum_course_id 缺失时自动按教师所在专业填充一个默认值。
若两位教师在同校、同 term、同 class_name 下创建教学班且自动命中同一个默认
curriculum_course_id，会触发旧 uq_course_offering(school_id, curriculum_course_id, term, class_name)
冲突。加 teacher_id 进唯一约束后，不同教师的教学班互不冲突，且符合业务语义：
"同一位教师，不能在同一学期同一班级下开设多门指向同一培养方案课程的教学班"。

本迁移不改变 nullable / FK 约束，仅收敛唯一约束。历史数据全部满足新约束
（同一个 teacher_id 下不会已有 term + class_name + curriculum_course_id 重复），
因此无需回填。

"""

from alembic import op

revision = "a1b2c3d4e5f6"
down_revision = "f6a7b8c9d0e1"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.drop_constraint("uq_course_offering", "courses", type_="unique")
    op.create_unique_constraint(
        "uq_course_offering",
        "courses",
        ["school_id", "teacher_id", "curriculum_course_id", "term", "class_name"],
    )


def downgrade() -> None:
    op.drop_constraint("uq_course_offering", "courses", type_="unique")
    op.create_unique_constraint(
        "uq_course_offering",
        "courses",
        ["school_id", "curriculum_course_id", "term", "class_name"],
    )
