"""Audit log query routes (v2 contract stub for Wave 0; implemented in Wave 1)."""

from typing import Optional
from fastapi import APIRouter, Query, status
from app.core.errors import AQBBException
from app.schemas.audit import AuditLogListResponse

router = APIRouter(prefix="/api/v1/courses/{course_id}/audit-logs", tags=["Audit Logs"])


@router.get("", response_model=AuditLogListResponse, status_code=status.HTTP_200_OK)
def list_audit_logs_endpoint(
    course_id: int,
    entity_type: Optional[str] = Query(default=None),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=50, ge=1, le=200),
) -> AuditLogListResponse:
    """Tra cứu nhật ký kiểm toán theo học phần."""
    raise AQBBException(
        code="NOT_IMPLEMENTED",
        message="Tính năng tra cứu nhật ký kiểm toán đang được hoàn thiện ở Wave 1.",
        status_code=status.HTTP_501_NOT_IMPLEMENTED,
    )
