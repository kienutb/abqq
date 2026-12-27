"""Audit log schemas matching docs/API_CONTRACT.md §3.10."""

from datetime import datetime
from typing import Any, Dict, List, Optional
from pydantic import Field
from app.schemas.common import BaseSchema


class AuditLogItem(BaseSchema):
    """Một bản ghi nhật ký kiểm toán."""
    id: int
    course_id: Optional[int] = None
    entity_type: str
    entity_id: str
    action: str
    before_state: Optional[Dict[str, Any]] = None
    after_state: Optional[Dict[str, Any]] = None
    user_id: str
    created_at: datetime


class AuditLogListResponse(BaseSchema):
    """Danh sách nhật ký kiểm toán có phân trang."""
    total: int
    page: int
    page_size: int
    items: List[AuditLogItem] = Field(default_factory=list)
