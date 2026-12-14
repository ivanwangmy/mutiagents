"""add classroom_sessions.deleted_at for soft delete

Revision ID: a7b8c9d0e1f2
Revises: c3d4e5f6a7b8
Create Date: 2026-12-13 16:00:00.000000

## 背景

智播课堂生命周期完善：教师可软删除自己创建的 ended/archived 课堂。
本迁移只新增一个可空列 deleted_at，用于把课堂从默认列表隐藏；
不删除任何历史表/列/数据，消息、Agent 输出、学情证据与 PPT 全部保留。

status 的 "archived" 取值由业务层校验，数据库 status 为 String(16)，无需改约束。
"""

from alembic import op
import sqlalchemy as sa


revision = "a7b8c9d0e1f2"
down_revision = "c3d4e5f6a7b8"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "classroom_sessions",
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("classroom_sessions", "deleted_at")
