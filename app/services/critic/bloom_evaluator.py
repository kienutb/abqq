"""Bloom pedagogical level evaluator component (SPEC line 116 & skill aqbb-quality-critic)."""

import json
import re
from typing import Dict, List
from app.core.llm_client import (
    build_generation_config,
    generate_content_with_fallback_async,
    get_gemini_client,
    get_model_chain_for_role,
    resolve_api_key,
)
from app.core.logging import get_logger
from app.schemas.critic import BloomBatchLLMOutput, BloomEvaluation, BloomLLMOutput
from app.schemas.question import Question

logger = get_logger(__name__)

BLOOM_LEVELS = ["nho", "hieu", "van_dung", "phan_tich", "danh_gia", "sang_tao"]


def _parse_json_safe(raw_text: str) -> dict:
    cleaned = (raw_text or "").strip()
    cleaned = re.sub(r"^```(?:json)?\s*", "", cleaned, flags=re.IGNORECASE)
    cleaned = re.sub(r"\s*```$", "", cleaned).strip()
    return json.loads(cleaned)


def _rule_based_bloom_heuristic(question: Question) -> str:
    """Heuristic đơn giản nhận diện mức Bloom ngoại tuyến."""
    text = question.noi_dung.lower()
    if any(k in text for k in ["định nghĩa", "khái niệm", "nêu tên", "liệt kê", "ký hiệu"]):
        return "nho"
    elif any(k in text for k in ["giải thích", "phân biệt", "ý nghĩa", "minh họa", "tại sao"]):
        return "hieu"
    elif any(k in text for k in ["tính toán", "áp dụng", "giải bài", "viết hàm", "thực thi"]):
        return "van_dung"
    elif any(k in text for k in ["phân tích", "so sánh", "mối liên hệ", "tìm lỗi", "cấu trúc"]):
        return "phan_tich"
    elif any(k in text for k in ["đánh giá", "nhận xét", "tối ưu", "chọn giải pháp", "phản biện"]):
        return "danh_gia"
    elif any(k in text for k in ["thiết kế", "đề xuất", "sáng tạo", "xây dựng mô hình"]):
        return "sang_tao"
    return question.bloom.lower()


class BloomEvaluator:
    """Bộ thẩm định mức độ nhận thức Bloom thực tế của câu hỏi."""

    def __init__(self, client=None):
        self.client = client if client is not None else get_gemini_client()
        chain = get_model_chain_for_role("critic_evaluator")
        self.model_name = chain[0] if chain else "gemini-3.5-flash-lite"

    async def evaluate(self, question: Question) -> BloomEvaluation:
        """Đánh giá và phân loại lại mức Bloom thực tế."""
        expected_bloom = question.bloom.lower()

        # Offline fallback
        if not self.client and not resolve_api_key():
            predicted = _rule_based_bloom_heuristic(question)
            is_pass = (predicted == expected_bloom)
            return BloomEvaluation(
                pass_=is_pass,
                bloom_du_doan=predicted,
                ly_do=(
                    f"Mức nhận thức thực tế '{predicted}' khớp với mức thiết kế (Heuristic)."
                    if is_pass
                    else f"Câu hỏi yêu cầu mức nhận thức '{predicted}' nhưng nhãn thiết kế là '{expected_bloom}'."
                ),
            )

        prompt = (
            "Bạn là Chuyên gia Đánh giá Khảo thí Giáo dục Đại học.\n"
            "Hãy đọc câu hỏi thi dưới đây và xác định mức độ nhận thức thực tế sinh viên cần có để trả lời theo thang Bloom 6 mức:\n"
            "- nho (Nhớ: nhắc lại định nghĩa, công thức, sự kiện)\n"
            "- hieu (Hiểu: giải thích ý nghĩa, phân biệt khái niệm, minh họa)\n"
            "- van_dung (Vận dụng: tính toán, áp dụng công thức giải bài toán cụ thể)\n"
            "- phan_tich (Phân tích: chia nhỏ vấn đề, so sánh đối chiếu, tìm lỗi, phân tích cấu trúc)\n"
            "- danh_gia (Đánh giá: nhận xét ưu nhược điểm, thẩm định, chọn giải pháp tối ưu kèm biện luận)\n"
            "- sang_tao (Sáng tạo: thiết kế, đề xuất mô hình/thuật toán mới)\n\n"
            f"NỘI DUNG CÂU HỎI:\n{question.noi_dung}\n\n"
            "YÊU CẦU ĐẦU RA:\n"
            "Trả về JSON:\n"
            "{\n"
            '  "bloom_du_doan": "nho|hieu|van_dung|phan_tich|danh_gia|sang_tao",\n'
            '  "ly_do": "Giải thích ngắn gọn lý do phân loại nhận thức..."\n'
            "}"
        )

        try:
            resp, _ = await generate_content_with_fallback_async(
                role="critic_evaluator",
                contents=prompt,
                config=build_generation_config(
                    "critic_evaluator",
                    response_mime_type="application/json",
                    response_schema=BloomLLMOutput,
                ),
                client=self.client,
            )
            data = _parse_json_safe(resp.text)
            predicted = str(data.get("bloom_du_doan", "")).strip().lower()
            explanation = data.get("ly_do", "")

            if predicted not in BLOOM_LEVELS:
                predicted = _rule_based_bloom_heuristic(question)

            is_pass = (predicted == expected_bloom)
            return BloomEvaluation(
                pass_=is_pass,
                bloom_du_doan=predicted,
                ly_do=(
                    f"Mức nhận thức '{predicted}' khớp hoàn toàn với thiết kế. {explanation}"
                    if is_pass
                    else f"Câu hỏi đòi hỏi nhận thức mức '{predicted}' (thiết kế ghi '{expected_bloom}'). {explanation}"
                ),
            )
        except Exception as e:
            logger.warning("Lỗi khi gọi Bloom Evaluator: %s", str(e))
            predicted = _rule_based_bloom_heuristic(question)
            is_pass = (predicted == expected_bloom)
            return BloomEvaluation(
                pass_=is_pass,
                bloom_du_doan=predicted,
                ly_do=f"Đánh giá Heuristic ngoại tuyến do lỗi API ({str(e)}).",
            )

    async def evaluate_batch(
        self,
        questions: List[Question],
        batch_size: int = 8,
    ) -> Dict[str, BloomEvaluation]:
        """Chấm mức Bloom theo lô (tối đa batch_size câu / 1 request) để tiết kiệm RPM/token."""
        results: Dict[str, BloomEvaluation] = {}
        if not questions:
            return results

        if not self.client and not resolve_api_key():
            for q in questions:
                results[q.id] = await self.evaluate(q)
            return results

        for start in range(0, len(questions), max(1, batch_size)):
            chunk = questions[start : start + max(1, batch_size)]
            if len(chunk) == 1:
                results[chunk[0].id] = await self.evaluate(chunk[0])
                continue

            q_blocks = "\n".join(
                f"- id: \"{q.id}\" | noi_dung: {q.noi_dung.strip()}"
                for q in chunk
            )
            prompt = (
                "Bạn là Chuyên gia Đánh giá Khảo thí Giáo dục Đại học.\n"
                "Hãy đọc danh sách câu hỏi dưới đây và phân loại mức độ nhận thức Bloom thực tế cho từng câu theo 6 mức:\n"
                "nho (Nhớ), hieu (Hiểu), van_dung (Vận dụng), phan_tich (Phân tích), danh_gia (Đánh giá), sang_tao (Sáng tạo).\n\n"
                f"DANH SÁCH CÂU HỎI:\n{q_blocks}\n\n"
                "Trả về JSON gồm danh sách `items` khớp đầy đủ từng `id`."
            )
            try:
                resp, _ = await generate_content_with_fallback_async(
                    role="critic_evaluator",
                    contents=prompt,
                    config=build_generation_config(
                        "critic_evaluator",
                        response_mime_type="application/json",
                        response_schema=BloomBatchLLMOutput,
                    ),
                    client=self.client,
                )
                data = _parse_json_safe(resp.text)
                by_id = {
                    str(item.get("id", "")).strip(): item
                    for item in (data.get("items") or [])
                    if isinstance(item, dict)
                }
                for q in chunk:
                    expected_bloom = q.bloom.lower()
                    item = by_id.get(q.id)
                    if item is None:
                        results[q.id] = await self.evaluate(q)
                        continue
                    predicted = str(item.get("bloom_du_doan", "")).strip().lower()
                    explanation = str(item.get("ly_do", "")).strip()
                    if predicted not in BLOOM_LEVELS:
                        predicted = _rule_based_bloom_heuristic(q)
                    is_pass = (predicted == expected_bloom)
                    results[q.id] = BloomEvaluation(
                        pass_=is_pass,
                        bloom_du_doan=predicted,
                        ly_do=(
                            f"Mức nhận thức '{predicted}' khớp hoàn toàn với thiết kế. {explanation}"
                            if is_pass
                            else f"Câu hỏi đòi hỏi nhận thức mức '{predicted}' (thiết kế ghi '{expected_bloom}'). {explanation}"
                        ),
                    )
            except Exception as exc:
                logger.warning("Batch Bloom Evaluator thất bại (%s); chuyển fallback đánh giá từng câu.", str(exc))
                for q in chunk:
                    results[q.id] = await self.evaluate(q)

        return results

