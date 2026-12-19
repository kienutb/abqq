"""SQLAlchemy model for Council and Lecturer information."""

from sqlalchemy import Column, Integer, String, JSON, ForeignKey
from sqlalchemy.orm import relationship, backref
from app.core.database import Base
from app.models.base import TimestampMixin


class CouncilModel(Base, TimestampMixin):
    """Thông tin hội đồng nghiệm thu và giảng viên biên soạn (BM-NHCHT-01)."""
    __tablename__ = "councils"

    id = Column(Integer, primary_key=True, index=True)
    course_id = Column(Integer, ForeignKey("courses.id", ondelete="CASCADE"), unique=True, nullable=False, index=True)
    
    giang_vien_bien_soan = Column(JSON, default=list, nullable=False)
    chu_tich = Column(String(255), nullable=True)
    thu_ky = Column(String(255), nullable=True)
    uy_vien_phan_bien = Column(JSON, default=list, nullable=False)
    uy_vien = Column(JSON, default=list, nullable=False)
    
    so_quyet_dinh = Column(String(100), nullable=True)
    ngay_quyet_dinh = Column(String(50), nullable=True)
    ngay_nghiem_thu = Column(String(50), nullable=True)
    dia_diem = Column(String(255), default="Trường Đại học", nullable=True)
    is_confirmed = Column(Integer, default=0, nullable=False)

    course = relationship("CourseModel", backref=backref("council", cascade="all, delete-orphan", uselist=False))

