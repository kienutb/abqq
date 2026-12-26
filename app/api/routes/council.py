"""API routes for Lecturer and Council information (BM-NHCHT-01, SPEC N8)."""

import json
from typing import Optional
from fastapi import APIRouter, Depends, status
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.errors import EntityNotFoundException
from app.core.security import require_course_role
from app.models.council import CouncilModel
from app.models.course import CourseModel
from app.models.proposal import AuditLogModel
from app.models.user import UserModel
from app.schemas.council import CouncilInfo, CouncilPerson

router = APIRouter(prefix="/api/v1/courses/{course_id}/council", tags=["Council & Approval"])


def _deserialize_person(raw_value: Optional[str]) -> Optional[CouncilPerson]:
    """Giải mã cột chu_tich/thu_ky hỗ trợ cả JSON object và chuỗi tên thuần legacy."""
    if not raw_value:
        return None
    cleaned = raw_value.strip()
    if not cleaned:
        return None
    if cleaned.startswith("{"):
        try:
            data = json.loads(cleaned)
            if isinstance(data, dict) and data.get("ho_ten"):
                return CouncilPerson.model_validate(data)
        except Exception:
            pass
    return CouncilPerson(ho_ten=cleaned)


def _serialize_person(person: Optional[CouncilPerson]) -> Optional[str]:
    if person is None:
        return None
    return json.dumps(person.model_dump(), ensure_ascii=False)


@router.get("", status_code=status.HTTP_200_OK, response_model=CouncilInfo)
def get_council_endpoint(
    course_id: int,
    current_user: UserModel = Depends(require_course_role("giang_vien", "hoi_dong", "admin")),
    db: Session = Depends(get_db),
) -> CouncilInfo:
    """Truy xuất thông tin giảng viên biên soạn và hội đồng nghiệm thu.
    Trả về rỗng []/null khi chưa nhập — tuyệt đối không bịa dữ liệu giả (SPEC N8).
    """
    course = db.query(CourseModel).filter_by(id=course_id).first()
    if not course:
        raise EntityNotFoundException("Học phần", str(course_id))

    record = db.query(CouncilModel).filter_by(course_id=course_id).first()
    if not record:
        return CouncilInfo()

    return CouncilInfo(
        giang_vien_bien_soan=record.giang_vien_bien_soan or [],
        chu_tich=_deserialize_person(record.chu_tich),
        thu_ky=_deserialize_person(record.thu_ky),
        uy_vien_phan_bien=record.uy_vien_phan_bien or [],
        uy_vien=record.uy_vien or [],
        so_quyet_dinh=record.so_quyet_dinh,
        ngay_quyet_dinh=record.ngay_quyet_dinh,
        ngay_nghiem_thu=record.ngay_nghiem_thu,
        dia_diem=record.dia_diem,
    )


@router.put("", status_code=status.HTTP_200_OK, response_model=CouncilInfo)
def update_council_endpoint(
    course_id: int,
    info: CouncilInfo,
    current_user: UserModel = Depends(require_course_role("giang_vien", "admin")),
    db: Session = Depends(get_db),
) -> CouncilInfo:
    """Cập nhật thông tin giảng viên biên soạn, hội đồng nghiệm thu, số và ngày ký quyết định."""
    course = db.query(CourseModel).filter_by(id=course_id).first()
    if not course:
        raise EntityNotFoundException("Học phần", str(course_id))

    record = db.query(CouncilModel).filter_by(course_id=course_id).first()
    if not record:
        record = CouncilModel(course_id=course_id)

    record.giang_vien_bien_soan = [p.model_dump() for p in info.giang_vien_bien_soan]
    record.chu_tich = _serialize_person(info.chu_tich)
    record.thu_ky = _serialize_person(info.thu_ky)
    record.uy_vien_phan_bien = [p.model_dump() for p in info.uy_vien_phan_bien]
    record.uy_vien = [p.model_dump() for p in info.uy_vien]
    record.so_quyet_dinh = info.so_quyet_dinh
    record.ngay_quyet_dinh = info.ngay_quyet_dinh
    record.ngay_nghiem_thu = info.ngay_nghiem_thu
    record.dia_diem = info.dia_diem
    record.is_confirmed = 1

    db.add(record)
    db.add(
        AuditLogModel(
            course_id=course_id,
            entity_type="council",
            entity_id=str(course_id),
            action="update_council",
            after_state={"so_quyet_dinh": info.so_quyet_dinh, "members_count": len(info.uy_vien) + len(info.uy_vien_phan_bien)},
            user_id=current_user.username,
        )
    )
    db.commit()

    return get_council_endpoint(course_id, current_user=current_user, db=db)
