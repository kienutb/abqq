"""API routes for Critic Engine & Auto-Repair (Prompt 08, SPEC lines 112-119)."""

import asyncio
from typing import Any, Dict, List, Optional
from fastapi import APIRouter, Depends, status
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.errors import EntityNotFoundException, AQBBException
from app.core.logging import get_logger
from app.models.course import CourseModel
from app.models.matrix import ModuleModel
from app.models.proposal import AuditLogModel
from app.models.question import QuestionModel, CriticReportModel
from app.schemas.question import Question, Option, RubricItem
from app.services.bank.rbac_compat import get_actor_username, require_course_access
from app.services.bank.service import _model_to_q_schema
from app.services.critic.pipeline import CriticPipeline, save_critic_result_to_db
from app.services.critic.structural import validate_question_structure
from app.services.material.embeddings import embed_texts_async, is_faiss_available

logger = get_logger(__name__)

router = APIRouter(prefix="/api/v1/courses/{course_id}/critic", tags=["Quality Critic & Repair"])


def _criterion_passed(obj: Any) -> bool:
    """Đọc trạng thái pass an toàn từ cả khóa 'pass' (chuẩn alias) và 'pass_' (dữ liệu cũ)."""
    if not isinstance(obj, dict):
        return True
    if "pass" in obj:
        return bool(obj["pass"])
    if "pass_" in obj:
        return bool(obj["pass_"])
    return True


class ManualEditRequest(BaseModel):
    """Nội dung giảng viên sửa tay cho câu hỏi bị flagged."""
    noi_dung: Optional[str] = None
    phuong_an: Optional[List[Option]] = None
    dap_an_dung: Optional[str] = None
    giai_thich: Optional[str] = None
    co_dinh: Optional[List[str]] = None
    diem: Optional[float] = None
    huong_dan_cham: Optional[List[RubricItem]] = None


@router.get("/summary", status_code=status.HTTP_200_OK)
def get_critic_summary_endpoint(
    course_id: int,
    db: Session = Depends(get_db),
    actor: Any = Depends(require_course_access(system_roles=("giang_vien", "hoi_dong", "admin"))),
) -> Dict[str, Any]:
    """Tổng hợp tình hình thẩm định chất lượng câu hỏi của học phần."""
    all_questions = db.query(QuestionModel).filter_by(course_id=course_id).all()
    reports = (
        db.query(CriticReportModel)
        .join(QuestionModel, CriticReportModel.question_id == QuestionModel.id)
        .filter(QuestionModel.course_id == course_id, QuestionModel.status != "archived")
        .all()
    )

    total_q = len(all_questions)
    approved_q = sum(1 for q in all_questions if q.status == "approved")
    flagged_q = sum(1 for q in all_questions if q.status == "flagged")
    draft_q = sum(1 for q in all_questions if q.status == "draft")
    repaired_q = sum(1 for q in all_questions if q.status == "repaired")
    archived_q = sum(1 for q in all_questions if q.status == "archived")

    fail_answer = 0
    fail_dup = 0
    fail_bloom = 0
    fail_struct = 0

    for rep in reports:
        if not _criterion_passed(rep.dap_an_hop_ly):
            fail_answer += 1
        if not _criterion_passed(rep.khong_trung):
            fail_dup += 1
        if not _criterion_passed(rep.dung_bloom):
            fail_bloom += 1
        if not _criterion_passed(rep.cau_truc):
            fail_struct += 1

    return {
        "course_id": course_id,
        "total_questions": total_q,
        "approved_count": approved_q,
        "flagged_count": flagged_q,
        "draft_count": draft_q,
        "repaired_count": repaired_q,
        "archived_count": archived_q,
        "criteria_failures": {
            "dap_an_hop_ly": fail_answer,
            "khong_trung": fail_dup,
            "dung_bloom": fail_bloom,
            "cau_truc": fail_struct,
        },
    }


@router.post("/run", status_code=status.HTTP_200_OK)
async def run_critic_batch_endpoint(
    course_id: int,
    question_ids: Optional[List[str]] = None,
    db: Session = Depends(get_db),
    actor: Any = Depends(require_course_access(system_roles=("giang_vien", "admin"))),
) -> Dict[str, Any]:
    """Chạy Critic Pipeline (4 lớp + Auto-Repair), tự động bỏ qua câu đã khóa (is_locked=True) và câu archived."""
    course = db.query(CourseModel).filter_by(id=course_id).first()
    if not course:
        raise EntityNotFoundException("Học phần", str(course_id))

    active_q_models = (
        db.query(QuestionModel)
        .filter(QuestionModel.course_id == course_id, QuestionModel.status != "archived")
        .order_by(QuestionModel.id.asc())
        .all()
    )
    all_schemas = [_model_to_q_schema(qm, db) for qm in active_q_models]

    if question_ids:
        id_set = set(question_ids)
        candidate_targets = [qm for qm in active_q_models if qm.ma in id_set]
    else:
        candidate_targets = [qm for qm in active_q_models if qm.status in {"draft", "repaired", "flagged"}]

    skipped_locked = sum(1 for qm in candidate_targets if qm.is_locked)
    targets = [qm for qm in candidate_targets if not qm.is_locked]

    if not targets:
        return {
            "course_id": course_id,
            "message": "Không có câu hỏi hợp lệ cần thẩm định (hoặc tất cả đã bị khóa/lưu trữ).",
            "total_processed": 0,
            "approved_count": 0,
            "flagged_count": 0,
            "skipped_locked": skipped_locked,
            "details": [],
        }

    modules = {m.module_code: m.clo_ids for m in db.query(ModuleModel).filter_by(course_id=course_id).all()}
    pipeline = CriticPipeline()

    # Batch embedding 1 lần cho toàn bộ câu hỏi active để phát hiện trùng lặp hiệu quả
    precomputed_embeddings: Optional[Dict[str, List[float]]] = None
    if is_faiss_available() and len(all_schemas) >= 2:
        vecs = await embed_texts_async([q.noi_dung for q in all_schemas], task_type="SEMANTIC_SIMILARITY")
        if vecs and len(vecs) == len(all_schemas):
            precomputed_embeddings = {q.id: vec for q, vec in zip(all_schemas, vecs)}

    target_items = [
        (q_model, _model_to_q_schema(q_model, db), modules.get(q_model.module_id, []))
        for q_model in targets
    ]

    gate_passed_schemas: List[Question] = []
    for _, q_schema, clos in target_items:
        s_res = validate_question_structure(q_schema, clos, bank_questions=all_schemas)
        d_res = pipeline.duplicate_detector.evaluate(
            q_schema,
            all_schemas,
            precomputed_embeddings=precomputed_embeddings,
        )
        if s_res.pass_ and d_res.pass_:
            gate_passed_schemas.append(q_schema)

    bloom_map = await pipeline.bloom_evaluator.evaluate_batch(gate_passed_schemas, batch_size=8)

    sem = asyncio.Semaphore(4)

    async def _eval_one(q_schema: Question, clos: List[str]):
        async with sem:
            return await pipeline.run_critic_and_repair(
                question=q_schema,
                bank_questions=all_schemas,
                module_clos=clos,
                initial_bloom=bloom_map.get(q_schema.id),
                precomputed_embeddings=precomputed_embeddings,
            )

    eval_results = await asyncio.gather(
        *(_eval_one(q_schema, clos) for _, q_schema, clos in target_items)
    )

    approved_count = 0
    flagged_count = 0
    results_detail = []

    for (q_model, _, _), (updated_q, final_rep, is_approved) in zip(target_items, eval_results):
        save_critic_result_to_db(q_model, updated_q, final_rep, db)

        if is_approved:
            approved_count += 1
        else:
            flagged_count += 1

        results_detail.append({
            "id": q_model.ma,
            "status": updated_q.status.value,
            "is_all_passed": final_rep.is_all_passed,
            "so_vong_sua": final_rep.so_vong_sua,
        })

    audit = AuditLogModel(
        course_id=course_id,
        entity_type="critic_pipeline",
        entity_id=str(course_id),
        action="run_critic_batch",
        after_state={
            "processed": len(targets),
            "approved": approved_count,
            "flagged": flagged_count,
            "skipped_locked": skipped_locked,
        },
        user_id=get_actor_username(actor, "giang_vien"),
    )
    db.add(audit)
    db.commit()

    return {
        "course_id": course_id,
        "total_processed": len(targets),
        "approved_count": approved_count,
        "flagged_count": flagged_count,
        "skipped_locked": skipped_locked,
        "details": results_detail,
    }


@router.post("/questions/{question_code}/manual-edit", status_code=status.HTTP_200_OK, response_model=Question)
async def manual_edit_and_recritic_endpoint(
    course_id: int,
    question_code: str,
    req: ManualEditRequest,
    db: Session = Depends(get_db),
    actor: Any = Depends(require_course_access(system_roles=("giang_vien", "admin"))),
) -> Question:
    """Giảng viên sửa tay câu hỏi và chạy lại thẩm định Critic."""
    q_model = db.query(QuestionModel).filter_by(course_id=course_id, ma=question_code).first()
    if not q_model:
        raise EntityNotFoundException("Câu hỏi", question_code)

    if q_model.is_locked:
        raise AQBBException(
            code="QUESTION_LOCKED",
            message=f"Câu hỏi {question_code} đã bị khóa, không thể sửa.",
            status_code=409,
            details={"question_ma": question_code},
        )

    if req.noi_dung is not None:
        q_model.noi_dung = req.noi_dung
    if req.phuong_an is not None:
        q_model.phuong_an = [opt.model_dump() for opt in req.phuong_an]
    if req.dap_an_dung is not None:
        q_model.dap_an_dung = req.dap_an_dung.strip().upper()
    if req.giai_thich is not None:
        q_model.giai_thich = req.giai_thich
    if req.co_dinh is not None:
        q_model.co_dinh = [c.strip().upper() for c in req.co_dinh]
    if req.diem is not None:
        q_model.diem = req.diem
    if req.huong_dan_cham is not None:
        q_model.huong_dan_cham = [r.model_dump() for r in req.huong_dan_cham]

    db.commit()
    db.refresh(q_model)

    all_schemas = [
        _model_to_q_schema(qm, db)
        for qm in db.query(QuestionModel)
        .filter(QuestionModel.course_id == course_id, QuestionModel.status != "archived")
        .all()
    ]
    mod = db.query(ModuleModel).filter_by(course_id=course_id, module_code=q_model.module_id).first()
    clos = mod.clo_ids if mod else []

    q_schema = _model_to_q_schema(q_model, db)
    pipeline = CriticPipeline(max_loops=1)
    updated_q, final_rep, _ = await pipeline.run_critic_and_repair(
        question=q_schema,
        bank_questions=all_schemas,
        module_clos=clos,
    )

    save_critic_result_to_db(q_model, updated_q, final_rep, db)
    return _model_to_q_schema(q_model, db)
