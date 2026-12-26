"""Duplicate question detector using Gemini Embeddings + FAISS (with TF-IDF/n-gram fallback).

SPEC line 115 & skill aqbb-quality-critic:
- Ưu tiên embedding vector (gemini-embedding-2 -> gemini-embedding-001) + FAISS IndexFlatIP.
- Fallback sang cosine n-gram/TF-IDF khi offline hoặc chưa có API key.
- Luôn loại trừ các câu hỏi có trạng thái 'archived' khỏi tập so sánh.
"""

from difflib import SequenceMatcher
import math
import re
from typing import Any, Dict, List, Optional
from app.core.logging import get_logger
from app.schemas.critic import DuplicateEvaluation
from app.schemas.question import Question
from app.services.material.embeddings import (
    embed_texts_async,
    embed_texts_sync,
    is_faiss_available,
)

logger = get_logger(__name__)


def _is_archived(q: Any) -> bool:
    status_val = getattr(q, "status", None)
    if hasattr(status_val, "value"):
        status_val = status_val.value
    return str(status_val or "").strip().lower() == "archived"


def _get_question_code(q: Any) -> str:
    return str(getattr(q, "ma", None) or getattr(q, "id", "") or "")


def _get_ngrams(text: str, n: int = 3) -> Dict[str, int]:
    """Tạo vector đếm n-gram ký tự cho văn bản tiếng Việt."""
    clean = re.sub(r"\s+", " ", text.lower().strip())
    ngrams: Dict[str, int] = {}
    if len(clean) < n:
        ngrams[clean] = 1
        return ngrams
    for i in range(len(clean) - n + 1):
        gram = clean[i : i + n]
        ngrams[gram] = ngrams.get(gram, 0) + 1
    return ngrams


def calculate_cosine_similarity(text1: str, text2: str) -> float:
    """Tính cosine similarity giữa 2 chuỗi văn bản bằng char 3-gram."""
    vec1 = _get_ngrams(text1, 3)
    vec2 = _get_ngrams(text2, 3)

    intersection = set(vec1.keys()) & set(vec2.keys())
    dot_product = sum(vec1[k] * vec2[k] for k in intersection)

    norm1 = math.sqrt(sum(v * v for v in vec1.values()))
    norm2 = math.sqrt(sum(v * v for v in vec2.values()))

    if norm1 == 0.0 or norm2 == 0.0:
        return 0.0

    return dot_product / (norm1 * norm2)


def _offline_text_similarity(text1: str, text2: str) -> float:
    """Độ tương đồng kết hợp offline: max(char 3-gram cosine, token SequenceMatcher)."""
    t1 = re.sub(r"\s+", " ", (text1 or "").strip().lower())
    t2 = re.sub(r"\s+", " ", (text2 or "").strip().lower())
    if not t1 or not t2:
        return 0.0
    ngram_sim = calculate_cosine_similarity(t1, t2)
    seq_sim = SequenceMatcher(None, t1, t2).ratio()
    return max(ngram_sim, seq_sim * 0.98)


def _vector_cosine(v1: List[float], v2: List[float]) -> float:
    if not v1 or not v2 or len(v1) != len(v2):
        return 0.0
    dot = sum(a * b for a, b in zip(v1, v2))
    n1 = math.sqrt(sum(a * a for a in v1))
    n2 = math.sqrt(sum(b * b for b in v2))
    if n1 == 0.0 or n2 == 0.0:
        return 0.0
    return max(0.0, min(1.0, dot / (n1 * n2)))


class DuplicateDetector:
    """Bộ kiểm tra chống trùng lặp câu hỏi trong ngân hàng (FAISS + Gemini Embedding / Offline fallback)."""

    def __init__(self, threshold: float = 0.85, use_embeddings: bool = True):
        self.threshold = threshold
        self.use_embeddings = use_embeddings

    def _build_eval_result(self, max_sim: float, nearest_id: Optional[str]) -> DuplicateEvaluation:
        is_pass = max_sim < self.threshold
        reason = (
            f"Không phát hiện trùng lặp. Độ tương đồng cao nhất là {round(max_sim, 3)} (ngưỡng {self.threshold})."
            if is_pass
            else f"Nghi ngờ trùng lặp với câu {nearest_id}: độ tương đồng {round(max_sim, 3)} >= {self.threshold}."
        )
        return DuplicateEvaluation(
            pass_=is_pass,
            cau_gan_nhat=nearest_id if not is_pass else None,
            do_tuong_dong=round(max(0.0, min(1.0, max_sim)), 3),
            ly_do=reason,
        )

    def evaluate(
        self,
        target_question: Question,
        bank_questions: List[Question],
        precomputed_embeddings: Optional[Dict[str, List[float]]] = None,
    ) -> DuplicateEvaluation:
        """So sánh đồng bộ câu hỏi mục tiêu với các câu hỏi không bị archived trong ngân hàng."""
        target_id = _get_question_code(target_question)
        target_text = (target_question.noi_dung or "").strip()
        active_bank = [
            q for q in bank_questions
            if not _is_archived(q) and _get_question_code(q) != target_id
        ]
        if not active_bank:
            return self._build_eval_result(0.0, None)

        if precomputed_embeddings and target_id in precomputed_embeddings:
            t_vec = precomputed_embeddings[target_id]
            max_sim = 0.0
            nearest_id: Optional[str] = None
            for q in active_bank:
                qid = _get_question_code(q)
                q_vec = precomputed_embeddings.get(qid)
                if q_vec:
                    sim = _vector_cosine(t_vec, q_vec)
                else:
                    sim = _offline_text_similarity(target_text, q.noi_dung or "")
                if sim > max_sim:
                    max_sim = sim
                    nearest_id = qid
            return self._build_eval_result(max_sim, nearest_id)

        max_sim = 0.0
        nearest_id = None
        for q in active_bank:
            sim = _offline_text_similarity(target_text, (q.noi_dung or "").strip())
            if sim > max_sim:
                max_sim = sim
                nearest_id = _get_question_code(q)

        return self._build_eval_result(max_sim, nearest_id)

    async def evaluate_async(
        self,
        target_question: Question,
        bank_questions: List[Question],
        precomputed_embeddings: Optional[Dict[str, List[float]]] = None,
    ) -> DuplicateEvaluation:
        """So sánh bất đồng bộ ưu tiên Gemini Embeddings + FAISS, fallback offline nếu thiếu key/lỗi."""
        target_id = _get_question_code(target_question)
        target_text = (target_question.noi_dung or "").strip()
        active_bank = [
            q for q in bank_questions
            if not _is_archived(q) and _get_question_code(q) != target_id
        ]
        if not active_bank:
            return self._build_eval_result(0.0, None)

        if precomputed_embeddings and target_id in precomputed_embeddings:
            return self.evaluate(target_question, active_bank, precomputed_embeddings=precomputed_embeddings)

        if self.use_embeddings and is_faiss_available():
            texts = [target_text] + [(q.noi_dung or "").strip() for q in active_bank]
            vectors = await embed_texts_async(texts, task_type="SEMANTIC_SIMILARITY")
            if vectors and len(vectors) == len(texts):
                import faiss
                import numpy as np

                dim = len(vectors[0])
                target_vec = np.asarray([vectors[0]], dtype="float32")
                bank_mat = np.asarray(vectors[1:], dtype="float32")
                faiss.normalize_L2(target_vec)
                faiss.normalize_L2(bank_mat)

                index = faiss.IndexFlatIP(dim)
                index.add(bank_mat)
                scores, indices = index.search(target_vec, 1)
                best_idx = int(indices[0][0])
                best_sim = float(scores[0][0])
                nearest_id = _get_question_code(active_bank[best_idx]) if 0 <= best_idx < len(active_bank) else None
                return self._build_eval_result(best_sim, nearest_id)

        return self.evaluate(target_question, active_bank)

    def find_duplicate_pairs(self, questions: List[Any]) -> List[Dict[str, Any]]:
        """Tìm đồng bộ các cặp câu hỏi không bị archived có độ tương đồng >= threshold."""
        active = [q for q in questions if not _is_archived(q)]
        pairs = []
        n = len(active)
        for i in range(n):
            for j in range(i + 1, n):
                q1 = active[i]
                q2 = active[j]
                t1 = getattr(q1, "noi_dung", "") or ""
                t2 = getattr(q2, "noi_dung", "") or ""
                sim = _offline_text_similarity(t1.strip(), t2.strip())
                if sim >= self.threshold:
                    pairs.append({"q1": q1, "q2": q2, "similarity": round(sim, 4)})
        return pairs

    async def find_duplicate_pairs_async(self, questions: List[Any]) -> List[Dict[str, Any]]:
        """Tìm các cặp trùng lặp bằng Gemini Embeddings + FAISS (fallback offline khi không có API)."""
        active = [q for q in questions if not _is_archived(q)]
        n = len(active)
        if n < 2:
            return []

        if self.use_embeddings and is_faiss_available():
            texts = [(getattr(q, "noi_dung", "") or "").strip() for q in active]
            vectors = await embed_texts_async(texts, task_type="SEMANTIC_SIMILARITY")
            if vectors and len(vectors) == n:
                import faiss
                import numpy as np

                dim = len(vectors[0])
                mat = np.asarray(vectors, dtype="float32")
                faiss.normalize_L2(mat)
                index = faiss.IndexFlatIP(dim)
                index.add(mat)

                k = min(n, 20)
                scores, indices = index.search(mat, k)
                pairs: List[Dict[str, Any]] = []
                seen_pairs = set()
                for i in range(n):
                    for pos in range(k):
                        j = int(indices[i][pos])
                        sim = float(scores[i][pos])
                        if j <= i or j >= n:
                            continue
                        if sim >= self.threshold:
                            key = (min(i, j), max(i, j))
                            if key not in seen_pairs:
                                seen_pairs.add(key)
                                pairs.append({"q1": active[i], "q2": active[j], "similarity": round(sim, 4)})
                pairs.sort(key=lambda p: p["similarity"], reverse=True)
                return pairs

        return self.find_duplicate_pairs(active)
