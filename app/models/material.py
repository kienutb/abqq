"""SQLAlchemy models for Material and Material Chunks (SPEC N9, N19)."""

from sqlalchemy import Column, Integer, String, Text, JSON, ForeignKey, Boolean
from sqlalchemy.orm import relationship
from app.core.database import Base
from app.models.base import TimestampMixin


class MaterialModel(Base, TimestampMixin):
    """Tài liệu giáo trình/bài giảng tham khảo do người dùng tải lên."""
    __tablename__ = "materials"

    id = Column(Integer, primary_key=True, index=True)
    course_id = Column(Integer, ForeignKey("courses.id", ondelete="CASCADE"), nullable=False, index=True)
    file_name = Column(String(255), nullable=False)
    file_path = Column(String(500), nullable=False)
    file_type = Column(String(20), nullable=False)  # pdf, docx, pptx
    file_size_bytes = Column(Integer, nullable=False, default=0)
    file_hash = Column(String(64), nullable=False, index=True)
    total_chunks = Column(Integer, nullable=False, default=0)

    # Quan hệ
    chunks = relationship("MaterialChunkModel", back_populates="material", cascade="all, delete-orphan")


class MaterialChunkModel(Base, TimestampMixin):
    """Một đoạn nội dung trích xuất từ tài liệu phục vụ tìm kiếm ngữ cảnh."""
    __tablename__ = "material_chunks"

    id = Column(Integer, primary_key=True, index=True)
    course_id = Column(Integer, ForeignKey("courses.id", ondelete="CASCADE"), nullable=False, index=True)
    material_id = Column(Integer, ForeignKey("materials.id", ondelete="CASCADE"), nullable=False, index=True)
    
    chunk_id = Column(String(100), nullable=False, index=True)
    file_name = Column(String(255), nullable=False)
    page_or_slide = Column(String(50), nullable=False)
    text = Column(Text, nullable=False)
    
    # Gán Module / CLO
    module_id = Column(String(50), nullable=True, index=True)
    clo_ids = Column(JSON, default=list, nullable=False)
    needs_review = Column(Boolean, default=False, nullable=False)
    
    # Mã băm nội dung để chống trùng
    chunk_hash = Column(String(64), nullable=False, index=True)
    
    # Vector embedding dạng JSON (mảng số thực thuần túy)
    embedding = Column(JSON, nullable=True)

    # Quan hệ
    material = relationship("MaterialModel", back_populates="chunks")

