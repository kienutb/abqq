"""Acceptance workflow service for BM-NHCHT-02, BM-NHCHT-03, and BM-NHCHT-04 (SPEC N5, N8, Q-008, ADR-008)."""

from typing import List, Optional
from sqlalchemy.orm import Session

from app.core.errors import AQBBException, EntityNotFoundException
from app.core.logging import get_logger
from app.models.acceptance import (
    CouncilMinutesBM03Model,
    CouncilReviewBM02Model,
    RevisionReportBM04Model,
)
from app.models.council import CouncilModel
from app.models.course import CourseModel
from app.models.proposal import AuditLogModel, EditProposalModel
from app.models.user import UserModel
from app.schemas.acceptance import (
    CouncilMinutesBM03,
    CouncilMinutesUpdateRequest,
    CouncilReviewBM02,
    CouncilReviewCreateRequest,
    MinutesConclusionBM03,
    MinutesStatusBM03,
    ReviewStatusBM02,
    ReviewVerdictBM02,
    RevisionApprovalStatusBM04,
    RevisionItemBM04,
    RevisionReportBM04,
    RevisionReportUpdateRequest,
)

logger = get_logger(__name__)

_TC_MAX_SCORES = {
    "diem_tc1": 30.0,
    "diem_tc2": 30.0,
    "diem_tc3": 20.0,
    "diem_tc4": 10.0,
    "diem_tc5": 10.0,
}


def _ensure_course(course_id: int, db: Session) -> CourseModel:
    course = db.query(CourseModel).filter_by(id=course_id).first()
    if not course:
        raise EntityNotFoundException("Học phần", str(course_id))
    return course


def _validate_and_sum_scores(
    tc1: float,
    tc2: float,
    tc3: float,
    tc4: float,
    tc5: float,
) -> float:
    """Kiểm tra phạm vi điểm 5 tiêu chí (30/30/20/10/10) và cộng tổng bằng Python thuần (SPEC N5)."""
    vals = {
        "diem_tc1": float(tc1),
        "diem_tc2": float(tc2),
        "diem_tc3": float(tc3),
        "diem_tc4": float(tc4),
        "diem_tc5": float(tc5),
    }
    errors: List[str] = []
    for field, val in vals.items():
        max_val = _TC_MAX_SCORES[field]
        if val < 0.0 or val > max_val:
            errors.append(f"{field} ({val}) phải nằm trong khoảng 0..{max_val}.")
    if errors:
        raise AQBBException(
            code="VALIDATION_ERROR",
            message="Điểm đánh giá không hợp lệ: " + "; ".join(errors),
            status_code=422,
            details=errors,
        )
    return round(sum(vals.values()), 2)


def _review_to_schema(model: CouncilReviewBM02Model) -> CouncilReviewBM02:
    return CouncilReviewBM02(
        id=model.id,
        course_id=model.course_id,
        reviewer_user_id=model.reviewer_user_id,
        reviewer_name=model.reviewer_name,
        reviewer_unit=model.reviewer_unit,
        reviewer_role_label=model.reviewer_role_label,
        nhan_xet_2_1=model.nhan_xet_2_1 or "",
        nhan_xet_2_2=model.nhan_xet_2_2 or "",
        nhan_xet_2_3=model.nhan_xet_2_3 or "",
        nhan_xet_2_4=model.nhan_xet_2_4 or "",
        nhan_xet_2_5=model.nhan_xet_2_5 or "",
        diem_tc1=float(model.diem_tc1),
        diem_tc2=float(model.diem_tc2),
        diem_tc3=float(model.diem_tc3),
        diem_tc4=float(model.diem_tc4),
        diem_tc5=float(model.diem_tc5),
        tong_diem=float(model.tong_diem),
        noi_dung_chinh_sua=model.noi_dung_chinh_sua or "",
        danh_gia_chung=ReviewVerdictBM02(model.danh_gia_chung),
        ngay_ky=model.ngay_ky,
        trang_thai=ReviewStatusBM02(model.trang_thai),
        updated_at=model.updated_at,
    )


def _minutes_to_schema(model: CouncilMinutesBM03Model) -> CouncilMinutesBM03:
    return CouncilMinutesBM03(
        id=model.id,
        course_id=model.course_id,
        thoi_gian_hop=model.thoi_gian_hop,
        dia_diem=model.dia_diem,
        nhan_xet_6_1=model.nhan_xet_6_1 or "",
        nhan_xet_6_2=model.nhan_xet_6_2 or "",
        nhan_xet_6_3=model.nhan_xet_6_3 or "",
        nhan_xet_6_4=model.nhan_xet_6_4 or "",
        nhan_xet_6_5=model.nhan_xet_6_5 or "",
        diem_tb_tc1=float(model.diem_tb_tc1),
        diem_tb_tc2=float(model.diem_tb_tc2),
        diem_tb_tc3=float(model.diem_tb_tc3),
        diem_tb_tc4=float(model.diem_tb_tc4),
        diem_tb_tc5=float(model.diem_tb_tc5),
        tong_diem_tb=float(model.tong_diem_tb),
        source_review_count=int(model.source_review_count),
        is_manual_override=bool(model.is_manual_override),
        override_reason=model.override_reason,
        noi_dung_chinh_sua=model.noi_dung_chinh_sua or "",
        ket_luan=MinutesConclusionBM03(model.ket_luan),
        ngay_ky=model.ngay_ky,
        trang_thai=MinutesStatusBM03(model.trang_thai),
        updated_at=model.updated_at,
    )


def _revision_to_schema(model: RevisionReportBM04Model) -> RevisionReportBM04:
    raw_items = model.items or []
    items = [RevisionItemBM04.model_validate(it) for it in raw_items]
    return RevisionReportBM04(
        id=model.id,
        course_id=model.course_id,
        items=items,
        trang_thai_duyet=RevisionApprovalStatusBM04(model.trang_thai_duyet),
        ngay_ky=model.ngay_ky,
        updated_at=model.updated_at,
    )


# ---------------------------------------------------------------------------
# BM-NHCHT-02: Phiếu nhận xét của thành viên Hội đồng
# ---------------------------------------------------------------------------

def list_reviews(course_id: int, db: Session) -> List[CouncilReviewBM02]:
    _ensure_course(course_id, db)
    rows = (
        db.query(CouncilReviewBM02Model)
        .filter_by(course_id=course_id)
        .order_by(CouncilReviewBM02Model.id.asc())
        .all()
    )
    return [_review_to_schema(r) for r in rows]


def create_review(
    course_id: int,
    req: CouncilReviewCreateRequest,
    current_user: UserModel,
    db: Session,
) -> CouncilReviewBM02:
    _ensure_course(course_id, db)
    tong_diem = _validate_and_sum_scores(
        req.diem_tc1, req.diem_tc2, req.diem_tc3, req.diem_tc4, req.diem_tc5
    )

    reviewer_name = (req.reviewer_name or "").strip() or current_user.full_name or current_user.username
    reviewer_unit = req.reviewer_unit if req.reviewer_unit is not None else current_user.don_vi

    model = CouncilReviewBM02Model(
        course_id=course_id,
        reviewer_user_id=current_user.id,
        reviewer_name=reviewer_name,
        reviewer_unit=reviewer_unit,
        reviewer_role_label=(req.reviewer_role_label or "Phản biện").strip(),
        nhan_xet_2_1=req.nhan_xet_2_1,
        nhan_xet_2_2=req.nhan_xet_2_2,
        nhan_xet_2_3=req.nhan_xet_2_3,
        nhan_xet_2_4=req.nhan_xet_2_4,
        nhan_xet_2_5=req.nhan_xet_2_5,
        diem_tc1=float(req.diem_tc1),
        diem_tc2=float(req.diem_tc2),
        diem_tc3=float(req.diem_tc3),
        diem_tc4=float(req.diem_tc4),
        diem_tc5=float(req.diem_tc5),
        tong_diem=tong_diem,
        noi_dung_chinh_sua=req.noi_dung_chinh_sua,
        danh_gia_chung=req.danh_gia_chung.value,
        ngay_ky=req.ngay_ky,
        trang_thai="draft",
    )
    db.add(model)
    db.flush()

    db.add(
        AuditLogModel(
            course_id=course_id,
            entity_type="acceptance_bm02",
            entity_id=str(model.id),
            action="create_bm02_review",
            after_state={"reviewer_name": model.reviewer_name, "tong_diem": tong_diem},
            user_id=current_user.username,
        )
    )
    db.commit()
    db.refresh(model)
    return _review_to_schema(model)


def update_review(
    course_id: int,
    review_id: int,
    req: CouncilReviewCreateRequest,
    current_user: UserModel,
    db: Session,
) -> CouncilReviewBM02:
    _ensure_course(course_id, db)
    model = (
        db.query(CouncilReviewBM02Model)
        .filter_by(id=review_id, course_id=course_id)
        .first()
    )
    if not model:
        raise EntityNotFoundException("Phiếu nhận xét BM-02", str(review_id))

    if current_user.role != "admin" and model.reviewer_user_id != current_user.id:
        raise AQBBException(
            code="FORBIDDEN",
            message="Chỉ tác giả phiếu nhận xét hoặc Quản trị viên mới được phép chỉnh sửa.",
            status_code=403,
        )

    if model.trang_thai == "submitted" and current_user.role != "admin":
        raise AQBBException(
            code="REVIEW_ALREADY_SUBMITTED",
            message="Phiếu nhận xét BM-02 đã nộp chính thức, không thể chỉnh sửa.",
            status_code=409,
        )

    tong_diem = _validate_and_sum_scores(
        req.diem_tc1, req.diem_tc2, req.diem_tc3, req.diem_tc4, req.diem_tc5
    )

    before_state = {"tong_diem": model.tong_diem, "danh_gia_chung": model.danh_gia_chung}
    if req.reviewer_name is not None and req.reviewer_name.strip():
        model.reviewer_name = req.reviewer_name.strip()
    if req.reviewer_unit is not None:
        model.reviewer_unit = req.reviewer_unit
    if req.reviewer_role_label:
        model.reviewer_role_label = req.reviewer_role_label.strip()
    model.nhan_xet_2_1 = req.nhan_xet_2_1
    model.nhan_xet_2_2 = req.nhan_xet_2_2
    model.nhan_xet_2_3 = req.nhan_xet_2_3
    model.nhan_xet_2_4 = req.nhan_xet_2_4
    model.nhan_xet_2_5 = req.nhan_xet_2_5
    model.diem_tc1 = float(req.diem_tc1)
    model.diem_tc2 = float(req.diem_tc2)
    model.diem_tc3 = float(req.diem_tc3)
    model.diem_tc4 = float(req.diem_tc4)
    model.diem_tc5 = float(req.diem_tc5)
    model.tong_diem = tong_diem
    model.noi_dung_chinh_sua = req.noi_dung_chinh_sua
    model.danh_gia_chung = req.danh_gia_chung.value
    model.ngay_ky = req.ngay_ky

    db.add(
        AuditLogModel(
            course_id=course_id,
            entity_type="acceptance_bm02",
            entity_id=str(model.id),
            action="update_bm02_review",
            before_state=before_state,
            after_state={"tong_diem": tong_diem, "danh_gia_chung": model.danh_gia_chung},
            user_id=current_user.username,
        )
    )
    db.commit()
    db.refresh(model)
    return _review_to_schema(model)


def submit_review(
    course_id: int,
    review_id: int,
    current_user: UserModel,
    db: Session,
) -> CouncilReviewBM02:
    _ensure_course(course_id, db)
    model = (
        db.query(CouncilReviewBM02Model)
        .filter_by(id=review_id, course_id=course_id)
        .first()
    )
    if not model:
        raise EntityNotFoundException("Phiếu nhận xét BM-02", str(review_id))

    if current_user.role != "admin" and model.reviewer_user_id != current_user.id:
        raise AQBBException(
            code="FORBIDDEN",
            message="Chỉ tác giả phiếu nhận xét hoặc Quản trị viên mới được phép nộp phiếu.",
            status_code=403,
        )

    # Bảo đảm tổng điểm luôn được tính chuẩn bằng code Python trước khi nộp
    model.tong_diem = _validate_and_sum_scores(
        model.diem_tc1, model.diem_tc2, model.diem_tc3, model.diem_tc4, model.diem_tc5
    )
    model.trang_thai = "submitted"

    db.add(
        AuditLogModel(
            course_id=course_id,
            entity_type="acceptance_bm02",
            entity_id=str(model.id),
            action="submit_bm02_review",
            after_state={"trang_thai": "submitted", "tong_diem": model.tong_diem},
            user_id=current_user.username,
        )
    )
    db.commit()
    db.refresh(model)
    return _review_to_schema(model)


# ---------------------------------------------------------------------------
# BM-NHCHT-03: Biên bản họp Hội đồng nghiệm thu
# ---------------------------------------------------------------------------

def get_minutes(course_id: int, db: Session) -> Optional[CouncilMinutesBM03]:
    _ensure_course(course_id, db)
    model = db.query(CouncilMinutesBM03Model).filter_by(course_id=course_id).first()
    if not model:
        return None
    return _minutes_to_schema(model)


def compute_minutes_averages(
    course_id: int,
    current_user: UserModel,
    db: Session,
) -> CouncilMinutesBM03:
    _ensure_course(course_id, db)
    submitted = (
        db.query(CouncilReviewBM02Model)
        .filter_by(course_id=course_id, trang_thai="submitted")
        .all()
    )
    if not submitted:
        raise AQBBException(
            code="NO_SUBMITTED_REVIEWS",
            message="Chưa có phiếu nhận xét BM-02 nào ở trạng thái đã nộp (submitted) để tính điểm trung bình.",
            status_code=400,
        )

    model = db.query(CouncilMinutesBM03Model).filter_by(course_id=course_id).first()
    if model and model.trang_thai == "finalized" and current_user.role != "admin":
        raise AQBBException(
            code="MINUTES_FINALIZED",
            message="Biên bản họp hội đồng BM-03 đã được chốt, không thể tính lại điểm.",
            status_code=409,
        )

    n = len(submitted)
    avg1 = round(sum(float(r.diem_tc1) for r in submitted) / n, 2)
    avg2 = round(sum(float(r.diem_tc2) for r in submitted) / n, 2)
    avg3 = round(sum(float(r.diem_tc3) for r in submitted) / n, 2)
    avg4 = round(sum(float(r.diem_tc4) for r in submitted) / n, 2)
    avg5 = round(sum(float(r.diem_tc5) for r in submitted) / n, 2)
    tong_tb = _validate_and_sum_scores(avg1, avg2, avg3, avg4, avg5)

    if not model:
        council = db.query(CouncilModel).filter_by(course_id=course_id).first()
        model = CouncilMinutesBM03Model(
            course_id=course_id,
            thoi_gian_hop=council.ngay_nghiem_thu if council else None,
            dia_diem=council.dia_diem if council else None,
            trang_thai="draft",
        )
        db.add(model)

    model.diem_tb_tc1 = avg1
    model.diem_tb_tc2 = avg2
    model.diem_tb_tc3 = avg3
    model.diem_tb_tc4 = avg4
    model.diem_tb_tc5 = avg5
    model.tong_diem_tb = tong_tb
    model.source_review_count = n
    model.is_manual_override = False
    model.override_reason = None

    # Tự động tổng hợp nhận xét & góp ý nếu biên bản chưa nhập tay
    if not (model.nhan_xet_6_1 or "").strip():
        notes = [r.nhan_xet_2_1.strip() for r in submitted if (r.nhan_xet_2_1 or "").strip()]
        if notes:
            model.nhan_xet_6_1 = "\n".join(f"- {x}" for x in notes)
    if not (model.nhan_xet_6_2 or "").strip():
        notes = [r.nhan_xet_2_2.strip() for r in submitted if (r.nhan_xet_2_2 or "").strip()]
        if notes:
            model.nhan_xet_6_2 = "\n".join(f"- {x}" for x in notes)
    if not (model.nhan_xet_6_3 or "").strip():
        notes = [r.nhan_xet_2_3.strip() for r in submitted if (r.nhan_xet_2_3 or "").strip()]
        if notes:
            model.nhan_xet_6_3 = "\n".join(f"- {x}" for x in notes)
    if not (model.nhan_xet_6_4 or "").strip():
        notes = [r.nhan_xet_2_4.strip() for r in submitted if (r.nhan_xet_2_4 or "").strip()]
        if notes:
            model.nhan_xet_6_4 = "\n".join(f"- {x}" for x in notes)
    if not (model.nhan_xet_6_5 or "").strip():
        notes = [r.nhan_xet_2_5.strip() for r in submitted if (r.nhan_xet_2_5 or "").strip()]
        if notes:
            model.nhan_xet_6_5 = "\n".join(f"- {x}" for x in notes)
    if not (model.noi_dung_chinh_sua or "").strip():
        edits = [
            f"- {r.reviewer_name} ({r.reviewer_role_label}): {r.noi_dung_chinh_sua.strip()}"
            for r in submitted
            if (r.noi_dung_chinh_sua or "").strip()
        ]
        if edits:
            model.noi_dung_chinh_sua = "\n".join(edits)

    db.flush()
    db.add(
        AuditLogModel(
            course_id=course_id,
            entity_type="acceptance_bm03",
            entity_id=str(model.id),
            action="compute_bm03_averages",
            after_state={
                "source_review_count": n,
                "tong_diem_tb": tong_tb,
            },
            user_id=current_user.username,
        )
    )
    db.commit()
    db.refresh(model)
    return _minutes_to_schema(model)


def update_minutes(
    course_id: int,
    req: CouncilMinutesUpdateRequest,
    current_user: UserModel,
    db: Session,
) -> CouncilMinutesBM03:
    _ensure_course(course_id, db)
    model = db.query(CouncilMinutesBM03Model).filter_by(course_id=course_id).first()
    if not model:
        council = db.query(CouncilModel).filter_by(course_id=course_id).first()
        model = CouncilMinutesBM03Model(
            course_id=course_id,
            thoi_gian_hop=council.ngay_nghiem_thu if council else None,
            dia_diem=council.dia_diem if council else None,
            trang_thai="draft",
        )
        db.add(model)
        db.flush()

    if model.trang_thai == "finalized" and current_user.role != "admin":
        raise AQBBException(
            code="MINUTES_FINALIZED",
            message="Biên bản họp hội đồng BM-03 đã chốt, không thể chỉnh sửa.",
            status_code=409,
        )

    score_inputs = {
        "diem_tb_tc1": req.diem_tb_tc1,
        "diem_tb_tc2": req.diem_tb_tc2,
        "diem_tb_tc3": req.diem_tb_tc3,
        "diem_tb_tc4": req.diem_tb_tc4,
        "diem_tb_tc5": req.diem_tb_tc5,
    }
    any_score_changed = any(
        val is not None and abs(float(val) - float(getattr(model, k))) > 1e-6
        for k, val in score_inputs.items()
    )
    manual_override_requested = bool(req.is_manual_override) or any_score_changed

    if manual_override_requested:
        reason = (req.override_reason if req.override_reason is not None else model.override_reason or "").strip()
        if not reason:
            raise AQBBException(
                code="OVERRIDE_REASON_REQUIRED",
                message="Phải cung cấp lý do (override_reason) khi ghi đè thủ công điểm trung bình BM-03.",
                status_code=400,
            )
        model.is_manual_override = True
        model.override_reason = reason
    elif req.is_manual_override is False:
        model.is_manual_override = False
        model.override_reason = req.override_reason

    if req.thoi_gian_hop is not None:
        model.thoi_gian_hop = req.thoi_gian_hop
    if req.dia_diem is not None:
        model.dia_diem = req.dia_diem
    if req.nhan_xet_6_1 is not None:
        model.nhan_xet_6_1 = req.nhan_xet_6_1
    if req.nhan_xet_6_2 is not None:
        model.nhan_xet_6_2 = req.nhan_xet_6_2
    if req.nhan_xet_6_3 is not None:
        model.nhan_xet_6_3 = req.nhan_xet_6_3
    if req.nhan_xet_6_4 is not None:
        model.nhan_xet_6_4 = req.nhan_xet_6_4
    if req.nhan_xet_6_5 is not None:
        model.nhan_xet_6_5 = req.nhan_xet_6_5
    if req.noi_dung_chinh_sua is not None:
        model.noi_dung_chinh_sua = req.noi_dung_chinh_sua
    if req.ket_luan is not None:
        model.ket_luan = req.ket_luan.value
    if req.ngay_ky is not None:
        model.ngay_ky = req.ngay_ky

    if req.diem_tb_tc1 is not None:
        model.diem_tb_tc1 = float(req.diem_tb_tc1)
    if req.diem_tb_tc2 is not None:
        model.diem_tb_tc2 = float(req.diem_tb_tc2)
    if req.diem_tb_tc3 is not None:
        model.diem_tb_tc3 = float(req.diem_tb_tc3)
    if req.diem_tb_tc4 is not None:
        model.diem_tb_tc4 = float(req.diem_tb_tc4)
    if req.diem_tb_tc5 is not None:
        model.diem_tb_tc5 = float(req.diem_tb_tc5)

    model.tong_diem_tb = _validate_and_sum_scores(
        model.diem_tb_tc1,
        model.diem_tb_tc2,
        model.diem_tb_tc3,
        model.diem_tb_tc4,
        model.diem_tb_tc5,
    )

    db.add(
        AuditLogModel(
            course_id=course_id,
            entity_type="acceptance_bm03",
            entity_id=str(model.id),
            action="update_bm03_minutes",
            after_state={
                "tong_diem_tb": model.tong_diem_tb,
                "is_manual_override": model.is_manual_override,
                "ket_luan": model.ket_luan,
            },
            user_id=current_user.username,
        )
    )
    db.commit()
    db.refresh(model)
    return _minutes_to_schema(model)


def finalize_minutes(
    course_id: int,
    current_user: UserModel,
    db: Session,
) -> CouncilMinutesBM03:
    _ensure_course(course_id, db)
    model = db.query(CouncilMinutesBM03Model).filter_by(course_id=course_id).first()
    if not model:
        raise EntityNotFoundException("Biên bản họp hội đồng BM-03", str(course_id))

    if model.source_review_count <= 0 and not model.is_manual_override:
        raise AQBBException(
            code="MINUTES_MISSING_SCORES",
            message="Biên bản BM-03 chưa tính điểm trung bình từ phiếu nhận xét hoặc chưa nhập điểm hợp lệ.",
            status_code=400,
        )

    model.tong_diem_tb = _validate_and_sum_scores(
        model.diem_tb_tc1,
        model.diem_tb_tc2,
        model.diem_tb_tc3,
        model.diem_tb_tc4,
        model.diem_tb_tc5,
    )
    model.trang_thai = "finalized"

    db.add(
        AuditLogModel(
            course_id=course_id,
            entity_type="acceptance_bm03",
            entity_id=str(model.id),
            action="finalize_bm03_minutes",
            after_state={"trang_thai": "finalized", "tong_diem_tb": model.tong_diem_tb, "ket_luan": model.ket_luan},
            user_id=current_user.username,
        )
    )
    db.commit()
    db.refresh(model)
    return _minutes_to_schema(model)


# ---------------------------------------------------------------------------
# BM-NHCHT-04: Báo cáo chỉnh sửa sau nghiệm thu
# ---------------------------------------------------------------------------

def get_revision_report(course_id: int, db: Session) -> Optional[RevisionReportBM04]:
    _ensure_course(course_id, db)
    model = db.query(RevisionReportBM04Model).filter_by(course_id=course_id).first()
    if not model:
        return None
    return _revision_to_schema(model)


def _split_feedback_lines(text: str) -> List[str]:
    lines: List[str] = []
    for raw in (text or "").splitlines():
        cleaned = raw.strip().lstrip("-•*").strip()
        if cleaned:
            lines.append(cleaned)
    return lines


def init_revision_report_from_reviews(
    course_id: int,
    current_user: UserModel,
    db: Session,
) -> RevisionReportBM04:
    _ensure_course(course_id, db)
    report = db.query(RevisionReportBM04Model).filter_by(course_id=course_id).first()
    if report and report.trang_thai_duyet == "approved" and current_user.role != "admin":
        raise AQBBException(
            code="REVISION_REPORT_APPROVED",
            message="Báo cáo chỉnh sửa BM-04 đã được Chủ tịch Hội đồng phê duyệt, không thể khởi tạo lại.",
            status_code=409,
        )

    items: List[Dict[str, object]] = []
    seen_keys = set()
    idx = 1

    # 1. Tổng hợp góp ý từ BM-02 Mục 4 (chỉ các phiếu đã nộp)
    submitted_reviews = (
        db.query(CouncilReviewBM02Model)
        .filter_by(course_id=course_id, trang_thai="submitted")
        .order_by(CouncilReviewBM02Model.id.asc())
        .all()
    )
    for rev in submitted_reviews:
        for line in _split_feedback_lines(rev.noi_dung_chinh_sua):
            y_kien = f"[{rev.reviewer_role_label} - {rev.reviewer_name}] {line}"
            key = y_kien.lower()
            if key not in seen_keys:
                seen_keys.add(key)
                items.append({
                    "tt": idx,
                    "y_kien_hoi_dong": y_kien,
                    "y_kien_giai_trinh": "",
                    "ghi_chu": f"BM-02 #{rev.id}",
                })
                idx += 1

    # 2. Tổng hợp góp ý từ BM-03 Mục 8
    minutes = db.query(CouncilMinutesBM03Model).filter_by(course_id=course_id).first()
    if minutes and (minutes.noi_dung_chinh_sua or "").strip():
        for line in _split_feedback_lines(minutes.noi_dung_chinh_sua):
            y_kien = f"[Biên bản Hội đồng] {line}"
            key = y_kien.lower()
            if key not in seen_keys:
                seen_keys.add(key)
                items.append({
                    "tt": idx,
                    "y_kien_hoi_dong": y_kien,
                    "y_kien_giai_trinh": "",
                    "ghi_chu": "BM-03 Mục 8",
                })
                idx += 1

    # 3. Tóm tắt các EditProposal đã áp dụng hoặc đang chờ áp dụng
    proposals = (
        db.query(EditProposalModel)
        .filter(
            EditProposalModel.course_id == course_id,
            EditProposalModel.trang_thai.in_(["applied", "pending"]),
        )
        .order_by(EditProposalModel.created_at.asc())
        .all()
    )
    for prop in proposals:
        status_label = "Đã áp dụng" if prop.trang_thai == "applied" else "Đang chờ xác nhận"
        summary_giai_trinh = (
            f"{status_label}: {prop.lenh_goc} ({prop.affected_question_count} câu hỏi bị ảnh hưởng)"
            if prop.trang_thai == "applied"
            else f"Đề xuất chỉnh sửa đang chờ xác nhận áp dụng ({prop.affected_question_count} câu hỏi)"
        )
        items.append({
            "tt": idx,
            "y_kien_hoi_dong": f"[Đề xuất AI - {prop.pham_vi}] {prop.lenh_goc}",
            "y_kien_giai_trinh": summary_giai_trinh,
            "ghi_chu": f"Proposal {prop.id} ({prop.trang_thai})",
        })
        idx += 1

    if not report:
        report = RevisionReportBM04Model(
            course_id=course_id,
            items=items,
            trang_thai_duyet="draft",
        )
        db.add(report)
    else:
        report.items = items
        if report.trang_thai_duyet != "approved":
            report.trang_thai_duyet = "draft"

    db.flush()
    db.add(
        AuditLogModel(
            course_id=course_id,
            entity_type="acceptance_bm04",
            entity_id=str(report.id),
            action="init_bm04_from_reviews",
            after_state={"items_count": len(items)},
            user_id=current_user.username,
        )
    )
    db.commit()
    db.refresh(report)
    return _revision_to_schema(report)


def update_revision_report(
    course_id: int,
    req: RevisionReportUpdateRequest,
    current_user: UserModel,
    db: Session,
) -> RevisionReportBM04:
    _ensure_course(course_id, db)
    report = db.query(RevisionReportBM04Model).filter_by(course_id=course_id).first()
    if not report:
        report = RevisionReportBM04Model(course_id=course_id, items=[], trang_thai_duyet="draft")
        db.add(report)
        db.flush()

    if report.trang_thai_duyet == "approved" and current_user.role != "admin":
        raise AQBBException(
            code="REVISION_REPORT_APPROVED",
            message="Báo cáo chỉnh sửa BM-04 đã được phê duyệt, không thể chỉnh sửa.",
            status_code=409,
        )

    normalized_items = []
    for idx, item in enumerate(req.items, 1):
        d = item.model_dump()
        d["tt"] = idx
        normalized_items.append(d)

    report.items = normalized_items
    if req.ngay_ky is not None:
        report.ngay_ky = req.ngay_ky

    db.add(
        AuditLogModel(
            course_id=course_id,
            entity_type="acceptance_bm04",
            entity_id=str(report.id),
            action="update_bm04_revision_report",
            after_state={"items_count": len(normalized_items)},
            user_id=current_user.username,
        )
    )
    db.commit()
    db.refresh(report)
    return _revision_to_schema(report)


def approve_revision_report(
    course_id: int,
    current_user: UserModel,
    db: Session,
) -> RevisionReportBM04:
    _ensure_course(course_id, db)
    report = db.query(RevisionReportBM04Model).filter_by(course_id=course_id).first()
    if not report:
        raise EntityNotFoundException("Báo cáo chỉnh sửa BM-04", str(course_id))

    report.trang_thai_duyet = "approved"
    db.add(
        AuditLogModel(
            course_id=course_id,
            entity_type="acceptance_bm04",
            entity_id=str(report.id),
            action="approve_bm04_revision_report",
            after_state={"trang_thai_duyet": "approved"},
            user_id=current_user.username,
        )
    )
    db.commit()
    db.refresh(report)
    return _revision_to_schema(report)
