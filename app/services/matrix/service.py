"""Matrix service managing generation, storage, Bloom distribution, cell updates, and approval."""

from typing import Any, Dict, List, Optional, Tuple
from sqlalchemy.orm import Session
from app.core.config import get_app_config
from app.core.errors import EntityNotFoundException, MatrixConstraintException, AQBBException
from app.core.logging import get_logger
from app.models.course import CourseModel
from app.models.matrix import ModuleModel, MatrixModel, ExamConfigModel
from app.models.proposal import AuditLogModel
from app.schemas.exam_policy import ExamFormat
from app.schemas.matrix import Matrix, MatrixRow, MatrixType, MatrixStatus
from app.schemas.module import ModuleItem
from app.services.matrix.calculator import MatrixCalculator, BLOOM_ORDER

logger = get_logger(__name__)


def get_course_bloom_distribution(course: Optional[CourseModel]) -> Dict[str, float]:
    """Lấy phân bổ Bloom của học phần (từ CourseModel hoặc config/bloom.yaml)."""
    default_cfg = (get_app_config().bloom or {}).get("default_distribution", {})
    base = {b: float(default_cfg.get(b, 0.0)) for b in BLOOM_ORDER}
    if course and isinstance(course.bloom_distribution, dict) and course.bloom_distribution:
        return {b: float(course.bloom_distribution.get(b, 0.0)) for b in BLOOM_ORDER}
    return base


def validate_bloom_distribution(dist: Dict[str, float]) -> Dict[str, float]:
    """Kiểm tra phân bổ Bloom 6 mức hợp lệ (không âm, tổng = 1.0 ± 0.001)."""
    if not isinstance(dist, dict):
        raise AQBBException(code="VALIDATION_ERROR", message="Phân bổ Bloom không hợp lệ.", status_code=422)

    unknown = set(dist.keys()) - set(BLOOM_ORDER)
    if unknown:
        raise AQBBException(
            code="VALIDATION_ERROR",
            message=f"Mức Bloom không hợp lệ: {', '.join(sorted(unknown))}",
            status_code=422,
        )

    cleaned: Dict[str, float] = {}
    for b in BLOOM_ORDER:
        val = float(dist.get(b, 0.0))
        if val < 0.0:
            raise AQBBException(
                code="VALIDATION_ERROR",
                message=f"Tỷ lệ mức Bloom '{b}' không được âm.",
                status_code=422,
            )
        cleaned[b] = val

    total = sum(cleaned.values())
    if abs(total - 1.0) > 0.001:
        raise AQBBException(
            code="VALIDATION_ERROR",
            message=f"Tổng tỷ lệ phân bổ 6 mức Bloom phải bằng 1.0 (100%), hiện tại là {total:.4f}.",
            status_code=422,
        )
    return cleaned


def _load_modules(course_id: int, db: Session) -> List[ModuleItem]:
    records = db.query(ModuleModel).filter_by(course_id=course_id).order_by(ModuleModel.id).all()
    if not records:
        raise AQBBException(code="NO_MODULES", message="Học phần chưa có module nào để tính ma trận.")
    return [
        ModuleItem(
            id=m.module_code,
            ten=m.ten,
            so_tiet=m.so_tiet,
            clo_ids=m.clo_ids or [],
            noi_dung=m.noi_dung or "",
            ma_kien_thuc=m.ma_kien_thuc,
            nguon_chuong=m.nguon_chuong or [],
        )
        for m in records
    ]


def _enrich_rows_with_module_metadata(rows: List[MatrixRow], course_id: int, db: Session) -> List[MatrixRow]:
    mod_records = db.query(ModuleModel).filter_by(course_id=course_id).all()
    mod_map = {m.module_code: m for m in mod_records}
    for r in rows:
        mod = mod_map.get(r.module_id)
        if mod:
            if not r.ten_module:
                r.ten_module = mod.ten
            if not r.ma_kien_thuc:
                r.ma_kien_thuc = mod.ma_kien_thuc
    return rows


def _model_to_matrix(record: MatrixModel, db: Optional[Session] = None) -> Matrix:
    rows = [MatrixRow.model_validate(r) for r in (record.rows or [])]
    if db is not None:
        _enrich_rows_with_module_metadata(rows, record.course_id, db)
    return Matrix(
        matrix_type=record.matrix_type,
        tong_cau=record.tong_cau,
        rows=rows,
        tong_cot=record.tong_cot or {},
        ti_le_tong=record.ti_le_tong,
        status=record.status,
    )


def _matrix_to_model(course_id: int, matrix: Matrix, record: Optional[MatrixModel] = None) -> MatrixModel:
    if not record:
        record = MatrixModel(course_id=course_id, matrix_type=matrix.matrix_type.value)

    record.tong_cau = matrix.tong_cau
    record.ti_le_tong = matrix.ti_le_tong
    record.rows = [r.model_dump() for r in matrix.rows]
    record.tong_cot = matrix.tong_cot
    record.status = matrix.status.value if hasattr(matrix.status, "value") else matrix.status
    return record


def generate_matrices_for_course(
    course_id: int,
    db: Session,
    commit: bool = True,
    bloom_distribution: Optional[Dict[str, float]] = None,
    actor: str = "system",
) -> Tuple[Matrix, Matrix]:
    """Tự động tính toán cả bank_matrix và exam_matrix dựa trên chính sách thi, danh sách module và phân bổ Bloom."""
    course = db.query(CourseModel).filter_by(id=course_id).first()
    if not course:
        raise EntityNotFoundException("Học phần", str(course_id))

    config_record = db.query(ExamConfigModel).filter_by(course_id=course_id).first()
    if not config_record:
        raise AQBBException(code="NO_EXAM_POLICY", message="Chưa thiết lập chính sách thi cho học phần.")

    if bloom_distribution is not None:
        active_bloom = validate_bloom_distribution(bloom_distribution)
        course.bloom_distribution = active_bloom
        db.add(course)
    else:
        active_bloom = get_course_bloom_distribution(course)

    modules = _load_modules(course_id, db)
    calc = MatrixCalculator(bloom_distribution=active_bloom)
    qd_rates = (get_app_config().qd1059 or {}).get("questions_per_credit", {})

    # 1. Xác định quy mô câu hỏi theo hình thức thi
    hinh_thuc = config_record.hinh_thuc
    bank_scale = config_record.quy_mo_ngan_hang or {}

    if hinh_thuc == ExamFormat.TRAC_NGHIEM.value:
        exam_total = int((config_record.trac_nghiem or {}).get("so_cau_moi_de") or 40)
        mcq_rate = int(qd_rates.get("trac_nghiem", 50))
        bank_total = int(bank_scale.get("trac_nghiem") or bank_scale.get("tong_cau") or (course.so_tin_chi * mcq_rate))
    elif hinh_thuc == ExamFormat.TU_LUAN.value:
        tl_cfg = config_record.tu_luan or {}
        exam_total = int(tl_cfg.get("so_cau_moi_de") or tl_cfg.get("so_cau") or 5)
        tl_exams = int(qd_rates.get("tu_luan_de", 3))
        bank_total = int(bank_scale.get("tu_luan") or (course.so_tin_chi * tl_exams * exam_total))
    elif hinh_thuc == ExamFormat.TN_KET_HOP_TL.value:
        tn_cfg = config_record.trac_nghiem or {}
        tl_cfg = config_record.tu_luan or {}
        so_tn = int(tn_cfg.get("so_cau_moi_de") or tn_cfg.get("so_cau") or 20)
        so_tl = int(tl_cfg.get("so_cau_moi_de") or tl_cfg.get("so_cau") or 3)
        exam_total = so_tn + so_tl
        kh_exams = int(qd_rates.get("ket_hop_de", 3))
        bank_tn = int(bank_scale.get("trac_nghiem") or 0)
        bank_tl = int(bank_scale.get("tu_luan") or 0)
        bank_total = (bank_tn + bank_tl) or (course.so_tin_chi * kh_exams * exam_total)
    elif hinh_thuc == ExamFormat.VAN_DAP.value:
        vd_cfg = config_record.van_dap or {}
        so_cau_phieu = int(vd_cfg.get("so_cau_moi_phieu") or vd_cfg.get("so_cau_hoi") or 2)
        exam_total = so_cau_phieu
        vd_rate = int(qd_rates.get("van_dap_cau", 10))
        vd_min_de = int(qd_rates.get("van_dap_min_de", 10))
        bank_total = int(bank_scale.get("van_dap") or max(course.so_tin_chi * vd_rate, vd_min_de * exam_total))
    else:
        mcq_rate = int(qd_rates.get("trac_nghiem", 50))
        bank_total = course.so_tin_chi * mcq_rate
        exam_total = 40

    # 2. Tính toán ma trận cấu trúc đề (exam_matrix) làm ma trận gốc (2D N6)
    exam_matrix = calc.calculate_matrix(
        matrix_type=MatrixType.EXAM_MATRIX,
        total_questions=exam_total,
        modules=modules,
    )

    # 3. Đồng bộ ma trận ngân hàng (bank_matrix) giữ chuẩn N6 & exam <= bank từng ô
    bank_matrix = MatrixCalculator.sync_bank_from_exam(
        exam_matrix=exam_matrix,
        bank_total=bank_total,
        bloom_distribution=active_bloom,
    )

    is_valid, errors = MatrixCalculator.validate_matrix_constraints(bank_matrix, exam_matrix)
    if not is_valid:
        logger.warning("Cảnh báo ma trận: %s", errors)

    for mat in [bank_matrix, exam_matrix]:
        rec = db.query(MatrixModel).filter_by(course_id=course_id, matrix_type=mat.matrix_type.value).first()
        rec = _matrix_to_model(course_id, mat, rec)
        db.add(rec)

    if commit:
        audit = AuditLogModel(
            course_id=course_id,
            entity_type="matrix",
            entity_id=str(course_id),
            action="generate_matrices",
            after_state={"bank_total": bank_total, "exam_total": exam_total, "bloom_distribution": active_bloom},
            user_id=actor,
        )
        db.add(audit)
        db.commit()
    else:
        db.flush()

    return bank_matrix, exam_matrix


def get_matrices_for_course(course_id: int, db: Session) -> Dict[str, Optional[Matrix]]:
    """Truy xuất cả hai ma trận từ CSDL kèm tên module & mã kiến thức."""
    bank_rec = db.query(MatrixModel).filter_by(course_id=course_id, matrix_type="bank_matrix").first()
    exam_rec = db.query(MatrixModel).filter_by(course_id=course_id, matrix_type="exam_matrix").first()

    return {
        "bank_matrix": _model_to_matrix(bank_rec, db=db) if bank_rec else None,
        "exam_matrix": _model_to_matrix(exam_rec, db=db) if exam_rec else None,
    }


def update_cell_value(
    course_id: int,
    matrix_type: MatrixType,
    module_id: str,
    bloom_level: str,
    new_value: int,
    db: Session,
    auto_sync: bool = False,
    actor: str = "giang_vien",
) -> Tuple[Matrix, List[str]]:
    """Sửa tay giá trị một ô ma trận; tính lại toàn bộ tổng hàng/cột/tỷ lệ bằng code xác định."""
    if new_value < 0:
        raise AQBBException(code="NEGATIVE_CELL_VALUE", message="Số lượng câu trong ô ma trận không được âm.")

    rec = db.query(MatrixModel).filter_by(course_id=course_id, matrix_type=matrix_type.value).first()
    if not rec:
        raise EntityNotFoundException("Ma trận", f"{matrix_type.value} của học phần {course_id}")

    mat = _model_to_matrix(rec, db=db)
    found_row = False
    for r in mat.rows:
        if r.module_id == module_id:
            found_row = True
            r.bloom[bloom_level] = new_value
            break

    if not found_row:
        raise EntityNotFoundException("Module", f"{module_id} trong ma trận")

    calc = MatrixCalculator()
    recalculated = calc.recalculate_matrix(mat)
    recalculated.status = MatrixStatus.DRAFT

    all_warnings: List[str] = []
    other_type = MatrixType.EXAM_MATRIX if matrix_type == MatrixType.BANK_MATRIX else MatrixType.BANK_MATRIX
    other_rec = db.query(MatrixModel).filter_by(course_id=course_id, matrix_type=other_type.value).first()

    if matrix_type == MatrixType.EXAM_MATRIX and auto_sync and other_rec:
        course = db.query(CourseModel).filter_by(id=course_id).first()
        other_mat = _model_to_matrix(other_rec, db=db)
        target_bank = max(other_mat.tong_cau, recalculated.tong_cau)
        synced_bank = MatrixCalculator.sync_bank_from_exam(
            recalculated,
            bank_total=target_bank,
            bloom_distribution=get_course_bloom_distribution(course),
        )
        _matrix_to_model(course_id, synced_bank, other_rec)
    elif other_rec:
        other_mat = _model_to_matrix(other_rec, db=db)
        bank_m = recalculated if matrix_type == MatrixType.BANK_MATRIX else other_mat
        exam_m = other_mat if matrix_type == MatrixType.BANK_MATRIX else recalculated
        is_valid, errors = MatrixCalculator.validate_matrix_constraints(bank_m, exam_m)
        if not is_valid:
            all_warnings.extend(errors)

    _matrix_to_model(course_id, recalculated, rec)
    audit = AuditLogModel(
        course_id=course_id,
        entity_type="matrix",
        entity_id=str(course_id),
        action="update_cell",
        after_state={"cell": f"{module_id}_{bloom_level}", "value": new_value, "auto_synced": auto_sync},
        user_id=actor,
    )
    db.add(audit)
    db.commit()

    return recalculated, all_warnings


def sync_matrices_for_course(
    course_id: int,
    direction: str = "exam_to_bank",
    target_total: Optional[int] = None,
    db: Session = None,
    commit: bool = True,
    actor: str = "giang_vien",
) -> Tuple[Matrix, Matrix]:
    """Đồng bộ hoàn toàn giữa hai ma trận để đảm bảo tỉ lệ câu hỏi luôn tương ứng."""
    bank_rec = db.query(MatrixModel).filter_by(course_id=course_id, matrix_type="bank_matrix").first()
    exam_rec = db.query(MatrixModel).filter_by(course_id=course_id, matrix_type="exam_matrix").first()

    if not bank_rec or not exam_rec:
        raise AQBBException(code="MISSING_MATRICES", message="Chưa đủ 2 ma trận để thực hiện đồng bộ.")

    course = db.query(CourseModel).filter_by(id=course_id).first()
    bloom_dist = get_course_bloom_distribution(course)
    bank_m = _model_to_matrix(bank_rec, db=db)
    exam_m = _model_to_matrix(exam_rec, db=db)

    config_record = db.query(ExamConfigModel).filter_by(course_id=course_id).first()

    if direction == "exam_to_bank":
        if target_total and target_total > 0:
            target_bank = target_total
        elif config_record and config_record.quy_mo_ngan_hang:
            scale = config_record.quy_mo_ngan_hang
            target_bank = (
                scale.get("tong_cau")
                or (
                    (scale.get("trac_nghiem") or 0)
                    + (scale.get("tu_luan") or 0)
                    + (scale.get("van_dap") or 0)
                )
                or bank_m.tong_cau
            )
        else:
            target_bank = bank_m.tong_cau or (exam_m.tong_cau * 4)

        bank_m = MatrixCalculator.sync_bank_from_exam(
            exam_m,
            bank_total=target_bank,
            bloom_distribution=bloom_dist,
        )
    elif direction == "bank_to_exam":
        if target_total and target_total > 0:
            target_exam = target_total
        elif config_record and config_record.trac_nghiem:
            target_exam = config_record.trac_nghiem.get("so_cau_moi_de", 40)
        else:
            target_exam = exam_m.tong_cau or 40

        exam_m = MatrixCalculator.sync_exam_from_bank(
            bank_m,
            exam_total=target_exam,
            bloom_distribution=bloom_dist,
        )
    else:
        raise AQBBException(code="INVALID_DIRECTION", message=f"Hướng đồng bộ không hợp lệ: {direction}")

    bank_m.status = MatrixStatus.DRAFT
    exam_m.status = MatrixStatus.DRAFT

    _matrix_to_model(course_id, bank_m, bank_rec)
    _matrix_to_model(course_id, exam_m, exam_rec)

    if commit:
        audit = AuditLogModel(
            course_id=course_id,
            entity_type="matrix",
            entity_id=str(course_id),
            action="sync_matrices",
            after_state={"direction": direction, "bank_total": bank_m.tong_cau, "exam_total": exam_m.tong_cau},
            user_id=actor,
        )
        db.add(audit)
        db.commit()
    else:
        db.flush()

    return bank_m, exam_m


def approve_matrices(course_id: int, db: Session, actor: str = "hoi_dong") -> Dict[str, Any]:
    """Phê duyệt ma trận sau khi đã kiểm tra đầy đủ các ràng buộc."""
    matrices = get_matrices_for_course(course_id, db)
    bank_m = matrices["bank_matrix"]
    exam_m = matrices["exam_matrix"]

    if not bank_m or not exam_m:
        raise AQBBException(code="MISSING_MATRICES", message="Chưa tạo đủ cả 2 ma trận để phê duyệt.")

    is_valid, errors = MatrixCalculator.validate_matrix_constraints(bank_m, exam_m)
    if not is_valid:
        raise MatrixConstraintException(
            message="Không thể duyệt ma trận do vi phạm ràng buộc:",
            details=errors,
        )

    for rec in db.query(MatrixModel).filter_by(course_id=course_id).all():
        rec.status = "approved"

    audit = AuditLogModel(
        course_id=course_id,
        entity_type="matrix",
        entity_id=str(course_id),
        action="approve_matrices",
        user_id=actor,
    )
    db.add(audit)
    db.commit()

    return {
        "status": "approved",
        "course_id": course_id,
        "message": "Cả hai ma trận đã được phê duyệt chính thức.",
    }


def save_and_approve_matrices(
    course_id: int,
    exam_rows: List[Dict[str, Any]],
    bank_rows: List[Dict[str, Any]],
    approve: bool,
    db: Session,
    actor: str = "giang_vien",
) -> Dict[str, Any]:
    """Lưu toàn bộ dữ liệu 2 ma trận sau khi người dùng chỉnh sửa, tự động tính lại tổng hàng/cột và duyệt nếu yêu cầu."""
    exam_rec = db.query(MatrixModel).filter_by(course_id=course_id, matrix_type=MatrixType.EXAM_MATRIX.value).first()
    bank_rec = db.query(MatrixModel).filter_by(course_id=course_id, matrix_type=MatrixType.BANK_MATRIX.value).first()

    if (not exam_rec or not bank_rec) and (not exam_rows or not bank_rows):
        raise AQBBException(code="MISSING_MATRICES", message="Chưa khởi tạo ma trận cho học phần này.")

    calc = MatrixCalculator()
    mod_map = {m.module_code: m for m in db.query(ModuleModel).filter_by(course_id=course_id).all()}

    def _parse_rows(raw_rows: List[Dict[str, Any]]) -> List[MatrixRow]:
        parsed: List[MatrixRow] = []
        for r in raw_rows:
            bloom_dict = {b: int(r.get("bloom", {}).get(b, r.get(b, 0))) for b in BLOOM_ORDER}
            m_id = r.get("module_id") or r.get("id")
            clos = r.get("clo_ids") or (r.get("clo", "").split(", ") if isinstance(r.get("clo"), str) else [])
            mod = mod_map.get(m_id)
            parsed.append(
                MatrixRow(
                    module_id=m_id,
                    ten_module=r.get("ten_module") or (mod.ten if mod else ""),
                    ma_kien_thuc=r.get("ma_kien_thuc") or (mod.ma_kien_thuc if mod else ""),
                    clo_ids=clos,
                    bloom=bloom_dict,
                )
            )
        return parsed

    exam_m = calc.recalculate_matrix(
        Matrix(
            matrix_type=MatrixType.EXAM_MATRIX,
            tong_cau=0,
            rows=_parse_rows(exam_rows),
            status=MatrixStatus.APPROVED if approve else MatrixStatus.DRAFT,
        )
    )
    bank_m = calc.recalculate_matrix(
        Matrix(
            matrix_type=MatrixType.BANK_MATRIX,
            tong_cau=0,
            rows=_parse_rows(bank_rows),
            status=MatrixStatus.APPROVED if approve else MatrixStatus.DRAFT,
        )
    )

    is_valid, errors = MatrixCalculator.validate_matrix_constraints(bank_m, exam_m)
    if approve:
        if not is_valid:
            raise MatrixConstraintException(
                message="Không thể phê duyệt ma trận do vi phạm ràng buộc:",
                details=errors,
            )
        exam_m.status = MatrixStatus.APPROVED
        bank_m.status = MatrixStatus.APPROVED
    else:
        exam_m.status = MatrixStatus.DRAFT
        bank_m.status = MatrixStatus.DRAFT

    exam_model = _matrix_to_model(course_id, exam_m, exam_rec)
    bank_model = _matrix_to_model(course_id, bank_m, bank_rec)
    db.add(exam_model)
    db.add(bank_model)

    audit = AuditLogModel(
        course_id=course_id,
        entity_type="matrix",
        entity_id=str(course_id),
        action="approve_matrices" if approve else "save_matrices",
        after_state={"exam_total": exam_m.tong_cau, "bank_total": bank_m.tong_cau, "status": exam_m.status.value},
        user_id=actor,
    )
    db.add(audit)
    db.commit()

    return {
        "status": exam_m.status.value,
        "is_approved": approve,
        "exam_matrix": exam_m.model_dump(),
        "bank_matrix": bank_m.model_dump(),
        "warnings": errors if not approve else [],
        "message": (
            "Cả hai ma trận đã được lưu và phê duyệt chính thức thành công!"
            if approve
            else "Đã lưu các thay đổi của ma trận thành công."
        ),
    }
