"""Question Authoring Engine with concurrency control, caching, retry, N10/N15/N16 enforcement, and atomic ID allocation."""

import asyncio
from collections import OrderedDict
import hashlib
import json
import math
import re
import time
from typing import Any, Dict, List, Optional, Tuple
from sqlalchemy.orm import Session

from app.core.config import get_app_config, get_settings
from app.core.errors import AQBBException
from app.core.llm_client import (
    build_generation_config,
    generate_content_with_fallback_async,
    get_gemini_client,
    get_model_chain_for_role,
    resolve_api_key,
)
from app.core.logging import get_logger
from app.models.matrix import MatrixModel, ModuleModel
from app.models.question import QuestionModel
from app.schemas.question import QuestionType
from app.services.authoring.id_generator import QuestionIdAllocator
from app.services.authoring.prompt_builder import build_generation_prompt, build_system_prompt
from app.services.authoring.schemas import (
    GeneratedEssayLLMBatch,
    GeneratedMCQBatch,
)
from app.services.critic.duplicate import calculate_cosine_similarity
from app.services.critic.structural import (
    FIXED_OPTION_MARKERS,
    get_max_fixed_option_percent,
    is_fixed_option_question,
)
from app.services.material.retriever import retrieve

logger = get_logger(__name__)
settings = get_settings()

MAX_LLM_BATCH_MCQ = 8
MAX_LLM_BATCH_ESSAY = 4

# Bộ đệm LRU + TTL kết quả gọi LLM (tránh phình RAM và tránh cache stale)
_PROMPT_CACHE_MAX = 128
_PROMPT_CACHE_TTL_SEC = 900.0
_prompt_cache: "OrderedDict[str, Tuple[str, float]]" = OrderedDict()

_SEM_LOCK = asyncio.Lock()
_SEMAPHORE_INSTANCE: Optional[asyncio.Semaphore] = None


def _get_max_concurrency() -> int:
    app_cfg = get_app_config()
    val = (app_cfg.critic_thresholds or {}).get("limits", {}).get("max_concurrent_generation_tasks", 5)
    return max(1, int(val or 5))


async def _get_generation_semaphore() -> asyncio.Semaphore:
    global _SEMAPHORE_INSTANCE
    async with _SEM_LOCK:
        if _SEMAPHORE_INSTANCE is None:
            _SEMAPHORE_INSTANCE = asyncio.Semaphore(_get_max_concurrency())
        return _SEMAPHORE_INSTANCE


def _compute_cache_key(prompt: str, model_name: str) -> str:
    """Tạo cache key duy nhất từ prompt và model_name."""
    content = f"{model_name}:{prompt}"
    return hashlib.sha256(content.encode("utf-8")).hexdigest()


def _get_cached_prompt_response(cache_key: str) -> Optional[str]:
    item = _prompt_cache.get(cache_key)
    if not item:
        return None
    raw_text, ts = item
    if (time.time() - ts) > _PROMPT_CACHE_TTL_SEC:
        _prompt_cache.pop(cache_key, None)
        return None
    _prompt_cache.move_to_end(cache_key)
    return raw_text


def _set_cached_prompt_response(cache_key: str, raw_text: str) -> None:
    _prompt_cache[cache_key] = (raw_text, time.time())
    _prompt_cache.move_to_end(cache_key)
    while len(_prompt_cache) > _PROMPT_CACHE_MAX:
        _prompt_cache.popitem(last=False)


def clean_question_stem(text: str) -> str:
    """Loại bỏ phần trích dẫn nguồn và tiền tố tên chương/module khỏi thân câu hỏi."""
    if not text:
        return ""
    text = re.sub(r"\s*\[(?:Tài liệu|Căn cứ|Nguồn|Tham khảo):[^\]]+\]", "", text, flags=re.IGNORECASE)
    text = re.sub(r"\s*\((?:Chương|Module|Trang|Slide|Tài liệu)[^)]*\)", "", text, flags=re.IGNORECASE)
    text = re.sub(r"\s*\[(?:Chương|Module|Trang|Slide|Tài liệu)[^\]]*\]", "", text, flags=re.IGNORECASE)
    text = re.sub(r"\s*\((?:xem|tham khảo|nguồn)\s*[^)]*\)", "", text, flags=re.IGNORECASE)
    text = re.sub(r"^(?:Chương|Module)\s*\d+[:\.\s\-–]+", "", text, flags=re.IGNORECASE).strip()
    text = re.sub(r"\s+([?.!,:])", r"\1", text).strip()
    return text


def _item_uses_fixed_option(item: Dict[str, Any]) -> Tuple[bool, Optional[str]]:
    """Kiểm tra phương án cố định N10/N15 trong item dict."""
    co_dinh = item.get("co_dinh")
    has_co_dinh = bool(co_dinh and len(co_dinh) > 0)
    marker_key: Optional[str] = None
    for opt in item.get("phuong_an") or []:
        t_low = str(opt.get("text", "")).lower()
        k_up = str(opt.get("key", "")).strip().upper()
        if any(marker in t_low for marker in FIXED_OPTION_MARKERS):
            marker_key = k_up
            break
    return (has_co_dinh or marker_key is not None), marker_key


def _scale_positive_rubric(rubric: List[Dict[str, Any]], target_score: float) -> Optional[List[Dict[str, Any]]]:
    """Đảm bảo mọi ý hướng dẫn chấm có điểm > 0 và tổng khớp chính xác target_score (N16)."""
    if not rubric or target_score <= 0:
        return None
    cleaned: List[Dict[str, Any]] = []
    for idx, r in enumerate(rubric, 1):
        d = float(r.get("diem", 0) or 0)
        if d <= 0:
            return None
        cleaned.append({
            "y": int(r.get("y") or idx),
            "noi_dung": str(r.get("noi_dung") or "").strip(),
            "diem": d,
        })

    total_rubric = sum(r["diem"] for r in cleaned)
    if abs(total_rubric - target_score) <= 0.05:
        if len(cleaned) > 0 and abs(total_rubric - target_score) > 1e-6:
            diff = round(target_score - total_rubric, 2)
            candidate_last = round(cleaned[-1]["diem"] + diff, 2)
            if candidate_last > 0:
                cleaned[-1]["diem"] = candidate_last
        return cleaned

    # Cân chỉnh theo tỷ lệ giữ toàn bộ ý > 0
    running = 0.0
    for r in cleaned[:-1]:
        scaled = round(max(0.05, (r["diem"] / total_rubric) * target_score), 2)
        r["diem"] = scaled
        running += scaled
    rem = round(target_score - running, 2)
    if rem <= 0:
        each = round(target_score / len(cleaned), 2)
        if each <= 0:
            return None
        for r in cleaned[:-1]:
            r["diem"] = each
        rem = round(target_score - each * (len(cleaned) - 1), 2)
        if rem <= 0:
            return None
    cleaned[-1]["diem"] = rem
    return cleaned


class QuestionGeneratorEngine:
    """Engine sinh câu hỏi tự động bằng Gemini API (không tự bịa dữ liệu mock)."""

    def __init__(self, api_key: Optional[str] = None):
        self._explicit_api_key = api_key.strip() if api_key is not None else None
        self.api_key = resolve_api_key(api_key) if api_key is None else (self._explicit_api_key or None)
        chain = get_model_chain_for_role("question_generator")
        self.model_name = chain[0] if chain else "gemini-helium"
        self.client = get_gemini_client(api_key=self._explicit_api_key, timeout_ms=25000) if self._explicit_api_key else None

    async def _call_gemini_with_retry(
        self,
        prompt: str,
        response_schema: Any,
        model_name: Optional[str] = None,
        max_retries: int = 2,
        use_cache: bool = True,
    ) -> str:
        """Gọi Gemini API có semaphore, LRU+TTL cache, quay vòng đa key và fallback model. Ném 503 LLM_UNAVAILABLE nếu thất bại."""
        if self._explicit_api_key is not None:
            effective_key = self._explicit_api_key or None
        else:
            effective_key = resolve_api_key()

        if self.client is None and not effective_key:
            raise AQBBException(
                code="LLM_UNAVAILABLE",
                message="Chưa cấu hình GEMINI_API_KEY nên không thể sinh câu hỏi.",
                status_code=503,
            )

        actual_model = model_name or self.model_name or "gemini-helium"
        cache_key = _compute_cache_key(prompt, actual_model)
        if use_cache:
            cached = _get_cached_prompt_response(cache_key)
            if cached is not None:
                logger.info("Lấy kết quả sinh câu hỏi từ Cache (Key: %s)", cache_key[:10])
                return cached

        sem = await _get_generation_semaphore()
        async with sem:
            system_prompt = build_system_prompt()
            last_err: Optional[Exception] = None

            for attempt in range(1, max_retries + 1):
                try:
                    logger.info("Gọi Gemini sinh câu hỏi (Lần %d/%d, ưu tiên model: %s)...", attempt, max_retries, actual_model)
                    gen_cfg = build_generation_config(
                        "question_generator",
                        system_instruction=system_prompt,
                        response_mime_type="application/json",
                        response_schema=response_schema,
                    )
                    resp, used_model = await generate_content_with_fallback_async(
                        role="question_generator",
                        contents=prompt,
                        config=gen_cfg,
                        client=self.client,
                        api_key=self._explicit_api_key if self._explicit_api_key else None,
                        model_override=model_name,
                        timeout_ms=25000,
                    )
                    raw_text = (getattr(resp, "text", None) or "").strip()
                    if not raw_text:
                        raise ValueError("Gemini trả về phản hồi rỗng.")
                    if use_cache:
                        _set_cached_prompt_response(cache_key, raw_text)
                    logger.info("Đã sinh batch câu hỏi bằng model '%s'.", used_model)
                    return raw_text
                except Exception as e:
                    last_err = e
                    logger.warning("Lỗi khi gọi Gemini (Lần %d): %s", attempt, str(e))
                    if attempt < max_retries:
                        await asyncio.sleep(min(2.0, 0.5 * (2 ** (attempt - 1))))

            raise AQBBException(
                code="LLM_UNAVAILABLE",
                message=f"Dịch vụ AI tạm thời không khả dụng khi sinh câu hỏi: {str(last_err)}",
                status_code=503,
            )

    def _validate_and_filter_questions(
        self,
        raw_items: List[Dict[str, Any]],
        question_type: QuestionType,
        expected_score: float,
        module_clos: List[str],
        existing_fixed_count: int = 0,
        total_bank_scope: int = 0,
    ) -> List[Dict[str, Any]]:
        """Hậu kiểm nghiêm ngặt các câu hỏi sinh ra theo quy chuẩn sư phạm và SPEC N10, N11, N15, N16."""
        valid_items: List[Dict[str, Any]] = []
        max_fixed_pct = get_max_fixed_option_percent()
        fixed_in_batch = 0

        for item in raw_items:
            if "noi_dung" in item and item["noi_dung"]:
                item["noi_dung"] = clean_question_stem(item["noi_dung"])
            if not (item.get("noi_dung") or "").strip():
                continue

            # 1. Kiểm tra CLO liên kết (N11)
            c_id = item.get("clo_id")
            if c_id and module_clos and c_id not in module_clos:
                item["clo_id"] = module_clos[0]
            elif not c_id and module_clos:
                item["clo_id"] = module_clos[0]

            if question_type == QuestionType.TRAC_NGHIEM:
                opts = item.get("phuong_an", [])
                if len(opts) != 4:
                    logger.warning("Loại bỏ câu trắc nghiệm không đủ 4 phương án (%d)", len(opts))
                    continue
                keys = {str(o.get("key", "")).strip().upper() for o in opts}
                if keys != {"A", "B", "C", "D"}:
                    continue
                ans = str(item.get("dap_an_dung", "")).strip().upper()
                if ans not in {"A", "B", "C", "D"}:
                    logger.warning("Loại bỏ câu có đáp án không hợp lệ: %s", ans)
                    continue
                item["dap_an_dung"] = ans

                # Kiểm tra N15 & N10 (phương án cố định <= 10% toàn ngân hàng)
                uses_fixed, marker_key = _item_uses_fixed_option(item)
                if marker_key is not None and marker_key != "D":
                    logger.warning("Loại bỏ câu có phương án cố định nằm sai vị trí %s (N15).", marker_key)
                    continue
                if marker_key == "D":
                    existing_cd = [str(c).strip().upper() for c in (item.get("co_dinh") or [])]
                    if "D" not in existing_cd:
                        existing_cd.append("D")
                    item["co_dinh"] = existing_cd

                if uses_fixed and total_bank_scope > 0:
                    projected_fixed = existing_fixed_count + fixed_in_batch + 1
                    if (projected_fixed / total_bank_scope) > max_fixed_pct + 1e-9:
                        logger.warning(
                            "Loại bỏ câu dùng phương án cố định vì vượt giới hạn N10 (%.0f%%).",
                            max_fixed_pct * 100,
                        )
                        continue

                if uses_fixed:
                    fixed_in_batch += 1
                valid_items.append(item)
            else:
                # Kiểm tra tự luận / vấn đáp: mọi ý > 0 và tổng điểm các ý == điểm câu (SPEC N16)
                rubric = item.get("huong_dan_cham", [])
                if not rubric:
                    continue
                target_score = float(item.get("diem") or expected_score)
                if target_score <= 0:
                    target_score = float(expected_score)
                if target_score <= 0:
                    continue

                normalized_rubric = _scale_positive_rubric(rubric, target_score)
                if normalized_rubric is None:
                    logger.warning("Loại bỏ câu tự luận/vấn đáp có ý hướng dẫn chấm <= 0 điểm (N16).")
                    continue

                item["diem"] = target_score
                item["huong_dan_cham"] = normalized_rubric
                valid_items.append(item)

        return valid_items

    async def generate_cell_items(
        self,
        module: ModuleModel,
        bloom_level: str,
        target_count: int,
        question_type: QuestionType,
        score_per_question: float,
        context: str,
        retrieval_chunks: Optional[List[Any]] = None,
        all_existing_texts: Optional[List[str]] = None,
        module_existing_texts: Optional[List[str]] = None,
        strict_materials_only: bool = False,
        base_start_index: int = 0,
        existing_fixed_count: int = 0,
        total_bank_scope: int = 0,
    ) -> List[Dict[str, Any]]:
        """Sinh phần nội dung câu hỏi cho 1 ô bằng Gemini (không dùng mock fallback)."""
        if target_count <= 0:
            return []

        effective_key = self.api_key if self.api_key is not None else resolve_api_key()
        if self.client is None and not effective_key:
            raise AQBBException(
                code="LLM_UNAVAILABLE",
                message="Chưa cấu hình GEMINI_API_KEY nên không thể sinh câu hỏi.",
                status_code=503,
            )

        all_known_texts = list(all_existing_texts or [])
        prompt_known_texts = list(module_existing_texts or [])
        collected_items: List[Dict[str, Any]] = []
        needed = target_count

        batch_limit = MAX_LLM_BATCH_MCQ if question_type == QuestionType.TRAC_NGHIEM else MAX_LLM_BATCH_ESSAY
        max_attempts = max(4, math.ceil(target_count / batch_limit) + 3)
        attempts = 0
        running_fixed = existing_fixed_count

        while needed > 0 and attempts < max_attempts:
            attempts += 1
            req_count = min(needed, batch_limit)
            prompt = build_generation_prompt(
                module_name=module.ten,
                module_content=module.noi_dung or "",
                clo_list=module.clo_ids or [],
                bloom_level=bloom_level,
                question_type=question_type,
                count=req_count,
                score_per_question=score_per_question,
                context=context,
                existing_questions=prompt_known_texts,
                strict_materials_only=strict_materials_only,
            )
            schema = GeneratedMCQBatch if question_type == QuestionType.TRAC_NGHIEM else GeneratedEssayLLMBatch

            resp_json = await self._call_gemini_with_retry(
                prompt,
                response_schema=schema,
                use_cache=(attempts == 1),
            )
            try:
                cleaned_json = re.sub(r"^```(?:json)?\s*", "", (resp_json or "").strip(), flags=re.IGNORECASE)
                cleaned_json = re.sub(r"\s*```$", "", cleaned_json).strip()
                parsed = json.loads(cleaned_json)
                raw_generated = parsed.get("items", [])
            except Exception as parse_exc:
                logger.warning("LLM trả về JSON không hợp lệ (lần %d): %s", attempts, str(parse_exc))
                if attempts >= max_attempts and not collected_items:
                    raise AQBBException(
                        code="LLM_UNAVAILABLE",
                        message=f"Mô hình AI trả về dữ liệu không đúng định dạng JSON: {str(parse_exc)}",
                        status_code=503,
                    )
                continue

            valid_batch = self._validate_and_filter_questions(
                raw_items=raw_generated,
                question_type=question_type,
                expected_score=score_per_question,
                module_clos=module.clo_ids or [],
                existing_fixed_count=running_fixed,
                total_bank_scope=total_bank_scope,
            )

            for cand in valid_batch:
                cand_text = cand.get("noi_dung", "").strip()
                is_duplicate = False
                for ex_text in all_known_texts:
                    sim = calculate_cosine_similarity(cand_text, ex_text)
                    if sim >= 0.80:
                        logger.warning("Loại bỏ câu hỏi do trùng lặp (Độ tương đồng %.2f >= 0.80): %s...", sim, cand_text[:60])
                        is_duplicate = True
                        break

                if not is_duplicate:
                    collected_items.append(cand)
                    all_known_texts.append(cand_text)
                    prompt_known_texts.insert(0, cand_text)
                    uses_fixed, _ = _item_uses_fixed_option(cand)
                    if uses_fixed:
                        running_fixed += 1
                    if len(collected_items) >= target_count:
                        break

            needed = target_count - len(collected_items)

        return collected_items[:target_count]

    async def generate_cell_questions(
        self,
        course_id: int,
        module: ModuleModel,
        bloom_level: str,
        target_count: int,
        question_type: QuestionType,
        score_per_question: float,
        db: Session,
        source_mode: str = "auto",
    ) -> List[QuestionModel]:
        """Sinh đầy đủ số câu hỏi cho một ô ma trận cụ thể (lưu trạng thái draft)."""
        if target_count <= 0:
            return []

        # 1. Lấy ngữ liệu context và source_refs qua module RAG (bỏ bloom_level thô làm nhiễu BM25)
        rag_query = f"{module.ten or ''} {module.noi_dung or ''}".strip()
        retrieval_res = retrieve(
            course_id=course_id,
            module_id=module.module_code,
            clo_ids=module.clo_ids or [],
            query=rag_query,
            top_k=3,
            db=db,
        )

        is_strict = (source_mode == "materials_only")
        if is_strict:
            if not retrieval_res.has_material or not retrieval_res.chunks:
                raise AQBBException(
                    code="NO_REFERENCE_MATERIAL",
                    message=f"Học phần chưa có tài liệu tham khảo nào phù hợp với {module.module_code} ({module.ten}). Bạn đã chọn chế độ 'Chỉ lấy từ tài liệu tải lên'. Vui lòng tải lên Bài giảng / Giáo trình hoặc chọn 'Tự động sinh kết hợp'.",
                )

        context = retrieval_res.context
        source_refs = retrieval_res.source_refs

        # 2. Lấy câu hỏi hiện có (loại trừ archived) để lọc trùng & kiểm soát N10
        existing_recs = (
            db.query(QuestionModel)
            .filter(QuestionModel.course_id == course_id, QuestionModel.status != "archived")
            .all()
        )
        all_existing_texts = [r.noi_dung.strip() for r in existing_recs if r.noi_dung]
        same_cell_texts = [
            r.noi_dung.strip()
            for r in existing_recs
            if r.noi_dung and r.module_id == module.module_code and r.bloom == bloom_level
        ]
        same_mod_other_bloom = [
            r.noi_dung.strip()
            for r in existing_recs
            if r.noi_dung and r.module_id == module.module_code and r.bloom != bloom_level
        ]
        module_existing_texts = same_cell_texts + same_mod_other_bloom

        existing_fixed_count = sum(1 for r in existing_recs if is_fixed_option_question(r))
        bank_mat = db.query(MatrixModel).filter_by(course_id=course_id, matrix_type="bank_matrix").first()
        planned_total = bank_mat.tong_cau if (bank_mat and bank_mat.tong_cau) else 0
        total_bank_scope = max(planned_total, len(existing_recs) + target_count)

        # 3. Sinh & lọc câu hỏi qua Gemini
        final_items = await self.generate_cell_items(
            module=module,
            bloom_level=bloom_level,
            target_count=target_count,
            question_type=question_type,
            score_per_question=score_per_question,
            context=context,
            retrieval_chunks=retrieval_res.chunks if retrieval_res.has_material else None,
            all_existing_texts=all_existing_texts,
            module_existing_texts=module_existing_texts,
            strict_materials_only=is_strict,
            existing_fixed_count=existing_fixed_count,
            total_bank_scope=total_bank_scope,
        )

        if not final_items:
            logger.warning("Không sinh được câu hỏi nào cho ô (Module %s, Bloom %s)", module.module_code, bloom_level)
            return []

        # 4. Cấp mã câu hỏi bất biến và duy nhất (SPEC N14)
        allocated_ids = await QuestionIdAllocator.allocate_ids(
            course_id=course_id,
            ma_kien_thuc=module.ma_kien_thuc or "C1",
            bloom_level=bloom_level,
            count=len(final_items),
            db=db,
        )

        # 5. Lưu vào CSDL với status="draft" (không tự động duyệt bỏ qua Critic)
        saved_questions: List[QuestionModel] = []
        for q_code, item in zip(allocated_ids, final_items):
            q_rec = QuestionModel(
                ma=q_code,
                course_id=course_id,
                module_id=module.module_code,
                clo_ids=[item.get("clo_id")] if item.get("clo_id") else (module.clo_ids or []),
                bloom=bloom_level,
                loai=question_type.value,
                noi_dung=item["noi_dung"],
                phuong_an=item.get("phuong_an"),
                dap_an_dung=item.get("dap_an_dung"),
                co_dinh=item.get("co_dinh"),
                loai_cau=item.get("loai_cau"),
                giai_thich=item.get("giai_thich"),
                diem=item.get("diem"),
                huong_dan_cham=item.get("huong_dan_cham"),
                source_refs=source_refs,
                status="draft",
                is_locked=False,
            )
            db.add(q_rec)
            saved_questions.append(q_rec)

        db.commit()
        for q in saved_questions:
            db.refresh(q)

        logger.info(
            "Đã sinh và lưu thành công %d câu hỏi draft cho ô (Module %s, Bloom %s, Mã từ %s đến %s)",
            len(saved_questions),
            module.module_code,
            bloom_level,
            saved_questions[0].ma,
            saved_questions[-1].ma,
        )
        return saved_questions
