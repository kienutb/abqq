"""SQLAlchemy models for Acceptance workflow (BM-02, BM-03, BM-04) and Agent Chat persistence."""

from datetime import datetime
from sqlalchemy import Boolean, Column, DateTime, Float, ForeignKey, Integer, JSON, String, Text, UniqueConstraint
from sqlalchemy.orm import relationship
from app.core.database import Base
from app.models.base import TimestampMixin


class CouncilReviewBM02Model(Base, TimestampMixin):
    """Phiếu nhận xét thành viên hội đồng (BM-NHCHT-02)."""
    __tablename__ = "council_reviews_bm02"

    id = Column(Integer, primary_key=True, index=True)
    course_id = Column(Integer, ForeignKey("courses.id", ondelete="CASCADE"), nullable=False, index=True)
    reviewer_user_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True)
    reviewer_name = Column(String(255), nullable=False)
    reviewer_unit = Column(String(255), nullable=True)
    reviewer_role_label = Column(String(100), default="Phản biện", nullable=False)

    nhan_xet_2_1 = Column(Text, default="", nullable=False)
    nhan_xet_2_2 = Column(Text, default="", nullable=False)
    nhan_xet_2_3 = Column(Text, default="", nullable=False)
    nhan_xet_2_4 = Column(Text, default="", nullable=False)
    nhan_xet_2_5 = Column(Text, default="", nullable=False)

    diem_tc1 = Column(Float, default=0.0, nullable=False)
    diem_tc2 = Column(Float, default=0.0, nullable=False)
    diem_tc3 = Column(Float, default=0.0, nullable=False)
    diem_tc4 = Column(Float, default=0.0, nullable=False)
    diem_tc5 = Column(Float, default=0.0, nullable=False)
    tong_diem = Column(Float, default=0.0, nullable=False)

    noi_dung_chinh_sua = Column(Text, default="", nullable=False)
    danh_gia_chung = Column(String(50), default="dat", nullable=False)
    ngay_ky = Column(String(50), nullable=True)
    trang_thai = Column(String(50), default="draft", nullable=False)  # draft | submitted

    course = relationship("CourseModel", back_populates="acceptance_reviews")


class CouncilMinutesBM03Model(Base, TimestampMixin):
    """Biên bản họp Hội đồng nghiệm thu (BM-NHCHT-03)."""
    __tablename__ = "council_minutes_bm03"

    id = Column(Integer, primary_key=True, index=True)
    course_id = Column(Integer, ForeignKey("courses.id", ondelete="CASCADE"), unique=True, nullable=False, index=True)

    thoi_gian_hop = Column(String(100), nullable=True)
    dia_diem = Column(String(255), nullable=True)
    nhan_xet_6_1 = Column(Text, default="", nullable=False)
    nhan_xet_6_2 = Column(Text, default="", nullable=False)
    nhan_xet_6_3 = Column(Text, default="", nullable=False)
    nhan_xet_6_4 = Column(Text, default="", nullable=False)
    nhan_xet_6_5 = Column(Text, default="", nullable=False)

    diem_tb_tc1 = Column(Float, default=0.0, nullable=False)
    diem_tb_tc2 = Column(Float, default=0.0, nullable=False)
    diem_tb_tc3 = Column(Float, default=0.0, nullable=False)
    diem_tb_tc4 = Column(Float, default=0.0, nullable=False)
    diem_tb_tc5 = Column(Float, default=0.0, nullable=False)
    tong_diem_tb = Column(Float, default=0.0, nullable=False)

    source_review_count = Column(Integer, default=0, nullable=False)
    is_manual_override = Column(Boolean, default=False, nullable=False)
    override_reason = Column(Text, nullable=True)
    noi_dung_chinh_sua = Column(Text, default="", nullable=False)
    ket_luan = Column(String(50), default="nghiem_thu", nullable=False)
    ngay_ky = Column(String(50), nullable=True)
    trang_thai = Column(String(50), default="draft", nullable=False)  # draft | finalized

    course = relationship("CourseModel", back_populates="acceptance_minutes")


class RevisionReportBM04Model(Base, TimestampMixin):
    """Báo cáo chỉnh sửa sau nghiệm thu (BM-NHCHT-04)."""
    __tablename__ = "revision_reports_bm04"

    id = Column(Integer, primary_key=True, index=True)
    course_id = Column(Integer, ForeignKey("courses.id", ondelete="CASCADE"), unique=True, nullable=False, index=True)

    items = Column(JSON, default=list, nullable=False)
    trang_thai_duyet = Column(String(50), default="draft", nullable=False)  # draft | submitted | approved
    ngay_ky = Column(String(50), nullable=True)

    course = relationship("CourseModel", back_populates="revision_report")


class AgentChatMessageModel(Base):
    """Lịch sử hội thoại AI Edit Agent cô lập theo course_id và conversation_id."""
    __tablename__ = "agent_chat_messages"

    id = Column(Integer, primary_key=True, index=True)
    course_id = Column(Integer, ForeignKey("courses.id", ondelete="CASCADE"), nullable=False, index=True)
    conversation_id = Column(String(100), nullable=False, index=True)
    user_id = Column(String(100), default="system", nullable=False)
    sender = Column(String(50), nullable=False)  # user | assistant | system
    text = Column(Text, nullable=False)
    msg_type = Column(String(50), default="answer", nullable=False)
    proposal_id = Column(String(50), nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)


class RevisionSnapshotModel(Base):
    """Bản chụp dữ liệu trước chỉnh sửa (pre_revision) và các đợt chỉnh sửa sau nghiệm thu (revision_checkpoint)."""
    __tablename__ = "revision_snapshots"

    id = Column(Integer, primary_key=True, index=True)
    course_id = Column(Integer, ForeignKey("courses.id", ondelete="CASCADE"), nullable=False, index=True)
    snapshot_type = Column(String(32), nullable=False, index=True)  # pre_revision | revision_checkpoint
    revision_number = Column(Integer, default=0, nullable=False)  # 0 cho pre_revision; 1, 2... cho checkpoint
    label = Column(String(255), nullable=False)
    summary = Column(Text, default="", nullable=False)
    snapshot_data = Column(JSON, nullable=False)
    diff_from_baseline = Column(JSON, nullable=True)
    created_by = Column(String(100), default="system", nullable=False)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)

    course = relationship("CourseModel", back_populates="revision_snapshots")


class RevisionTargetModel(Base):
    """Danh sách câu hỏi được giảng viên tự chọn thêm vào Bước Chỉnh sửa sau nghiệm thu."""
    __tablename__ = "revision_targets"
    __table_args__ = (
        UniqueConstraint("course_id", "question_ma", name="uq_revision_targets_course_question"),
    )

    id = Column(Integer, primary_key=True, index=True)
    course_id = Column(Integer, ForeignKey("courses.id", ondelete="CASCADE"), nullable=False, index=True)
    question_ma = Column(String(100), nullable=False, index=True)
    reason = Column(Text, default="", nullable=False)
    added_by = Column(String(100), default="system", nullable=False)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)

    course = relationship("CourseModel", back_populates="revision_targets")
