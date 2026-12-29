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


def _sanitize_legacy_subconfigs(record: ExamConfigModel):
    """Kẹp biên an toàn các giá trị cũ/lệch chuẩn trong DB để không gây lỗi 500 khi mở trang Chính sách thi."""
    legacy_warnings = []

    thoi_gian = record.thoi_gian_lam_bai_phut
    if thoi_gian is not None:
        if thoi_gian < 10 or thoi_gian > 300:
            clamped_t = max(10, min(int(thoi_gian), 300))
            legacy_warnings.append(
                f"Thời gian làm bài trong dữ liệu ({thoi_gian} phút) vượt biên 10–300 phút; tạm hiển thị {clamped_t} phút."
            )
            thoi_gian = clamped_t

    tn = dict(record.trac_nghiem) if isinstance(record.trac_nghiem, dict) else None
    if tn is not None and "so_cau_moi_de" in tn:
        raw_n = tn["so_cau_moi_de"]
        if isinstance(raw_n, (int, float)) and (raw_n < 1 or raw_n > 200):
            clamped = max(1, min(int(raw_n), 200))
            legacy_warnings.append(
                f"Cấu hình trắc nghiệm trong dữ liệu có {int(raw_n)} câu/đề (giới hạn 1–200); tạm hiển thị {clamped}."
            )
            tn["so_cau_moi_de"] = clamped

    tl = dict(record.tu_luan) if isinstance(record.tu_luan, dict) else None
    if tl is not None and "so_cau_moi_de" in tl:
        raw_n = tl["so_cau_moi_de"]
        if isinstance(raw_n, (int, float)) and (raw_n < 1 or raw_n > 20):
            clamped = max(1, min(int(raw_n), 20))
            legacy_warnings.append(
                f"Cấu hình tự luận trong dữ liệu có {int(raw_n)} câu/đề (vượt giới hạn 20 câu tự luận); "
                f"tạm hiển thị {clamped} — hãy chuyển sang Trắc nghiệm nếu đề thi là trắc nghiệm rồi bấm Lưu chính sách."
            )
            tl["so_cau_moi_de"] = clamped

    vd = dict(record.van_dap) if isinstance(record.van_dap, dict) else None
    if vd is not None and "so_cau_moi_phieu" in vd:
        raw_n = vd["so_cau_moi_phieu"]
        if isinstance(raw_n, (int, float)) and (raw_n < 1 or raw_n > 10):
            clamped = max(1, min(int(raw_n), 10))
            legacy_warnings.append(
                f"Cấu hình vấn đáp trong dữ liệu có {int(raw_n)} câu/phiếu (giới hạn 1–10); tạm hiển thị {clamped}."
            )
            vd["so_cau_moi_phieu"] = clamped

    return thoi_gian, tn, tl, vd, legacy_warnings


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

    thoi_gian, tn, tl, vd, legacy_warnings = _sanitize_legacy_subconfigs(record)

    cfg = ExamConfig(
        hinh_thuc=record.hinh_thuc,
        thoi_gian_lam_bai_phut=thoi_gian,
        thang_diem=record.thang_diem,
        trac_nghiem=MCQExamConfig.model_validate(tn) if tn else None,
        tu_luan=EssayExamConfig.model_validate(tl) if tl else None,
        van_dap=OralExamConfig.model_validate(vd) if vd else None,
        quy_mo_ngan_hang=BankScaleConfig.model_validate(record.quy_mo_ngan_hang),
        tai_lieu_duoc_su_dung=record.tai_lieu_duoc_su_dung,
        nguon=record.nguon or {},
        ly_do_ngoai_le=record.ly_do_ngoai_le,
        is_confirmed=bool(record.is_confirmed),
    )
    cfg.warnings = collect_policy_warnings(cfg, course.so_tin_chi) + legacy_warnings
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
