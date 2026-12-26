"""Independent solver component for Quality Critic (SPEC line 114 & skill aqbb-quality-critic).

Quy tắc bất biến:
- Model giải TUYỆT ĐỐI KHÔNG ĐƯỢC NHẬN đáp án đúng gốc đối với câu trắc nghiệm.
- Đối với câu tự luận/vấn đáp, đánh giá tính rõ ràng của đề bài và mức độ khớp thang điểm/hướng dẫn chấm.
- Fail-closed: Khi thiếu API key hoặc lỗi kết nối/parse LLM -> trả về pass=False để không lọt câu lỗi.
"""

import json
import re
from app.core.llm_client import (
    build_generation_config,
    generate_content_with_fallback_async,
    get_gemini_client,
    get_model_chain_for_role,
    resolve_api_key,
)
from app.core.logging import get_logger
from app.schemas.critic import EssaySolverLLMOutput, SolverLLMOutput, SubCriterionResult
from app.schemas.question import Question

logger = get_logger(__name__)


def _parse_json_safe(raw_text: str) -> dict:
    cleaned = (raw_text or "").strip()
    cleaned = re.sub(r"^```(?:json)?\s*", "", cleaned, flags=re.IGNORECASE)
    cleaned = re.sub(r"\s*```$", "", cleaned).strip()
    return json.loads(cleaned)


def build_solver_prompt(question: Question) -> str:
    """Tạo prompt cho solver độc lập trắc nghiệm: CHỈ chứa thân câu và phương án, KHÔNG chứa đáp án gốc."""
    options_text = ""
    if question.phuong_an:
        options_text = "\n".join(f"{opt.key}. {opt.text}" for opt in question.phuong_an)

    return (
        "Bạn là Giảng viên Đại học phản biện đề thi độc lập.\n"
        "Hãy đọc câu hỏi dưới đây, tự suy luận, giải quyết vấn đề và chọn đáp án chính xác nhất.\n"
        "TUYỆT ĐỐI chọn đáp án dựa trên kiến thức khoa học chuẩn xác.\n\n"
        f"NỘI DUNG CÂU HỎI:\n{question.noi_dung}\n\n"
        f"CÁC PHƯƠNG ÁN LỰA CHỌN:\n{options_text}\n\n"
        "YÊU CẦU ĐẦU RA:\n"
        "Trả về JSON đúng cấu trúc sau:\n"
        "{\n"
        '  "dap_an_giai_duoc": "A",\n'
        '  "ly_giai": "Giải thích ngắn gọn vì sao chọn phương án này..."\n'
        "}"
    )


def build_essay_solver_prompt(question: Question) -> str:
    """Tạo prompt thẩm định độc lập cho câu hỏi Tự luận / Vấn đáp (kiểm tra rõ đề và khớp rubric)."""
    rubric_lines = []
    for item in (question.huong_dan_cham or []):
        rubric_lines.append(f"- Ý {item.y} ({item.diem} điểm): {item.noi_dung}")
    rubric_text = "\n".join(rubric_lines) if rubric_lines else "(Không có hướng dẫn chấm)"

    return (
        "Bạn là Giảng viên Đại học phản biện đề thi độc lập.\n"
        "Hãy thẩm định câu hỏi tự luận/vấn đáp dưới đây theo 2 tiêu chí:\n"
        "1. Đề bài có rõ ràng, đầy đủ dữ kiện, không mơ hồ và có thể giải được theo kiến thức học phần không?\n"
        "2. Hướng dẫn chấm (rubric) có giải quyết đúng trọng tâm yêu cầu của đề bài và phân bổ điểm hợp lý không?\n\n"
        f"LOẠI CÂU: {question.loai}\n"
        f"ĐIỂM TỐI ĐA: {question.diem}\n"
        f"ĐỀ BÀI:\n{question.noi_dung}\n\n"
        f"HƯỚNG DẪN CHẤM:\n{rubric_text}\n\n"
        "Trả về JSON đúng cấu trúc:\n"
        "{\n"
        '  "dat_yeu_cau": true,\n'
        '  "ly_giai": "Nhận xét ngắn gọn về độ rõ ràng của đề bài và sự phù hợp của hướng dẫn chấm..."\n'
        "}"
    )


class IndependentSolver:
    """Bộ giải câu hỏi độc lập (Fail-closed) để kiểm tra tính hợp lý của đáp án & rubric."""

    def __init__(self, client=None):
        self.client = client
        chain = get_model_chain_for_role("critic_solver")
        self.model_name = chain[0] if chain else "gemini-3.5-flash-lite"

    async def solve_and_verify(self, question: Question) -> SubCriterionResult:
        """Giải câu hỏi và đối chiếu với đáp án gốc (trắc nghiệm) hoặc thẩm định rubric (tự luận/vấn đáp)."""
        active_client = self.client if self.client is not None else get_gemini_client()
        if not active_client and not resolve_api_key():
            return SubCriterionResult(
                pass_=False,
                ly_do="Không thể thực thi thẩm định độc lập do thiếu cấu hình GEMINI_API_KEY (fail-closed).",
            )

        if question.loai in {"tu_luan", "van_dap"}:
            if not question.huong_dan_cham or question.diem is None or question.diem <= 0:
                return SubCriterionResult(
                    pass_=False,
                    ly_do="Câu tự luận/vấn đáp thiếu điểm tối đa hoặc thiếu hướng dẫn chấm chi tiết.",
                )

            prompt = build_essay_solver_prompt(question)
            try:
                resp, _ = await generate_content_with_fallback_async(
                    role="critic_solver",
                    contents=prompt,
                    config=build_generation_config(
                        "critic_solver",
                        response_mime_type="application/json",
                        response_schema=EssaySolverLLMOutput,
                    ),
                    client=active_client,
                )
                data = _parse_json_safe(resp.text)
                is_ok = bool(data.get("dat_yeu_cau", False))
                explanation = str(data.get("ly_giai", "")).strip()
                return SubCriterionResult(
                    pass_=is_ok,
                    ly_do=explanation or (
                        "Đề bài rõ ràng và hướng dẫn chấm phù hợp."
                        if is_ok
                        else "Đề bài hoặc hướng dẫn chấm chưa đạt yêu cầu thẩm định độc lập."
                    ),
                )
            except Exception as e:
                logger.warning("Lỗi khi thẩm định độc lập câu tự luận/vấn đáp: %s", str(e))
                return SubCriterionResult(
                    pass_=False,
                    ly_do=f"Không thể hoàn tất thẩm định độc lập câu tự luận/vấn đáp (fail-closed): {str(e)}",
                )

        # Trắc nghiệm
        original_ans = (question.dap_an_dung or "").strip().upper()
        if original_ans not in {"A", "B", "C", "D"}:
            return SubCriterionResult(
                pass_=False,
                ly_do="Câu hỏi trắc nghiệm không có đáp án đúng gốc hợp lệ (A/B/C/D).",
            )

        prompt = build_solver_prompt(question)
        try:
            resp, _ = await generate_content_with_fallback_async(
                role="critic_solver",
                contents=prompt,
                config=build_generation_config(
                    "critic_solver",
                    response_mime_type="application/json",
                    response_schema=SolverLLMOutput,
                ),
                client=active_client,
            )
            data = _parse_json_safe(resp.text)
            solver_ans = str(data.get("dap_an_giai_duoc", "")).strip().upper()
            explanation = str(data.get("ly_giai", "")).strip()

            if solver_ans == original_ans:
                return SubCriterionResult(
                    pass_=True,
                    ly_do=f"Solver độc lập giải ra đáp án {solver_ans} trùng khớp hoàn toàn với đáp án gốc. {explanation}".strip(),
                )
            return SubCriterionResult(
                pass_=False,
                ly_do=f"Solver độc lập giải ra đáp án {solver_ans} khác với đáp án gốc {original_ans}. {explanation}".strip(),
            )
        except Exception as e:
            logger.warning("Lỗi trong quá trình Solver độc lập (fail-closed): %s", str(e))
            return SubCriterionResult(
                pass_=False,
                ly_do=f"Lỗi khi thực thi solver độc lập (fail-closed): {str(e)}",
            )
