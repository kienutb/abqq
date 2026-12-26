"""Retrieval engine for Material Chunks (FAISS + Gemini Embedding / BM25 fallback) and Syllabus Fallback (SPEC N9)."""

import math
import re
import threading
from typing import Any, Dict, List, Optional, Set, Tuple
from sqlalchemy.orm import Session

from app.core.logging import get_logger
from app.models.course import SyllabusModel
from app.models.material import MaterialChunkModel
from app.models.matrix import ModuleModel
from app.schemas.material import MaterialChunk, RetrievalResult
from app.services.material.embeddings import embed_texts_sync, is_faiss_available

logger = get_logger(__name__)

_INDEX_LOCK = threading.Lock()
_COURSE_FAISS_CACHE: Dict[int, Dict[str, Any]] = {}


def invalidate_course_material_index(course_id: int) -> None:
    """Xóa cache FAISS của học phần khi upload, xóa, phân lại chunk hoặc gộp module."""
    with _INDEX_LOCK:
        removed = _COURSE_FAISS_CACHE.pop(course_id, None)
    if removed is not None:
        logger.info("Đã hủy cache FAISS material index của học phần %d.", course_id)


def _tokenize(text: str) -> List[str]:
    """Tách từ đơn giản cho tiếng Việt và tiếng Anh."""
    words = re.findall(r"\w+", text.lower())
    return [w for w in words if len(w) >= 2]


class BM25Ranker:
    """Thuật toán xếp hạng BM25 thuần Python (Okapi BM25)."""

    def __init__(self, corpus: List[str], k1: float = 1.5, b: float = 0.75):
        self.k1 = k1
        self.b = b
        self.corpus_size = len(corpus)
        self.doc_lens: List[int] = []
        self.doc_freqs: Dict[str, int] = {}
        self.doc_tokens: List[List[str]] = []

        total_len = 0
        for doc in corpus:
            tokens = _tokenize(doc)
            self.doc_tokens.append(tokens)
            doc_len = len(tokens)
            self.doc_lens.append(doc_len)
            total_len += doc_len

            seen_words: Set[str] = set(tokens)
            for w in seen_words:
                self.doc_freqs[w] = self.doc_freqs.get(w, 0) + 1

        self.avg_doc_len = (total_len / self.corpus_size) if self.corpus_size > 0 else 1.0

    def score(self, query: str) -> List[float]:
        q_tokens = _tokenize(query)
        scores = [0.0] * self.corpus_size
        if not q_tokens or self.corpus_size == 0:
            return scores

        for token in q_tokens:
            df = self.doc_freqs.get(token, 0)
            if df == 0:
                continue
            idf = math.log((self.corpus_size - df + 0.5) / (df + 0.5) + 1.0)

            for idx, doc_toks in enumerate(self.doc_tokens):
                tf = doc_toks.count(token)
                if tf == 0:
                    continue
                d_len = self.doc_lens[idx]
                denom = tf + self.k1 * (1 - self.b + self.b * (d_len / self.avg_doc_len))
                scores[idx] += idf * (tf * (self.k1 + 1.0)) / denom

        return scores


def _syllabus_fallback(
    course_id: int,
    module_id: Optional[str],
    clo_ids: Optional[List[str]],
    db: Session,
    reason_note: Optional[str] = None,
) -> RetrievalResult:
    """Fallback an toàn về nội dung Đề cương chi tiết khi không có tài liệu phù hợp."""
    mod_records = db.query(ModuleModel).filter_by(course_id=course_id).all()
    syllabus = db.query(SyllabusModel).filter_by(course_id=course_id).first()

    target_mod: Optional[ModuleModel] = None
    if module_id:
        for m in mod_records:
            if m.module_code == module_id:
                target_mod = m
                break
    elif mod_records:
        target_mod = mod_records[0]

    context_lines: List[str] = ["[Nguồn: Đề cương chi tiết học phần]"]
    if reason_note:
        context_lines.append(f"- Ghi chú: {reason_note}")
    if target_mod:
        context_lines.append(f"- Module / Chương: {target_mod.ten} (Mã kiến thức: {target_mod.ma_kien_thuc})")
        if target_mod.noi_dung:
            context_lines.append(f"- Nội dung cốt lõi: {target_mod.noi_dung}")
        if target_mod.clo_ids:
            context_lines.append(f"- Chuẩn đầu ra (CLO) liên kết: {', '.join(target_mod.clo_ids)}")

    if syllabus and syllabus.clos:
        clo_list = syllabus.clos if isinstance(syllabus.clos, list) else []
        relevant_clos = []
        for c in clo_list:
            cid = c.get("id") or c.get("code") or ""
            desc = c.get("noi_dung") or c.get("description") or ""
            if (not clo_ids or cid in clo_ids) and (not target_mod or cid in (target_mod.clo_ids or [])):
                relevant_clos.append(f"  + {cid}: {desc}")
        if relevant_clos:
            context_lines.append("- Chi tiết chuẩn đầu ra:\n" + "\n".join(relevant_clos))

    return RetrievalResult(
        context="\n".join(context_lines),
        source_refs=["de_cuong"],
        has_material=False,
        retrieval_mode="syllabus_fallback",
        chunks=[],
    )


def _get_or_build_course_faiss_index(course_id: int, all_chunks: List[MaterialChunkModel]) -> Optional[Dict[str, Any]]:
    """Xây dựng hoặc tái sử dụng FAISS IndexFlatIP (L2-normalized) cho toàn bộ chunks có embedding của học phần."""
    if not is_faiss_available():
        return None

    import faiss
    import numpy as np

    embedded_chunks = [
        c for c in all_chunks
        if isinstance(c.embedding, list) and len(c.embedding) > 0
    ]
    if not embedded_chunks:
        return None

    dim = len(embedded_chunks[0].embedding)
    valid_chunks = [c for c in embedded_chunks if len(c.embedding) == dim]
    if not valid_chunks:
        return None

    signature = tuple((c.id, c.module_id, tuple(c.clo_ids or []), c.chunk_hash, len(c.embedding)) for c in valid_chunks)

    with _INDEX_LOCK:
        cached = _COURSE_FAISS_CACHE.get(course_id)
        if cached and cached.get("signature") == signature:
            return cached

    matrix = np.asarray([c.embedding for c in valid_chunks], dtype="float32")
    faiss.normalize_L2(matrix)
    index = faiss.IndexFlatIP(dim)
    index.add(matrix)

    entry = {
        "signature": signature,
        "index": index,
        "dim": dim,
        "chunk_ids": [c.id for c in valid_chunks],
    }
    with _INDEX_LOCK:
        _COURSE_FAISS_CACHE[course_id] = entry
    return entry


def retrieve(
    course_id: int,
    module_id: Optional[str] = None,
    clo_ids: Optional[List[str]] = None,
    query: str = "",
    top_k: int = 3,
    db: Optional[Session] = None,
    allow_cross_module_fallback: bool = False,
) -> RetrievalResult:
    """Tra cứu ngữ cảnh phục vụ sinh câu hỏi theo SPEC N9.

    - Ưu tiên Vector RAG bằng Gemini Embedding + FAISS IndexFlatIP (retrieval_mode='faiss').
    - Fallback sang BM25 thuần Python khi offline hoặc chưa có embedding (retrieval_mode='bm25').
    - Chặn rò rỉ chéo module (cross-module leakage): lọc nghiêm ngặt theo module_id và clo_ids,
      chỉ mở rộng sang module khác khi allow_cross_module_fallback=True.
    - Nếu không có tài liệu hoặc không có chunk phù hợp -> fallback đề cương (retrieval_mode='syllabus_fallback').
    """
    if db is None:
        raise ValueError("Session cơ sở dữ liệu 'db' không được là None.")

    all_chunks: List[MaterialChunkModel] = (
        db.query(MaterialChunkModel)
        .filter_by(course_id=course_id)
        .order_by(MaterialChunkModel.id.asc())
        .all()
    )

    # TÌNH HUỐNG 1: KHÔNG CÓ TÀI LIỆU
    if not all_chunks:
        logger.info("Học phần %d không có tài liệu tham khảo. Fallback về đề cương chi tiết.", course_id)
        return _syllabus_fallback(course_id, module_id, clo_ids, db)

    # TÌNH HUỐNG 2: CÓ TÀI LIỆU -> LỌC NGHIÊM NGẶT THEO MODULE VÀ CLO
    if module_id:
        candidate_chunks = [c for c in all_chunks if c.module_id == module_id]
        if not candidate_chunks:
            if allow_cross_module_fallback:
                candidate_chunks = all_chunks
            else:
                logger.info(
                    "Học phần %d không có chunk tài liệu thuộc module %s (chặn rò rỉ chéo module); fallback về đề cương.",
                    course_id,
                    module_id,
                )
                return _syllabus_fallback(
                    course_id,
                    module_id,
                    clo_ids,
                    db,
                    reason_note=f"Không có đoạn tài liệu nào được gán cho module {module_id}.",
                )
    else:
        candidate_chunks = all_chunks

    if clo_ids:
        requested_clos = {c.strip().upper() for c in clo_ids if c and str(c).strip()}
        if requested_clos:
            clo_matched = [
                c for c in candidate_chunks
                if not c.clo_ids or any(str(cid).strip().upper() in requested_clos for cid in c.clo_ids)
            ]
            if clo_matched:
                candidate_chunks = clo_matched
            elif not allow_cross_module_fallback:
                logger.info(
                    "Học phần %d (module=%s) không có chunk khớp CLO %s; fallback về đề cương.",
                    course_id,
                    module_id,
                    sorted(requested_clos),
                )
                return _syllabus_fallback(
                    course_id,
                    module_id,
                    clo_ids,
                    db,
                    reason_note=f"Không có đoạn tài liệu nào khớp CLO {', '.join(sorted(requested_clos))}.",
                )

    search_query = query.strip()
    if not search_query and module_id:
        mod = db.query(ModuleModel).filter_by(course_id=course_id, module_code=module_id).first()
        if mod:
            search_query = f"{mod.ten} {mod.noi_dung or ''}"

    retrieval_mode = "bm25"
    top_candidates: List[MaterialChunkModel] = []

    # Thử truy xuất bằng FAISS trước nếu có index & embedding query
    if search_query:
        faiss_entry = _get_or_build_course_faiss_index(course_id, all_chunks)
        if faiss_entry is not None:
            q_embs = embed_texts_sync([search_query], task_type="RETRIEVAL_QUERY")
            if q_embs and len(q_embs[0]) == faiss_entry["dim"]:
                import faiss
                import numpy as np

                q_vec = np.asarray([q_embs[0]], dtype="float32")
                faiss.normalize_L2(q_vec)
                k_all = len(faiss_entry["chunk_ids"])
                scores, indices = faiss_entry["index"].search(q_vec, k_all)

                candidate_by_id = {c.id: c for c in candidate_chunks}
                scored_faiss: List[Tuple[float, MaterialChunkModel]] = []
                requested_clos = {c.strip().upper() for c in (clo_ids or []) if c}

                for sc, idx_pos in zip(scores[0], indices[0]):
                    if idx_pos < 0 or idx_pos >= k_all:
                        continue
                    cid_db = faiss_entry["chunk_ids"][idx_pos]
                    ch = candidate_by_id.get(cid_db)
                    if ch is None:
                        continue
                    bonus = 0.0
                    if requested_clos and ch.clo_ids:
                        if any(str(x).strip().upper() in requested_clos for x in ch.clo_ids):
                            bonus += 0.05
                    scored_faiss.append((float(sc) + bonus, ch))

                if scored_faiss:
                    scored_faiss.sort(key=lambda x: x[0], reverse=True)
                    top_candidates = [c for _, c in scored_faiss[:top_k]]
                    retrieval_mode = "faiss"

    # Fallback về BM25 nếu chưa dùng được FAISS
    if not top_candidates:
        if search_query:
            corpus = [c.text for c in candidate_chunks]
            ranker = BM25Ranker(corpus)
            scores = ranker.score(search_query)
            scored_chunks: List[Tuple[float, MaterialChunkModel]] = []
            requested_clos = {c.strip().upper() for c in (clo_ids or []) if c}
            for score, chunk in zip(scores, candidate_chunks):
                bonus = 0.0
                if requested_clos and chunk.clo_ids:
                    if any(str(clo).strip().upper() in requested_clos for clo in chunk.clo_ids):
                        bonus += 1.5
                scored_chunks.append((score + bonus, chunk))
            scored_chunks.sort(key=lambda x: x[0], reverse=True)
            top_candidates = [c for _, c in scored_chunks[:top_k]]
        else:
            top_candidates = candidate_chunks[:top_k]

    context_blocks: List[str] = []
    source_refs_set: Set[str] = set()
    result_chunks: List[MaterialChunk] = []

    for c in top_candidates:
        ref_label = f"{c.file_name} ({c.page_or_slide})"
        source_refs_set.add(ref_label)
        context_blocks.append(f"[{ref_label}]:\n{c.text.strip()}")

        result_chunks.append(
            MaterialChunk(
                id=c.id,
                material_id=c.material_id,
                chunk_id=c.chunk_id,
                file_name=c.file_name,
                page_or_slide=c.page_or_slide,
                text=c.text,
                module_id=c.module_id,
                clo_ids=c.clo_ids or [],
                needs_review=bool(c.needs_review),
                chunk_hash=c.chunk_hash,
            )
        )

    full_context = "\n\n".join(context_blocks)
    sorted_refs = sorted(list(source_refs_set))

    logger.info(
        "Đã tra cứu ngữ liệu học phần %d (%s): %d chunks từ %d nguồn.",
        course_id,
        retrieval_mode,
        len(result_chunks),
        len(sorted_refs),
    )

    return RetrievalResult(
        context=full_context,
        source_refs=sorted_refs,
        has_material=True,
        retrieval_mode=retrieval_mode,
        chunks=result_chunks,
    )
