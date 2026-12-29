"""Create revision_targets table for manually selected questions in post-review revision step.

Revision ID: 0006_revision_targets
Revises: 0005_revision_snapshots
Create Date: 2026-12-27 16:08:00

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy import inspect

revision: str = "0006_revision_targets"
down_revision: Union[str, Sequence[str], None] = "0005_revision_snapshots"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    insp = inspect(op.get_bind())
    if insp.has_table("revision_targets"):
        return
    op.create_table(
        "revision_targets",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("course_id", sa.Integer(), nullable=False),
        sa.Column("question_ma", sa.String(length=100), nullable=False),
        sa.Column("reason", sa.Text(), nullable=False, server_default=""),
        sa.Column("added_by", sa.String(length=100), nullable=False, server_default="system"),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(["course_id"], ["courses.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("course_id", "question_ma", name="uq_revision_targets_course_question"),
    )
    op.create_index("ix_revision_targets_id", "revision_targets", ["id"], unique=False)
    op.create_index("ix_revision_targets_course_id", "revision_targets", ["course_id"], unique=False)
    op.create_index("ix_revision_targets_question_ma", "revision_targets", ["question_ma"], unique=False)


def downgrade() -> None:
    insp = inspect(op.get_bind())
    if not insp.has_table("revision_targets"):
        return
    op.drop_index("ix_revision_targets_question_ma", table_name="revision_targets")
    op.drop_index("ix_revision_targets_course_id", table_name="revision_targets")
    op.drop_index("ix_revision_targets_id", table_name="revision_targets")
    op.drop_table("revision_targets")
