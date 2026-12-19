"""Retrieval engine for Material Chunks and Syllabus Fallback (SPEC N9, N19).

Quy tắc bất biến:
- Nếu học phần CÓ tài liệu tham khảo: Tìm kiếm và trích xuất ngữ liệu liên quan nhất kèm source_refs cụ thể (file_name, trang/slide).
- Nếu học phần KHÔNG CÓ tài liệu tham khảo: Tự động fallback về nội dung Đề cương chi tiết và trả về source_refs = ["de_cuong"].
- Đảm bảo hệ thống Question Authoring luôn hoạt động ổn định, không phụ thuộc tuyệt đối vào RAG.
"""

import math
import re
from typing import Dict, List, Optional, Set, Tuple
from sqlalchemy.orm import Session

from app.core.logging import get_logger
from app.models.course import CourseModel, SyllabusModel
from app.models.material import MaterialChunkModel, MaterialModel
from app.models.matrix import ModuleModel
from app.schemas.material import MaterialChunk, RetrievalResult

logger = get_logger(__name__)


def _tokenize(text: str) -> List[str]:
    """Tách từ đơn giản cho tiếng Việt và tiếng Anh."""
    words = re.findall(r"\w+", text.lower())
    # Loại bỏ các từ quá ngắn (dưới 2 ký tự)
    return [w for w in words if len(w) >= 2]


class BM25Ranker:
    """Thuật toán xếp hạng BM25 thuần Python (Okapi BM25)."""
    def __init__(self, corpus: List[str], k1: float = 1.5, b: float = 0.75):
        self.k1 = k1
        self.b = b
        self.corpus_size = len(corpus)
        self.doc_lens = []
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
            # IDF calculation with smoothing
            idf = math.log((self.corpus_size - df + 0.5) / (df + 0.5) + 1.0)

            for idx, doc_toks in enumerate(self.doc_tokens):
                tf = doc_toks.count(token)
                if tf == 0:
                    continue
                d_len = self.doc_lens[idx]
                denom = tf + self.k1 * (1 - self.b + self.b * (d_len / self.avg_doc_len))
                scores[idx] += idf * (tf * (self.k1 + 1.0)) / denom

        return scores


def retrieve(
    course_id: int,
    module_id: Optional[str] = None,
    clo_ids: Optional[List[str]] = None,
    query: str = "",
    top_k: int = 3,
    db: Optional[Session] = None,
) -> RetrievalResult:
    """Tra cứu ngữ cảnh phục vụ sinh câu hỏi theo SPEC N9.
    
    Tự động phân biệt hai tình huống:
    1. Có tài liệu: Tra cứu top_k đoạn trích xuất phù hợp nhất.
    2. Không có tài liệu: Fallback an toàn về nội dung đề cương chi tiết.
    """
    if db is None:
        raise ValueError("Session cơ sở dữ liệu 'db' không được là None.")

    # 1. Kiểm tra xem học phần đã có chunk tài liệu nào chưa
    chunks_query = db.query(MaterialChunkModel).filter_by(course_id=course_id)
    total_chunks = chunks_query.count()

    # TÌNH HUỐNG 1: KHÔNG CÓ TÀI LIỆU -> FALLBACK VỀ ĐỀ CƯƠNG CHI TIẾT
    if total_chunks == 0:
        logger.info("Học phần %d không có tài liệu tham khảo. Sử dụng ngữ liệu fallback từ đề cương chi tiết.", course_id)
        
        # Lấy thông tin module và CLO từ đề cương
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
        if target_mod:
            context_lines.append(f"- Module / Chương: {target_mod.ten} (Mã kiến thức: {target_mod.ma_kien_thuc})")
            if target_mod.noi_dung:
                context_lines.append(f"- Nội dung cốt lõi: {target_mod.noi_dung}")
            if target_mod.clo_ids:
                context_lines.append(f"- Chuẩn đầu ra (CLO) liên kết: {', '.join(target_mod.clo_ids)}")

        # Bổ sung mô tả chi tiết của các CLO nếu có trong đề cương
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
            chunks=[],
        )

    # TÌNH HUỐNG 2: CÓ TÀI LIỆU -> TÌM KIẾM TRONG CSDL CHUNKS
    all_chunks: List[MaterialChunkModel] = chunks_query.all()

    # Bộ lọc ưu tiên theo module_id nếu có
    candidate_chunks: List[MaterialChunkModel] = []
    if module_id:
        candidate_chunks = [c for c in all_chunks if c.module_id == module_id]

    # Nếu không có chunk nào khớp chính xác module_id, sử dụng toàn bộ chunks của học phần
    if not candidate_chunks:
        candidate_chunks = all_chunks

    # Nếu có query tìm kiếm: Dùng BM25 để xếp hạng
    scored_chunks: List[Tuple[float, MaterialChunkModel]] = []
    search_query = query.strip()
    if not search_query and module_id:
        # Nếu query rỗng, tạo query từ tên và nội dung của module
        mod = db.query(ModuleModel).filter_by(course_id=course_id, module_code=module_id).first()
        if mod:
            search_query = f"{mod.ten} {mod.noi_dung or ''}"

    if search_query:
        corpus = [c.text for c in candidate_chunks]
        ranker = BM25Ranker(corpus)
        scores = ranker.score(search_query)
        for score, chunk in zip(scores, candidate_chunks):
            # Tăng điểm nếu khớp CLO
            bonus = 0.0
            if clo_ids and chunk.clo_ids:
                if any(clo in chunk.clo_ids for clo in clo_ids):
                    bonus += 1.5
            scored_chunks.append((score + bonus, chunk))

        # Sắp xếp theo điểm giảm dần
        scored_chunks.sort(key=lambda x: x[0], reverse=True)
        top_candidates = [c for _, c in scored_chunks[:top_k]]
    else:
        top_candidates = candidate_chunks[:top_k]

    # Xây dựng Context và Source Refs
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
        "Đã tra cứu ngữ liệu học phần %d: %d chunks từ %d nguồn.",
        course_id,
        len(result_chunks),
        len(sorted_refs),
    )

    return RetrievalResult(
        context=full_context,
        source_refs=sorted_refs,
        has_material=True,
        chunks=result_chunks,
    )

