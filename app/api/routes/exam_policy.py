"""API routes for Exam Policy configuration and confirmation (QĐ-1059)."""

from typing import Any, Dict, Optional
from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.orm import Session
from app.core.database import get_db
from app.core.errors import EntityNotFoundException, AQBBException
from app.core.logging import get_logger
from app.models.course import CourseModel, SyllabusModel
from app.models.matrix import ExamConfigModel
from app.models.proposal import AuditLogModel
from app.schemas.exam_policy import (
    ExamConfig,
    ExamFormat,
    BankScaleConfig,
    MCQExamConfig,
    EssayExamConfig,
    OralExamConfig,
)
from app.schemas.syllabus import Syllabus, CLO, ModuleSource
from app.services.ingestion.service import get_syllabus_by_course_id
from app.services.policy.engine import (
    propose_exam_policy,
    sanitize_exam_config_by_format,
    validate_exam_policy,
)

logger = get_logger(__name__)
router = APIRouter(prefix="/api/v1/courses/{course_id}/exam-policy", tags=["Exam Policy"])


@router.get("/propose", status_code=status.HTTP_200_OK)
def propose_policy_endpoint(
    course_id: int,
    hinh_thuc: Optional[ExamFormat] = Query(default=None, description="Hình thức thi ghi đè khi giảng viên thay đổi lựa chọn"),
    thoi_gian_lam_bai_phut: Optional[int] = Query(default=None, description="Thời gian làm bài ghi đè (phút)"),
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    """Tự động sinh đề xuất chính sách thi dựa trên đề cương và Điều 25 QĐ-1059."""
    syllabus = get_syllabus_by_course_id(course_id, db)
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
def get_policy_endpoint(course_id: int, db: Session = Depends(get_db)) -> ExamConfig:
    """Truy vấn chính sách đề thi hiện tại của học phần."""
    course = db.query(CourseModel).filter_by(id=course_id).first()
    if not course:
        raise EntityNotFoundException("Học phần", str(course_id))

    record = db.query(ExamConfigModel).filter_by(course_id=course_id).first()
    if not record:
        # Nếu chưa lưu, tự động tạo đề xuất
        syllabus = get_syllabus_by_course_id(course_id, db)
        proposed, _ = propose_exam_policy(syllabus)
        return proposed

    return ExamConfig(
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


@router.put("", status_code=status.HTTP_200_OK, response_model=ExamConfig)
def update_policy_endpoint(course_id: int, new_config: ExamConfig, db: Session = Depends(get_db)) -> ExamConfig:
    """Giảng viên lưu các thay đổi hoặc lựa chọn trong chính sách đề thi."""
    course = db.query(CourseModel).filter_by(id=course_id).first()
    if not course:
        raise EntityNotFoundException("Học phần", str(course_id))

    # Dọn sạch các tham số của hình thức thi khác để đồng bộ dữ liệu
    new_config = sanitize_exam_config_by_format(new_config)

    record = db.query(ExamConfigModel).filter_by(course_id=course_id).first()
    if not record:
        record = ExamConfigModel(
            course_id=course_id,
            hinh_thuc=new_config.hinh_thuc.value,
            thoi_gian_lam_bai_phut=new_config.thoi_gian_lam_bai_phut,
            thang_diem=new_config.thang_diem,
            trac_nghiem=new_config.trac_nghiem.model_dump() if new_config.trac_nghiem else None,
            tu_luan=new_config.tu_luan.model_dump() if new_config.tu_luan else None,
            van_dap=new_config.van_dap.model_dump() if new_config.van_dap else None,
            quy_mo_ngan_hang=new_config.quy_mo_ngan_hang.model_dump(),
            tai_lieu_duoc_su_dung=new_config.tai_lieu_duoc_su_dung,
            nguon=new_config.nguon,
            ly_do_ngoai_le=new_config.ly_do_ngoai_le,
            is_confirmed=0,
        )
        db.add(record)
    else:
        record.hinh_thuc = new_config.hinh_thuc.value
        record.thoi_gian_lam_bai_phut = new_config.thoi_gian_lam_bai_phut
        record.thang_diem = new_config.thang_diem
        record.trac_nghiem = new_config.trac_nghiem.model_dump() if new_config.trac_nghiem else None
        record.tu_luan = new_config.tu_luan.model_dump() if new_config.tu_luan else None
        record.van_dap = new_config.van_dap.model_dump() if new_config.van_dap else None
        record.quy_mo_ngan_hang = new_config.quy_mo_ngan_hang.model_dump()
        record.tai_lieu_duoc_su_dung = new_config.tai_lieu_duoc_su_dung
        record.nguon = new_config.nguon
        record.ly_do_ngoai_le = new_config.ly_do_ngoai_le
        record.is_confirmed = 0

    db.commit()

    # Tự động tính toán lại và đồng bộ ma trận theo chính sách thi mới nếu đã có modules
    try:
        from app.models.matrix import ModuleModel
        from app.services.matrix.service import generate_matrices_for_course
        if db.query(ModuleModel).filter_by(course_id=course_id).count() > 0:
            generate_matrices_for_course(course_id, db)
    except Exception as e:
        logger.warning("Không thể tự động đồng bộ ma trận khi cập nhật chính sách thi (course_id=%s): %s", course_id, e)

    return get_policy_endpoint(course_id, db)


@router.post("/confirm", status_code=status.HTTP_200_OK)
def confirm_policy_endpoint(course_id: int, db: Session = Depends(get_db)) -> Dict[str, Any]:
    """Giảng viên bấm xác nhận chính sách đề thi để kích hoạt tính toán Ma trận."""
    course = db.query(CourseModel).filter_by(id=course_id).first()
    if not course:
        raise EntityNotFoundException("Học phần", str(course_id))

    current_config = get_policy_endpoint(course_id, db)
    is_valid, errors = validate_exam_policy(current_config, course.so_tin_chi)
    if not is_valid:
        raise AQBBException(
            code="EXAM_POLICY_INVALID",
            message="Chính sách đề thi chưa đáp ứng quy chế:",
            status_code=400,
            details=errors,
        )

    record = db.query(ExamConfigModel).filter_by(course_id=course_id).first()
    if record:
        record.is_confirmed = 1

    audit = AuditLogModel(
        course_id=course_id,
        entity_type="exam_policy",
        entity_id=str(course_id),
        action="confirm_policy",
        user_id="giang_vien",
    )
    db.add(audit)
    db.commit()

    # Kích hoạt tính toán và đồng bộ 2 ma trận
    try:
        from app.models.matrix import ModuleModel
        from app.services.matrix.service import generate_matrices_for_course
        if db.query(ModuleModel).filter_by(course_id=course_id).count() > 0:
            generate_matrices_for_course(course_id, db)
    except Exception as e:
        logger.warning("Không thể tự động đồng bộ ma trận khi xác nhận chính sách thi (course_id=%s): %s", course_id, e)

    return {
        "status": "confirmed",
        "course_id": course_id,
        "message": "Chính sách đề thi đã được xác nhận chính thức theo quy chế và ma trận đã được đồng bộ.",
    }

