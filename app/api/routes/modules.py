"""API routes for Module management and deterministic operations (SPEC N17)."""

from typing import Any, Dict, List
from fastapi import APIRouter, Depends, status
from sqlalchemy.orm import Session
from app.core.database import get_db
from app.core.errors import EntityNotFoundException, AQBBException
from app.core.logging import get_logger
from app.models.course import CourseModel, SyllabusModel
from app.models.matrix import ExamConfigModel, ModuleModel, MatrixModel
from app.models.proposal import AuditLogModel
from app.models.question import QuestionModel
from app.schemas.matrix import Matrix, MatrixRow, MatrixStatus, MatrixType
from app.schemas.module import (
    ModuleItem,
    ModuleRenameOp,
    ModuleAddOp,
    ModuleRemoveOp,
    ModuleSplitOp,
    ModuleMergeOp,
)
from app.services.matrix.calculator import BLOOM_ORDER, MatrixCalculator
from app.services.module_ops.operations import (
    rename_module,
    add_module,
    remove_module,
    split_module,
    merge_modules,
    validate_modules,
)

logger = get_logger(__name__)
router = APIRouter(prefix="/api/v1/courses/{course_id}/modules", tags=["Module Management"])


def _load_current_modules(course_id: int, db: Session) -> List[ModuleItem]:
    records = db.query(ModuleModel).filter_by(course_id=course_id).order_by(ModuleModel.id).all()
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


def _get_course_clo_ids(course_id: int, db: Session) -> List[str]:
    s = db.query(SyllabusModel).filter_by(course_id=course_id).first()
    if not s or not s.clos:
        return []
    return [c.get("id") for c in s.clos if isinstance(c, dict) and "id" in c]


def _sync_existing_matrices_preserve_cells(
    course_id: int,
    updated_modules: List[ModuleItem],
    db: Session,
) -> bool:
    """Cập nhật hàng của cả exam_matrix và bank_matrix theo danh sách module mới,
    giữ nguyên số liệu ô Bloom các module cũ và tính lại tổng/tỷ lệ bằng MatrixCalculator.
    """
    matrices = db.query(MatrixModel).filter_by(course_id=course_id).all()
    if not matrices:
        return False

    calc = MatrixCalculator()
    for mat_rec in matrices:
        old_rows_map = {
            r.get("module_id"): r
            for r in (mat_rec.rows or [])
            if isinstance(r, dict) and r.get("module_id")
        }
        new_rows: List[MatrixRow] = []
        for m in updated_modules:
            old = old_rows_map.get(m.id)
            if old and isinstance(old.get("bloom"), dict):
                bloom_dict = {b: int(old["bloom"].get(b, 0) or 0) for b in BLOOM_ORDER}
            else:
                bloom_dict = {b: 0 for b in BLOOM_ORDER}
            new_rows.append(
                MatrixRow(
                    module_id=m.id,
                    clo_ids=list(m.clo_ids or []),
                    bloom=bloom_dict,
                    tong=sum(bloom_dict.values()),
                    ti_le=0.0,
                )
            )

        mat_type = (
            MatrixType.EXAM_MATRIX
            if mat_rec.matrix_type == MatrixType.EXAM_MATRIX.value
            else MatrixType.BANK_MATRIX
        )
        recalculated = calc.recalculate_matrix(
            Matrix(
                matrix_type=mat_type,
                tong_cau=sum(r.tong for r in new_rows),
                rows=new_rows,
                status=MatrixStatus.DRAFT,
            )
        )
        mat_rec.rows = [r.model_dump() for r in recalculated.rows]
        mat_rec.tong_cau = recalculated.tong_cau
        mat_rec.tong_cot = recalculated.tong_cot
        mat_rec.ti_le_tong = recalculated.ti_le_tong
        mat_rec.status = MatrixStatus.DRAFT.value
        db.add(mat_rec)

    db.commit()
    return True


def _save_modules_and_invalidate_matrix(
    course_id: int,
    updated_modules: List[ModuleItem],
    action_name: str,
    db: Session,
    preserve_existing_matrix: bool = False,
) -> None:
    # 1. Kiểm tra tính hợp lệ nghiệp vụ của danh sách module
    all_clos = _get_course_clo_ids(course_id, db)
    is_valid, errors = validate_modules(updated_modules, all_clos)
    if not is_valid:
        raise AQBBException(
            code="MODULES_INVALID",
            message="Danh sách module vi phạm ràng buộc:",
            status_code=400,
            details=errors,
        )

    # 2. Đồng bộ CSDL
    db.query(ModuleModel).filter_by(course_id=course_id).delete()
    for m in updated_modules:
        db.add(ModuleModel(
            course_id=course_id,
            module_code=m.id,
            ten=m.ten,
            so_tiet=m.so_tiet,
            clo_ids=m.clo_ids,
            noi_dung=m.noi_dung,
            ma_kien_thuc=m.ma_kien_thuc,
            nguon_chuong=m.nguon_chuong,
        ))

    # 3. SPEC N17: Sửa module sau khi đã duyệt ma trận thì ma trận về trạng thái 'chưa duyệt' (draft)
    matrices = db.query(MatrixModel).filter_by(course_id=course_id).all()
    matrix_invalidated = False
    for mat in matrices:
        if mat.status != "draft":
            mat.status = "draft"
            matrix_invalidated = True

    # 4. Ghi audit log
    audit = AuditLogModel(
        course_id=course_id,
        entity_type="module",
        entity_id=str(course_id),
        action=action_name,
        after_state={
            "modules_count": len(updated_modules),
            "matrix_invalidated": matrix_invalidated,
            "preserve_existing_matrix": preserve_existing_matrix,
        },
        user_id="giang_vien",
    )
    db.add(audit)
    db.commit()

    # SPEC N17: Đồng bộ cấu trúc hàng ma trận theo danh sách module mới
    try:
        if preserve_existing_matrix:
            synced = _sync_existing_matrices_preserve_cells(course_id, updated_modules, db)
            if not synced and db.query(ExamConfigModel).filter_by(course_id=course_id).first():
                from app.services.matrix.service import generate_matrices_for_course
                generate_matrices_for_course(course_id, db)
        else:
            if db.query(ExamConfigModel).filter_by(course_id=course_id).first():
                from app.services.matrix.service import generate_matrices_for_course
                generate_matrices_for_course(course_id, db)
            else:
                _sync_existing_matrices_preserve_cells(course_id, updated_modules, db)
    except Exception as e:
        logger.warning("Không thể tự động tính lại ma trận sau khi đổi module: %s", e)


@router.get("", response_model=List[ModuleItem])
def get_modules_endpoint(course_id: int, db: Session = Depends(get_db)) -> List[ModuleItem]:
    """Lấy danh sách các module hiện tại của học phần."""
    return _load_current_modules(course_id, db)


@router.post("/rename", response_model=List[ModuleItem])
def rename_module_endpoint(course_id: int, op: ModuleRenameOp, db: Session = Depends(get_db)) -> List[ModuleItem]:
    """Đổi tên module: chỉ đổi tên hiển thị, mã kiến thức giữ nguyên (SPEC N17)."""
    current = _load_current_modules(course_id, db)
    updated = rename_module(current, op)
    _save_modules_and_invalidate_matrix(course_id, updated, "rename_module", db, preserve_existing_matrix=True)
    return _load_current_modules(course_id, db)


@router.post("/add", response_model=List[ModuleItem])
def add_module_endpoint(course_id: int, op: ModuleAddOp, db: Session = Depends(get_db)) -> List[ModuleItem]:
    """Thêm module mới: tự động cấp mã module và mã kiến thức kế tiếp (SPEC N17)."""
    current = _load_current_modules(course_id, db)
    updated = add_module(current, op)
    _save_modules_and_invalidate_matrix(
        course_id,
        updated,
        "add_module",
        db,
        preserve_existing_matrix=op.preserve_existing_matrix,
    )
    return _load_current_modules(course_id, db)


@router.post("/remove", response_model=List[ModuleItem])
def remove_module_endpoint(course_id: int, op: ModuleRemoveOp, db: Session = Depends(get_db)) -> List[ModuleItem]:
    """Bớt module: mặc định chặn nếu có câu hỏi approved hoặc bị khóa; hỗ trợ chuyển sang module khác hoặc lưu trữ mềm khi giảng viên xác nhận."""
    action = (op.question_action or "block").strip().lower()
    if action not in {"block", "move", "archive"}:
        raise AQBBException(
            code="INVALID_QUESTION_ACTION",
            message=f"Tùy chọn xử lý câu hỏi không hợp lệ: '{op.question_action}'. Chỉ chấp nhận 'block', 'move' hoặc 'archive'.",
            status_code=400,
        )

    current = _load_current_modules(course_id, db)
    remaining_ids = {m.id for m in current if m.id != op.module_id}

    active_questions = (
        db.query(QuestionModel)
        .filter(
            QuestionModel.course_id == course_id,
            QuestionModel.module_id == op.module_id,
            QuestionModel.status != "archived",
        )
        .all()
    )
    approved_questions = [q for q in active_questions if q.status == "approved"]
    locked_questions = [q for q in active_questions if q.is_locked]

    if action == "block":
        if locked_questions:
            raise AQBBException(
                code="CANNOT_REMOVE_MODULE_WITH_LOCKED_QUESTIONS",
                message=(
                    f"Không thể xóa module {op.module_id} vì có {len(locked_questions)} câu hỏi đang bị khóa. "
                    "Vui lòng mở khóa và chuyển/lưu trữ các câu hỏi trước khi xóa module."
                ),
                status_code=400,
            )
        updated = remove_module(current, op, approved_questions_count=len(approved_questions))
    else:
        if locked_questions and not op.confirm_unlock_questions:
            raise AQBBException(
                code="UNLOCK_CONFIRMATION_REQUIRED",
                message=(
                    f"Module {op.module_id} có {len(locked_questions)} câu hỏi đang bị khóa. "
                    "Vui lòng tích xác nhận mở khóa các câu hỏi này trước khi chuyển hoặc lưu trữ (SPEC N21)."
                ),
                status_code=400,
            )
        if action == "move":
            dest_mod = (op.move_questions_to or "").strip()
            if not dest_mod or dest_mod not in remaining_ids:
                raise AQBBException(
                    code="INVALID_TARGET_MODULE",
                    message="Vui lòng chọn một module đích hợp lệ còn lại để chuyển các câu hỏi sang.",
                    status_code=400,
                )

        # Kiểm tra hợp lệ danh sách module trước khi sửa câu hỏi trong DB
        updated = remove_module(current, op, approved_questions_count=0)
        all_clos = _get_course_clo_ids(course_id, db)
        is_valid, errors = validate_modules(updated, all_clos)
        if not is_valid:
            raise AQBBException(
                code="MODULES_INVALID",
                message="Danh sách module vi phạm ràng buộc:",
                status_code=400,
                details=errors,
            )

        if active_questions:
            affected_mas = [q.ma for q in active_questions]
            if action == "move":
                dest_mod = op.move_questions_to.strip()
                for q in active_questions:
                    q.module_id = dest_mod
                    if q.is_locked and op.confirm_unlock_questions:
                        q.is_locked = False
                    db.add(q)
                db.add(
                    AuditLogModel(
                        course_id=course_id,
                        entity_type="question",
                        entity_id=op.module_id,
                        action="move_questions_on_module_remove",
                        before_state={"module_id": op.module_id, "question_mas": affected_mas, "locked_count": len(locked_questions)},
                        after_state={"move_to_module": dest_mod, "count": len(affected_mas)},
                        user_id="giang_vien",
                    )
                )
            elif action == "archive":
                for q in active_questions:
                    q.status = "archived"
                    q.is_locked = False
                    db.add(q)
                db.add(
                    AuditLogModel(
                        course_id=course_id,
                        entity_type="question",
                        entity_id=op.module_id,
                        action="archive_questions_on_module_remove",
                        before_state={"module_id": op.module_id, "question_mas": affected_mas, "locked_count": len(locked_questions)},
                        after_state={"status": "archived", "count": len(affected_mas)},
                        user_id="giang_vien",
                    )
                )

    _save_modules_and_invalidate_matrix(
        course_id,
        updated,
        "remove_module",
        db,
        preserve_existing_matrix=op.preserve_existing_matrix,
    )
    return _load_current_modules(course_id, db)


@router.post("/split", response_model=List[ModuleItem])
def split_module_endpoint(course_id: int, op: ModuleSplitOp, db: Session = Depends(get_db)) -> List[ModuleItem]:
    """Tách một module thành hai module: phần 1 giữ mã cũ, phần 2 nhận mã mới (SPEC N17)."""
    current = _load_current_modules(course_id, db)
    updated = split_module(current, op)
    _save_modules_and_invalidate_matrix(course_id, updated, "split_module", db)
    return _load_current_modules(course_id, db)


@router.post("/merge", response_model=List[ModuleItem])
def merge_modules_endpoint(course_id: int, op: ModuleMergeOp, db: Session = Depends(get_db)) -> List[ModuleItem]:
    """Gộp hai hoặc nhiều module thành một: số tiết cộng lại, giữ mã của module đầu (SPEC N17)."""
    current = _load_current_modules(course_id, db)
    updated = merge_modules(current, op)
    _save_modules_and_invalidate_matrix(course_id, updated, "merge_modules", db)
    return _load_current_modules(course_id, db)


@router.post("/validate")
def validate_modules_endpoint(course_id: int, db: Session = Depends(get_db)) -> Dict[str, Any]:
    """Kiểm tra tính hợp lệ của toàn bộ module học phần và mức độ bao phủ CLO."""
    current = _load_current_modules(course_id, db)
    all_clos = _get_course_clo_ids(course_id, db)
    is_valid, errors = validate_modules(current, all_clos)
    return {
        "is_valid": is_valid,
        "errors": errors,
        "modules_count": len(current),
        "clo_coverage_count": len(all_clos),
    }

