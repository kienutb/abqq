"""API routes for Exam Policy configuration and confirmation (QĐ-1059)."""

from typing import Any, Dict, Optional
from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.errors import AQBBException, EntityNotFoundException
from app.core.logging import get_logger
from app.core.security import require_course_role
from app.models.course import CourseModel, SyllabusModel
from app.models.matrix import ExamConfigModel, ModuleModel
from app.models.proposal import AuditLogModel
from app.models.user import UserModel
from app.schemas.exam_policy import (
    BankScaleConfig,
    EssayExamConfig,
    ExamConfig,
    ExamFormat,
    MCQExamConfig,
    OralExamConfig,
)
from app.services.ingestion.service import get_syllabus_by_course_id
from app.services.policy.engine import (
    collect_policy_warnings,
    propose_exam_policy,
    sanitize_exam_config_by_format,
    validate_exam_policy,
)

logger = get_logger(__name__)
router = APIRouter(prefix="/api/v1/courses/{course_id}/exam-policy", tags=["Exam Policy"])


def _load_full_syllabus(course_id: int, db: Session):
    syl = get_syllabus_by_course_id(course_id, db)
    rec = db.query(SyllabusModel).filter_by(course_id=course_id).first()
    if rec:
        syl.hinh_thuc_thi = rec.hinh_thuc_thi
        syl.thoi_gian_thi_phut = rec.thoi_gian_thi_phut
        syl.is_confirmed = bool(rec.is_confirmed)
    return syl


def _upsert_exam_config_record(
    course_id: int,
    config: ExamConfig,
    is_confirmed: int,
    db: Session,
) -> ExamConfigModel:
    record = db.query(ExamConfigModel).filter_by(course_id=course_id).first()
    if not record:
        record = ExamConfigModel(course_id=course_id)
    record.hinh_thuc = config.hinh_thuc.value
    record.thoi_gian_lam_bai_phut = config.thoi_gian_lam_bai_phut
    record.thang_diem = config.thang_diem
    record.trac_nghiem = config.trac_nghiem.model_dump() if config.trac_nghiem else None
    record.tu_luan = config.tu_luan.model_dump() if config.tu_luan else None
    record.van_dap = config.van_dap.model_dump() if config.van_dap else None
    record.quy_mo_ngan_hang = config.quy_mo_ngan_hang.model_dump()
    record.tai_lieu_duoc_su_dung = config.tai_lieu_duoc_su_dung
    record.nguon = {
        k: (v.value if hasattr(v, "value") else v) for k, v in (config.nguon or {}).items()
    }
    record.ly_do_ngoai_le = config.ly_do_ngoai_le
    record.is_confirmed = is_confirmed
    db.add(record)
    return record


@router.get("/propose", status_code=status.HTTP_200_OK)
def propose_policy_endpoint(
    course_id: int,
    hinh_thuc: Optional[ExamFormat] = Query(default=None, description="Hình thức thi ghi đè khi giảng viên thay đổi lựa chọn"),
    thoi_gian_lam_bai_phut: Optional[int] = Query(default=None, description="Thời gian làm bài ghi đè (phút)"),
    current_user: UserModel = Depends(require_course_role("giang_vien", "hoi_dong", "admin")),
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    """Tự động sinh đề xuất chính sách thi dựa trên đề cương và Điều 25 QĐ-1059."""
    syllabus = _load_full_syllabus(course_id, db)
    proposed_config, warnings = propose_exam_policy(
        syllabus,
        override_format=hinh_thuc,
        override_time=thoi_gian_lam_bai_phut,
    )

    return {
        "status": "success",
        "course_id": course_id,
        "so_tin_chi": syllabus.so_tin_chi,
        "config": proposed_config.model_dump(),
        "warnings": warnings,
    }


@router.get("", status_code=status.HTTP_200_OK, response_model=ExamConfig)
def get_policy_endpoint(
    course_id: int,
    current_user: UserModel = Depends(require_course_role("giang_vien", "hoi_dong", "admin")),
    db: Session = Depends(get_db),
) -> ExamConfig:
    """Truy vấn chính sách đề thi hiện tại của học phần."""
    course = db.query(CourseModel).filter_by(id=course_id).first()
    if not course:
        raise EntityNotFoundException("Học phần", str(course_id))

    record = db.query(ExamConfigModel).filter_by(course_id=course_id).first()
    if not record:
        syllabus = _load_full_syllabus(course_id, db)
        proposed, _ = propose_exam_policy(syllabus)
        return proposed

    cfg = ExamConfig(
        hinh_thuc=record.hinh_thuc,
        thoi_gian_lam_bai_phut=record.thoi_gian_lam_bai_phut,
        thang_diem=record.thang_diem,
        trac_nghiem=MCQExamConfig.model_validate(record.trac_nghiem) if record.trac_nghiem else None,
        tu_luan=EssayExamConfig.model_validate(record.tu_luan) if record.tu_luan else None,
        van_dap=OralExamConfig.model_validate(record.van_dap) if record.van_dap else None,
        quy_mo_ngan_hang=BankScaleConfig.model_validate(record.quy_mo_ngan_hang),
        tai_lieu_duoc_su_dung=record.tai_lieu_duoc_su_dung,
        nguon=record.nguon or {},
        ly_do_ngoai_le=record.ly_do_ngoai_le,
        is_confirmed=bool(record.is_confirmed),
    )
    cfg.warnings = collect_policy_warnings(cfg, course.so_tin_chi)
    return cfg


@router.put("", status_code=status.HTTP_200_OK, response_model=ExamConfig)
def update_policy_endpoint(
    course_id: int,
    new_config: ExamConfig,
    current_user: UserModel = Depends(require_course_role("giang_vien", "admin")),
    db: Session = Depends(get_db),
) -> ExamConfig:
    """Giảng viên lưu các thay đổi hoặc lựa chọn trong chính sách đề thi."""
    course = db.query(CourseModel).filter_by(id=course_id).first()
    if not course:
        raise EntityNotFoundException("Học phần", str(course_id))

    cleaned = sanitize_exam_config_by_format(new_config)
    _upsert_exam_config_record(course_id, cleaned, is_confirmed=0, db=db)

    db.add(
        AuditLogModel(
            course_id=course_id,
            entity_type="exam_policy",
            entity_id=str(course_id),
            action="update_policy",
            after_state={"hinh_thuc": cleaned.hinh_thuc.value, "thoi_gian_lam_bai_phut": cleaned.thoi_gian_lam_bai_phut},
            user_id=current_user.username,
        )
    )
    db.commit()

    try:
        from app.services.matrix.service import generate_matrices_for_course
        if db.query(ModuleModel).filter_by(course_id=course_id).count() > 0:
            generate_matrices_for_course(course_id, db, actor=current_user.username)
    except Exception as e:
        logger.warning("Không thể tự động đồng bộ ma trận khi cập nhật chính sách thi (course_id=%s): %s", course_id, e)

    return get_policy_endpoint(course_id, current_user=current_user, db=db)


@router.post("/confirm", status_code=status.HTTP_200_OK)
def confirm_policy_endpoint(
    course_id: int,
    current_user: UserModel = Depends(require_course_role("giang_vien", "admin")),
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    """Giảng viên bấm xác nhận chính sách đề thi; luôn persist bản ghi ExamConfigModel xuống DB."""
    course = db.query(CourseModel).filter_by(id=course_id).first()
    if not course:
        raise EntityNotFoundException("Học phần", str(course_id))

    current_config = get_policy_endpoint(course_id, current_user=current_user, db=db)
    cleaned = sanitize_exam_config_by_format(current_config)
    is_valid, errors = validate_exam_policy(cleaned, course.so_tin_chi)
    if not is_valid:
        raise AQBBException(
            code="EXAM_POLICY_INVALID",
            message="Chính sách đề thi chưa đáp ứng quy chế:",
            status_code=400,
            details=errors,
        )

    _upsert_exam_config_record(course_id, cleaned, is_confirmed=1, db=db)
    db.add(
        AuditLogModel(
            course_id=course_id,
            entity_type="exam_policy",
            entity_id=str(course_id),
            action="confirm_policy",
            after_state={"hinh_thuc": cleaned.hinh_thuc.value, "is_confirmed": True},
            user_id=current_user.username,
        )
    )
    db.commit()

    try:
        from app.services.matrix.service import generate_matrices_for_course
        if db.query(ModuleModel).filter_by(course_id=course_id).count() > 0:
            generate_matrices_for_course(course_id, db, actor=current_user.username)
    except Exception as e:
        logger.warning("Không thể tự động đồng bộ ma trận khi xác nhận chính sách thi (course_id=%s): %s", course_id, e)

    confirmed_cfg = get_policy_endpoint(course_id, current_user=current_user, db=db)
    return {
        "status": "confirmed",
        "course_id": course_id,
        "config": confirmed_cfg.model_dump(),
        "message": "Chính sách đề thi đã được xác nhận chính thức theo quy chế và ma trận đã được đồng bộ.",
    }
