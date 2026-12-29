"""SQLAlchemy models for Course and Syllabus."""

from sqlalchemy import Column, Integer, String, Text, JSON, ForeignKey, UniqueConstraint
from sqlalchemy.orm import relationship
from app.core.database import Base
from app.models.base import TimestampMixin


class CourseModel(Base, TimestampMixin):
    """Thông tin học phần / phiên bản ngân hàng câu hỏi."""
    __tablename__ = "courses"
    __table_args__ = (
        UniqueConstraint("ma_hoc_phan", "bank_version", name="uq_courses_ma_hoc_phan_bank_version"),
    )

    id = Column(Integer, primary_key=True, index=True)
    ma_hoc_phan = Column(String(50), index=True, nullable=False)
    ten_hoc_phan = Column(String(255), nullable=False)
    so_tin_chi = Column(Integer, nullable=False)
    doi_tuong = Column(String(100), nullable=True)
    bank_version = Column(Integer, default=1, nullable=False)  # Phiên bản ngân hàng (SPEC N23)
    version_label = Column(String(120), nullable=True)  # Nhãn phiên bản tùy chọn (vd: HK1 2026-2027)
    bloom_distribution = Column(JSON, nullable=True)  # Phân bổ Bloom tùy chỉnh theo học phần (N6)

    # Relationships
    syllabus = relationship("SyllabusModel", back_populates="course", uselist=False, cascade="all, delete-orphan")
    modules = relationship("ModuleModel", back_populates="course", cascade="all, delete-orphan")
    matrices = relationship("MatrixModel", back_populates="course", cascade="all, delete-orphan")
    questions = relationship("QuestionModel", back_populates="course", cascade="all, delete-orphan")
    exam_config = relationship("ExamConfigModel", back_populates="course", uselist=False, cascade="all, delete-orphan")
    members = relationship("CourseMemberModel", back_populates="course", cascade="all, delete-orphan")
    acceptance_reviews = relationship("CouncilReviewBM02Model", back_populates="course", cascade="all, delete-orphan")
    acceptance_minutes = relationship("CouncilMinutesBM03Model", back_populates="course", uselist=False, cascade="all, delete-orphan")
    revision_report = relationship("RevisionReportBM04Model", back_populates="course", uselist=False, cascade="all, delete-orphan")
    revision_snapshots = relationship("RevisionSnapshotModel", back_populates="course", cascade="all, delete-orphan")
    revision_targets = relationship("RevisionTargetModel", back_populates="course", cascade="all, delete-orphan")


class SyllabusModel(Base, TimestampMixin):
    """Đề cương chi tiết học phần đã parse và xác nhận."""
    __tablename__ = "syllabuses"

    id = Column(Integer, primary_key=True, index=True)
    course_id = Column(Integer, ForeignKey("courses.id", ondelete="CASCADE"), unique=True, nullable=False, index=True)
    
    file_path = Column(String(500), nullable=True)
    file_hash = Column(String(64), nullable=True)
    parser_version = Column(String(50), default="1.0.0")
    
    # Dữ liệu JSON cấu trúc & thông tin hình thức thi từ đề cương
    hinh_thuc_thi = Column(String(100), nullable=True)
    thoi_gian_thi_phut = Column(Integer, nullable=True)
    raw_text = Column(Text, nullable=True)
    clos = Column(JSON, default=list, nullable=False)
    warnings = Column(JSON, default=list, nullable=False)
    is_confirmed = Column(Integer, default=0, nullable=False)  # 0: draft, 1: confirmed

    course = relationship("CourseModel", back_populates="syllabus")
