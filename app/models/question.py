"""SQLAlchemy models for Questions and Critic Reports."""

from sqlalchemy import Column, Integer, String, Text, Float, JSON, ForeignKey, Boolean, UniqueConstraint
from sqlalchemy.orm import relationship
from app.core.database import Base
from app.models.base import TimestampMixin


class QuestionModel(Base, TimestampMixin):
    """Bảng lưu trữ câu hỏi thi."""
    __tablename__ = "questions"
    __table_args__ = (
        UniqueConstraint("course_id", "ma", name="uq_course_question_ma"),
    )

    id = Column(Integer, primary_key=True, index=True)
    ma = Column(String(50), index=True, nullable=False)  # C1-1-001 (SPEC N14)
    course_id = Column(Integer, ForeignKey("courses.id", ondelete="CASCADE"), nullable=False, index=True)
    module_id = Column(String(50), nullable=False, index=True)  # M1, M2...
    clo_ids = Column(JSON, default=list, nullable=False)
    bloom = Column(String(50), nullable=False, index=True)  # nho, hieu, van_dung, phan_tich, danh_gia, sang_tao
    loai = Column(String(50), nullable=False, index=True)  # trac_nghiem, tu_luan, van_dap
    noi_dung = Column(Text, nullable=False)
    
    # Trường trắc nghiệm
    phuong_an = Column(JSON, nullable=True)  # [{"key": "A", "text": "..."}]
    dap_an_dung = Column(String(10), nullable=True)
    co_dinh = Column(JSON, nullable=True)  # ["D"]
    loai_cau = Column(String(50), nullable=True)
    giai_thich = Column(Text, nullable=True)
    
    # Trường tự luận / vấn đáp
    diem = Column(Float, nullable=True)
    huong_dan_cham = Column(JSON, nullable=True)  # [{"y": 1, "noi_dung": "...", "diem": 1.0}]
    
    # Quản lý nguồn & trạng thái
    source_refs = Column(JSON, default=list, nullable=False)
    needs_regen = Column(Boolean, default=False, nullable=False)  # Cờ đánh dấu khi sửa module (SPEC N17)
    status = Column(String(50), default="draft", nullable=False, index=True)  # draft, repaired, approved, flagged, archived
    is_locked = Column(Boolean, default=False, nullable=False)  # SPEC N21

    # Relationships
    course = relationship("CourseModel", back_populates="questions")
    critic_report = relationship("CriticReportModel", back_populates="question", uselist=False, cascade="all, delete-orphan")


class CriticReportModel(Base, TimestampMixin):
    """Báo cáo thẩm định chất lượng câu hỏi."""
    __tablename__ = "critic_reports"

    id = Column(Integer, primary_key=True, index=True)
    question_id = Column(Integer, ForeignKey("questions.id", ondelete="CASCADE"), unique=True, nullable=False, index=True)
    
    dap_an_hop_ly = Column(JSON, nullable=False)
    khong_trung = Column(JSON, nullable=False)
    dung_bloom = Column(JSON, nullable=False)
    cau_truc = Column(JSON, nullable=False)
    so_vong_sua = Column(Integer, default=0, nullable=False)
    is_overall_pass = Column(Boolean, default=False, nullable=False)

    question = relationship("QuestionModel", back_populates="critic_report")

