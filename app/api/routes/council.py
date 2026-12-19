"""API routes for Lecturer and Council information (BM-01)."""

from typing import Any, Dict
from fastapi import APIRouter, Depends, status
from sqlalchemy.orm import Session
from app.core.database import get_db
from app.core.errors import EntityNotFoundException
from app.models.course import CourseModel
from app.models.council import CouncilModel
from app.models.proposal import AuditLogModel
from app.schemas.council import CouncilInfo, LecturerInfo

router = APIRouter(prefix="/api/v1/courses/{course_id}/council", tags=["Council & Approval"])


@router.get("", status_code=status.HTTP_200_OK, response_model=CouncilInfo)
def get_council_endpoint(course_id: int, db: Session = Depends(get_db)) -> CouncilInfo:
    """Truy xuất thông tin giảng viên biên soạn và hội đồng nghiệm thu."""
    course = db.query(CourseModel).filter_by(id=course_id).first()
    if not course:
        raise EntityNotFoundException("Học phần", str(course_id))

    record = db.query(CouncilModel).filter_by(course_id=course_id).first()
    if not record:
        return CouncilInfo(
            giang_vien_bien_soan=[
                LecturerInfo(ho_ten="TS. Giảng viên biên soạn", hoc_ham_hoc_vi="Tiến sĩ", don_vi="Bộ môn chuyên ngành")
            ],
            chu_tich="PGS. TS. Chủ tịch Hội đồng",
            thu_ky="ThS. Thư ký Hội đồng",
            uy_vien_phan_bien=["TS. Phản biện 1", "TS. Phản biện 2"],
            uy_vien=["TS. Ủy viên"],
            so_quyet_dinh="1059/QĐ-ĐHT",
            ngay_quyet_dinh="20/10/2026",
            ngay_nghiem_thu="05/11/2026",
            dia_diem="Phòng họp Hội đồng - Trường Đại học",
        )

    lecturers = [LecturerInfo.model_validate(l) for l in (record.giang_vien_bien_soan or [])]
    return CouncilInfo(
        giang_vien_bien_soan=lecturers,
        chu_tich=record.chu_tich,
        thu_ky=record.thu_ky,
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
    db: Session = Depends(get_db),
) -> CouncilInfo:
    """Cập nhật thông tin giảng viên biên soạn, hội đồng nghiệm thu, số và ngày ký quyết định."""
    course = db.query(CourseModel).filter_by(id=course_id).first()
    if not course:
        raise EntityNotFoundException("Học phần", str(course_id))

    record = db.query(CouncilModel).filter_by(course_id=course_id).first()
    if not record:
        record = CouncilModel(
            course_id=course_id,
            giang_vien_bien_soan=[l.model_dump() for l in info.giang_vien_bien_soan],
            chu_tich=info.chu_tich,
            thu_ky=info.thu_ky,
            uy_vien_phan_bien=info.uy_vien_phan_bien,
            uy_vien=info.uy_vien,
            so_quyet_dinh=info.so_quyet_dinh,
            ngay_quyet_dinh=info.ngay_quyet_dinh,
            ngay_nghiem_thu=info.ngay_nghiem_thu,
            dia_diem=info.dia_diem,
            is_confirmed=1,
        )
        db.add(record)
    else:
        record.giang_vien_bien_soan = [l.model_dump() for l in info.giang_vien_bien_soan]
        record.chu_tich = info.chu_tich
        record.thu_ky = info.thu_ky
        record.uy_vien_phan_bien = info.uy_vien_phan_bien
        record.uy_vien = info.uy_vien
        record.so_quyet_dinh = info.so_quyet_dinh
        record.ngay_quyet_dinh = info.ngay_quyet_dinh
        record.ngay_nghiem_thu = info.ngay_nghiem_thu
        record.dia_diem = info.dia_diem
        record.is_confirmed = 1

    audit = AuditLogModel(
        course_id=course_id,
        entity_type="council",
        entity_id=str(course_id),
        action="update_council",
        user_id="giang_vien",
    )
    db.add(audit)
    db.commit()

    return get_council_endpoint(course_id, db)

