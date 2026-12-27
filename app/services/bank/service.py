"""Question Bank management service (Prompt 09, SPEC N6, N7, N10, N11, N14, N15, N16, N21 & AGENTS.md Điều 6)."""

import asyncio
from typing import Any, Dict, List, Optional, Tuple
from sqlalchemy.orm import Session

from app.core.config import get_app_config
from app.core.errors import EntityNotFoundException, AQBBException
from app.core.logging import get_logger
from app.models.course import CourseModel
from app.models.matrix import ModuleModel, MatrixModel, ExamConfigModel
from app.models.proposal import AuditLogModel
from app.models.question import QuestionModel, CriticReportModel
from app.schemas.critic import CriticReport
from app.schemas.question import Question, QuestionType, QuestionStatus, Option, RubricItem
from app.services.authoring.generator import QuestionGeneratorEngine
from app.services.authoring.id_generator import QuestionIdAllocator
from app.services.critic.duplicate import calculate_cosine_similarity
from app.services.critic.pipeline import CriticPipeline, save_critic_result_to_db
from app.services.critic.structural import (
    FIXED_OPTION_MARKERS,
    get_max_fixed_option_percent,
    is_fixed_option_question,
)
from app.services.material.retriever import retrieve
from app.services.matrix.calculator import (
    BLOOM_ORDER,
    _largest_remainder_distribution,
    _normalize_percentages,
)

logger = get_logger(__name__)


def _build_critic_report_schema(q: QuestionModel, db: Optional[Session] = None) -> Optional[CriticReport]:
    rep_model = getattr(q, "critic_report", None)
    if rep_model is None and db is not None:
        rep_model = db.query(CriticReportModel).filter_by(question_id=q.id).first()
    if not rep_model:
        return None
    return CriticReport(
        dap_an_hop_ly=rep_model.dap_an_hop_ly,
        khong_trung=rep_model.khong_trung,
        dung_bloom=rep_model.dung_bloom,
        cau_truc=rep_model.cau_truc,
        so_vong_sua=rep_model.so_vong_sua,
    )


def _model_to_q_schema(q: QuestionModel, db: Optional[Session] = None) -> Question:
    """Chuyển đổi từ QuestionModel sang Question schema (đầy đủ ma, needs_regen và critic)."""
    return Question(
        id=q.ma,
        ma=q.ma,
        module_id=q.module_id,
        clo_ids=q.clo_ids or [],
        bloom=q.bloom,
        loai=QuestionType(q.loai),
        noi_dung=q.noi_dung,
        phuong_an=q.phuong_an,
        dap_an_dung=q.dap_an_dung,
        co_dinh=q.co_dinh,
        loai_cau=q.loai_cau,
        giai_thich=q.giai_thich,
        diem=q.diem,
        huong_dan_cham=q.huong_dan_cham,
        source_refs=q.source_refs or ["de_cuong"],
        needs_regen=bool(getattr(q, "needs_regen", False)),
        status=QuestionStatus(q.status),
        is_locked=q.is_locked,
        critic=_build_critic_report_schema(q, db),
    )


def get_question_by_code(course_id: int, question_code: str, db: Session) -> QuestionModel:
    """Truy xuất câu hỏi theo mã bất biến hoặc ID số."""
    q = None
    if str(question_code).isdigit():
        q = db.query(QuestionModel).filter_by(course_id=course_id, id=int(question_code)).first()
    if not q:
        q = db.query(QuestionModel).filter_by(course_id=course_id, ma=question_code).first()
    if not q:
        raise EntityNotFoundException("Câu hỏi", question_code)
    return q


def _validate_question_update_rules(q: QuestionModel, course_id: int, was_fixed_before: bool, db: Session) -> None:
    """Kiểm tra N10, N11, N15, N16 khi cập nhật câu hỏi."""
    errors: List[str] = []

    if not q.noi_dung or len(q.noi_dung.strip()) < 5:
        errors.append("Nội dung thân câu hỏi không được để trống hoặc quá ngắn.")

    # N11: Kiểm tra CLO thuộc module
    mod = db.query(ModuleModel).filter_by(course_id=course_id, module_code=q.module_id).first()
    if not q.clo_ids or len(q.clo_ids) == 0:
        errors.append("Câu hỏi phải gắn ít nhất 1 chuẩn đầu ra (CLO) (SPEC N11).")
    elif mod and mod.clo_ids:
        invalid_clos = [c for c in q.clo_ids if c not in mod.clo_ids]
        if invalid_clos:
            errors.append(f"CLO {invalid_clos} không thuộc danh sách CLO của module {q.module_id} (SPEC N11).")

    if q.loai == "trac_nghiem":
        opts = q.phuong_an or []
        if opts:
            if len(opts) != 4:
                errors.append(f"Câu trắc nghiệm phải có chính xác 4 phương án A, B, C, D (hiện có {len(opts)}).")
            else:
                keys = {str(o.get("key", "")).strip().upper() for o in opts if isinstance(o, dict)}
                if keys != {"A", "B", "C", "D"}:
                    errors.append("Các phương án trắc nghiệm phải đủ key A, B, C, D.")
                for o in opts:
                    t_low = str(o.get("text", "")).lower()
                    k_up = str(o.get("key", "")).strip().upper()
                    if any(marker in t_low for marker in FIXED_OPTION_MARKERS):
                        if k_up != "D":
                            errors.append(f"Phương án dạng '{o.get('text')}' phải đặt ở vị trí D (SPEC N15).")
                        else:
                            cur_cd = [str(c).strip().upper() for c in (q.co_dinh or [])]
                            if "D" not in cur_cd:
                                q.co_dinh = cur_cd + ["D"]

        if q.dap_an_dung and q.dap_an_dung.strip().upper() not in {"A", "B", "C", "D"}:
            errors.append("Đáp án đúng phải là A, B, C hoặc D.")

        # N10: Tỷ lệ phương án cố định <= 10%
        if is_fixed_option_question(q) and not was_fixed_before:
            active_qs = (
                db.query(QuestionModel)
                .filter(QuestionModel.course_id == course_id, QuestionModel.status != "archived")
                .all()
            )
            total_active = max(1, len(active_qs))
            fixed_count = sum(1 for item in active_qs if is_fixed_option_question(item))
            max_pct = get_max_fixed_option_percent()
            if (fixed_count / total_active) > max_pct + 1e-9:
                errors.append(
                    f"Tỷ lệ câu hỏi có phương án cố định (co_dinh) vượt ngưỡng {int(max_pct * 100)}% "
                    f"({fixed_count}/{total_active} câu) theo quy tắc N10."
                )

    elif q.loai in {"tu_luan", "van_dap"}:
        # N16: điểm > 0, rubric mỗi ý > 0, tổng == diem
        if q.diem is None or float(q.diem) <= 0:
            errors.append("Câu tự luận/vấn đáp phải có điểm tối đa > 0 (SPEC N16).")
        rubric = q.huong_dan_cham or []
        if not rubric:
            errors.append("Câu tự luận/vấn đáp phải có hướng dẫn chấm chi tiết (SPEC N16).")
        else:
            item_scores = [float(r.get("diem", 0) if isinstance(r, dict) else getattr(r, "diem", 0)) for r in rubric]
            if any(s <= 0 for s in item_scores):
                errors.append("Mỗi ý hướng dẫn chấm phải có điểm > 0 (SPEC N16).")
            if q.diem is not None and abs(sum(item_scores) - float(q.diem)) > 0.05:
                errors.append(
                    f"Tổng điểm các ý ({sum(item_scores)}) không khớp với điểm của câu ({q.diem}) (SPEC N16)."
                )

    if errors:
        raise AQBBException(
            code="QUESTION_VALIDATION_ERROR",
            message="; ".join(errors),
            status_code=400,
            details=errors,
        )


def update_question(
    course_id: int,
    question_code: str,
    data: Dict[str, Any],
    db: Session,
    user_id: str = "giang_vien",
) -> QuestionModel:
    """Sửa tay câu hỏi trong ngân hàng (N21 chặn khóa 409, chặn gán approved trực tiếp, reset approved -> repaired, check N10/N11/N15/N16)."""
    q = get_question_by_code(course_id, question_code, db)
    if q.is_locked:
        raise AQBBException(
            code="QUESTION_LOCKED",
            message=f"Câu hỏi {q.ma} đã bị khóa, không thể sửa đổi.",
            status_code=409,
            details={"question_ma": q.ma},
        )

    # Cấm đặt trực tiếp status="approved" qua API cập nhật
    if "status" in data and data["status"] is not None:
        s_val = data["status"].value if hasattr(data["status"], "value") else str(data["status"])
        if s_val == "approved":
            raise AQBBException(
                code="DIRECT_APPROVAL_FORBIDDEN",
                message="Không được phép gán trực tiếp trạng thái 'approved' khi cập nhật câu hỏi. Hãy dùng quy trình Critic hoặc /approve.",
                status_code=400,
            )

    was_fixed_before = is_fixed_option_question(q)

    before_state = {
        "noi_dung": q.noi_dung,
        "phuong_an": q.phuong_an,
        "dap_an_dung": q.dap_an_dung,
        "giai_thich": q.giai_thich,
        "co_dinh": q.co_dinh,
        "loai_cau": q.loai_cau,
        "bloom": q.bloom,
        "clo_ids": q.clo_ids,
        "diem": q.diem,
        "huong_dan_cham": q.huong_dan_cham,
        "status": q.status,
    }

    content_changed = False

    if "noi_dung" in data and data["noi_dung"] is not None:
        cleaned = str(data["noi_dung"]).strip()
        if cleaned:
            q.noi_dung = cleaned
            content_changed = True
    if "phuong_an" in data and data["phuong_an"] is not None:
        q.phuong_an = [
            p.model_dump() if hasattr(p, "model_dump") else p
            for p in data["phuong_an"]
        ]
        content_changed = True
    if "dap_an_dung" in data and data["dap_an_dung"] is not None:
        q.dap_an_dung = str(data["dap_an_dung"]).strip().upper()
        content_changed = True
    if "giai_thich" in data:
        q.giai_thich = data["giai_thich"].strip() if isinstance(data["giai_thich"], str) else data["giai_thich"]
        content_changed = True
    if "co_dinh" in data:
        q.co_dinh = [str(c).strip().upper() for c in data["co_dinh"]] if data["co_dinh"] is not None else None
        content_changed = True
    if "loai_cau" in data:
        q.loai_cau = data["loai_cau"]
    if "bloom" in data and data["bloom"] is not None:
        b_val = data["bloom"].value if hasattr(data["bloom"], "value") else str(data["bloom"])
        q.bloom = b_val
        content_changed = True
    if "diem" in data and data["diem"] is not None:
        q.diem = float(data["diem"])
        content_changed = True
    if "huong_dan_cham" in data and data["huong_dan_cham"] is not None:
        q.huong_dan_cham = [
            r.model_dump() if hasattr(r, "model_dump") else r
            for r in data["huong_dan_cham"]
        ]
        content_changed = True
    if "clo_ids" in data and data["clo_ids"] is not None:
        q.clo_ids = data["clo_ids"]
        content_changed = True

    if "status" in data and data["status"] is not None:
        s_val = data["status"].value if hasattr(data["status"], "value") else str(data["status"])
        if s_val != "approved":
            q.status = s_val

    # Khi sửa tay nội dung câu đã duyệt, chuyển trạng thái về repaired để thẩm định lại
    if content_changed and q.status == "approved":
        q.status = "repaired"

    if content_changed and hasattr(q, "needs_regen"):
        q.needs_regen = False

    if "is_locked" in data and data["is_locked"] is not None:
        if bool(data["is_locked"]):
            q.is_locked = True

    try:
        _validate_question_update_rules(q, course_id, was_fixed_before, db)
    except AQBBException:
        db.rollback()
        raise

    after_state = {
        "noi_dung": q.noi_dung,
        "phuong_an": q.phuong_an,
        "dap_an_dung": q.dap_an_dung,
        "giai_thich": q.giai_thich,
        "co_dinh": q.co_dinh,
        "bloom": q.bloom,
        "clo_ids": q.clo_ids,
        "diem": q.diem,
        "huong_dan_cham": q.huong_dan_cham,
        "status": q.status,
        "is_locked": q.is_locked,
    }

    audit = AuditLogModel(
        course_id=course_id,
        entity_type="question",
        entity_id=q.ma,
        action="update_question",
        before_state=before_state,
        after_state=after_state,
        user_id=user_id,
    )
    db.add(audit)
    db.commit()
    db.refresh(q)
    return q


def set_question_lock(
    course_id: int,
    question_code: str,
    locked: bool,
    db: Session,
    user_id: str = "giang_vien",
    reason: Optional[str] = None,
) -> QuestionModel:
    """Khóa hoặc mở khóa câu hỏi (SPEC N21 & AGENTS.md Điều 6)."""
    q = get_question_by_code(course_id, question_code, db)
    q.is_locked = locked

    after_state: Dict[str, Any] = {"is_locked": locked}
    if reason:
        after_state["reason"] = reason

    audit = AuditLogModel(
        course_id=course_id,
        entity_type="question",
        entity_id=q.ma,
        action="lock_question" if locked else "unlock_question",
        after_state=after_state,
        user_id=user_id,
    )
    db.add(audit)
    db.commit()
    db.refresh(q)
    return q


def archive_question(
    course_id: int,
    question_code: str,
    db: Session,
    user_id: str = "giang_vien",
) -> QuestionModel:
    """Lưu trữ mềm (soft-delete) câu hỏi, bảo tồn mã câu hỏi vĩnh viễn (AGENTS.md Điều 6)."""
    q = get_question_by_code(course_id, question_code, db)
    if q.is_locked:
        raise AQBBException(
            code="QUESTION_LOCKED",
            message=f"Câu hỏi {q.ma} đã bị khóa, không thể lưu trữ.",
            status_code=409,
            details={"question_ma": q.ma},
        )

    q.status = "archived"

    audit = AuditLogModel(
        course_id=course_id,
        entity_type="question",
        entity_id=q.ma,
        action="archive_question",
        after_state={"status": "archived"},
        user_id=user_id,
    )
    db.add(audit)
    db.commit()
    db.refresh(q)
    return q


def restore_question(
    course_id: int,
    question_code: str,
    db: Session,
    user_id: str = "giang_vien",
) -> QuestionModel:
    """Khôi phục câu hỏi từ trạng thái archived về draft."""
    q = get_question_by_code(course_id, question_code, db)
    if q.status != "archived":
        raise AQBBException(code="INVALID_STATE", message=f"Câu hỏi {q.ma} không ở trạng thái lưu trữ.")

    q.status = "draft"

    audit = AuditLogModel(
        course_id=course_id,
        entity_type="question",
        entity_id=q.ma,
        action="restore_question",
        after_state={"status": "draft"},
        user_id=user_id,
    )
    db.add(audit)
    db.commit()
    db.refresh(q)
    return q


def reassign_question_module(
    course_id: int,
    question_code: str,
    new_module_id: str,
    new_clo_ids: List[str],
    db: Session,
    user_id: str = "giang_vien",
) -> QuestionModel:
    """Chuyển câu hỏi sang module mới và cập nhật CLO (giữ nguyên mã định danh bất biến N14)."""
    q = get_question_by_code(course_id, question_code, db)
    if q.is_locked:
        raise AQBBException(
            code="QUESTION_LOCKED",
            message=f"Câu hỏi {q.ma} đã bị khóa, không thể chuyển module.",
            status_code=409,
            details={"question_ma": q.ma},
        )

    target_mod = db.query(ModuleModel).filter_by(course_id=course_id, module_code=new_module_id).first()
    if not target_mod:
        raise EntityNotFoundException("Module", new_module_id)

    mod_clos = list(target_mod.clo_ids or [])
    final_clos = list(new_clo_ids or [])
    if not final_clos:
        final_clos = mod_clos
    elif mod_clos:
        invalid = [c for c in final_clos if c not in mod_clos]
        if invalid:
            raise AQBBException(
                code="INVALID_CLO_FOR_MODULE",
                message=f"CLO {invalid} không thuộc danh sách CLO của module {new_module_id} (SPEC N11).",
                status_code=400,
            )

    before_state = {"module_id": q.module_id, "clo_ids": q.clo_ids or []}
    q.module_id = target_mod.module_code
    q.clo_ids = final_clos

    audit = AuditLogModel(
        course_id=course_id,
        entity_type="question",
        entity_id=q.ma,
        action="reassign_module",
        before_state=before_state,
        after_state={"module_id": q.module_id, "clo_ids": q.clo_ids, "ma_preserved": q.ma},
        user_id=user_id,
    )
    db.add(audit)
    db.commit()
    db.refresh(q)
    return q


def approve_question_manually(
    course_id: int,
    question_code: str,
    db: Session,
    user_id: str = "giang_vien",
) -> QuestionModel:
    """Giảng viên duyệt câu hỏi thủ công chuyển sang approved."""
    q = get_question_by_code(course_id, question_code, db)
    q.status = "approved"
    if hasattr(q, "needs_regen"):
        q.needs_regen = False

    audit = AuditLogModel(
        course_id=course_id,
        entity_type="question",
        entity_id=q.ma,
        action="manual_approve_question",
        after_state={"status": "approved"},
        user_id=user_id,
    )
    db.add(audit)
    db.commit()
    db.refresh(q)
    return q


def reject_question_manually(
    course_id: int,
    question_code: str,
    reason: str,
    db: Session,
    user_id: str = "giang_vien",
) -> QuestionModel:
    """Giảng viên từ chối câu hỏi chuyển về flagged kèm lý do."""
    q = get_question_by_code(course_id, question_code, db)
    q.status = "flagged"

    audit = AuditLogModel(
        course_id=course_id,
        entity_type="question",
        entity_id=q.ma,
        action="manual_reject_question",
        after_state={"status": "flagged", "reason": reason},
        user_id=user_id,
    )
    db.add(audit)
    db.commit()
    db.refresh(q)
    return q


def get_bank_actual_matrix(course_id: int, db: Session) -> Dict[str, Any]:
    """Thống kê ma trận thực tế của ngân hàng (Mục 6 của BM-01) đếm các câu approved, chuẩn hóa 100.0% (SPEC N4, N5, N7)."""
    bank_mat = db.query(MatrixModel).filter_by(course_id=course_id, matrix_type="bank_matrix").first()
    planned_total = bank_mat.tong_cau if bank_mat else 0

    approved_questions = (
        db.query(QuestionModel)
        .filter_by(course_id=course_id, status="approved")
        .all()
    )

    modules = db.query(ModuleModel).filter_by(course_id=course_id).order_by(ModuleModel.id).all()
    actual_rows: List[Dict[str, Any]] = []

    total_actual = len(approved_questions)
    col_totals: Dict[str, int] = {b: 0 for b in BLOOM_ORDER}
    raw_percentages: List[float] = []

    for mod in modules:
        mod_qs = [q for q in approved_questions if q.module_id == mod.module_code]
        bloom_counts = {b: 0 for b in BLOOM_ORDER}
        for q in mod_qs:
            b = q.bloom.lower()
            if b in bloom_counts:
                bloom_counts[b] += 1
                col_totals[b] += 1

        mod_total = len(mod_qs)
        raw_percentages.append((mod_total / total_actual * 100.0) if total_actual > 0 else 0.0)

        actual_rows.append({
            "module_id": mod.module_code,
            "ten_module": mod.ten,
            "ma_kien_thuc": mod.ma_kien_thuc,
            "clo_ids": mod.clo_ids or [],
            "bloom": bloom_counts,
            "tong": mod_total,
            "ti_le": 0.0,
        })

    if total_actual > 0 and actual_rows:
        norm_pcts = _normalize_percentages(raw_percentages)
        for row, pct in zip(actual_rows, norm_pcts):
            row["ti_le"] = pct
        total_percent = 100.0
    else:
        total_percent = 0.0

    col_totals["tong"] = total_actual

    return {
        "course_id": course_id,
        "planned_total": planned_total,
        "actual_approved_total": total_actual,
        "completion_rate": round((total_actual / planned_total * 100.0), 2) if planned_total > 0 else 0.0,
        "rows": actual_rows,
        "col_totals": col_totals,
        "total_percent": total_percent,
    }


def compute_tn_tl_cell_splits(
    cell_deficits: List[Tuple[str, str, int]],
    config: Optional[ExamConfigModel],
    existing_tn_by_cell: Optional[Dict[Tuple[str, str], int]] = None,
    existing_tl_by_cell: Optional[Dict[Tuple[str, str], int]] = None,
) -> Dict[Tuple[str, str], Tuple[int, int]]:
    """Chia đều số lượng cần sinh từng ô thành (so_tn, so_tl) cho hình thức tn_ket_hop_tl bằng Largest Remainder."""
    if not cell_deficits:
        return {}

    total_needed = sum(cnt for _, _, cnt in cell_deficits)
    if total_needed <= 0:
        return { (m, b): (0, 0) for m, b, _ in cell_deficits }

    if not config or config.hinh_thuc != "tn_ket_hop_tl":
        q_type_is_tl = bool(config and config.hinh_thuc in {"tu_luan", "van_dap"})
        return {
            (m, b): ((0, cnt) if q_type_is_tl else (cnt, 0))
            for m, b, cnt in cell_deficits
        }

    scale = config.quy_mo_ngan_hang or {}
    planned_tn = int(scale.get("trac_nghiem") or 0)
    planned_tl = int(scale.get("tu_luan") or 0)
    if planned_tn == 0 and planned_tl == 0:
        planned_tn = int((config.trac_nghiem or {}).get("so_cau_moi_de") or 20)
        planned_tl = int((config.tu_luan or {}).get("so_cau_moi_de") or 3)

    cur_tn = sum((existing_tn_by_cell or {}).values())
    cur_tl = sum((existing_tl_by_cell or {}).values())
    rem_tn = max(0, planned_tn - cur_tn)
    rem_tl = max(0, planned_tl - cur_tl)

    if rem_tn + rem_tl > 0:
        target_tl_total = round(total_needed * (rem_tl / (rem_tn + rem_tl)))
    elif planned_tn + planned_tl > 0:
        target_tl_total = round(total_needed * (planned_tl / (planned_tn + planned_tl)))
    else:
        target_tl_total = 0
    target_tl_total = max(0, min(total_needed, target_tl_total))

    weights = [float(cnt) for _, _, cnt in cell_deficits]
    tl_alloc = _largest_remainder_distribution(target_tl_total, weights)

    splits: Dict[Tuple[str, str], Tuple[int, int]] = {}
    for (m_id, b_low, cnt), n_tl in zip(cell_deficits, tl_alloc):
        n_tl_clamped = min(cnt, max(0, n_tl))
        n_tn = cnt - n_tl_clamped
        splits[(m_id, b_low)] = (n_tn, n_tl_clamped)
    return splits


async def replenish_missing_questions(course_id: int, db: Session) -> Dict[str, Any]:
    """Tự động sinh bù và thẩm định có giới hạn đồng thời + timeout cho các ô chưa đủ câu approved."""
    bank_mat = db.query(MatrixModel).filter_by(course_id=course_id, matrix_type="bank_matrix").first()
    if not bank_mat or not bank_mat.rows:
        raise AQBBException(code="NO_MATRIX", message="Chưa có ma trận ngân hàng để đối chiếu số lượng.")

    config = db.query(ExamConfigModel).filter_by(course_id=course_id).first()
    hinh_thuc = config.hinh_thuc if config else "trac_nghiem"
    default_q_type = QuestionType.TRAC_NGHIEM
    score_val = 2.0
    if hinh_thuc == "tu_luan":
        default_q_type = QuestionType.TU_LUAN
        score_val = float((config.tu_luan or {}).get("diem_moi_cau", 2.0))
    elif hinh_thuc == "van_dap":
        default_q_type = QuestionType.VAN_DAP
        vd_cfg = config.van_dap or {}
        so_phieu = max(1, int(vd_cfg.get("so_cau_moi_phieu") or vd_cfg.get("so_cau_hoi") or 2))
        score_val = round(float(config.thang_diem or 10.0) / so_phieu, 2)
    elif hinh_thuc == "tn_ket_hop_tl":
        score_val = float((config.tu_luan or {}).get("diem_moi_cau", 2.0))

    approved_recs = db.query(QuestionModel).filter_by(course_id=course_id, status="approved").all()
    approved_map: Dict[Tuple[str, str], int] = {}
    approved_tn_map: Dict[Tuple[str, str], int] = {}
    approved_tl_map: Dict[Tuple[str, str], int] = {}
    for q in approved_recs:
        key = (q.module_id, q.bloom.lower())
        approved_map[key] = approved_map.get(key, 0) + 1
        if q.loai == "trac_nghiem":
            approved_tn_map[key] = approved_tn_map.get(key, 0) + 1
        else:
            approved_tl_map[key] = approved_tl_map.get(key, 0) + 1

    active_recs = (
        db.query(QuestionModel)
        .filter(QuestionModel.course_id == course_id, QuestionModel.status != "archived")
        .all()
    )
    global_texts = [q.noi_dung.strip() for q in active_recs if q.noi_dung]
    existing_fixed_count = sum(1 for q in active_recs if is_fixed_option_question(q))
    total_bank_scope = max(int(bank_mat.tong_cau or 0), len(active_recs))

    modules_dict = {m.module_code: m for m in db.query(ModuleModel).filter_by(course_id=course_id).all()}

    # Phase 1 (DB Read): thu thập các ô thiếu và RAG context
    cell_deficits: List[Tuple[str, str, int]] = []
    for row in bank_mat.rows:
        m_id = row.get("module_id")
        if m_id not in modules_dict:
            continue
        for bloom, planned_cnt in row.get("bloom", {}).items():
            b_low = bloom.lower()
            deficit = int(planned_cnt) - approved_map.get((m_id, b_low), 0)
            if deficit > 0:
                cell_deficits.append((m_id, b_low, deficit))

    if not cell_deficits:
        return {
            "course_id": course_id,
            "cells_processed": 0,
            "total_approved_replenished": 0,
            "flagged_count": 0,
        }

    splits = compute_tn_tl_cell_splits(
        cell_deficits,
        config,
        existing_tn_by_cell=approved_tn_map,
        existing_tl_by_cell=approved_tl_map,
    )

    rag_by_module: Dict[str, Any] = {}
    gen_jobs: List[Dict[str, Any]] = []
    for m_id, b_low, deficit in cell_deficits:
        mod = modules_dict[m_id]
        if m_id not in rag_by_module:
            rag_query = f"{mod.ten or ''} {mod.noi_dung or ''}".strip()
            rag_by_module[m_id] = retrieve(
                course_id=course_id,
                module_id=mod.module_code,
                clo_ids=mod.clo_ids or [],
                query=rag_query,
                top_k=3,
                db=db,
            )
        ret = rag_by_module[m_id]
        mod_texts = [q.noi_dung.strip() for q in active_recs if q.noi_dung and q.module_id == m_id]

        n_tn, n_tl = splits[(m_id, b_low)]
        if n_tn > 0:
            gen_jobs.append({
                "mod": mod,
                "bloom": b_low,
                "count": n_tn,
                "q_type": QuestionType.TRAC_NGHIEM,
                "score": 1.0,
                "ret": ret,
                "mod_texts": mod_texts,
            })
        if n_tl > 0:
            essay_type = QuestionType.VAN_DAP if default_q_type == QuestionType.VAN_DAP else QuestionType.TU_LUAN
            gen_jobs.append({
                "mod": mod,
                "bloom": b_low,
                "count": n_tl,
                "q_type": essay_type,
                "score": score_val,
                "ret": ret,
                "mod_texts": mod_texts,
            })

    # Phase 2 (Bounded Concurrent Async Generation with timeout)
    app_cfg = get_app_config()
    max_conc = max(1, int((app_cfg.critic_thresholds or {}).get("limits", {}).get("max_concurrent_generation_tasks", 5) or 5))
    gen_sem = asyncio.Semaphore(max_conc)
    generator = QuestionGeneratorEngine()

    async def _run_gen(job: Dict[str, Any]):
        async with gen_sem:
            ret = job["ret"]
            return await asyncio.wait_for(
                generator.generate_cell_items(
                    module=job["mod"],
                    bloom_level=job["bloom"],
                    target_count=job["count"],
                    question_type=job["q_type"],
                    score_per_question=job["score"],
                    context=ret.context,
                    retrieval_chunks=ret.chunks if ret.has_material else None,
                    all_existing_texts=global_texts,
                    module_existing_texts=job["mod_texts"],
                    existing_fixed_count=existing_fixed_count,
                    total_bank_scope=total_bank_scope,
                ),
                timeout=120.0,
            )

    gen_results = await asyncio.gather(*(_run_gen(job) for job in gen_jobs), return_exceptions=True)

    # Phase 3 (DB Write các câu draft mới sinh)
    created_models: List[Tuple[QuestionModel, List[str]]] = []
    for job, res in zip(gen_jobs, gen_results):
        if isinstance(res, AQBBException):
            raise res
        if isinstance(res, Exception):
            logger.warning("Lỗi sinh bù ô (%s, %s): %s", job["mod"].module_code, job["bloom"], str(res))
            continue

        deduped: List[Dict[str, Any]] = []
        for item in res:
            txt = (item.get("noi_dung") or "").strip()
            if txt and not any(calculate_cosine_similarity(txt, ex) >= 0.80 for ex in global_texts):
                deduped.append(item)
                global_texts.append(txt)
        if not deduped:
            continue

        mod = job["mod"]
        allocated_ids = await QuestionIdAllocator.allocate_ids(
            course_id=course_id,
            ma_kien_thuc=mod.ma_kien_thuc or "C1",
            bloom_level=job["bloom"],
            count=len(deduped),
            db=db,
        )
        for q_code, item in zip(allocated_ids, deduped):
            q_rec = QuestionModel(
                ma=q_code,
                course_id=course_id,
                module_id=mod.module_code,
                clo_ids=[item.get("clo_id")] if item.get("clo_id") else (mod.clo_ids or []),
                bloom=job["bloom"],
                loai=job["q_type"].value,
                noi_dung=item["noi_dung"],
                phuong_an=item.get("phuong_an"),
                dap_an_dung=item.get("dap_an_dung"),
                co_dinh=item.get("co_dinh"),
                loai_cau=item.get("loai_cau"),
                giai_thich=item.get("giai_thich"),
                diem=item.get("diem"),
                huong_dan_cham=item.get("huong_dan_cham"),
                source_refs=job["ret"].source_refs,
                status="draft",
                is_locked=False,
            )
            db.add(q_rec)
            created_models.append((q_rec, mod.clo_ids or []))
        db.flush()

    db.commit()

    # Phase 4 (Bounded Concurrent Critic + Repair)
    total_replenished = 0
    flagged_count = 0
    if created_models:
        all_active_schemas = [
            _model_to_q_schema(q)
            for q in db.query(QuestionModel)
            .filter(QuestionModel.course_id == course_id, QuestionModel.status != "archived")
            .all()
        ]
        critic = CriticPipeline()
        target_pairs = [(_model_to_q_schema(nq), clos, nq) for nq, clos in created_models]
        bloom_map = await critic.bloom_evaluator.evaluate_batch(
            [q_s for q_s, _, _ in target_pairs],
            batch_size=8,
        )

        critic_sem = asyncio.Semaphore(4)

        async def _run_critic(q_s: Question, clos: List[str]):
            async with critic_sem:
                return await asyncio.wait_for(
                    critic.run_critic_and_repair(
                        question=q_s,
                        bank_questions=all_active_schemas,
                        module_clos=clos,
                        initial_bloom=bloom_map.get(q_s.id),
                    ),
                    timeout=60.0,
                )

        critic_results = await asyncio.gather(
            *(_run_critic(q_s, clos) for q_s, clos, _ in target_pairs),
            return_exceptions=True,
        )

        for (_, _, nq), c_res in zip(target_pairs, critic_results):
            if isinstance(c_res, Exception):
                logger.warning("Critic timeout/lỗi khi sinh bù %s: %s", nq.ma, str(c_res))
                nq.status = "flagged"
                flagged_count += 1
                db.add(nq)
                continue
            final_q, rep, is_app = c_res
            save_critic_result_to_db(nq, final_q, rep, db)
            if is_app:
                total_replenished += 1
            else:
                flagged_count += 1
        db.commit()

    return {
        "course_id": course_id,
        "cells_processed": len(cell_deficits),
        "total_approved_replenished": total_replenished,
        "flagged_count": flagged_count,
    }
