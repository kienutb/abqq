"""SQLAlchemy models for EditProposal and AuditLog."""

from datetime import datetime
from sqlalchemy import Boolean, Column, Integer, String, Text, JSON, ForeignKey, DateTime
from app.core.database import Base
from app.models.base import TimestampMixin


class EditProposalModel(Base, TimestampMixin):
    """Lưu trữ lịch sử các bản đề xuất chỉnh sửa của Agent."""
    __tablename__ = "edit_proposals"

    id = Column(String(50), primary_key=True, index=True)  # UUID string
    course_id = Column(Integer, ForeignKey("courses.id", ondelete="CASCADE"), nullable=False, index=True)
    lenh_goc = Column(Text, nullable=False)
    pham_vi = Column(String(50), nullable=False)  # ma_tran, ngan_hang, ca_hai
    thao_tac = Column(JSON, default=list, nullable=False)
    diff = Column(JSON, default=dict, nullable=False)
    canh_bao = Column(JSON, default=list, nullable=False)
    critic = Column(JSON, default=dict, nullable=False)
    before_snapshot = Column(JSON, default=dict, nullable=False)  # Snapshot trạng thái trước khi áp dụng để phục vụ Undo
    requires_large_batch_confirm = Column(Boolean, default=False, nullable=False)  # SPEC N19
    affected_question_count = Column(Integer, default=0, nullable=False)
    trang_thai = Column(String(50), default="pending", nullable=False, index=True)  # pending, applied, rejected, undone
    nguoi_dung = Column(String(100), default="system", nullable=False)
    applied_at = Column(DateTime, nullable=True, index=True)


class AuditLogModel(Base):
    """Nhật ký kiểm toán truy vết mọi thay đổi dữ liệu quan trọng (SPEC N23 & AGENTS.md N4)."""
    __tablename__ = "audit_logs"

    id = Column(Integer, primary_key=True, index=True)
    course_id = Column(Integer, index=True, nullable=True)
    entity_type = Column(String(50), nullable=False, index=True)  # question, matrix, module, exam_config
    entity_id = Column(String(100), nullable=False, index=True)
    action = Column(String(50), nullable=False)  # create, update, archive, restore, approve, lock, apply_proposal
    before_state = Column(JSON, nullable=True)
    after_state = Column(JSON, nullable=True)
    user_id = Column(String(100), default="system", nullable=False)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)

