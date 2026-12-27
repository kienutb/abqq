"""Audit log query routes by course (RBAC protected)."""

from typing import Optional
from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.errors import EntityNotFoundException
from app.core.security import require_course_role
from app.models.course import CourseModel
from app.models.proposal import AuditLogModel
from app.models.user import UserModel
from app.schemas.audit import AuditLogItem, AuditLogListResponse

router = APIRouter(prefix="/api/v1/courses/{course_id}/audit-logs", tags=["Audit Logs"])


@router.get("", response_model=AuditLogListResponse, status_code=status.HTTP_200_OK)
def list_audit_logs_endpoint(
    course_id: int,
    entity_type: Optional[str] = Query(default=None),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=50, ge=1, le=200),
    current_user: UserModel = Depends(require_course_role("giang_vien", "hoi_dong", "admin")),
    db: Session = Depends(get_db),
) -> AuditLogListResponse:
    """Tra cứu nhật ký kiểm toán theo học phần."""
    course = db.query(CourseModel).filter_by(id=course_id).first()
    if not course:
        raise EntityNotFoundException("Học phần", str(course_id))

    query = db.query(AuditLogModel).filter(AuditLogModel.course_id == course_id)
    if entity_type and entity_type.strip():
        query = query.filter(AuditLogModel.entity_type == entity_type.strip())

    total = query.count()
    offset = (page - 1) * page_size
    records = (
        query.order_by(AuditLogModel.created_at.desc(), AuditLogModel.id.desc())
        .offset(offset)
        .limit(page_size)
        .all()
    )

    items = [
        AuditLogItem(
            id=r.id,
            course_id=r.course_id,
            entity_type=r.entity_type,
            entity_id=r.entity_id,
            action=r.action,
            before_state=r.before_state,
            after_state=r.after_state,
            user_id=r.user_id,
            created_at=r.created_at,
        )
        for r in records
    ]

    return AuditLogListResponse(
        total=total,
        page=page,
        page_size=page_size,
        items=items,
    )
