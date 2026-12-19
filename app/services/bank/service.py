"""Question Bank management service (Prompt 09, SPEC N6, N7, N14, N21 & AGENTS.md Điều 6)."""

from typing import Any, Dict, List, Optional, Tuple
from sqlalchemy.orm import Session

from app.core.errors import EntityNotFoundException, AQBBException
from app.core.logging import get_logger
from app.models.course import CourseModel
from app.models.matrix import ModuleModel, MatrixModel, ExamConfigModel
from app.models.proposal import AuditLogModel
from app.models.question import QuestionModel, CriticReportModel
from app.schemas.critic import CriticReport
from app.schemas.question import Question, QuestionType, QuestionStatus, Option, RubricItem
from app.services.authoring.generator import QuestionGeneratorEngine
from app.services.critic.pipeline import CriticPipeline, save_critic_result_to_db
from app.services.matrix.calculator import BLOOM_ORDER

logger = get_logger(__name__)


def get_question_by_code(course_id: int, question_code: str, db: Session) -> QuestionModel:
    """Truy xuất câu hỏi theo mã bất biến."""
    q = db.query(QuestionModel).filter_by(course_id=course_id, ma=question_code).first()
    if not q:
        raise EntityNotFoundException("Câu hỏi", question_code)
    return q


def update_question(
    course_id: int,
    question_code: str,
    data: Dict[str, Any],
    db: Session,
    user_id: str = "giang_vien",
) -> QuestionModel:
    """Sửa tay câu hỏi trong ngân hàng (SPEC N21: chặn sửa nếu is_locked = True)."""
    q = get_question_by_code(course_id, question_code, db)
    if q.is_locked:
        raise AQBBException(code="QUESTION_LOCKED", message=f"Câu hỏi {question_code} đã bị khóa, không thể sửa đổi.")

    before_state = {
        "noi_dung": q.noi_dung,
        "dap_an_dung": q.dap_an_dung,
        "bloom": q.bloom,
        "status": q.status,
    }

    if "noi_dung" in data and data["noi_dung"]:
        q.noi_dung = data["noi_dung"]
    if "phuong_an" in data and data["phuong_an"] is not None:
        q.phuong_an = data["phuong_an"]
    if "dap_an_dung" in data and data["dap_an_dung"]:
        q.dap_an_dung = data["dap_an_dung"].strip().upper()
    if "giai_thich" in data:
        q.giai_thich = data["giai_thich"]
    if "diem" in data and data["diem"] is not None:
        q.diem = float(data["diem"])
    if "huong_dan_cham" in data and data["huong_dan_cham"] is not None:
        q.huong_dan_cham = data["huong_dan_cham"]
    if "clo_ids" in data and data["clo_ids"] is not None:
        q.clo_ids = data["clo_ids"]

    # Khi sửa tay nội dung, chuyển trạng thái về draft/repaired để thẩm định lại
    if q.status == "approved":
        q.status = "repaired"

    audit = AuditLogModel(
        course_id=course_id,
        entity_type="question",
        entity_id=question_code,
        action="update_question",
        before_state=before_state,
        after_state={"noi_dung": q.noi_dung, "status": q.status},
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
) -> QuestionModel:
    """Khóa hoặc mở khóa câu hỏi (SPEC N21 & AGENTS.md Điều 6)."""
    q = get_question_by_code(course_id, question_code, db)
    q.is_locked = locked

    audit = AuditLogModel(
        course_id=course_id,
        entity_type="question",
        entity_id=question_code,
        action="lock_question" if locked else "unlock_question",
        after_state={"is_locked": locked},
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
        raise AQBBException(code="QUESTION_LOCKED", message=f"Câu hỏi {question_code} đã bị khóa, không thể lưu trữ.")

    q.status = "archived"

    audit = AuditLogModel(
        course_id=course_id,
        entity_type="question",
        entity_id=question_code,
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
        raise AQBBException(code="INVALID_STATE", message=f"Câu hỏi {question_code} không ở trạng thái lưu trữ.")

    q.status = "draft"

    audit = AuditLogModel(
        course_id=course_id,
        entity_type="question",
        entity_id=question_code,
        action="restore_question",
        after_state={"status": "draft"},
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

    audit = AuditLogModel(
        course_id=course_id,
        entity_type="question",
        entity_id=question_code,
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
        entity_id=question_code,
        action="manual_reject_question",
        after_state={"status": "flagged", "reason": reason},
        user_id=user_id,
    )
    db.add(audit)
    db.commit()
    db.refresh(q)
    return q


def _model_to_q_schema(q: QuestionModel) -> Question:
    """Chuyển đổi từ QuestionModel sang Question schema."""
    return Question(
        id=q.ma,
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
        status=QuestionStatus(q.status),
        is_locked=q.is_locked,
    )


def get_bank_actual_matrix(course_id: int, db: Session) -> Dict[str, Any]:
    """Thống kê ma trận thực tế của ngân hàng (Mục 6 của BM-01) đếm các câu approved (SPEC N7)."""
    bank_mat = db.query(MatrixModel).filter_by(course_id=course_id, matrix_type="bank_matrix").first()
    planned_total = bank_mat.tong_cau if bank_mat else 0

    # SPEC N7: Mục 6 đếm các câu có status = approved
    approved_questions = (
        db.query(QuestionModel)
        .filter_by(course_id=course_id, status="approved")
        .all()
    )

    modules = db.query(ModuleModel).filter_by(course_id=course_id).order_by(ModuleModel.id).all()
    actual_rows: List[Dict[str, Any]] = []

    total_actual = len(approved_questions)
    col_totals: Dict[str, int] = {b: 0 for b in BLOOM_ORDER}

    for mod in modules:
        mod_qs = [q for q in approved_questions if q.module_id == mod.module_code]
        bloom_counts = {b: 0 for b in BLOOM_ORDER}
        for q in mod_qs:
            b = q.bloom.lower()
            if b in bloom_counts:
                bloom_counts[b] += 1
                col_totals[b] += 1

        mod_total = len(mod_qs)
        ti_le = round((mod_total / total_actual * 100.0), 2) if total_actual > 0 else 0.0

        actual_rows.append({
            "module_id": mod.module_code,
            "ten_module": mod.ten,
            "ma_kien_thuc": mod.ma_kien_thuc,
            "clo_ids": mod.clo_ids or [],
            "bloom": bloom_counts,
            "tong": mod_total,
            "ti_le": ti_le,
        })

    return {
        "course_id": course_id,
        "planned_total": planned_total,
        "actual_approved_total": total_actual,
        "completion_rate": round((total_actual / planned_total * 100.0), 2) if planned_total > 0 else 0.0,
        "rows": actual_rows,
        "col_totals": col_totals,
    }


async def replenish_missing_questions(course_id: int, db: Session) -> Dict[str, Any]:
    """Tự động sinh thêm và thẩm định cho các ô chưa đủ số câu approved so với kế hoạch bank_matrix."""
    bank_mat = db.query(MatrixModel).filter_by(course_id=course_id, matrix_type="bank_matrix").first()
    if not bank_mat or not bank_mat.rows:
        raise AQBBException(code="NO_MATRIX", message="Chưa có ma trận ngân hàng để đối chiếu số lượng.")

    config = db.query(ExamConfigModel).filter_by(course_id=course_id).first()
    q_type = QuestionType.TRAC_NGHIEM
    if config and config.hinh_thuc == "tu_luan":
        q_type = QuestionType.TU_LUAN
    elif config and config.hinh_thuc == "van_dap":
        q_type = QuestionType.VAN_DAP

    # Lấy các câu approved hiện có
    approved_recs = db.query(QuestionModel).filter_by(course_id=course_id, status="approved").all()
    approved_map: Dict[Tuple[str, str], int] = {}
    for q in approved_recs:
        key = (q.module_id, q.bloom.lower())
        approved_map[key] = approved_map.get(key, 0) + 1

    modules_dict = {m.module_code: m for m in db.query(ModuleModel).filter_by(course_id=course_id).all()}
    generator = QuestionGeneratorEngine()
    critic = CriticPipeline()

    total_replenished = 0
    cells_replenished = 0

    for row in bank_mat.rows:
        m_id = row.get("module_id")
        mod = modules_dict.get(m_id)
        if not mod:
            continue

        for bloom, planned_cnt in row.get("bloom", {}).items():
            b_low = bloom.lower()
            current_approved = approved_map.get((m_id, b_low), 0)
            deficit = planned_cnt - current_approved

            if deficit > 0:
                cells_replenished += 1
                logger.info("Ô (Module %s, Bloom %s) thiếu %d câu. Đang sinh bù...", m_id, b_low, deficit)
                
                # Sinh bù số câu thiếu
                new_questions = await generator.generate_cell_questions(
                    course_id=course_id,
                    module=mod,
                    bloom_level=b_low,
                    target_count=deficit,
                    question_type=q_type,
                    score_per_question=2.0,
                    db=db,
                )

                # Chạy Critic cho các câu mới sinh
                all_schemas = [
                    _model_to_q_schema(q)
                    for q in db.query(QuestionModel).filter_by(course_id=course_id).all()
                ]

                for nq in new_questions:
                    nq_schema = _model_to_q_schema(nq)
                    final_q, rep, is_app = await critic.run_critic_and_repair(
                        question=nq_schema,
                        bank_questions=all_schemas,
                        module_clos=mod.clo_ids or [],
                    )
                    save_critic_result_to_db(nq, final_q, rep, db)
                    if is_app:
                        total_replenished += 1

    return {
        "course_id": course_id,
        "cells_processed": cells_replenished,
        "total_approved_replenished": total_replenished,
    }

