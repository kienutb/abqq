"""SQLAlchemy mixins for timestamping and common fields."""

from datetime import datetime
from sqlalchemy import Column, DateTime


class TimestampMixin:
    """Tự động ghi nhận thời gian tạo và cập nhật bản ghi."""
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow, nullable=False)

