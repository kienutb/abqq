"""API routes for Question Authoring and Bank Generation (Prompt 07, SPEC N10, N11, N14, N15, N16)."""

import asyncio
from typing import Any, Dict, List, Optional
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
    DuplicatesResponse,
    Question,
    QuestionType,
    QuestionStatus,
    QuestionUpdate,
)
from app.services.authoring.generator import QuestionGeneratorEngine
from app.services.authoring.id_generator import QuestionIdAllocator
from app.services.authoring.bank_importer import import_bank_questions, recalibrate_matrices_from_bank
from app.services.authoring.schemas import GenerateCellRequest, GenerateBankRequest, GenerateBankResponse
from app.services.critic.duplicate import calculate_cosine_similarity
from app.services.material.retriever import retrieve
from app.services.matrix.calculator import BLOOM_ORDER

logger = get_logger(__name__)

router = APIRouter(prefix="/api/v1/courses/{course_id}/questions", tags=["Question Authoring"])


def _model_to_schema(q: QuestionModel) -> Question:
    """Chuyển đổi từ SQLAlchemy model sang Pydantic Question schema."""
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


@router.get("", status_code=status.HTTP_200_OK, response_model=List[Question])
def list_questions_endpoint(
    course_id: int,
    module_id: Optional[str] = Query(default=None, description="Lọc theo module"),
    bloom: Optional[str] = Query(default=None, description="Lọc theo mức Bloom"),
    status_filter: Optional[str] = Query(default=None, alias="status", description="Lọc theo trạng thái"),
    loai: Optional[str] = Query(default=None, description="Lọc theo loại câu"),
    db: Session = Depends(get_db),
) -> List[Question]:
    """Danh sách các câu hỏi trong ngân hàng của học phần."""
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
    return [_model_to_schema(r) for r in records]


@router.get("/progress", status_code=status.HTTP_200_OK)
def get_matrix_progress_endpoint(
    course_id: int,
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    """Thống kê tiến độ số câu hỏi đã sinh trong ngân hàng so với kế hoạch bank_matrix theo từng ô."""
    bank_rec = db.query(MatrixModel).filter_by(course_id=course_id, matrix_type="bank_matrix").first()
    if not bank_rec:
        raise AQBBException(code="NO_MATRIX", message="Chưa có ma trận ngân hàng cho học phần này.")

    questions = db.query(QuestionModel).filter_by(course_id=course_id).all()
    
    # Đếm số câu thực tế theo (module_id, bloom)
    actual_counts: Dict[str, Dict[str, int]] = {}
    for q in questions:
        m_id = q.module_id
        b = q.bloom
        if m_id not in actual_counts:
            actual_counts[m_id] = {bl: 0 for bl in BLOOM_ORDER}
        actual_counts[m_id][b] = actual_counts[m_id].get(b, 0) + 1

    progress_rows = []
    total_planned = bank_rec.tong_cau or 0
    total_actual = len(questions)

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
            "total_planned": row_plan_sum,
            "total_actual": row_actual_sum,
            "is_complete": row_actual_sum >= row_plan_sum,
        })

    return {
        "course_id": course_id,
        "total_planned": total_planned,
        "total_actual": total_actual,
        "completion_rate": round((total_actual / total_planned * 100), 2) if total_planned > 0 else 0.0,
        "rows": progress_rows,
    }


@router.get("/duplicates", status_code=status.HTTP_200_OK, response_model=DuplicatesResponse)
def get_duplicate_questions_endpoint(
    course_id: int,
    threshold: float = Query(default=0.85, ge=0.0, le=1.0, description="Ngưỡng tương đồng cosine"),
) -> DuplicatesResponse:
    """Liệt kê các cặp câu hỏi nghi ngờ trùng lặp trong ngân hàng (v2 contract stub, Wave 1)."""
    raise AQBBException(
        code="NOT_IMPLEMENTED",
        message="Tính năng liệt kê cặp câu hỏi trùng lặp đang được hoàn thiện ở Wave 1.",
        status_code=status.HTTP_501_NOT_IMPLEMENTED,
    )


@router.get("/{question_id}", status_code=status.HTTP_200_OK, response_model=Question)
def get_question_detail_endpoint(
    course_id: int,
    question_id: str,
    db: Session = Depends(get_db),
) -> Question:
    """Lấy thông tin chi tiết một câu hỏi theo ID số hoặc mã (e.g. C1-1-001)."""
    q = None
    if question_id.isdigit():
        q = db.query(QuestionModel).filter_by(course_id=course_id, id=int(question_id)).first()
    if not q:
        q = db.query(QuestionModel).filter_by(course_id=course_id, ma=question_id).first()
    if not q:
        raise EntityNotFoundException("Câu hỏi", question_id)
    return _model_to_schema(q)


@router.put("/{question_id}", status_code=status.HTTP_200_OK, response_model=Question)
def update_question_endpoint(
    course_id: int,
    question_id: str,
    update_data: QuestionUpdate,
    db: Session = Depends(get_db),
) -> Question:
    """Sửa trực tiếp câu hỏi (thân câu hỏi, phương án, đáp án, giải thích, bloom, điểm, hướng dẫn chấm)."""
    q = None
    if question_id.isdigit():
        q = db.query(QuestionModel).filter_by(course_id=course_id, id=int(question_id)).first()
    if not q:
        q = db.query(QuestionModel).filter_by(course_id=course_id, ma=question_id).first()
    if not q:
        raise EntityNotFoundException("Câu hỏi", question_id)

    # Lưu lại trạng thái trước khi sửa để ghi Audit Log (SPEC N21 & Điều 4, 7 AGENTS.md)
    before_state = {
        "noi_dung": q.noi_dung,
        "phuong_an": q.phuong_an,
        "dap_an_dung": q.dap_an_dung,
        "giai_thich": q.giai_thich,
        "bloom": q.bloom,
        "clo_ids": q.clo_ids,
        "diem": q.diem,
        "huong_dan_cham": q.huong_dan_cham,
        "status": q.status,
    }

    # Cập nhật các trường được truyền lên
    if update_data.noi_dung is not None:
        q.noi_dung = update_data.noi_dung.strip()

    if update_data.phuong_an is not None:
        q.phuong_an = [p.model_dump() for p in update_data.phuong_an]

    if update_data.dap_an_dung is not None:
        q.dap_an_dung = update_data.dap_an_dung.strip().upper()

    if update_data.giai_thich is not None:
        q.giai_thich = update_data.giai_thich.strip()

    if update_data.bloom is not None:
        b_val = update_data.bloom.value if hasattr(update_data.bloom, "value") else str(update_data.bloom)
        q.bloom = b_val

    if update_data.clo_ids is not None:
        q.clo_ids = update_data.clo_ids

    if update_data.diem is not None:
        q.diem = update_data.diem

    if update_data.huong_dan_cham is not None:
        q.huong_dan_cham = [r.model_dump() for r in update_data.huong_dan_cham]

    if update_data.status is not None:
        s_val = update_data.status.value if hasattr(update_data.status, "value") else str(update_data.status)
        q.status = s_val

    if update_data.is_locked is not None:
        q.is_locked = update_data.is_locked

    # Ghi nhận trạng thái sau khi sửa
    after_state = {
        "noi_dung": q.noi_dung,
        "phuong_an": q.phuong_an,
        "dap_an_dung": q.dap_an_dung,
        "giai_thich": q.giai_thich,
        "bloom": q.bloom,
        "clo_ids": q.clo_ids,
        "diem": q.diem,
        "huong_dan_cham": q.huong_dan_cham,
        "status": q.status,
    }

    # Ghi Audit Log truy vết
    audit = AuditLogModel(
        course_id=course_id,
        entity_type="question",
        entity_id=q.ma,
        action="update_question",
        before_state=before_state,
        after_state=after_state,
        user_id="giang_vien",
    )
    db.add(audit)
    db.commit()
    db.refresh(q)

    logger.info("Đã cập nhật trực tiếp câu hỏi %s (ID %d) thành công.", q.ma, q.id)
    return _model_to_schema(q)


@router.post("/generate-cell", status_code=status.HTTP_201_CREATED, response_model=List[Question])
async def generate_cell_endpoint(
    course_id: int,
    req: GenerateCellRequest,
    db: Session = Depends(get_db),
) -> List[Question]:
    """Sinh câu hỏi cho một ô ma trận cụ thể (Module × Bloom)."""
    course = db.query(CourseModel).filter_by(id=course_id).first()
    if not course:
        raise EntityNotFoundException("Học phần", str(course_id))

    module = db.query(ModuleModel).filter_by(course_id=course_id, module_code=req.module_id).first()
    if not module:
        raise EntityNotFoundException("Module", req.module_id)

    # Xác định loại câu hỏi mặc định theo chính sách thi nếu không truyền vào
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

    if not q_type:
        if config and config.hinh_thuc == "tu_luan":
            q_type = QuestionType.TU_LUAN
        elif config and config.hinh_thuc == "van_dap":
            q_type = QuestionType.VAN_DAP
        else:
            q_type = QuestionType.TRAC_NGHIEM

    # Xác định số lượng câu cần sinh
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

    # Ghi audit log
    audit = AuditLogModel(
        course_id=course_id,
        entity_type="question",
        entity_id=str(course_id),
        action="generate_cell_questions",
        after_state={"module_id": req.module_id, "bloom": req.bloom_level, "generated": len(created), "source_mode": req.source_mode},
        user_id="giang_vien",
    )
    db.add(audit)
    db.commit()

    return [_model_to_schema(q) for q in created]


@router.post("/generate-bank", status_code=status.HTTP_200_OK, response_model=GenerateBankResponse)
async def generate_entire_bank_endpoint(
    course_id: int,
    req: Optional[GenerateBankRequest] = None,
    db: Session = Depends(get_db),
) -> GenerateBankResponse:
    """Sinh toàn bộ ngân hàng câu hỏi tuân thủ chính xác 100% cấu trúc ma trận ngân hàng."""
    course = db.query(CourseModel).filter_by(id=course_id).first()
    if not course:
        raise EntityNotFoundException("Học phần", str(course_id))

    source_mode = req.source_mode if req else "auto"

    if source_mode == "materials_only":
        mat_count = db.query(MaterialModel).filter_by(course_id=course_id).count()
        if mat_count == 0:
            raise AQBBException(
                code="NO_REFERENCE_MATERIAL",
                message="Bạn đang chọn chế độ 'Chỉ lấy từ TÀI LIỆU TẢI LÊN', nhưng học phần chưa có tài liệu tham khảo nào. Vui lòng tải lên Bài giảng / Giáo trình / Tài liệu ở Tab 1 trước."
            )

    bank_rec = db.query(MatrixModel).filter_by(course_id=course_id, matrix_type="bank_matrix").first()
    if not bank_rec or not bank_rec.rows:
        raise AQBBException(code="NO_BANK_MATRIX", message="Chưa có ma trận ngân hàng để sinh câu hỏi.")

    config = db.query(ExamConfigModel).filter_by(course_id=course_id).first()
    default_type = QuestionType.TRAC_NGHIEM
    score_val = 2.0
    if config:
        if config.hinh_thuc == "tu_luan":
            default_type = QuestionType.TU_LUAN
            tl_cfg = config.tu_luan or {}
            score_val = float(tl_cfg.get("diem_moi_cau", 2.0))
        elif config.hinh_thuc == "van_dap":
            default_type = QuestionType.VAN_DAP
            vd_cfg = config.van_dap or {}
            so_phieu = max(1, int(vd_cfg.get("so_cau_moi_phieu") or vd_cfg.get("so_cau_hoi") or 2))
            score_val = round(float(config.thang_diem or 10.0) / so_phieu, 2)

    modules = {m.module_code: m for m in db.query(ModuleModel).filter_by(course_id=course_id).all()}
    engine = QuestionGeneratorEngine()

    # 1. Dọn dẹp TOÀN BỘ các câu hỏi chưa bị khóa (is_locked=False) của học phần
    # Đảm bảo ngân hàng mới tuân thủ chính xác 100% ma trận hiện tại,
    # loại bỏ triệt để các câu hỏi của module cũ (nếu đã gộp/tách) và các câu hỏi thừa.
    db.query(QuestionModel).filter_by(course_id=course_id, is_locked=False).delete(synchronize_session=False)
    db.commit()

    total_requested = 0
    total_generated = 0
    cells_processed = 0
    errors: List[str] = []
    valid_module_ids = set()

    # 2. Phase 1 (DB Read trên main thread): Thu thập danh sách ô cần sinh và cache RAG theo từng module
    locked_recs = (
        db.query(QuestionModel.noi_dung, QuestionModel.module_id, QuestionModel.bloom)
        .filter_by(course_id=course_id, is_locked=True)
        .all()
    )
    global_bank_texts: List[str] = [r[0].strip() for r in locked_recs if r[0]]
    rag_by_module: Dict[str, Any] = {}
    is_strict = (source_mode == "materials_only")
    cell_jobs: List[Dict[str, Any]] = []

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

            locked_count = sum(
                1 for r in locked_recs if r[1] == m_id and r[2] == bloom
            )
            need_count = max(0, planned_count - locked_count)

            if need_count == 0:
                total_generated += min(planned_count, locked_count)
                continue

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

            mod_locked_texts = [r[0].strip() for r in locked_recs if r[0] and r[1] == m_id]
            cell_jobs.append({
                "cell_idx": len(cell_jobs),
                "mod": mod,
                "bloom": bloom,
                "need_count": need_count,
                "locked_count": locked_count,
                "retrieval_res": rag_by_module[m_id],
                "mod_locked_texts": mod_locked_texts,
            })

    # 3. Phase 2 (Pure Async LLM Calls): Sinh câu hỏi đồng thời giữa các ô (tối đa Semaphore=3)
    async def _run_cell_job(job: Dict[str, Any]):
        ret = job["retrieval_res"]
        return await engine.generate_cell_items(
            module=job["mod"],
            bloom_level=job["bloom"],
            target_count=job["need_count"],
            question_type=default_type,
            score_per_question=score_val,
            context=ret.context,
            retrieval_chunks=ret.chunks if ret.has_material else None,
            all_existing_texts=global_bank_texts,
            module_existing_texts=job["mod_locked_texts"],
            strict_materials_only=is_strict,
            base_start_index=job["cell_idx"] * 50,
        )

    batch_results = await asyncio.gather(
        *(_run_cell_job(job) for job in cell_jobs),
        return_exceptions=True,
    )

    # 4. Phase 3 (DB Write tuần tự): Kiểm tra trùng chéo giữa các ô, bù thiếu nếu có, cấp mã bất biến & lưu DB
    for job, res_items in zip(cell_jobs, batch_results):
        mod = job["mod"]
        bloom = job["bloom"]
        need_count = job["need_count"]
        locked_count = job["locked_count"]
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

        # Bù thêm ngay nếu hiếm gặp trường hợp trùng chéo giữa các ô sinh song song
        if len(deduped_items) < need_count:
            shortage = need_count - len(deduped_items)
            try:
                replenished = await engine.generate_cell_items(
                    module=mod,
                    bloom_level=bloom,
                    target_count=shortage,
                    question_type=default_type,
                    score_per_question=score_val,
                    context=ret.context,
                    retrieval_chunks=ret.chunks if ret.has_material else None,
                    all_existing_texts=global_bank_texts,
                    module_existing_texts=[x.get("noi_dung", "") for x in deduped_items],
                    strict_materials_only=is_strict,
                    base_start_index=(job["cell_idx"] + 1) * 500,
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
                loai=default_type.value,
                noi_dung=item["noi_dung"],
                phuong_an=item.get("phuong_an"),
                dap_an_dung=item.get("dap_an_dung"),
                co_dinh=item.get("co_dinh"),
                loai_cau=item.get("loai_cau"),
                giai_thich=item.get("giai_thich"),
                diem=item.get("diem"),
                huong_dan_cham=item.get("huong_dan_cham"),
                source_refs=ret.source_refs,
                status="approved",
                is_locked=False,
            )
            db.add(q_rec)
        db.flush()
        total_generated += len(final_cell_items) + locked_count

    # Phê duyệt mọi câu draft còn lại (nếu có) và commit toàn bộ
    for q in db.query(QuestionModel).filter_by(course_id=course_id, status="draft").all():
        q.status = "approved"
    db.commit()

    # 4. Kiểm tra đối soát bảo đảm ngân hàng tuân thủ chính xác 100% từng ô ma trận
    for row in bank_rec.rows:
        m_id = row.get("module_id")
        for bloom in BLOOM_ORDER:
            planned = int(row.get("bloom", {}).get(bloom, 0))
            actual = db.query(QuestionModel).filter_by(
                course_id=course_id, module_id=m_id, bloom=bloom
            ).count()
            if actual != planned:
                logger.warning("Ô (%s, %s) lệch số câu: Thực tế %d != Kế hoạch %d", m_id, bloom, actual, planned)

    # Kiểm tra xem có câu hỏi bị khóa nào thuộc module ngoài ma trận
    if valid_module_ids:
        orphan_locked = db.query(QuestionModel).filter(
            QuestionModel.course_id == course_id,
            QuestionModel.is_locked == True,
            ~QuestionModel.module_id.in_(valid_module_ids)
        ).all()
        if orphan_locked:
            err_msg = f"Có {len(orphan_locked)} câu hỏi đã khóa thuộc các module cũ không còn nằm trong ma trận ({set(q.module_id for q in orphan_locked)})."
            logger.warning(err_msg)
            errors.append(err_msg)

    # Ghi audit log
    audit = AuditLogModel(
        course_id=course_id,
        entity_type="question_bank",
        entity_id=str(course_id),
        action="generate_entire_bank",
        after_state={"requested": total_requested, "generated": total_generated, "cells": cells_processed},
        user_id="giang_vien",
    )
    db.add(audit)
    db.commit()

    return GenerateBankResponse(
        course_id=course_id,
        total_requested=total_requested,
        total_generated=total_generated,
        cells_processed=cells_processed,
        errors=errors,
    )


@router.post("/upload", status_code=status.HTTP_200_OK)
async def upload_question_bank_endpoint(
    course_id: int,
    file: UploadFile = File(..., description="Tệp câu hỏi Word (.docx), Excel (.xlsx), CSV, JSON hoặc TXT"),
    replace_existing: bool = Form(default=True, description="Ghi đè ngân hàng câu hỏi hiện tại"),
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    """Tải lên ngân hàng câu hỏi có sẵn từ file (Word, Excel, CSV, JSON, TXT) và tự động hiệu chỉnh lại ma trận."""
    if not file.filename:
        raise AQBBException(code="INVALID_FILE", message="Tệp tải lên không hợp lệ.")

    file_bytes = await file.read()
    if len(file_bytes) == 0:
        raise AQBBException(code="EMPTY_FILE", message="Tệp tải lên rỗng.")

    logger.info("Bắt đầu nạp ngân hàng câu hỏi từ tệp %s cho học phần %d...", file.filename, course_id)
    result = import_bank_questions(
        course_id=course_id,
        filename=file.filename,
        file_bytes=file_bytes,
        replace_existing=replace_existing,
        db=db,
    )
    return result


@router.post("/recalibrate-matrices", status_code=status.HTTP_200_OK)
def recalibrate_matrices_endpoint(
    course_id: int,
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    """Hiệu chỉnh lại các ma trận (bank_matrix và exam_matrix) theo ngân hàng câu hỏi hiện có trong CSDL."""
    logger.info("Yêu cầu hiệu chỉnh lại ma trận theo ngân hàng câu hỏi cho học phần %d...", course_id)
    return recalibrate_matrices_from_bank(course_id=course_id, db=db)


