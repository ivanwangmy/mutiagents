"""add curriculum parsing and review fields

Revision ID: a1c4b7e9f210
Revises: 31417059b73d
Create Date: 2026-11-29 16:20:00.000000
"""
from __future__ import annotations

from alembic import op
import sqlalchemy as sa


revision = 'a1c4b7e9f210'
down_revision = '31417059b73d'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        'curriculum_versions', sa.Column('objectives', sa.Text(), nullable=True)
    )
    op.add_column(
        'curriculum_versions',
        sa.Column('graduation_requirements', sa.Text(), nullable=True),
    )
    op.add_column(
        'curriculum_versions',
        sa.Column(
            'parse_status',
            sa.String(length=16),
            server_default=sa.text("'none'"),
            nullable=False,
        ),
    )
    op.add_column(
        'curriculum_versions', sa.Column('parse_error', sa.Text(), nullable=True)
    )
    op.add_column(
        'curriculum_versions',
        sa.Column(
            'parse_warnings',
            sa.JSON(),
            server_default=sa.text("'[]'"),
            nullable=False,
        ),
    )
    op.alter_column('curriculum_versions', 'parse_status', server_default=None)
    op.alter_column('curriculum_versions', 'parse_warnings', server_default=None)
    op.create_foreign_key(
        'fk_curriculum_version_source_file',
        'curriculum_versions',
        'files',
        ['source_file_id'],
        ['id'],
        ondelete='SET NULL',
    )

    op.add_column(
        'curriculum_courses',
        sa.Column(
            'uncertain_fields',
            sa.JSON(),
            server_default=sa.text("'[]'"),
            nullable=False,
        ),
    )
    op.add_column(
        'curriculum_courses',
        sa.Column(
            'source_evidence',
            sa.JSON(),
            server_default=sa.text("'{}'"),
            nullable=False,
        ),
    )
    op.alter_column('curriculum_courses', 'uncertain_fields', server_default=None)
    op.alter_column('curriculum_courses', 'source_evidence', server_default=None)


def downgrade() -> None:
    op.drop_column('curriculum_courses', 'source_evidence')
    op.drop_column('curriculum_courses', 'uncertain_fields')
    op.drop_constraint(
        'fk_curriculum_version_source_file',
        'curriculum_versions',
        type_='foreignkey',
    )
    op.drop_column('curriculum_versions', 'parse_warnings')
    op.drop_column('curriculum_versions', 'parse_error')
    op.drop_column('curriculum_versions', 'parse_status')
    op.drop_column('curriculum_versions', 'graduation_requirements')
    op.drop_column('curriculum_versions', 'objectives')
