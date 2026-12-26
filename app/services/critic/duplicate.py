"""Duplicate question detector using Cosine Similarity (SPEC line 115 & skill aqbb-quality-critic)."""

import math
import re
from typing import Any, Dict, List, Optional, Tuple
from app.schemas.critic import DuplicateEvaluation
from app.schemas.question import Question


def _get_ngrams(text: str, n: int = 3) -> Dict[str, int]:
    """Tạo vector đếm n-gram ký tự cho văn bản tiếng Việt."""
    clean = re.sub(r"\s+", " ", text.lower().strip())
    ngrams: Dict[str, int] = {}
    if len(clean) < n:
        ngrams[clean] = 1
        return ngrams
    for i in range(len(clean) - n + 1):
        gram = clean[i:i + n]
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


class DuplicateDetector:
    """Bộ kiểm tra chống trùng lặp câu hỏi trong ngân hàng."""

    def __init__(self, threshold: float = 0.85):
        self.threshold = threshold

    def evaluate(
        self,
        target_question: Question,
        bank_questions: List[Question],
    ) -> DuplicateEvaluation:
        """So sánh câu hỏi mục tiêu với tất cả câu hỏi khác trong ngân hàng."""
        max_sim = 0.0
        nearest_id: Optional[str] = None
        target_text = target_question.noi_dung.strip()

        for q in bank_questions:
            # Bỏ qua chính nó
            if q.id == target_question.id:
                continue

            sim = calculate_cosine_similarity(target_text, q.noi_dung.strip())
            if sim > max_sim:
                max_sim = sim
                nearest_id = q.id

        is_pass = max_sim < self.threshold
        reason = (
            f"Không phát hiện trùng lặp. Độ tương đồng cao nhất là {round(max_sim, 3)} (ngưỡng {self.threshold})."
            if is_pass
            else f"Nghi ngờ trùng lặp với câu {nearest_id}: độ tương đồng {round(max_sim, 3)} >= {self.threshold}."
        )

        return DuplicateEvaluation(
            pass_=is_pass,
            cau_gan_nhat=nearest_id if not is_pass else None,
            do_tuong_dong=round(max_sim, 3),
            ly_do=reason,
        )

    def find_duplicate_pairs(self, questions: List[Any]) -> List[Dict[str, Any]]:
        """Tìm các cặp câu hỏi có độ tương đồng >= threshold."""
        pairs = []
        n = len(questions)
        for i in range(n):
            for j in range(i + 1, n):
                q1 = questions[i]
                q2 = questions[j]
                t1 = getattr(q1, "noi_dung", "") or ""
                t2 = getattr(q2, "noi_dung", "") or ""
                sim = calculate_cosine_similarity(t1.strip(), t2.strip())
                if sim >= self.threshold:
                    pairs.append({"q1": q1, "q2": q2, "similarity": sim})
        return pairs

