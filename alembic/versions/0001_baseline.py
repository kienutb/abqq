"""Baseline schema matching Wave 0 AQBB models.

Revision ID: 0001_baseline
Revises:
Create Date: 2026-12-26 00:00:00

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy import inspect

revision: str = "0001_baseline"
down_revision: Union[str, Sequence[str], None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _has_table(name: str) -> bool:
    return inspect(op.get_bind()).has_table(name)


def upgrade() -> None:
    if not _has_table("courses"):
        op.create_table(
            "courses",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("ma_hoc_phan", sa.String(length=50), nullable=False),
            sa.Column("ten_hoc_phan", sa.String(length=255), nullable=False),
            sa.Column("so_tin_chi", sa.Integer(), nullable=False),
            sa.Column("doi_tuong", sa.String(length=100), nullable=True),
            sa.Column("bank_version", sa.Integer(), nullable=False, server_default="1"),
            sa.Column("created_at", sa.DateTime(), nullable=False),
            sa.Column("updated_at", sa.DateTime(), nullable=False),
        )
        op.create_index("ix_courses_id", "courses", ["id"])
        op.create_index("ix_courses_ma_hoc_phan", "courses", ["ma_hoc_phan"], unique=True)

    if not _has_table("syllabuses"):
        op.create_table(
            "syllabuses",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("course_id", sa.Integer(), sa.ForeignKey("courses.id", ondelete="CASCADE"), nullable=False),
            sa.Column("file_path", sa.String(length=500), nullable=True),
            sa.Column("file_hash", sa.String(length=64), nullable=True),
            sa.Column("parser_version", sa.String(length=50), nullable=True),
            sa.Column("raw_text", sa.Text(), nullable=True),
            sa.Column("clos", sa.JSON(), nullable=False),
            sa.Column("warnings", sa.JSON(), nullable=False),
            sa.Column("is_confirmed", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("created_at", sa.DateTime(), nullable=False),
            sa.Column("updated_at", sa.DateTime(), nullable=False),
        )
        op.create_index("ix_syllabuses_id", "syllabuses", ["id"])
        op.create_index("ix_syllabuses_course_id", "syllabuses", ["course_id"], unique=True)

    if not _has_table("exam_configs"):
        op.create_table(
            "exam_configs",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("course_id", sa.Integer(), sa.ForeignKey("courses.id", ondelete="CASCADE"), nullable=False),
            sa.Column("hinh_thuc", sa.String(length=50), nullable=False),
            sa.Column("thoi_gian_lam_bai_phut", sa.Integer(), nullable=True),
            sa.Column("thang_diem", sa.Float(), nullable=False, server_default="10.0"),
            sa.Column("trac_nghiem", sa.JSON(), nullable=True),
            sa.Column("tu_luan", sa.JSON(), nullable=True),
            sa.Column("van_dap", sa.JSON(), nullable=True),
            sa.Column("quy_mo_ngan_hang", sa.JSON(), nullable=False),
            sa.Column("tai_lieu_duoc_su_dung", sa.String(length=255), nullable=True),
            sa.Column("nguon", sa.JSON(), nullable=False),
            sa.Column("ly_do_ngoai_le", sa.Text(), nullable=True),
            sa.Column("is_confirmed", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("created_at", sa.DateTime(), nullable=False),
            sa.Column("updated_at", sa.DateTime(), nullable=False),
        )
        op.create_index("ix_exam_configs_id", "exam_configs", ["id"])
        op.create_index("ix_exam_configs_course_id", "exam_configs", ["course_id"], unique=True)

    if not _has_table("modules"):
        op.create_table(
            "modules",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("course_id", sa.Integer(), sa.ForeignKey("courses.id", ondelete="CASCADE"), nullable=False),
            sa.Column("module_code", sa.String(length=50), nullable=False),
            sa.Column("ten", sa.String(length=255), nullable=False),
            sa.Column("so_tiet", sa.Integer(), nullable=False),
            sa.Column("clo_ids", sa.JSON(), nullable=False),
            sa.Column("noi_dung", sa.Text(), nullable=False),
            sa.Column("ma_kien_thuc", sa.String(length=50), nullable=False),
            sa.Column("nguon_chuong", sa.JSON(), nullable=False),
            sa.Column("created_at", sa.DateTime(), nullable=False),
            sa.Column("updated_at", sa.DateTime(), nullable=False),
        )
        op.create_index("ix_modules_id", "modules", ["id"])
        op.create_index("ix_modules_course_id", "modules", ["course_id"])
        op.create_index("ix_modules_module_code", "modules", ["module_code"])

    if not _has_table("matrices"):
        op.create_table(
            "matrices",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("course_id", sa.Integer(), sa.ForeignKey("courses.id", ondelete="CASCADE"), nullable=False),
            sa.Column("matrix_type", sa.String(length=50), nullable=False),
            sa.Column("tong_cau", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("ti_le_tong", sa.Float(), nullable=False, server_default="100.0"),
            sa.Column("rows", sa.JSON(), nullable=False),
            sa.Column("tong_cot", sa.JSON(), nullable=False),
            sa.Column("status", sa.String(length=50), nullable=False, server_default="draft"),
            sa.Column("created_at", sa.DateTime(), nullable=False),
            sa.Column("updated_at", sa.DateTime(), nullable=False),
        )
        op.create_index("ix_matrices_id", "matrices", ["id"])
        op.create_index("ix_matrices_course_id", "matrices", ["course_id"])
        op.create_index("ix_matrices_matrix_type", "matrices", ["matrix_type"])

    if not _has_table("questions"):
        op.create_table(
            "questions",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("ma", sa.String(length=50), nullable=False),
            sa.Column("course_id", sa.Integer(), sa.ForeignKey("courses.id", ondelete="CASCADE"), nullable=False),
            sa.Column("module_id", sa.String(length=50), nullable=False),
            sa.Column("clo_ids", sa.JSON(), nullable=False),
            sa.Column("bloom", sa.String(length=50), nullable=False),
            sa.Column("loai", sa.String(length=50), nullable=False),
            sa.Column("noi_dung", sa.Text(), nullable=False),
            sa.Column("phuong_an", sa.JSON(), nullable=True),
            sa.Column("dap_an_dung", sa.String(length=10), nullable=True),
            sa.Column("co_dinh", sa.JSON(), nullable=True),
            sa.Column("loai_cau", sa.String(length=50), nullable=True),
            sa.Column("giai_thich", sa.Text(), nullable=True),
            sa.Column("diem", sa.Float(), nullable=True),
            sa.Column("huong_dan_cham", sa.JSON(), nullable=True),
            sa.Column("source_refs", sa.JSON(), nullable=False),
            sa.Column("status", sa.String(length=50), nullable=False, server_default="draft"),
            sa.Column("is_locked", sa.Boolean(), nullable=False, server_default=sa.false()),
            sa.Column("created_at", sa.DateTime(), nullable=False),
            sa.Column("updated_at", sa.DateTime(), nullable=False),
            sa.UniqueConstraint("course_id", "ma", name="uq_course_question_ma"),
        )
        op.create_index("ix_questions_id", "questions", ["id"])
        op.create_index("ix_questions_ma", "questions", ["ma"])
        op.create_index("ix_questions_course_id", "questions", ["course_id"])
        op.create_index("ix_questions_module_id", "questions", ["module_id"])
        op.create_index("ix_questions_bloom", "questions", ["bloom"])
        op.create_index("ix_questions_loai", "questions", ["loai"])
        op.create_index("ix_questions_status", "questions", ["status"])

    if not _has_table("critic_reports"):
        op.create_table(
            "critic_reports",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("question_id", sa.Integer(), sa.ForeignKey("questions.id", ondelete="CASCADE"), nullable=False),
            sa.Column("dap_an_hop_ly", sa.JSON(), nullable=False),
            sa.Column("khong_trung", sa.JSON(), nullable=False),
            sa.Column("dung_bloom", sa.JSON(), nullable=False),
            sa.Column("cau_truc", sa.JSON(), nullable=False),
            sa.Column("so_vong_sua", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("is_overall_pass", sa.Boolean(), nullable=False, server_default=sa.false()),
            sa.Column("created_at", sa.DateTime(), nullable=False),
            sa.Column("updated_at", sa.DateTime(), nullable=False),
        )
        op.create_index("ix_critic_reports_id", "critic_reports", ["id"])
        op.create_index("ix_critic_reports_question_id", "critic_reports", ["question_id"], unique=True)

    if not _has_table("edit_proposals"):
        op.create_table(
            "edit_proposals",
            sa.Column("id", sa.String(length=50), primary_key=True),
            sa.Column("course_id", sa.Integer(), sa.ForeignKey("courses.id", ondelete="CASCADE"), nullable=False),
            sa.Column("lenh_goc", sa.Text(), nullable=False),
            sa.Column("pham_vi", sa.String(length=50), nullable=False),
            sa.Column("thao_tac", sa.JSON(), nullable=False),
            sa.Column("diff", sa.JSON(), nullable=False),
            sa.Column("canh_bao", sa.JSON(), nullable=False),
            sa.Column("critic", sa.JSON(), nullable=False),
            sa.Column("before_snapshot", sa.JSON(), nullable=False),
            sa.Column("trang_thai", sa.String(length=50), nullable=False, server_default="pending"),
            sa.Column("nguoi_dung", sa.String(length=100), nullable=False, server_default="system"),
            sa.Column("created_at", sa.DateTime(), nullable=False),
            sa.Column("updated_at", sa.DateTime(), nullable=False),
        )
        op.create_index("ix_edit_proposals_id", "edit_proposals", ["id"])
        op.create_index("ix_edit_proposals_course_id", "edit_proposals", ["course_id"])
        op.create_index("ix_edit_proposals_trang_thai", "edit_proposals", ["trang_thai"])

    if not _has_table("audit_logs"):
        op.create_table(
            "audit_logs",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("course_id", sa.Integer(), nullable=True),
            sa.Column("entity_type", sa.String(length=50), nullable=False),
            sa.Column("entity_id", sa.String(length=100), nullable=False),
            sa.Column("action", sa.String(length=50), nullable=False),
            sa.Column("before_state", sa.JSON(), nullable=True),
            sa.Column("after_state", sa.JSON(), nullable=True),
            sa.Column("user_id", sa.String(length=100), nullable=False, server_default="system"),
            sa.Column("created_at", sa.DateTime(), nullable=False),
        )
        op.create_index("ix_audit_logs_id", "audit_logs", ["id"])
        op.create_index("ix_audit_logs_course_id", "audit_logs", ["course_id"])
        op.create_index("ix_audit_logs_entity_type", "audit_logs", ["entity_type"])
        op.create_index("ix_audit_logs_entity_id", "audit_logs", ["entity_id"])

    if not _has_table("councils"):
        op.create_table(
            "councils",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("course_id", sa.Integer(), sa.ForeignKey("courses.id", ondelete="CASCADE"), nullable=False),
            sa.Column("giang_vien_bien_soan", sa.JSON(), nullable=False),
            sa.Column("chu_tich", sa.String(length=255), nullable=True),
            sa.Column("thu_ky", sa.String(length=255), nullable=True),
            sa.Column("uy_vien_phan_bien", sa.JSON(), nullable=False),
            sa.Column("uy_vien", sa.JSON(), nullable=False),
            sa.Column("so_quyet_dinh", sa.String(length=100), nullable=True),
            sa.Column("ngay_quyet_dinh", sa.String(length=50), nullable=True),
            sa.Column("ngay_nghiem_thu", sa.String(length=50), nullable=True),
            sa.Column("dia_diem", sa.String(length=255), nullable=True),
            sa.Column("is_confirmed", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("created_at", sa.DateTime(), nullable=False),
            sa.Column("updated_at", sa.DateTime(), nullable=False),
        )
        op.create_index("ix_councils_id", "councils", ["id"])
        op.create_index("ix_councils_course_id", "councils", ["course_id"], unique=True)

    if not _has_table("materials"):
        op.create_table(
            "materials",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("course_id", sa.Integer(), sa.ForeignKey("courses.id", ondelete="CASCADE"), nullable=False),
            sa.Column("file_name", sa.String(length=255), nullable=False),
            sa.Column("file_path", sa.String(length=500), nullable=False),
            sa.Column("file_type", sa.String(length=20), nullable=False),
            sa.Column("file_size_bytes", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("file_hash", sa.String(length=64), nullable=False),
            sa.Column("total_chunks", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("created_at", sa.DateTime(), nullable=False),
            sa.Column("updated_at", sa.DateTime(), nullable=False),
        )
        op.create_index("ix_materials_id", "materials", ["id"])
        op.create_index("ix_materials_course_id", "materials", ["course_id"])
        op.create_index("ix_materials_file_hash", "materials", ["file_hash"])

    if not _has_table("material_chunks"):
        op.create_table(
            "material_chunks",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("course_id", sa.Integer(), sa.ForeignKey("courses.id", ondelete="CASCADE"), nullable=False),
            sa.Column("material_id", sa.Integer(), sa.ForeignKey("materials.id", ondelete="CASCADE"), nullable=False),
            sa.Column("chunk_id", sa.String(length=100), nullable=False),
            sa.Column("file_name", sa.String(length=255), nullable=False),
            sa.Column("page_or_slide", sa.String(length=50), nullable=False),
            sa.Column("text", sa.Text(), nullable=False),
            sa.Column("module_id", sa.String(length=50), nullable=True),
            sa.Column("clo_ids", sa.JSON(), nullable=False),
            sa.Column("needs_review", sa.Boolean(), nullable=False, server_default=sa.false()),
            sa.Column("chunk_hash", sa.String(length=64), nullable=False),
            sa.Column("embedding", sa.JSON(), nullable=True),
            sa.Column("created_at", sa.DateTime(), nullable=False),
            sa.Column("updated_at", sa.DateTime(), nullable=False),
        )
        op.create_index("ix_material_chunks_id", "material_chunks", ["id"])
        op.create_index("ix_material_chunks_course_id", "material_chunks", ["course_id"])
        op.create_index("ix_material_chunks_material_id", "material_chunks", ["material_id"])
        op.create_index("ix_material_chunks_chunk_id", "material_chunks", ["chunk_id"])
        op.create_index("ix_material_chunks_module_id", "material_chunks", ["module_id"])
        op.create_index("ix_material_chunks_chunk_hash", "material_chunks", ["chunk_hash"])


def downgrade() -> None:
    op.drop_table("material_chunks")
    op.drop_table("materials")
    op.drop_table("councils")
    op.drop_table("audit_logs")
    op.drop_table("edit_proposals")
    op.drop_table("critic_reports")
    op.drop_table("questions")
    op.drop_table("matrices")
    op.drop_table("modules")
    op.drop_table("exam_configs")
    op.drop_table("syllabuses")
    op.drop_table("courses")
