"""SQLAlchemy models for ExamConfig, Module, and Matrix."""

from sqlalchemy import Column, Integer, String, Text, Float, JSON, ForeignKey
from sqlalchemy.orm import relationship
from app.core.database import Base
from app.models.base import TimestampMixin


class ExamConfigModel(Base, TimestampMixin):
    """Chính sách đề thi và quy mô ngân hàng của học phần."""
    __tablename__ = "exam_configs"

    id = Column(Integer, primary_key=True, index=True)
    course_id = Column(Integer, ForeignKey("courses.id", ondelete="CASCADE"), unique=True, nullable=False, index=True)
    
    hinh_thuc = Column(String(50), nullable=False)
    thoi_gian_lam_bai_phut = Column(Integer, default=60, nullable=True)
    thang_diem = Column(Float, default=10.0, nullable=False)
    
    trac_nghiem = Column(JSON, nullable=True)
    tu_luan = Column(JSON, nullable=True)
    van_dap = Column(JSON, nullable=True)
    quy_mo_ngan_hang = Column(JSON, nullable=False)
    
    tai_lieu_duoc_su_dung = Column(String(255), nullable=True)
    nguon = Column(JSON, default=dict, nullable=False)
    ly_do_ngoai_le = Column(Text, nullable=True)
    is_confirmed = Column(Integer, default=0, nullable=False)

    course = relationship("CourseModel", back_populates="exam_config")


class ModuleModel(Base, TimestampMixin):
    """Module học phần (SPEC N17)."""
    __tablename__ = "modules"

    id = Column(Integer, primary_key=True, index=True)
    course_id = Column(Integer, ForeignKey("courses.id", ondelete="CASCADE"), nullable=False, index=True)
    module_code = Column(String(50), nullable=False, index=True)  # M1, M2...
    ten = Column(String(255), nullable=False)
    so_tiet = Column(Integer, nullable=False)
    clo_ids = Column(JSON, default=list, nullable=False)
    noi_dung = Column(Text, default="", nullable=False)
    ma_kien_thuc = Column(String(50), nullable=False)  # C1, C2...
    nguon_chuong = Column(JSON, default=list, nullable=False)

    course = relationship("CourseModel", back_populates="modules")


class MatrixModel(Base, TimestampMixin):
    """Bảng lưu trữ hai loại ma trận (bank_matrix hoặc exam_matrix)."""
    __tablename__ = "matrices"

    id = Column(Integer, primary_key=True, index=True)
    course_id = Column(Integer, ForeignKey("courses.id", ondelete="CASCADE"), nullable=False, index=True)
    matrix_type = Column(String(50), nullable=False, index=True)  # bank_matrix | exam_matrix
    tong_cau = Column(Integer, default=0, nullable=False)
    ti_le_tong = Column(Float, default=100.0, nullable=False)
    
    rows = Column(JSON, default=list, nullable=False)
    tong_cot = Column(JSON, default=dict, nullable=False)
    status = Column(String(50), default="draft", nullable=False)  # draft | pending_review | approved

    course = relationship("CourseModel", back_populates="matrices")

    @property
    def is_approved(self) -> int:
        return 1 if self.status == "approved" else 0

    @is_approved.setter
    def is_approved(self, val):
        self.status = "approved" if val in (1, True, "approved") else "draft"

