"""Matrix service managing generation, storage, cell updates, and approval."""

from typing import Any, Dict, List, Optional, Tuple
from sqlalchemy.orm import Session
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


def _model_to_matrix(record: MatrixModel) -> Matrix:
    rows = [MatrixRow.model_validate(r) for r in (record.rows or [])]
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
) -> Tuple[Matrix, Matrix]:
    """Tự động tính toán cả bank_matrix và exam_matrix dựa trên chính sách thi và danh sách module."""
    course = db.query(CourseModel).filter_by(id=course_id).first()
    if not course:
        raise EntityNotFoundException("Học phần", str(course_id))

    config_record = db.query(ExamConfigModel).filter_by(course_id=course_id).first()
    if not config_record:
        raise AQBBException(code="NO_EXAM_POLICY", message="Chưa thiết lập chính sách thi cho học phần.")

    modules = _load_modules(course_id, db)
    calc = MatrixCalculator()

    # 1. Xác định quy mô câu hỏi
    hinh_thuc = config_record.hinh_thuc
    bank_scale = config_record.quy_mo_ngan_hang or {}

    if hinh_thuc == ExamFormat.TRAC_NGHIEM.value:
        exam_total = (config_record.trac_nghiem or {}).get("so_cau_moi_de") or 40
        bank_total = bank_scale.get("trac_nghiem") or bank_scale.get("tong_cau") or (course.so_tin_chi * 50)
    elif hinh_thuc == ExamFormat.TU_LUAN.value:
        tl_cfg = config_record.tu_luan or {}
        exam_total = tl_cfg.get("so_cau_moi_de") or tl_cfg.get("so_cau") or 5
        bank_total = bank_scale.get("tu_luan") or (course.so_tin_chi * 3 * exam_total)
    elif hinh_thuc == ExamFormat.TN_KET_HOP_TL.value:
        tn_cfg = config_record.trac_nghiem or {}
        tl_cfg = config_record.tu_luan or {}
        so_tn = tn_cfg.get("so_cau_moi_de") or 20
        so_tl = tl_cfg.get("so_cau_moi_de") or tl_cfg.get("so_cau") or 3
        exam_total = so_tn + so_tl
        bank_total = ((bank_scale.get("trac_nghiem") or 0) + (bank_scale.get("tu_luan") or 0)) or (course.so_tin_chi * 3 * exam_total)
    elif hinh_thuc == ExamFormat.VAN_DAP.value:
        vd_cfg = config_record.van_dap or {}
        so_cau_phieu = vd_cfg.get("so_cau_moi_phieu") or vd_cfg.get("so_cau_hoi") or 2
        exam_total = so_cau_phieu
        bank_total = bank_scale.get("van_dap") or max(course.so_tin_chi * 10, 10 * exam_total, 20)
    else:
        bank_total = course.so_tin_chi * 50
        exam_total = 40

    # 2. Tính toán ma trận cấu trúc đề (exam_matrix) làm ma trận gốc
    exam_matrix = calc.calculate_matrix(
        matrix_type=MatrixType.EXAM_MATRIX,
        total_questions=exam_total,
        modules=modules
    )

    # 3. Đồng bộ ma trận ngân hàng (bank_matrix) theo đúng tỉ lệ tương ứng của exam_matrix
    bank_matrix = MatrixCalculator.sync_bank_from_exam(
        exam_matrix=exam_matrix,
        bank_total=bank_total
    )

    # 4. Kiểm tra ràng buộc
    is_valid, errors = MatrixCalculator.validate_matrix_constraints(bank_matrix, exam_matrix)
    if not is_valid:
        logger.warning("Cảnh báo ma trận: %s", errors)

    # 5. Lưu vào CSDL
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
            after_state={"bank_total": bank_total, "exam_total": exam_total},
            user_id="system",
        )
        db.add(audit)
        db.commit()
    else:
        db.flush()

    return bank_matrix, exam_matrix


def get_matrices_for_course(course_id: int, db: Session) -> Dict[str, Optional[Matrix]]:
    """Truy xuất cả hai ma trận từ CSDL."""
    bank_rec = db.query(MatrixModel).filter_by(course_id=course_id, matrix_type="bank_matrix").first()
    exam_rec = db.query(MatrixModel).filter_by(course_id=course_id, matrix_type="exam_matrix").first()

    return {
        "bank_matrix": _model_to_matrix(bank_rec) if bank_rec else None,
        "exam_matrix": _model_to_matrix(exam_rec) if exam_rec else None,
    }


def update_cell_value(
    course_id: int,
    matrix_type: MatrixType,
    module_id: str,
    bloom_level: str,
    new_value: int,
    db: Session,
    auto_sync: bool = False,
) -> Tuple[Matrix, List[str]]:
    """Sửa tay giá trị một ô ma trận; tính lại toàn bộ tổng hàng/cột/tỷ lệ bằng code xác định.
    Nếu auto_sync=True và đang sửa exam_matrix, tự động đồng bộ lại bank_matrix để tỉ lệ câu hỏi luôn tương ứng.
    """
    if new_value < 0:
        raise AQBBException(code="NEGATIVE_CELL_VALUE", message="Số lượng câu trong ô ma trận không được âm.")

    rec = db.query(MatrixModel).filter_by(course_id=course_id, matrix_type=matrix_type.value).first()
    if not rec:
        raise EntityNotFoundException("Ma trận", f"{matrix_type.value} của học phần {course_id}")

    mat = _model_to_matrix(rec)
    found_row = False
    for r in mat.rows:
        if r.module_id == module_id:
            found_row = True
            r.bloom[bloom_level] = new_value
            break

    if not found_row:
        raise EntityNotFoundException("Module", f"{module_id} trong ma trận")

    # Tính toán lại các tổng
    calc = MatrixCalculator()
    recalculated = calc.recalculate_matrix(mat)
    recalculated.status = MatrixStatus.DRAFT  # Quay về chưa duyệt khi sửa

    all_warnings: List[str] = []
    other_type = MatrixType.EXAM_MATRIX if matrix_type == MatrixType.BANK_MATRIX else MatrixType.BANK_MATRIX
    other_rec = db.query(MatrixModel).filter_by(course_id=course_id, matrix_type=other_type.value).first()

    # Nếu đang sửa exam_matrix và auto_sync=True: tự động đồng bộ tỉ lệ sang bank_matrix
    if matrix_type == MatrixType.EXAM_MATRIX and auto_sync and other_rec:
        other_mat = _model_to_matrix(other_rec)
        target_bank = max(other_mat.tong_cau, recalculated.tong_cau)
        synced_bank = MatrixCalculator.sync_bank_from_exam(recalculated, bank_total=target_bank)
        _matrix_to_model(course_id, synced_bank, other_rec)
        bank_m = synced_bank
        exam_m = recalculated
    else:
        # Kiểm tra ràng buộc với ma trận còn lại
        if other_rec:
            other_mat = _model_to_matrix(other_rec)
            bank_m = recalculated if matrix_type == MatrixType.BANK_MATRIX else other_mat
            exam_m = other_mat if matrix_type == MatrixType.BANK_MATRIX else recalculated
            is_valid, errors = MatrixCalculator.validate_matrix_constraints(bank_m, exam_m)
            if not is_valid:
                all_warnings.extend(errors)

    # Lưu lại DB
    _matrix_to_model(course_id, recalculated, rec)
    audit = AuditLogModel(
        course_id=course_id,
        entity_type="matrix",
        entity_id=str(course_id),
        action="update_cell",
        after_state={"cell": f"{module_id}_{bloom_level}", "value": new_value, "auto_synced": auto_sync},
        user_id="giang_vien",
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
) -> Tuple[Matrix, Matrix]:
    """Đồng bộ hoàn toàn giữa hai ma trận để đảm bảo tỉ lệ câu hỏi luôn tương ứng.
    - direction='exam_to_bank': Đồng bộ ma trận ngân hàng theo ma trận đề thi (khuyên dùng).
    - direction='bank_to_exam': Đồng bộ ma trận đề thi theo ma trận ngân hàng.
    """
    bank_rec = db.query(MatrixModel).filter_by(course_id=course_id, matrix_type="bank_matrix").first()
    exam_rec = db.query(MatrixModel).filter_by(course_id=course_id, matrix_type="exam_matrix").first()

    if not bank_rec or not exam_rec:
        raise AQBBException(code="MISSING_MATRICES", message="Chưa đủ 2 ma trận để thực hiện đồng bộ.")

    bank_m = _model_to_matrix(bank_rec)
    exam_m = _model_to_matrix(exam_rec)

    config_record = db.query(ExamConfigModel).filter_by(course_id=course_id).first()

    if direction == "exam_to_bank":
        if target_total and target_total > 0:
            target_bank = target_total
        elif config_record and config_record.quy_mo_ngan_hang:
            scale = config_record.quy_mo_ngan_hang
            target_bank = scale.get("tong_cau") or scale.get("trac_nghiem") or bank_m.tong_cau
        else:
            target_bank = bank_m.tong_cau or (exam_m.tong_cau * 4)

        bank_m = MatrixCalculator.sync_bank_from_exam(exam_m, bank_total=target_bank)
    elif direction == "bank_to_exam":
        if target_total and target_total > 0:
            target_exam = target_total
        elif config_record and config_record.trac_nghiem:
            target_exam = config_record.trac_nghiem.get("so_cau_moi_de", 40)
        else:
            target_exam = exam_m.tong_cau or 40

        exam_m = MatrixCalculator.sync_exam_from_bank(bank_m, exam_total=target_exam)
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
            user_id="giang_vien",
        )
        db.add(audit)
        db.commit()
    else:
        db.flush()

    return bank_m, exam_m



def approve_matrices(course_id: int, db: Session) -> Dict[str, Any]:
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
            details=errors
        )

    for rec in db.query(MatrixModel).filter_by(course_id=course_id).all():
        rec.status = "approved"

    audit = AuditLogModel(
        course_id=course_id,
        entity_type="matrix",
        entity_id=str(course_id),
        action="approve_matrices",
        user_id="giang_vien",
    )
    db.add(audit)
    db.commit()

    return {
        "status": "approved",
        "course_id": course_id,
        "message": "Cả hai ma trận đã được phê duyệt chính thức."
    }


def save_and_approve_matrices(
    course_id: int,
    exam_rows: List[Dict[str, Any]],
    bank_rows: List[Dict[str, Any]],
    approve: bool,
    db: Session,
) -> Dict[str, Any]:
    """Lưu toàn bộ dữ liệu 2 ma trận sau khi người dùng chỉnh sửa, tự động tính lại tổng hàng/cột và duyệt nếu yêu cầu."""
    exam_rec = db.query(MatrixModel).filter_by(course_id=course_id, matrix_type=MatrixType.EXAM_MATRIX.value).first()
    bank_rec = db.query(MatrixModel).filter_by(course_id=course_id, matrix_type=MatrixType.BANK_MATRIX.value).first()

    if not exam_rec or not bank_rec:
        raise AQBBException(code="MISSING_MATRICES", message="Chưa khởi tạo ma trận cho học phần này.")

    calc = MatrixCalculator()

    # 1. Parse các hàng exam
    exam_m_rows = []
    for r in exam_rows:
        bloom_dict = {b: int(r.get("bloom", {}).get(b, r.get(b, 0))) for b in BLOOM_ORDER}
        m_id = r.get("module_id") or r.get("id")
        clos = r.get("clo_ids") or (r.get("clo", "").split(", ") if isinstance(r.get("clo"), str) else [])
        exam_m_rows.append(MatrixRow(module_id=m_id, clo_ids=clos, bloom=bloom_dict))

    exam_m = Matrix(
        matrix_type=MatrixType.EXAM_MATRIX,
        tong_cau=0,
        rows=exam_m_rows,
        status=MatrixStatus.APPROVED if approve else MatrixStatus.DRAFT,
    )
    exam_m = calc.recalculate_matrix(exam_m)

    # 2. Parse các hàng bank
    bank_m_rows = []
    for r in bank_rows:
        bloom_dict = {b: int(r.get("bloom", {}).get(b, r.get(b, 0))) for b in BLOOM_ORDER}
        m_id = r.get("module_id") or r.get("id")
        clos = r.get("clo_ids") or (r.get("clo", "").split(", ") if isinstance(r.get("clo"), str) else [])
        bank_m_rows.append(MatrixRow(module_id=m_id, clo_ids=clos, bloom=bloom_dict))

    bank_m = Matrix(
        matrix_type=MatrixType.BANK_MATRIX,
        tong_cau=0,
        rows=bank_m_rows,
        status=MatrixStatus.APPROVED if approve else MatrixStatus.DRAFT,
    )
    bank_m = calc.recalculate_matrix(bank_m)

    # 3. Kiểm tra ràng buộc
    is_valid, errors = MatrixCalculator.validate_matrix_constraints(bank_m, exam_m)
    if approve:
        if not is_valid:
            raise MatrixConstraintException(
                message="Không thể phê duyệt ma trận do vi phạm ràng buộc:",
                details=errors
            )
        exam_m.status = MatrixStatus.APPROVED
        bank_m.status = MatrixStatus.APPROVED
    else:
        exam_m.status = MatrixStatus.DRAFT
        bank_m.status = MatrixStatus.DRAFT

    # 4. Lưu lại DB
    _matrix_to_model(course_id, exam_m, exam_rec)
    _matrix_to_model(course_id, bank_m, bank_rec)

    audit = AuditLogModel(
        course_id=course_id,
        entity_type="matrix",
        entity_id=str(course_id),
        action="approve_matrices" if approve else "save_matrices",
        after_state={"exam_total": exam_m.tong_cau, "bank_total": bank_m.tong_cau, "status": exam_m.status.value},
        user_id="giang_vien",
    )
    db.add(audit)
    db.commit()

    return {
        "status": exam_m.status.value,
        "is_approved": approve,
        "exam_matrix": exam_m.model_dump(),
        "bank_matrix": bank_m.model_dump(),
        "warnings": errors if not approve else [],
        "message": "Cả hai ma trận đã được lưu và phê duyệt chính thức thành công!" if approve else "Đã lưu các thay đổi của ma trận thành công."
    }


