"""Allow multiple question bank versions per course code (ma_hoc_phan, bank_version) and add version_label.

Revision ID: 0004_course_multi_version
Revises: 0003_gemini_api_keys
Create Date: 2026-12-27 15:15:00

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy import inspect

revision: str = "0004_course_multi_version"
down_revision: Union[str, Sequence[str], None] = "0003_gemini_api_keys"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _course_columns() -> set[str]:
    insp = inspect(op.get_bind())
    if not insp.has_table("courses"):
        return set()
    return {c["name"] for c in insp.get_columns("courses")}


def upgrade() -> None:
    cols = _course_columns()
    if not cols:
        return
    bind = op.get_bind()
    is_sqlite = bind.dialect.name == "sqlite"
    if is_sqlite:
        bind.execute(sa.text("PRAGMA foreign_keys=OFF"))
    try:
        with op.batch_alter_table("courses", recreate="always") as batch_op:
            if "version_label" not in cols:
                batch_op.add_column(sa.Column("version_label", sa.String(length=120), nullable=True))
            # Thay ràng buộc UNIQUE đơn cột ma_hoc_phan bằng UNIQUE(ma_hoc_phan, bank_version)
            insp = inspect(bind)
            for idx in insp.get_indexes("courses"):
                if idx.get("name") == "ix_courses_ma_hoc_phan" or (
                    idx.get("unique") and idx.get("column_names") == ["ma_hoc_phan"] and idx.get("name")
                ):
                    try:
                        batch_op.drop_index(idx["name"])
                    except Exception:
                        pass
            batch_op.create_index("ix_courses_ma_hoc_phan", ["ma_hoc_phan"], unique=False)
            batch_op.create_unique_constraint(
                "uq_courses_ma_hoc_phan_bank_version",
                ["ma_hoc_phan", "bank_version"],
            )
    finally:
        if is_sqlite:
            bind.execute(sa.text("PRAGMA foreign_keys=ON"))


def downgrade() -> None:
    cols = _course_columns()
    if not cols:
        return
    bind = op.get_bind()
    is_sqlite = bind.dialect.name == "sqlite"
    if is_sqlite:
        bind.execute(sa.text("PRAGMA foreign_keys=OFF"))
    try:
        with op.batch_alter_table("courses", recreate="always") as batch_op:
            try:
                batch_op.drop_constraint("uq_courses_ma_hoc_phan_bank_version", type_="unique")
            except Exception:
                pass
            if "version_label" in cols:
                batch_op.drop_column("version_label")
            batch_op.create_index("ix_courses_ma_hoc_phan", ["ma_hoc_phan"], unique=True)
    finally:
        if is_sqlite:
            bind.execute(sa.text("PRAGMA foreign_keys=ON"))
