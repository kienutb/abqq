"""API routes for Course Bank Backup and Restore (Prompt 13, SPEC N23)."""

from typing import Any, Dict
from fastapi import APIRouter, Depends, Body
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.services.backup.service import export_course_backup, restore_course_backup
from app.services.bank.rbac_compat import get_actor_username, require_course_access

router = APIRouter(prefix="/api/v1/courses", tags=["Backup & Restore"])


@router.get("/{course_id}/backup/export", response_model=Dict[str, Any])
@router.post("/{course_id}/backup/export", response_model=Dict[str, Any])
def export_course_backup_endpoint(
    course_id: int,
    db: Session = Depends(get_db),
    actor: Any = Depends(
        require_course_access(
            system_roles=("giang_vien", "admin"),
            course_roles=("chu_tri",),
        )
    ),
) -> Dict[str, Any]:
    """Xuất toàn bộ dữ liệu ngân hàng, ma trận, câu hỏi, tài liệu và audit logs thành gói backup JSON có SHA-256."""
    return export_course_backup(course_id=course_id, db=db)


@router.post("/backup/restore", response_model=Dict[str, Any])
def restore_course_backup_endpoint(
    backup_data: Dict[str, Any] = Body(..., description="Gói dữ liệu backup JSON kèm mã checksum_sha256"),
    db: Session = Depends(get_db),
    actor: Any = Depends(require_course_access(system_roles=("admin",))),
) -> Dict[str, Any]:
    """Khôi phục dữ liệu học phần từ gói backup (kiểm tra toàn vẹn SHA-256 trước khi khôi phục nguyên tử)."""
    course = restore_course_backup(
        backup_data=backup_data,
        db=db,
        user_id=get_actor_username(actor, "admin"),
    )
    return {
        "message": f"Đã khôi phục thành công học phần {course.ma_hoc_phan} ({course.ten_hoc_phan})",
        "course_id": course.id,
        "ma_hoc_phan": course.ma_hoc_phan,
        "bank_version": getattr(course, "bank_version", 1),
    }
