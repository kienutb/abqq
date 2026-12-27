"""SQLAlchemy models for encrypted Gemini API key pool and runtime system settings."""

from datetime import datetime, timezone
from sqlalchemy import Boolean, Column, DateTime, Integer, String, Text

from app.core.database import Base
from app.models.base import TimestampMixin


class GeminiApiKeyModel(Base, TimestampMixin):
    """Lưu trữ danh sách Gemini API key đã mã hóa Fernet để quay vòng đa key."""

    __tablename__ = "gemini_api_keys"

    id = Column(Integer, primary_key=True, index=True, autoincrement=True)
    label = Column(String(120), nullable=False)
    encrypted_key = Column(Text, nullable=False)
    key_fingerprint = Column(String(64), unique=True, index=True, nullable=False)
    masked_preview = Column(String(32), nullable=False)
    priority = Column(Integer, default=100, nullable=False)
    is_active = Column(Boolean, default=True, nullable=False)
    notes = Column(Text, nullable=True)
    created_by = Column(String(100), nullable=True)


class SystemSettingModel(Base):
    """Lưu cấu hình vận hành có thể chỉnh bởi Admin (ví dụ chiến lược xoay key, cooldown)."""

    __tablename__ = "system_settings"

    key = Column(String(100), primary_key=True)
    value = Column(String(255), nullable=False)
    updated_by = Column(String(100), nullable=True)
    updated_at = Column(
        DateTime,
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
        nullable=False,
    )
