"""Add gemini_api_keys and system_settings tables for multi-key rotation and Admin configuration.

Revision ID: 0003_gemini_api_keys
Revises: 0002_auth_syllabus_acceptance
Create Date: 2026-12-27 08:30:00

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy import inspect

revision: str = "0003_gemini_api_keys"
down_revision: Union[str, Sequence[str], None] = "0002_auth_syllabus_acceptance"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _has_table(name: str) -> bool:
    return inspect(op.get_bind()).has_table(name)


def upgrade() -> None:
    if not _has_table("gemini_api_keys"):
        op.create_table(
            "gemini_api_keys",
            sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
            sa.Column("label", sa.String(length=120), nullable=False),
            sa.Column("encrypted_key", sa.Text(), nullable=False),
            sa.Column("key_fingerprint", sa.String(length=64), nullable=False),
            sa.Column("masked_preview", sa.String(length=32), nullable=False),
            sa.Column("priority", sa.Integer(), nullable=False, server_default="100"),
            sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
            sa.Column("notes", sa.Text(), nullable=True),
            sa.Column("created_by", sa.String(length=100), nullable=True),
            sa.Column("created_at", sa.DateTime(), nullable=False),
            sa.Column("updated_at", sa.DateTime(), nullable=False),
            sa.PrimaryKeyConstraint("id"),
            sa.UniqueConstraint("key_fingerprint", name="uq_gemini_api_keys_fingerprint"),
        )
        op.create_index("ix_gemini_api_keys_id", "gemini_api_keys", ["id"], unique=False)
        op.create_index("ix_gemini_api_keys_key_fingerprint", "gemini_api_keys", ["key_fingerprint"], unique=True)

    if not _has_table("system_settings"):
        op.create_table(
            "system_settings",
            sa.Column("key", sa.String(length=100), nullable=False),
            sa.Column("value", sa.String(length=255), nullable=False),
            sa.Column("updated_by", sa.String(length=100), nullable=True),
            sa.Column("updated_at", sa.DateTime(), nullable=False),
            sa.PrimaryKeyConstraint("key"),
        )


def downgrade() -> None:
    if _has_table("system_settings"):
        op.drop_table("system_settings")
    if _has_table("gemini_api_keys"):
        op.drop_table("gemini_api_keys")
