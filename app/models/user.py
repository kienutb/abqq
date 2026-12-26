"""SQLAlchemy models for User authentication and per-course RBAC membership."""

from sqlalchemy import Boolean, Column, ForeignKey, Integer, String, UniqueConstraint
from sqlalchemy.orm import relationship
from app.core.database import Base
from app.models.base import TimestampMixin


class UserModel(Base, TimestampMixin):
    """Tài khoản người dùng hệ thống (giang_vien, hoi_dong, admin)."""
    __tablename__ = "users"

    id = Column(Integer, primary_key=True, index=True)
    username = Column(String(64), unique=True, index=True, nullable=False)
    password_hash = Column(String(255), nullable=False)
    full_name = Column(String(255), nullable=False)
    email = Column(String(255), nullable=True)
    don_vi = Column(String(255), nullable=True)
    hoc_ham_hoc_vi = Column(String(100), nullable=True)
    role = Column(String(50), default="giang_vien", nullable=False, index=True)
    is_active = Column(Boolean, default=True, nullable=False)
    is_demo = Column(Boolean, default=False, nullable=False)

    course_memberships = relationship(
        "CourseMemberModel",
        back_populates="user",
        cascade="all, delete-orphan",
    )


class CourseMemberModel(Base, TimestampMixin):
    """Phân công thành viên và vai trò theo từng học phần (chống IDOR)."""
    __tablename__ = "course_members"
    __table_args__ = (
        UniqueConstraint("course_id", "user_id", "course_role", name="uq_course_member_role"),
    )

    id = Column(Integer, primary_key=True, index=True)
    course_id = Column(Integer, ForeignKey("courses.id", ondelete="CASCADE"), nullable=False, index=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    course_role = Column(String(50), nullable=False)  # chu_tri | bien_soan | chu_tich | phan_bien | thu_ky | uy_vien

    course = relationship("CourseModel", back_populates="members")
    user = relationship("UserModel", back_populates="course_memberships")
