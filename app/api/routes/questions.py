"""API routes for Question Authoring and Bank Generation (Prompt 07, SPEC N10, N11, N14, N15, N16)."""

import asyncio
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple
from fastapi import APIRouter, Depends, Query, UploadFile, File, Form, status
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.errors import EntityNotFoundException, AQBBException
from app.core.logging import get_logger
from app.models.course import CourseModel
from app.models.material import MaterialModel
from app.models.matrix import ModuleModel, ExamConfigModel, MatrixModel
from app.models.proposal import AuditLogModel
from app.models.question import QuestionModel
from app.schemas.question import (
    DuplicatePair,
    DuplicatesResponse,
    Question,
    QuestionType,
    QuestionUpdate,
)
from app.services.authoring.generator import QuestionGeneratorEngine
from app.services.authoring.id_generator import QuestionIdAllocator
from app.services.authoring.bank_importer import import_bank_questions, recalibrate_matrices_from_bank
from app.services.authoring.schemas import GenerateCellRequest, GenerateBankRequest, GenerateBankResponse
from app.services.bank.rbac_compat import get_actor_username, require_course_access
from app.services.bank.service import (
    _model_to_q_schema,
    compute_tn_tl_cell_splits,
    update_question as bank_update_question,
)
from app.services.critic.duplicate import DuplicateDetector, calculate_cosine_similarity
from app.services.critic.pipeline import CriticPipeline, save_critic_result_to_db
from app.services.critic.structural import is_fixed_option_question
from app.services.ingestion.file_manager import get_max_upload_size_bytes, validate_magic_bytes
from app.services.material.retriever import retrieve
from app.services.matrix.calculator import BLOOM_ORDER

logger = get_logger(__name__)

router = APIRouter(prefix="/api/v1/courses/{course_id}/questions", tags=["Question Authoring"])


@router.get("", status_code=status.HTTP_200_OK, response_model=List[Question])
def list_questions_endpoint(
    course_id: int,
    module_id: Optional[str] = Query(default=None, description="Lọc theo module"),
    bloom: Optional[str] = Query(default=None, description="Lọc theo mức Bloom"),
    status_filter: Optional[str] = Query(default=None, alias="status", description="Lọc theo trạng thái"),
    loai: Optional[str] = Query(default=None, description="Lọc theo loại câu"),
    db: Session = Depends(get_db),
    actor: Any = Depends(require_course_access(system_roles=("giang_vien", "hoi_dong", "admin"))),
) -> List[Question]:
    """Danh sách các câu hỏi trong ngân hàng của học phần (luôn kèm critic)."""
    query = db.query(QuestionModel).filter_by(course_id=course_id)
    if module_id:
        query = query.filter_by(module_id=module_id)
    if bloom:
        query = query.filter_by(bloom=bloom)
    if status_filter:
        query = query.filter_by(status=status_filter)
    if loai:
        query = query.filter_by(loai=loai)

    records = query.order_by(QuestionModel.id.asc()).all()
    return [_model_to_q_schema(r, db) for r in records]


@router.get("/progress", status_code=status.HTTP_200_OK)
def get_matrix_progress_endpoint(
    course_id: int,
    db: Session = Depends(get_db),
    actor: Any = Depends(require_course_access(system_roles=("giang_vien", "hoi_dong", "admin"))),
) -> Dict[str, Any]:
    """Thống kê tiến độ số câu hỏi đã sinh trong ngân hàng so với kế hoạch bank_matrix theo từng ô."""
    bank_rec = db.query(MatrixModel).filter_by(course_id=course_id, matrix_type="bank_matrix").first()
    if not bank_rec:
        raise AQBBException(code="NO_MATRIX", message="Chưa có ma trận ngân hàng cho học phần này.")

    questions = (
        db.query(QuestionModel)
        .filter(QuestionModel.course_id == course_id, QuestionModel.status != "archived")
        .all()
    )

    actual_counts: Dict[str, Dict[str, int]] = {}
    approved_counts: Dict[str, Dict[str, int]] = {}
    for q in questions:
        m_id = q.module_id
        b = q.bloom
        if m_id not in actual_counts:
            actual_counts[m_id] = {bl: 0 for bl in BLOOM_ORDER}
            approved_counts[m_id] = {bl: 0 for bl in BLOOM_ORDER}
        actual_counts[m_id][b] = actual_counts[m_id].get(b, 0) + 1
        if q.status == "approved":
            approved_counts[m_id][b] = approved_counts[m_id].get(b, 0) + 1

    progress_rows = []
    total_planned = bank_rec.tong_cau or 0
    total_actual = len(questions)
    total_actual_approved = sum(1 for q in questions if q.status == "approved")

    for row in (bank_rec.rows or []):
        m_id = row.get("module_id")
        bloom_plan = row.get("bloom", {})
        bloom_actual = actual_counts.get(m_id, {bl: 0 for bl in BLOOM_ORDER})

        row_plan_sum = sum(bloom_plan.values())
        row_actual_sum = sum(bloom_actual.values())

        progress_rows.append({
            "module_id": m_id,
            "clo_ids": row.get("clo_ids", []),
            "planned": bloom_plan,
            "actual": bloom_actual,
            "approved": approved_counts.get(m_id, {bl: 0 for bl in BLOOM_ORDER}),
            "total_planned": row_plan_sum,
            "total_actual": row_actual_sum,
            "is_complete": row_actual_sum >= row_plan_sum,
        })

    return {
        "course_id": course_id,
        "total_planned": total_planned,
        "total_actual": total_actual,
        "total_actual_approved": total_actual_approved,
        "completion_rate": round((total_actual / total_planned * 100), 2) if total_planned > 0 else 0.0,
        "rows": progress_rows,
    }


@router.get("/duplicates", status_code=status.HTTP_200_OK, response_model=DuplicatesResponse)
async def get_duplicate_questions_endpoint(
    course_id: int,
    threshold: float = Query(default=0.85, ge=0.0, le=1.0, description="Ngưỡng tương đồng cosine"),
    db: Session = Depends(get_db),
    actor: Any = Depends(require_course_access(system_roles=("giang_vien", "hoi_dong", "admin"))),
) -> DuplicatesResponse:
    """Liệt kê các cặp câu hỏi nghi ngờ trùng lặp trong ngân hàng (loại trừ câu archived)."""
    course = db.query(CourseModel).filter_by(id=course_id).first()
    if not course:
        raise EntityNotFoundException("Học phần", str(course_id))

    active_questions = (
        db.query(QuestionModel)
        .filter(QuestionModel.course_id == course_id, QuestionModel.status != "archived")
        .order_by(QuestionModel.id.asc())
        .all()
    )

    detector = DuplicateDetector(threshold=threshold)
    raw_pairs = await detector.find_duplicate_pairs_async(active_questions)
    pairs = [
        DuplicatePair(
            ma_a=p["q1"].ma,
            ma_b=p["q2"].ma,
            similarity=round(float(p["similarity"]), 4),
        )
        for p in raw_pairs
    ]
    return DuplicatesResponse(pairs=pairs)


@router.get("/{question_id}", status_code=status.HTTP_200_OK, response_model=Question)
def get_question_detail_endpoint(
    course_id: int,
    question_id: str,
    db: Session = Depends(get_db),
    actor: Any = Depends(require_course_access(system_roles=("giang_vien", "hoi_dong", "admin"))),
) -> Question:
    """Lấy thông tin chi tiết một câu hỏi theo ID số hoặc mã (e.g. C1-1-001)."""
    q = None
    if question_id.isdigit():
        q = db.query(QuestionModel).filter_by(course_id=course_id, id=int(question_id)).first()
    if not q:
        q = db.query(QuestionModel).filter_by(course_id=course_id, ma=question_id).first()
    if not q:
        raise EntityNotFoundException("Câu hỏi", question_id)
    return _model_to_q_schema(q, db)


@router.put("/{question_id}", status_code=status.HTTP_200_OK, response_model=Question)
def update_question_endpoint(
    course_id: int,
    question_id: str,
    update_data: QuestionUpdate,
    db: Session = Depends(get_db),
    actor: Any = Depends(require_course_access(system_roles=("giang_vien", "admin"))),
) -> Question:
    """Sửa trực tiếp câu hỏi (dùng chung service bank.update_question: kiểm tra khóa 409, cấm gán approved trực tiếp, check N10/N11/N15/N16)."""
    q = None
    if question_id.isdigit():
        q = db.query(QuestionModel).filter_by(course_id=course_id, id=int(question_id)).first()
    if not q:
        q = db.query(QuestionModel).filter_by(course_id=course_id, ma=question_id).first()
    if not q:
        raise EntityNotFoundException("Câu hỏi", question_id)

    updated = bank_update_question(
        course_id=course_id,
        question_code=q.ma,
        data=update_data.model_dump(exclude_unset=True),
        db=db,
        user_id=get_actor_username(actor, "giang_vien"),
    )
    return _model_to_q_schema(updated, db)


@router.post("/generate-cell", status_code=status.HTTP_201_CREATED, response_model=List[Question])
async def generate_cell_endpoint(
    course_id: int,
    req: GenerateCellRequest,
    db: Session = Depends(get_db),
    actor: Any = Depends(require_course_access(system_roles=("giang_vien", "admin"))),
) -> List[Question]:
    """Sinh câu hỏi cho một ô ma trận cụ thể (Module × Bloom) ở trạng thái draft."""
    course = db.query(CourseModel).filter_by(id=course_id).first()
    if not course:
        raise EntityNotFoundException("Học phần", str(course_id))

    module = db.query(ModuleModel).filter_by(course_id=course_id, module_code=req.module_id).first()
    if not module:
        raise EntityNotFoundException("Module", req.module_id)

    q_type = req.question_type
    config = db.query(ExamConfigModel).filter_by(course_id=course_id).first()
    score_val = req.score_per_question
    if score_val is None:
        score_val = 2.0
        if config:
            if config.hinh_thuc == "tu_luan":
                tl_cfg = config.tu_luan or {}
                score_val = float(tl_cfg.get("diem_moi_cau", 2.0))
            elif config.hinh_thuc == "van_dap":
                vd_cfg = config.van_dap or {}
                so_phieu = max(1, int(vd_cfg.get("so_cau_moi_phieu") or vd_cfg.get("so_cau_hoi") or 2))
                score_val = round(float(config.thang_diem or 10.0) / so_phieu, 2)
            elif config.hinh_thuc == "tn_ket_hop_tl":
                tl_cfg = config.tu_luan or {}
                score_val = float(tl_cfg.get("diem_moi_cau", 2.0))

    if not q_type:
        if config and config.hinh_thuc == "tu_luan":
            q_type = QuestionType.TU_LUAN
        elif config and config.hinh_thuc == "van_dap":
            q_type = QuestionType.VAN_DAP
        else:
            q_type = QuestionType.TRAC_NGHIEM

    count = req.count
    if count is None or count <= 0:
        bank_mat = db.query(MatrixModel).filter_by(course_id=course_id, matrix_type="bank_matrix").first()
        if bank_mat and bank_mat.rows:
            for r in bank_mat.rows:
                if r.get("module_id") == req.module_id:
                    count = r.get("bloom", {}).get(req.bloom_level, 5)
                    break
        count = count or 5

    engine = QuestionGeneratorEngine()
    created = await engine.generate_cell_questions(
        course_id=course_id,
        module=module,
        bloom_level=req.bloom_level,
        target_count=count,
        question_type=q_type,
        score_per_question=score_val,
        source_mode=req.source_mode,
        db=db,
    )

    audit = AuditLogModel(
        course_id=course_id,
        entity_type="question",
        entity_id=str(course_id),
        action="generate_cell_questions",
        after_state={"module_id": req.module_id, "bloom": req.bloom_level, "generated": len(created), "source_mode": req.source_mode},
        user_id=get_actor_username(actor, "giang_vien"),
    )
    db.add(audit)
    db.commit()

    return [_model_to_q_schema(q, db) for q in created]


@router.post("/generate-bank", status_code=status.HTTP_200_OK, response_model=GenerateBankResponse)
async def generate_entire_bank_endpoint(
    course_id: int,
    req: Optional[GenerateBankRequest] = None,
    db: Session = Depends(get_db),
    actor: Any = Depends(require_course_access(system_roles=("giang_vien", "admin"))),
) -> GenerateBankResponse:
    """Sinh toàn bộ ngân hàng câu hỏi theo ma trận: không xóa vật lý, lưu draft và chạy qua CriticPipeline."""
    course = db.query(CourseModel).filter_by(id=course_id).first()
    if not course:
        raise EntityNotFoundException("Học phần", str(course_id))

    source_mode = req.source_mode if req else "auto"
    archive_existing_drafts = bool(req.archive_existing_drafts) if req else False
    run_critic = bool(req.run_critic) if req else True

    if source_mode == "materials_only":
        mat_count = db.query(MaterialModel).filter_by(course_id=course_id).count()
        if mat_count == 0:
            raise AQBBException(
                code="NO_REFERENCE_MATERIAL",
                message="Bạn đang chọn chế độ 'Chỉ lấy từ TÀI LIỆU TẢI LÊN', nhưng học phần chưa có tài liệu tham khảo nào. Vui lòng tải lên Bài giảng / Giáo trình / Tài liệu ở Tab 1 trước.",
            )

    bank_rec = db.query(MatrixModel).filter_by(course_id=course_id, matrix_type="bank_matrix").first()
    if not bank_rec or not bank_rec.rows:
        raise AQBBException(code="NO_BANK_MATRIX", message="Chưa có ma trận ngân hàng để sinh câu hỏi.")

    config = db.query(ExamConfigModel).filter_by(course_id=course_id).first()
    hinh_thuc = config.hinh_thuc if config else "trac_nghiem"
    default_type = QuestionType.TRAC_NGHIEM
    score_val = 2.0
    if hinh_thuc == "tu_luan":
        default_type = QuestionType.TU_LUAN
        score_val = float((config.tu_luan or {}).get("diem_moi_cau", 2.0))
    elif hinh_thuc == "van_dap":
        default_type = QuestionType.VAN_DAP
        vd_cfg = config.van_dap or {}
        so_phieu = max(1, int(vd_cfg.get("so_cau_moi_phieu") or vd_cfg.get("so_cau_hoi") or 2))
        score_val = round(float(config.thang_diem or 10.0) / so_phieu, 2)
    elif hinh_thuc == "tn_ket_hop_tl":
        score_val = float((config.tu_luan or {}).get("diem_moi_cau", 2.0))

    # 1. Không xóa vật lý câu hỏi cũ (AGENTS.md §6). Nếu archive_existing_drafts=True -> lưu trữ mềm các draft/repaired/flagged chưa khóa.
    if archive_existing_drafts:
        drafts_to_archive = (
            db.query(QuestionModel)
            .filter(
                QuestionModel.course_id == course_id,
                QuestionModel.is_locked == False,
                QuestionModel.status.in_(["draft", "repaired", "flagged"]),
            )
            .all()
        )
        for q_old in drafts_to_archive:
            q_old.status = "archived"
        db.commit()

    modules = {m.module_code: m for m in db.query(ModuleModel).filter_by(course_id=course_id).all()}
    engine = QuestionGeneratorEngine()

    total_requested = 0
    total_generated = 0
    cells_processed = 0
    errors: List[str] = []
    warnings: List[str] = []
    valid_module_ids = set()

    # 2. Phase 1 (DB Read): Thu thập câu hiện có (không tính archived) và tính số lượng thiếu từng ô
    active_recs = (
        db.query(QuestionModel)
        .filter(QuestionModel.course_id == course_id, QuestionModel.status != "archived")
        .all()
    )
    global_bank_texts: List[str] = [q.noi_dung.strip() for q in active_recs if q.noi_dung]
    existing_fixed_count = sum(1 for q in active_recs if is_fixed_option_question(q))
    total_bank_scope = max(int(bank_rec.tong_cau or 0), len(active_recs))

    existing_by_cell: Dict[Tuple[str, str], int] = {}
    existing_tn_by_cell: Dict[Tuple[str, str], int] = {}
    existing_tl_by_cell: Dict[Tuple[str, str], int] = {}
    for q in active_recs:
        key = (q.module_id, q.bloom.lower())
        existing_by_cell[key] = existing_by_cell.get(key, 0) + 1
        if q.loai == "trac_nghiem":
            existing_tn_by_cell[key] = existing_tn_by_cell.get(key, 0) + 1
        else:
            existing_tl_by_cell[key] = existing_tl_by_cell.get(key, 0) + 1

    cell_deficits: List[Tuple[str, str, int]] = []
    for row in bank_rec.rows:
        m_id = row.get("module_id")
        mod = modules.get(m_id)
        if not mod:
            continue
        valid_module_ids.add(m_id)

        for bloom in BLOOM_ORDER:
            planned_count = int(row.get("bloom", {}).get(bloom, 0))
            if planned_count <= 0:
                continue
            total_requested += planned_count
            cells_processed += 1

            existing_cnt = existing_by_cell.get((m_id, bloom), 0)
            need_count = max(0, planned_count - existing_cnt)
            if need_count > 0:
                cell_deficits.append((m_id, bloom, need_count))

    splits = compute_tn_tl_cell_splits(
        cell_deficits,
        config,
        existing_tn_by_cell=existing_tn_by_cell,
        existing_tl_by_cell=existing_tl_by_cell,
    )

    rag_by_module: Dict[str, Any] = {}
    is_strict = (source_mode == "materials_only")
    cell_jobs: List[Dict[str, Any]] = []

    for m_id, bloom, need_count in cell_deficits:
        mod = modules[m_id]
        if m_id not in rag_by_module:
            rag_query = f"{mod.ten or ''} {mod.noi_dung or ''}".strip()
            retrieval_res = retrieve(
                course_id=course_id,
                module_id=mod.module_code,
                clo_ids=mod.clo_ids or [],
                query=rag_query,
                top_k=3,
                db=db,
            )
            if is_strict and (not retrieval_res.has_material or not retrieval_res.chunks):
                raise AQBBException(
                    code="NO_REFERENCE_MATERIAL",
                    message=f"Học phần chưa có tài liệu tham khảo nào phù hợp với {mod.module_code} ({mod.ten}). Bạn đã chọn chế độ 'Chỉ lấy từ tài liệu tải lên'. Vui lòng tải lên Bài giảng / Giáo trình hoặc chọn 'Tự động sinh kết hợp'.",
                )
            rag_by_module[m_id] = retrieval_res

        mod_existing_texts = [q.noi_dung.strip() for q in active_recs if q.noi_dung and q.module_id == m_id]
        n_tn, n_tl = splits[(m_id, bloom)]
        if n_tn > 0:
            cell_jobs.append({
                "cell_idx": len(cell_jobs),
                "mod": mod,
                "bloom": bloom,
                "need_count": n_tn,
                "question_type": QuestionType.TRAC_NGHIEM,
                "score_val": 1.0,
                "retrieval_res": rag_by_module[m_id],
                "mod_existing_texts": mod_existing_texts,
            })
        if n_tl > 0:
            essay_type = QuestionType.VAN_DAP if default_type == QuestionType.VAN_DAP else QuestionType.TU_LUAN
            cell_jobs.append({
                "cell_idx": len(cell_jobs),
                "mod": mod,
                "bloom": bloom,
                "need_count": n_tl,
                "question_type": essay_type,
                "score_val": score_val,
                "retrieval_res": rag_by_module[m_id],
                "mod_existing_texts": mod_existing_texts,
            })

    # 3. Phase 2 (Pure Async LLM Calls)
    async def _run_cell_job(job: Dict[str, Any]):
        ret = job["retrieval_res"]
        return await engine.generate_cell_items(
            module=job["mod"],
            bloom_level=job["bloom"],
            target_count=job["need_count"],
            question_type=job["question_type"],
            score_per_question=job["score_val"],
            context=ret.context,
            retrieval_chunks=ret.chunks if ret.has_material else None,
            all_existing_texts=global_bank_texts,
            module_existing_texts=job["mod_existing_texts"],
            strict_materials_only=is_strict,
            base_start_index=job["cell_idx"] * 50,
            existing_fixed_count=existing_fixed_count,
            total_bank_scope=total_bank_scope,
        )

    batch_results = await asyncio.gather(
        *(_run_cell_job(job) for job in cell_jobs),
        return_exceptions=True,
    )

    # Nếu toàn bộ tác vụ thất bại với LLM_UNAVAILABLE (503) -> nâng lỗi 503 rõ ràng
    first_aqbb_503 = next(
        (res for res in batch_results if isinstance(res, AQBBException) and res.status_code == 503),
        None,
    )
    if first_aqbb_503 is not None and not any(isinstance(res, list) and len(res) > 0 for res in batch_results):
        raise first_aqbb_503

    # 4. Phase 3 (DB Write tuần tự với status="draft")
    newly_created_models: List[Tuple[QuestionModel, List[str]]] = []
    for job, res_items in zip(cell_jobs, batch_results):
        mod = job["mod"]
        bloom = job["bloom"]
        need_count = job["need_count"]
        q_type = job["question_type"]
        ret = job["retrieval_res"]

        if isinstance(res_items, Exception):
            err_msg = f"Ô (Module {mod.module_code}, Mức {bloom}): {str(res_items)}"
            logger.error(err_msg)
            errors.append(err_msg)
            continue

        deduped_items: List[Dict[str, Any]] = []
        for item in res_items:
            txt = item.get("noi_dung", "").strip()
            if not any(calculate_cosine_similarity(txt, ex) >= 0.80 for ex in global_bank_texts):
                deduped_items.append(item)
                global_bank_texts.append(txt)

        if len(deduped_items) < need_count:
            shortage = need_count - len(deduped_items)
            try:
                replenished = await engine.generate_cell_items(
                    module=mod,
                    bloom_level=bloom,
                    target_count=shortage,
                    question_type=q_type,
                    score_per_question=job["score_val"],
                    context=ret.context,
                    retrieval_chunks=ret.chunks if ret.has_material else None,
                    all_existing_texts=global_bank_texts,
                    module_existing_texts=[x.get("noi_dung", "") for x in deduped_items],
                    strict_materials_only=is_strict,
                    base_start_index=(job["cell_idx"] + 1) * 500,
                    existing_fixed_count=existing_fixed_count,
                    total_bank_scope=total_bank_scope,
                )
                for item in replenished:
                    txt = item.get("noi_dung", "").strip()
                    if not any(calculate_cosine_similarity(txt, ex) >= 0.80 for ex in global_bank_texts):
                        deduped_items.append(item)
                        global_bank_texts.append(txt)
                        if len(deduped_items) >= need_count:
                            break
            except Exception as rep_err:
                logger.warning("Lỗi bù trùng chéo ô (%s, %s): %s", mod.module_code, bloom, str(rep_err))

        final_cell_items = deduped_items[:need_count]
        if not final_cell_items:
            continue

        allocated_ids = await QuestionIdAllocator.allocate_ids(
            course_id=course_id,
            ma_kien_thuc=mod.ma_kien_thuc or "C1",
            bloom_level=bloom,
            count=len(final_cell_items),
            db=db,
        )
        for q_code, item in zip(allocated_ids, final_cell_items):
            q_rec = QuestionModel(
                ma=q_code,
                course_id=course_id,
                module_id=mod.module_code,
                clo_ids=[item.get("clo_id")] if item.get("clo_id") else (mod.clo_ids or []),
                bloom=bloom,
                loai=q_type.value,
                noi_dung=item["noi_dung"],
                phuong_an=item.get("phuong_an"),
                dap_an_dung=item.get("dap_an_dung"),
                co_dinh=item.get("co_dinh"),
                loai_cau=item.get("loai_cau"),
                giai_thich=item.get("giai_thich"),
                diem=item.get("diem"),
                huong_dan_cham=item.get("huong_dan_cham"),
                source_refs=ret.source_refs,
                status="draft",
                is_locked=False,
            )
            db.add(q_rec)
            newly_created_models.append((q_rec, mod.clo_ids or []))
        db.flush()
        total_generated += len(final_cell_items)

    db.commit()

    # 5. Phase 4 (Chạy CriticPipeline cho các câu mới sinh nếu run_critic=True)
    if run_critic and newly_created_models:
        all_active_schemas = [
            _model_to_q_schema(q, db)
            for q in db.query(QuestionModel)
            .filter(QuestionModel.course_id == course_id, QuestionModel.status != "archived")
            .all()
        ]
        pipeline = CriticPipeline()
        target_pairs = [(_model_to_q_schema(qm, db), clos, qm) for qm, clos in newly_created_models]
        bloom_map = await pipeline.bloom_evaluator.evaluate_batch(
            [qs for qs, _, _ in target_pairs],
            batch_size=8,
        )

        critic_sem = asyncio.Semaphore(4)

        async def _eval_one(q_s: Question, clos: List[str]):
            async with critic_sem:
                return await pipeline.run_critic_and_repair(
                    question=q_s,
                    bank_questions=all_active_schemas,
                    module_clos=clos,
                    initial_bloom=bloom_map.get(q_s.id),
                )

        critic_results = await asyncio.gather(
            *(_eval_one(q_s, clos) for q_s, clos, _ in target_pairs),
            return_exceptions=True,
        )
        for (_, _, qm), cres in zip(target_pairs, critic_results):
            if isinstance(cres, Exception):
                warnings.append(f"Câu {qm.ma}: lỗi thẩm định Critic ({str(cres)}).")
                continue
            updated_q, final_rep, _ = cres
            save_critic_result_to_db(qm, updated_q, final_rep, db)

    # Đối soát số lượng và câu khóa ngoài ma trận
    if valid_module_ids:
        orphan_locked = db.query(QuestionModel).filter(
            QuestionModel.course_id == course_id,
            QuestionModel.is_locked == True,
            QuestionModel.status != "archived",
            ~QuestionModel.module_id.in_(valid_module_ids),
        ).all()
        if orphan_locked:
            warn_msg = f"Có {len(orphan_locked)} câu hỏi đã khóa thuộc các module cũ không còn nằm trong ma trận ({set(q.module_id for q in orphan_locked)})."
            logger.warning(warn_msg)
            warnings.append(warn_msg)

    all_after = db.query(QuestionModel).filter_by(course_id=course_id).all()
    status_summary: Dict[str, int] = {"draft": 0, "repaired": 0, "approved": 0, "flagged": 0, "archived": 0}
    for q in all_after:
        status_summary[q.status] = status_summary.get(q.status, 0) + 1

    audit = AuditLogModel(
        course_id=course_id,
        entity_type="question_bank",
        entity_id=str(course_id),
        action="generate_entire_bank",
        after_state={
            "requested": total_requested,
            "generated": total_generated,
            "cells": cells_processed,
            "run_critic": run_critic,
            "status_summary": status_summary,
        },
        user_id=get_actor_username(actor, "giang_vien"),
    )
    db.add(audit)
    db.commit()

    return GenerateBankResponse(
        course_id=course_id,
        total_requested=total_requested,
        total_generated=total_generated,
        generated_count=total_generated,
        cells_processed=cells_processed,
        status_summary=status_summary,
        warnings=warnings,
        errors=errors,
    )


@router.post("/upload", status_code=status.HTTP_200_OK)
async def upload_question_bank_endpoint(
    course_id: int,
    file: UploadFile = File(..., description="Tệp câu hỏi Word (.docx), Excel (.xlsx), CSV, JSON hoặc TXT"),
    replace_existing: bool = Form(default=True, description="Lưu trữ câu hỏi chưa khóa hiện tại trước khi nạp mới"),
    db: Session = Depends(get_db),
    actor: Any = Depends(require_course_access(system_roles=("giang_vien", "admin"))),
) -> Dict[str, Any]:
    """Tải lên ngân hàng câu hỏi có sẵn từ file (tối đa 30MB) và tự động hiệu chỉnh lại ma trận."""
    if not file.filename:
        raise AQBBException(code="INVALID_FILE", message="Tệp tải lên không hợp lệ.")

    max_size = get_max_upload_size_bytes()
    total_bytes = 0
    chunks_buf: List[bytes] = []
    while True:
        chunk = await file.read(1024 * 1024)
        if not chunk:
            break
        total_bytes += len(chunk)
        if total_bytes > max_size:
            raise AQBBException(
                code="FILE_TOO_LARGE",
                message=f"Kích thước tệp vượt quá giới hạn cho phép (tối đa {max_size // (1024 * 1024)}MB).",
            )
        chunks_buf.append(chunk)

    if total_bytes == 0:
        raise AQBBException(code="EMPTY_FILE", message="Tệp tải lên rỗng.")

    file_bytes = b"".join(chunks_buf)
    ext = Path(file.filename).suffix.lower()
    if ext in {".docx", ".xlsx"}:
        validate_magic_bytes(file_bytes[:64], ext)

    logger.info("Bắt đầu nạp ngân hàng câu hỏi từ tệp %s cho học phần %d...", file.filename, course_id)
    return import_bank_questions(
        course_id=course_id,
        filename=file.filename,
        file_bytes=file_bytes,
        replace_existing=replace_existing,
        db=db,
        user_id=get_actor_username(actor, "giang_vien"),
    )


@router.post("/recalibrate-matrices", status_code=status.HTTP_200_OK)
def recalibrate_matrices_endpoint(
    course_id: int,
    db: Session = Depends(get_db),
    actor: Any = Depends(require_course_access(system_roles=("giang_vien", "admin"))),
) -> Dict[str, Any]:
    """Hiệu chỉnh lại các ma trận (bank_matrix và exam_matrix) theo ngân hàng câu hỏi hiện có trong CSDL."""
    logger.info("Yêu cầu hiệu chỉnh lại ma trận theo ngân hàng câu hỏi cho học phần %d...", course_id)
    return recalibrate_matrices_from_bank(course_id=course_id, db=db)
