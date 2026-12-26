"""API routes for Module management and deterministic operations (SPEC N17)."""

import re
from typing import Any, Dict, List, Optional, Set, Tuple
from fastapi import APIRouter, Depends, status
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.errors import AQBBException
from app.core.logging import get_logger
from app.core.security import require_course_role
from app.models.course import SyllabusModel
from app.models.material import MaterialChunkModel
from app.models.matrix import ExamConfigModel, MatrixModel, ModuleModel
from app.models.proposal import AuditLogModel
from app.models.question import QuestionModel
from app.models.user import UserModel
from app.schemas.matrix import Matrix, MatrixRow, MatrixStatus, MatrixType
from app.schemas.module import (
    ModuleAddOp,
    ModuleItem,
    ModuleMergeOp,
    ModuleRemoveOp,
    ModuleRenameOp,
    ModuleSplitOp,
)
from app.services.matrix.calculator import BLOOM_ORDER, MatrixCalculator
from app.services.module_ops.operations import (
    add_module,
    merge_modules,
    remove_module,
    rename_module,
    split_module,
    validate_modules,
)

logger = get_logger(__name__)
router = APIRouter(prefix="/api/v1/courses/{course_id}/modules", tags=["Module Management"])


def _invalidate_faiss_index_safely(course_id: int) -> None:
    """Vô hiệu hóa FAISS index của học phần khi chuyển MaterialChunk sang module khác (AG-W1 <-> AG-W2)."""
    try:
        from app.services.material.retriever import invalidate_course_material_index
        invalidate_course_material_index(course_id)
    except (ImportError, AttributeError):
        pass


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


def _collect_historical_codes(course_id: int, db: Session) -> Tuple[Set[str], Set[str]]:
    """Thu thập toàn bộ mã kiến thức C# và mã module M# từng tồn tại để không bao giờ tái sử dụng (SPEC N17)."""
    c_codes: Set[str] = set()
    m_ids: Set[str] = set()

    for mod in db.query(ModuleModel).filter_by(course_id=course_id).all():
        if mod.ma_kien_thuc:
            c_codes.add(mod.ma_kien_thuc.upper())
        if mod.module_code:
            m_ids.add(mod.module_code.upper())

    for q in db.query(QuestionModel.ma, QuestionModel.module_id).filter_by(course_id=course_id).all():
        if q.module_id:
            m_ids.add(q.module_id.upper())
        if q.ma:
            m = re.match(r"^(C\d+)-", q.ma.strip(), flags=re.IGNORECASE)
            if m:
                c_codes.add(m.group(1).upper())

    for log in (
        db.query(AuditLogModel)
        .filter(AuditLogModel.course_id == course_id, AuditLogModel.entity_type == "module")
        .all()
    ):
        for state in (log.before_state, log.after_state):
            if not isinstance(state, dict):
                continue
            for c in state.get("used_c_codes", []) or []:
                if isinstance(c, str):
                    c_codes.add(c.upper())
            for mid in state.get("used_m_ids", []) or []:
                if isinstance(mid, str):
                    m_ids.add(mid.upper())

    return c_codes, m_ids


def _get_course_clo_ids(course_id: int, db: Session) -> List[str]:
    s = db.query(SyllabusModel).filter_by(course_id=course_id).first()
    if not s or not s.clos:
        return []
    return [c.get("id") for c in s.clos if isinstance(c, dict) and "id" in c]


def _mark_draft_questions_needs_regen(course_id: int, affected_module_ids: List[str], db: Session) -> int:
    """Đánh dấu needs_regen=True cho câu hỏi trạng thái draft thuộc module bị sửa; giữ nguyên câu approved (N17)."""
    if not affected_module_ids:
        return 0
    draft_qs = (
        db.query(QuestionModel)
        .filter(
            QuestionModel.course_id == course_id,
            QuestionModel.module_id.in_(affected_module_ids),
            QuestionModel.status == "draft",
        )
        .all()
    )
    for q in draft_qs:
        q.needs_regen = True
        db.add(q)
    return len(draft_qs)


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
                    ten_module=m.ten,
                    ma_kien_thuc=m.ma_kien_thuc,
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
    actor: str = "giang_vien",
    extra_c_codes: Optional[Set[str]] = None,
    extra_m_ids: Optional[Set[str]] = None,
) -> None:
    all_clos = _get_course_clo_ids(course_id, db)
    is_valid, errors = validate_modules(updated_modules, all_clos)
    if not is_valid:
        raise AQBBException(
            code="MODULES_INVALID",
            message="Danh sách module vi phạm ràng buộc:",
            status_code=400,
            details=errors,
        )

    hist_c, hist_m = _collect_historical_codes(course_id, db)
    if extra_c_codes:
        hist_c.update(c.upper() for c in extra_c_codes)
    if extra_m_ids:
        hist_m.update(m.upper() for m in extra_m_ids)
    for m in updated_modules:
        hist_c.add(m.ma_kien_thuc.upper())
        hist_m.add(m.id.upper())

    db.query(ModuleModel).filter_by(course_id=course_id).delete()
    for m in updated_modules:
        db.add(
            ModuleModel(
                course_id=course_id,
                module_code=m.id,
                ten=m.ten,
                so_tiet=m.so_tiet,
                clo_ids=m.clo_ids,
                noi_dung=m.noi_dung,
                ma_kien_thuc=m.ma_kien_thuc,
                nguon_chuong=m.nguon_chuong,
            )
        )

    matrices = db.query(MatrixModel).filter_by(course_id=course_id).all()
    matrix_invalidated = False
    for mat in matrices:
        if mat.status != "draft":
            mat.status = "draft"
            matrix_invalidated = True

    db.add(
        AuditLogModel(
            course_id=course_id,
            entity_type="module",
            entity_id=str(course_id),
            action=action_name,
            after_state={
                "modules_count": len(updated_modules),
                "matrix_invalidated": matrix_invalidated,
                "preserve_existing_matrix": preserve_existing_matrix,
                "used_c_codes": sorted(hist_c),
                "used_m_ids": sorted(hist_m),
            },
            user_id=actor,
        )
    )
    db.commit()

    try:
        if preserve_existing_matrix:
            synced = _sync_existing_matrices_preserve_cells(course_id, updated_modules, db)
            if not synced and db.query(ExamConfigModel).filter_by(course_id=course_id).first():
                from app.services.matrix.service import generate_matrices_for_course
                generate_matrices_for_course(course_id, db, actor=actor)
        else:
            if db.query(ExamConfigModel).filter_by(course_id=course_id).first():
                from app.services.matrix.service import generate_matrices_for_course
                generate_matrices_for_course(course_id, db, actor=actor)
            else:
                _sync_existing_matrices_preserve_cells(course_id, updated_modules, db)
    except Exception as e:
        logger.warning("Không thể tự động tính lại ma trận sau khi đổi module: %s", e)


@router.get("", response_model=List[ModuleItem])
def get_modules_endpoint(
    course_id: int,
    current_user: UserModel = Depends(require_course_role("giang_vien", "hoi_dong", "admin")),
    db: Session = Depends(get_db),
) -> List[ModuleItem]:
    """Lấy danh sách các module hiện tại của học phần."""
    return _load_current_modules(course_id, db)


@router.post("/rename", response_model=List[ModuleItem])
def rename_module_endpoint(
    course_id: int,
    op: ModuleRenameOp,
    current_user: UserModel = Depends(require_course_role("giang_vien", "admin")),
    db: Session = Depends(get_db),
) -> List[ModuleItem]:
    """Đổi tên module: chỉ đổi tên hiển thị, mã kiến thức giữ nguyên (SPEC N17)."""
    current = _load_current_modules(course_id, db)
    updated = rename_module(current, op)
    _mark_draft_questions_needs_regen(course_id, [op.module_id], db)
    _save_modules_and_invalidate_matrix(
        course_id,
        updated,
        "rename_module",
        db,
        preserve_existing_matrix=True,
        actor=current_user.username,
    )
    return _load_current_modules(course_id, db)


@router.post("/add", response_model=List[ModuleItem])
def add_module_endpoint(
    course_id: int,
    op: ModuleAddOp,
    current_user: UserModel = Depends(require_course_role("giang_vien", "admin")),
    db: Session = Depends(get_db),
) -> List[ModuleItem]:
    """Thêm module mới: cấp mã module và mã kiến thức đơn điệu tăng, không tái sử dụng mã cũ (SPEC N17)."""
    current = _load_current_modules(course_id, db)
    hist_c, hist_m = _collect_historical_codes(course_id, db)
    updated = add_module(current, op, historical_c_codes=hist_c, historical_m_ids=hist_m)
    _save_modules_and_invalidate_matrix(
        course_id,
        updated,
        "add_module",
        db,
        preserve_existing_matrix=op.preserve_existing_matrix,
        actor=current_user.username,
        extra_c_codes=hist_c,
        extra_m_ids=hist_m,
    )
    return _load_current_modules(course_id, db)


@router.post("/remove", response_model=List[ModuleItem])
def remove_module_endpoint(
    course_id: int,
    op: ModuleRemoveOp,
    current_user: UserModel = Depends(require_course_role("giang_vien", "admin")),
    db: Session = Depends(get_db),
) -> List[ModuleItem]:
    """Bớt module: chia lại số tiết mặc định theo tỷ lệ (proportional), bảo vệ câu approved/locked (SPEC N17)."""
    action = (op.question_action or "block").strip().lower()
    if action not in {"block", "move", "archive"}:
        raise AQBBException(
            code="INVALID_QUESTION_ACTION",
            message=f"Tùy chọn xử lý câu hỏi không hợp lệ: '{op.question_action}'. Chỉ chấp nhận 'block', 'move' hoặc 'archive'.",
            status_code=400,
        )

    current = _load_current_modules(course_id, db)
    hist_c, hist_m = _collect_historical_codes(course_id, db)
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
                    if q.status == "draft":
                        q.needs_regen = True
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
                        user_id=current_user.username,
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
                        user_id=current_user.username,
                    )
                )

    _save_modules_and_invalidate_matrix(
        course_id,
        updated,
        "remove_module",
        db,
        preserve_existing_matrix=op.preserve_existing_matrix,
        actor=current_user.username,
        extra_c_codes=hist_c,
        extra_m_ids=hist_m,
    )
    return _load_current_modules(course_id, db)


@router.post("/split", response_model=List[ModuleItem])
def split_module_endpoint(
    course_id: int,
    op: ModuleSplitOp,
    current_user: UserModel = Depends(require_course_role("giang_vien", "admin")),
    db: Session = Depends(get_db),
) -> List[ModuleItem]:
    """Tách một module thành >= 2 module; phần đầu giữ mã cũ, gán lại câu hỏi và đánh dấu draft needs_regen (N17)."""
    current = _load_current_modules(course_id, db)
    hist_c, hist_m = _collect_historical_codes(course_id, db)
    updated = split_module(current, op, historical_c_codes=hist_c, historical_m_ids=hist_m)

    # Xác định các module phần mới tạo từ source_module_id
    existing_ids = {m.id for m in current}
    new_part_ids = [m.id for m in updated if m.id == op.source_module_id or m.id not in existing_ids]
    part_objs = [m for m in updated if m.id in new_part_ids]
    part_by_idx = {f"part_{i}": p.id for i, p in enumerate(part_objs)}
    valid_part_ids = {p.id for p in part_objs}

    source_questions = (
        db.query(QuestionModel)
        .filter(
            QuestionModel.course_id == course_id,
            QuestionModel.module_id == op.source_module_id,
            QuestionModel.status != "archived",
        )
        .all()
    )
    reassignments = op.question_reassignments or {}
    part0 = part_objs[0] if part_objs else None
    part0_clos = set(part0.clo_ids) if part0 else set()

    for q in source_questions:
        target_mod_id: Optional[str] = None
        if q.ma in reassignments:
            raw_target = str(reassignments[q.ma]).strip()
            if raw_target in part_by_idx:
                target_mod_id = part_by_idx[raw_target]
            elif raw_target in valid_part_ids:
                target_mod_id = raw_target
        elif q.clo_ids and not any(c in part0_clos for c in q.clo_ids):
            for cand in part_objs[1:]:
                if any(c in (cand.clo_ids or []) for c in q.clo_ids):
                    target_mod_id = cand.id
                    break

        if target_mod_id and target_mod_id != q.module_id:
            q.module_id = target_mod_id
        if q.status == "draft":
            q.needs_regen = True
        db.add(q)

    # Chuyển MaterialChunk nếu CLO của chunk thuộc phần mới tách
    chunks = (
        db.query(MaterialChunkModel)
        .filter(MaterialChunkModel.course_id == course_id, MaterialChunkModel.module_id == op.source_module_id)
        .all()
    )
    chunks_moved = False
    for chunk in chunks:
        c_clos = chunk.clo_ids or []
        if c_clos and not any(c in part0_clos for c in c_clos):
            for cand in part_objs[1:]:
                if any(c in (cand.clo_ids or []) for c in c_clos):
                    chunk.module_id = cand.id
                    db.add(chunk)
                    chunks_moved = True
                    break

    _save_modules_and_invalidate_matrix(
        course_id,
        updated,
        "split_module",
        db,
        actor=current_user.username,
        extra_c_codes=hist_c,
        extra_m_ids=hist_m,
    )
    if chunks_moved:
        _invalidate_faiss_index_safely(course_id)
    return _load_current_modules(course_id, db)


@router.post("/merge", response_model=List[ModuleItem])
def merge_modules_endpoint(
    course_id: int,
    op: ModuleMergeOp,
    current_user: UserModel = Depends(require_course_role("giang_vien", "admin")),
    db: Session = Depends(get_db),
) -> List[ModuleItem]:
    """Gộp >= 2 module: chuyển QuestionModel & MaterialChunkModel sang module đích, vô hiệu hóa FAISS và đánh dấu draft needs_regen."""
    current = _load_current_modules(course_id, db)
    hist_c, hist_m = _collect_historical_codes(course_id, db)
    updated = merge_modules(current, op)

    lead_id = op.module_ids[0]
    other_ids = [mid for mid in op.module_ids if mid != lead_id]

    if other_ids:
        questions_to_migrate = (
            db.query(QuestionModel)
            .filter(QuestionModel.course_id == course_id, QuestionModel.module_id.in_(other_ids))
            .all()
        )
        for q in questions_to_migrate:
            q.module_id = lead_id
            db.add(q)

        chunks_to_migrate = (
            db.query(MaterialChunkModel)
            .filter(MaterialChunkModel.course_id == course_id, MaterialChunkModel.module_id.in_(other_ids))
            .all()
        )
        for ch in chunks_to_migrate:
            ch.module_id = lead_id
            db.add(ch)

    _mark_draft_questions_needs_regen(course_id, op.module_ids, db)

    _save_modules_and_invalidate_matrix(
        course_id,
        updated,
        "merge_modules",
        db,
        actor=current_user.username,
        extra_c_codes=hist_c,
        extra_m_ids=hist_m,
    )
    _invalidate_faiss_index_safely(course_id)
    return _load_current_modules(course_id, db)


@router.post("/validate")
def validate_modules_endpoint(
    course_id: int,
    current_user: UserModel = Depends(require_course_role("giang_vien", "hoi_dong", "admin")),
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    """Kiểm tra tính hợp lệ của toàn bộ module học phần và mức độ bao phủ CLO."""
    current = _load_current_modules(course_id, db)
    all_clos = _get_course_clo_ids(course_id, db)
    is_valid, errors = validate_modules(current, all_clos)
    return {
        "is_valid": is_valid,
        "errors": errors,
        "warnings": [],
        "modules_count": len(current),
        "clo_coverage_count": len(all_clos),
    }
