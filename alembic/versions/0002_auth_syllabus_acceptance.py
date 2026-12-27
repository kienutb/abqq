"""Add Auth/RBAC, Acceptance BM-02/03/04, Agent Chat history, and v2 columns/constraints.

Revision ID: 0002_auth_syllabus_acceptance
Revises: 0001_baseline
Create Date: 2026-12-26 08:15:00

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy import inspect

revision: str = "0002_auth_syllabus_acceptance"
down_revision: Union[str, Sequence[str], None] = "0001_baseline"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _has_table(name: str) -> bool:
    return inspect(op.get_bind()).has_table(name)


def _has_column(table_name: str, col_name: str) -> bool:
    if not _has_table(table_name):
        return False
    cols = {c["name"] for c in inspect(op.get_bind()).get_columns(table_name)}
    return col_name in cols


def _has_unique_constraint(table_name: str, constraint_name: str, column_names: tuple[str, ...]) -> bool:
    if not _has_table(table_name):
        return False
    insp = inspect(op.get_bind())
    for uc in insp.get_unique_constraints(table_name):
        if uc.get("name") == constraint_name:
            return True
        if tuple(uc.get("column_names") or ()) == column_names:
            return True
    for idx in insp.get_indexes(table_name):
        if idx.get("unique") and tuple(idx.get("column_names") or ()) == column_names:
            return True
    return False


def upgrade() -> None:
    # 1. New tables: users, course_members, acceptance BM-02/03/04, agent_chat_messages
    if not _has_table("users"):
        op.create_table(
            "users",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("username", sa.String(length=64), nullable=False),
            sa.Column("password_hash", sa.String(length=255), nullable=False),
            sa.Column("full_name", sa.String(length=255), nullable=False),
            sa.Column("email", sa.String(length=255), nullable=True),
            sa.Column("don_vi", sa.String(length=255), nullable=True),
            sa.Column("hoc_ham_hoc_vi", sa.String(length=100), nullable=True),
            sa.Column("role", sa.String(length=50), nullable=False, server_default="giang_vien"),
            sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
            sa.Column("is_demo", sa.Boolean(), nullable=False, server_default=sa.false()),
            sa.Column("created_at", sa.DateTime(), nullable=False),
            sa.Column("updated_at", sa.DateTime(), nullable=False),
        )
        op.create_index("ix_users_id", "users", ["id"])
        op.create_index("ix_users_username", "users", ["username"], unique=True)
        op.create_index("ix_users_role", "users", ["role"])

    if not _has_table("course_members"):
        op.create_table(
            "course_members",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("course_id", sa.Integer(), sa.ForeignKey("courses.id", ondelete="CASCADE"), nullable=False),
            sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
            sa.Column("course_role", sa.String(length=50), nullable=False),
            sa.Column("created_at", sa.DateTime(), nullable=False),
            sa.Column("updated_at", sa.DateTime(), nullable=False),
            sa.UniqueConstraint("course_id", "user_id", "course_role", name="uq_course_member_role"),
        )
        op.create_index("ix_course_members_id", "course_members", ["id"])
        op.create_index("ix_course_members_course_id", "course_members", ["course_id"])
        op.create_index("ix_course_members_user_id", "course_members", ["user_id"])

    if not _has_table("council_reviews_bm02"):
        op.create_table(
            "council_reviews_bm02",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("course_id", sa.Integer(), sa.ForeignKey("courses.id", ondelete="CASCADE"), nullable=False),
            sa.Column("reviewer_user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
            sa.Column("reviewer_name", sa.String(length=255), nullable=False),
            sa.Column("reviewer_unit", sa.String(length=255), nullable=True),
            sa.Column("reviewer_role_label", sa.String(length=100), nullable=False, server_default="Phản biện"),
            sa.Column("nhan_xet_2_1", sa.Text(), nullable=False, server_default=""),
            sa.Column("nhan_xet_2_2", sa.Text(), nullable=False, server_default=""),
            sa.Column("nhan_xet_2_3", sa.Text(), nullable=False, server_default=""),
            sa.Column("nhan_xet_2_4", sa.Text(), nullable=False, server_default=""),
            sa.Column("nhan_xet_2_5", sa.Text(), nullable=False, server_default=""),
            sa.Column("diem_tc1", sa.Float(), nullable=False, server_default="0.0"),
            sa.Column("diem_tc2", sa.Float(), nullable=False, server_default="0.0"),
            sa.Column("diem_tc3", sa.Float(), nullable=False, server_default="0.0"),
            sa.Column("diem_tc4", sa.Float(), nullable=False, server_default="0.0"),
            sa.Column("diem_tc5", sa.Float(), nullable=False, server_default="0.0"),
            sa.Column("tong_diem", sa.Float(), nullable=False, server_default="0.0"),
            sa.Column("noi_dung_chinh_sua", sa.Text(), nullable=False, server_default=""),
            sa.Column("danh_gia_chung", sa.String(length=50), nullable=False, server_default="dat"),
            sa.Column("ngay_ky", sa.String(length=50), nullable=True),
            sa.Column("trang_thai", sa.String(length=50), nullable=False, server_default="draft"),
            sa.Column("created_at", sa.DateTime(), nullable=False),
            sa.Column("updated_at", sa.DateTime(), nullable=False),
        )
        op.create_index("ix_council_reviews_bm02_id", "council_reviews_bm02", ["id"])
        op.create_index("ix_council_reviews_bm02_course_id", "council_reviews_bm02", ["course_id"])
        op.create_index("ix_council_reviews_bm02_reviewer_user_id", "council_reviews_bm02", ["reviewer_user_id"])

    if not _has_table("council_minutes_bm03"):
        op.create_table(
            "council_minutes_bm03",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("course_id", sa.Integer(), sa.ForeignKey("courses.id", ondelete="CASCADE"), nullable=False),
            sa.Column("thoi_gian_hop", sa.String(length=100), nullable=True),
            sa.Column("dia_diem", sa.String(length=255), nullable=True),
            sa.Column("nhan_xet_6_1", sa.Text(), nullable=False, server_default=""),
            sa.Column("nhan_xet_6_2", sa.Text(), nullable=False, server_default=""),
            sa.Column("nhan_xet_6_3", sa.Text(), nullable=False, server_default=""),
            sa.Column("nhan_xet_6_4", sa.Text(), nullable=False, server_default=""),
            sa.Column("nhan_xet_6_5", sa.Text(), nullable=False, server_default=""),
            sa.Column("diem_tb_tc1", sa.Float(), nullable=False, server_default="0.0"),
            sa.Column("diem_tb_tc2", sa.Float(), nullable=False, server_default="0.0"),
            sa.Column("diem_tb_tc3", sa.Float(), nullable=False, server_default="0.0"),
            sa.Column("diem_tb_tc4", sa.Float(), nullable=False, server_default="0.0"),
            sa.Column("diem_tb_tc5", sa.Float(), nullable=False, server_default="0.0"),
            sa.Column("tong_diem_tb", sa.Float(), nullable=False, server_default="0.0"),
            sa.Column("source_review_count", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("is_manual_override", sa.Boolean(), nullable=False, server_default=sa.false()),
            sa.Column("override_reason", sa.Text(), nullable=True),
            sa.Column("noi_dung_chinh_sua", sa.Text(), nullable=False, server_default=""),
            sa.Column("ket_luan", sa.String(length=50), nullable=False, server_default="nghiem_thu"),
            sa.Column("ngay_ky", sa.String(length=50), nullable=True),
            sa.Column("trang_thai", sa.String(length=50), nullable=False, server_default="draft"),
            sa.Column("created_at", sa.DateTime(), nullable=False),
            sa.Column("updated_at", sa.DateTime(), nullable=False),
        )
        op.create_index("ix_council_minutes_bm03_id", "council_minutes_bm03", ["id"])
        op.create_index("ix_council_minutes_bm03_course_id", "council_minutes_bm03", ["course_id"], unique=True)

    if not _has_table("revision_reports_bm04"):
        op.create_table(
            "revision_reports_bm04",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("course_id", sa.Integer(), sa.ForeignKey("courses.id", ondelete="CASCADE"), nullable=False),
            sa.Column("items", sa.JSON(), nullable=False),
            sa.Column("trang_thai_duyet", sa.String(length=50), nullable=False, server_default="draft"),
            sa.Column("ngay_ky", sa.String(length=50), nullable=True),
            sa.Column("created_at", sa.DateTime(), nullable=False),
            sa.Column("updated_at", sa.DateTime(), nullable=False),
        )
        op.create_index("ix_revision_reports_bm04_id", "revision_reports_bm04", ["id"])
        op.create_index("ix_revision_reports_bm04_course_id", "revision_reports_bm04", ["course_id"], unique=True)

    if not _has_table("agent_chat_messages"):
        op.create_table(
            "agent_chat_messages",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("course_id", sa.Integer(), sa.ForeignKey("courses.id", ondelete="CASCADE"), nullable=False),
            sa.Column("conversation_id", sa.String(length=100), nullable=False),
            sa.Column("user_id", sa.String(length=100), nullable=False, server_default="system"),
            sa.Column("sender", sa.String(length=50), nullable=False),
            sa.Column("text", sa.Text(), nullable=False),
            sa.Column("msg_type", sa.String(length=50), nullable=False, server_default="answer"),
            sa.Column("proposal_id", sa.String(length=50), nullable=True),
            sa.Column("created_at", sa.DateTime(), nullable=False),
        )
        op.create_index("ix_agent_chat_messages_id", "agent_chat_messages", ["id"])
        op.create_index("ix_agent_chat_messages_course_id", "agent_chat_messages", ["course_id"])
        op.create_index("ix_agent_chat_messages_conversation_id", "agent_chat_messages", ["conversation_id"])

    # 2. Alter existing tables safely with batch_alter_table for SQLite
    if not _has_column("courses", "bloom_distribution"):
        with op.batch_alter_table("courses") as batch_op:
            batch_op.add_column(sa.Column("bloom_distribution", sa.JSON(), nullable=True))

    add_hinh_thuc = not _has_column("syllabuses", "hinh_thuc_thi")
    add_thoi_gian = not _has_column("syllabuses", "thoi_gian_thi_phut")
    if add_hinh_thuc or add_thoi_gian:
        with op.batch_alter_table("syllabuses") as batch_op:
            if add_hinh_thuc:
                batch_op.add_column(sa.Column("hinh_thuc_thi", sa.String(length=100), nullable=True))
            if add_thoi_gian:
                batch_op.add_column(sa.Column("thoi_gian_thi_phut", sa.Integer(), nullable=True))

    need_mod_code_uq = not _has_unique_constraint("modules", "uq_course_module_code", ("course_id", "module_code"))
    need_mod_mk_uq = not _has_unique_constraint("modules", "uq_course_ma_kien_thuc", ("course_id", "ma_kien_thuc"))
    if need_mod_code_uq or need_mod_mk_uq:
        with op.batch_alter_table("modules") as batch_op:
            if need_mod_code_uq:
                batch_op.create_unique_constraint("uq_course_module_code", ["course_id", "module_code"])
            if need_mod_mk_uq:
                batch_op.create_unique_constraint("uq_course_ma_kien_thuc", ["course_id", "ma_kien_thuc"])

    if not _has_unique_constraint("matrices", "uq_course_matrix_type", ("course_id", "matrix_type")):
        with op.batch_alter_table("matrices") as batch_op:
            batch_op.create_unique_constraint("uq_course_matrix_type", ["course_id", "matrix_type"])

    if not _has_column("questions", "needs_regen"):
        with op.batch_alter_table("questions") as batch_op:
            batch_op.add_column(sa.Column("needs_regen", sa.Boolean(), nullable=False, server_default=sa.false()))

    add_applied_at = not _has_column("edit_proposals", "applied_at")
    add_large_batch = not _has_column("edit_proposals", "requires_large_batch_confirm")
    add_affected_cnt = not _has_column("edit_proposals", "affected_question_count")
    if add_applied_at or add_large_batch or add_affected_cnt:
        with op.batch_alter_table("edit_proposals") as batch_op:
            if add_large_batch:
                batch_op.add_column(
                    sa.Column("requires_large_batch_confirm", sa.Boolean(), nullable=False, server_default=sa.false())
                )
            if add_affected_cnt:
                batch_op.add_column(
                    sa.Column("affected_question_count", sa.Integer(), nullable=False, server_default="0")
                )
            if add_applied_at:
                batch_op.add_column(sa.Column("applied_at", sa.DateTime(), nullable=True))
                batch_op.create_index("ix_edit_proposals_applied_at", ["applied_at"])


def downgrade() -> None:
    if _has_column("edit_proposals", "applied_at") or _has_column("edit_proposals", "requires_large_batch_confirm") or _has_column("edit_proposals", "affected_question_count"):
        with op.batch_alter_table("edit_proposals") as batch_op:
            if _has_column("edit_proposals", "applied_at"):
                batch_op.drop_index("ix_edit_proposals_applied_at")
                batch_op.drop_column("applied_at")
            if _has_column("edit_proposals", "affected_question_count"):
                batch_op.drop_column("affected_question_count")
            if _has_column("edit_proposals", "requires_large_batch_confirm"):
                batch_op.drop_column("requires_large_batch_confirm")

    if _has_column("questions", "needs_regen"):
        with op.batch_alter_table("questions") as batch_op:
            batch_op.drop_column("needs_regen")

    if _has_unique_constraint("matrices", "uq_course_matrix_type", ("course_id", "matrix_type")):
        with op.batch_alter_table("matrices") as batch_op:
            batch_op.drop_constraint("uq_course_matrix_type", type_="unique")

    if _has_unique_constraint("modules", "uq_course_ma_kien_thuc", ("course_id", "ma_kien_thuc")) or _has_unique_constraint("modules", "uq_course_module_code", ("course_id", "module_code")):
        with op.batch_alter_table("modules") as batch_op:
            if _has_unique_constraint("modules", "uq_course_ma_kien_thuc", ("course_id", "ma_kien_thuc")):
                batch_op.drop_constraint("uq_course_ma_kien_thuc", type_="unique")
            if _has_unique_constraint("modules", "uq_course_module_code", ("course_id", "module_code")):
                batch_op.drop_constraint("uq_course_module_code", type_="unique")

    if _has_column("syllabuses", "hinh_thuc_thi") or _has_column("syllabuses", "thoi_gian_thi_phut"):
        with op.batch_alter_table("syllabuses") as batch_op:
            if _has_column("syllabuses", "thoi_gian_thi_phut"):
                batch_op.drop_column("thoi_gian_thi_phut")
            if _has_column("syllabuses", "hinh_thuc_thi"):
                batch_op.drop_column("hinh_thuc_thi")

    if _has_column("courses", "bloom_distribution"):
        with op.batch_alter_table("courses") as batch_op:
            batch_op.drop_column("bloom_distribution")

    for tbl in (
        "agent_chat_messages",
        "revision_reports_bm04",
        "council_minutes_bm03",
        "council_reviews_bm02",
        "course_members",
        "users",
    ):
        if _has_table(tbl):
            op.drop_table(tbl)
