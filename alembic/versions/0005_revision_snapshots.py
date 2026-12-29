"""Create revision_snapshots table for storing pre-revision baselines and post-revision checkpoints.

Revision ID: 0005_revision_snapshots
Revises: 0004_course_multi_version
Create Date: 2026-12-27 15:40:00

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy import inspect

revision: str = "0005_revision_snapshots"
down_revision: Union[str, Sequence[str], None] = "0004_course_multi_version"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    insp = inspect(op.get_bind())
    if insp.has_table("revision_snapshots"):
        return
    op.create_table(
        "revision_snapshots",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("course_id", sa.Integer(), nullable=False),
        sa.Column("snapshot_type", sa.String(length=32), nullable=False),
        sa.Column("revision_number", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("label", sa.String(length=255), nullable=False),
        sa.Column("summary", sa.Text(), nullable=False, server_default=""),
        sa.Column("snapshot_data", sa.JSON(), nullable=False),
        sa.Column("diff_from_baseline", sa.JSON(), nullable=True),
        sa.Column("created_by", sa.String(length=100), nullable=False, server_default="system"),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(["course_id"], ["courses.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_revision_snapshots_id", "revision_snapshots", ["id"], unique=False)
    op.create_index("ix_revision_snapshots_course_id", "revision_snapshots", ["course_id"], unique=False)
    op.create_index("ix_revision_snapshots_snapshot_type", "revision_snapshots", ["snapshot_type"], unique=False)


def downgrade() -> None:
    insp = inspect(op.get_bind())
    if not insp.has_table("revision_snapshots"):
        return
    op.drop_index("ix_revision_snapshots_snapshot_type", table_name="revision_snapshots")
    op.drop_index("ix_revision_snapshots_course_id", table_name="revision_snapshots")
    op.drop_index("ix_revision_snapshots_id", table_name="revision_snapshots")
    op.drop_table("revision_snapshots")
