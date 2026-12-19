"""API routes for Critic Engine & Auto-Repair (Prompt 08, SPEC lines 112-119)."""

import asyncio
from typing import Any, Dict, List, Optional
from fastapi import APIRouter, Depends, Query, status
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.errors import EntityNotFoundException, AQBBException
from app.core.logging import get_logger
from app.models.course import CourseModel
from app.models.matrix import ModuleModel
from app.models.proposal import AuditLogModel
from app.models.question import QuestionModel, CriticReportModel
from app.schemas.critic import CriticReport
from app.schemas.question import Question, QuestionType, QuestionStatus, Option, RubricItem
from app.services.critic.pipeline import CriticPipeline, save_critic_result_to_db
from app.services.critic.structural import validate_question_structure

logger = get_logger(__name__)

router = APIRouter(prefix="/api/v1/courses/{course_id}/critic", tags=["Quality Critic & Repair"])


def _model_to_schema(q: QuestionModel, db: Session) -> Question:
    rep_model = db.query(CriticReportModel).filter_by(question_id=q.id).first()
    critic_rep = None
    if rep_model:
        critic_rep = CriticReport(
            dap_an_hop_ly=rep_model.dap_an_hop_ly,
            khong_trung=rep_model.khong_trung,
            dung_bloom=rep_model.dung_bloom,
            cau_truc=rep_model.cau_truc,
            so_vong_sua=rep_model.so_vong_sua,
        )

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
        critic=critic_rep,
    )


class ManualEditRequest(BaseModel):
    """Nội dung giảng viên sửa tay cho câu hỏi bị flagged."""
    noi_dung: Optional[str] = None
    phuong_an: Optional[List[Option]] = None
    dap_an_dung: Optional[str] = None
    giai_thich: Optional[str] = None
    diem: Optional[float] = None
    huong_dan_cham: Optional[List[RubricItem]] = None


@router.get("/summary", status_code=status.HTTP_200_OK)
def get_critic_summary_endpoint(course_id: int, db: Session = Depends(get_db)) -> Dict[str, Any]:
    """Tổng hợp tình hình thẩm định chất lượng câu hỏi của học phần."""
    all_questions = db.query(QuestionModel).filter_by(course_id=course_id).all()
    reports = (
        db.query(CriticReportModel)
        .join(QuestionModel, CriticReportModel.question_id == QuestionModel.id)
        .filter(QuestionModel.course_id == course_id)
        .all()
    )

    total_q = len(all_questions)
    approved_q = sum(1 for q in all_questions if q.status == "approved")
    flagged_q = sum(1 for q in all_questions if q.status == "flagged")
    draft_q = sum(1 for q in all_questions if q.status in {"draft", "repaired"})

    fail_answer = 0
    fail_dup = 0
    fail_bloom = 0
    fail_struct = 0

    for rep in reports:
        if not (rep.dap_an_hop_ly or {}).get("pass", True):
            fail_answer += 1
        if not (rep.khong_trung or {}).get("pass", True):
            fail_dup += 1
        if not (rep.dung_bloom or {}).get("pass", True):
            fail_bloom += 1
        if not (rep.cau_truc or {}).get("pass", True):
            fail_struct += 1

    return {
        "course_id": course_id,
        "total_questions": total_q,
        "approved_count": approved_q,
        "flagged_count": flagged_q,
        "draft_count": draft_q,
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
) -> Dict[str, Any]:
    """Chạy toàn bộ Critic Pipeline (4 lớp + Auto-Repair) cho các câu hỏi draft/repaired."""
    course = db.query(CourseModel).filter_by(id=course_id).first()
    if not course:
        raise EntityNotFoundException("Học phần", str(course_id))

    all_q_models = db.query(QuestionModel).filter_by(course_id=course_id).all()
    all_schemas = [_model_to_schema(qm, db) for qm in all_q_models]

    # Lọc danh sách câu cần chạy Critic
    targets: List[QuestionModel] = []
    if question_ids:
        targets = [qm for qm in all_q_models if qm.ma in question_ids]
    else:
        # Mặc định chạy cho các câu chưa approved
        targets = [qm for qm in all_q_models if qm.status in {"draft", "repaired", "flagged"}]

    if not targets:
        return {"message": "Không có câu hỏi nào cần thẩm định.", "total_processed": 0}

    modules = {m.module_code: m.clo_ids for m in db.query(ModuleModel).filter_by(course_id=course_id).all()}
    pipeline = CriticPipeline()

    # Phase 1: Chuẩn bị dữ liệu Pydantic (trên main thread, an toàn SQLAlchemy Session)
    target_items = [
        (q_model, _model_to_schema(q_model, db), modules.get(q_model.module_id, []))
        for q_model in targets
    ]

    # Pre-filter fast-gate 0-token để batch chấm Bloom cho toàn bộ câu đạt cấu trúc/trùng lặp
    gate_passed_schemas: List[Question] = []
    for _, q_schema, clos in target_items:
        s_res = validate_question_structure(q_schema, clos)
        d_res = pipeline.duplicate_detector.evaluate(q_schema, all_schemas)
        if s_res.pass_ and d_res.pass_:
            gate_passed_schemas.append(q_schema)

    bloom_map = await pipeline.bloom_evaluator.evaluate_batch(gate_passed_schemas, batch_size=8)

    # Phase 2: Chạy Critic + Auto-Repair song song có giới hạn concurrency (không đụng DB Session)
    sem = asyncio.Semaphore(4)

    async def _eval_one(q_schema: Question, clos: List[str]):
        async with sem:
            return await pipeline.run_critic_and_repair(
                question=q_schema,
                bank_questions=all_schemas,
                module_clos=clos,
                initial_bloom=bloom_map.get(q_schema.id),
            )

    eval_results = await asyncio.gather(
        *(_eval_one(q_schema, clos) for _, q_schema, clos in target_items)
    )

    # Phase 3: Ghi kết quả vào DB tuần tự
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

    # Ghi audit log
    audit = AuditLogModel(
        course_id=course_id,
        entity_type="critic_pipeline",
        entity_id=str(course_id),
        action="run_critic_batch",
        after_state={"processed": len(targets), "approved": approved_count, "flagged": flagged_count},
        user_id="giang_vien",
    )
    db.add(audit)
    db.commit()

    return {
        "course_id": course_id,
        "total_processed": len(targets),
        "approved_count": approved_count,
        "flagged_count": flagged_count,
        "details": results_detail,
    }


@router.post("/questions/{question_code}/manual-edit", status_code=status.HTTP_200_OK, response_model=Question)
async def manual_edit_and_recritic_endpoint(
    course_id: int,
    question_code: str,
    req: ManualEditRequest,
    db: Session = Depends(get_db),
) -> Question:
    """Giảng viên sửa tay câu hỏi và chạy lại thẩm định Critic."""
    q_model = db.query(QuestionModel).filter_by(course_id=course_id, ma=question_code).first()
    if not q_model:
        raise EntityNotFoundException("Câu hỏi", question_code)

    if q_model.is_locked:
        raise AQBBException(code="QUESTION_LOCKED", message=f"Câu hỏi {question_code} đã bị khóa, không thể sửa.")

    # Cập nhật các trường được truyền vào
    if req.noi_dung is not None:
        q_model.noi_dung = req.noi_dung
    if req.phuong_an is not None:
        q_model.phuong_an = [opt.model_dump() for opt in req.phuong_an]
    if req.dap_an_dung is not None:
        q_model.dap_an_dung = req.dap_an_dung
    if req.giai_thich is not None:
        q_model.giai_thich = req.giai_thich
    if req.diem is not None:
        q_model.diem = req.diem
    if req.huong_dan_cham is not None:
        q_model.huong_dan_cham = [r.model_dump() for r in req.huong_dan_cham]

    db.commit()
    db.refresh(q_model)

    # Chạy lại Critic
    all_schemas = [_model_to_schema(qm, db) for qm in db.query(QuestionModel).filter_by(course_id=course_id).all()]
    mod = db.query(ModuleModel).filter_by(course_id=course_id, module_code=q_model.module_id).first()
    clos = mod.clo_ids if mod else []

    q_schema = _model_to_schema(q_model, db)
    pipeline = CriticPipeline(max_loops=1)
    updated_q, final_rep, is_approved = await pipeline.run_critic_and_repair(
        question=q_schema,
        bank_questions=all_schemas,
        module_clos=clos,
    )

    save_critic_result_to_db(q_model, updated_q, final_rep, db)
    return _model_to_schema(q_model, db)

