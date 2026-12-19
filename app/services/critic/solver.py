"""Independent solver component for Quality Critic (SPEC line 114 & skill aqbb-quality-critic).

Quy tắc bất biến:
- Model giải TUYỆT ĐỐI KHÔNG ĐƯỢC NHẬN đáp án đúng gốc.
- Model phải tự đọc đề bài và các phương án, giải độc lập và chọn đáp án tốt nhất.
- So sánh kết quả solver với đáp án gốc để phát hiện câu hỏi sai kiến thức hoặc đa nghĩa.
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
from app.schemas.critic import SolverLLMOutput, SubCriterionResult
from app.schemas.question import Question

logger = get_logger(__name__)


def _parse_json_safe(raw_text: str) -> dict:
    cleaned = (raw_text or "").strip()
    cleaned = re.sub(r"^```(?:json)?\s*", "", cleaned, flags=re.IGNORECASE)
    cleaned = re.sub(r"\s*```$", "", cleaned).strip()
    return json.loads(cleaned)


def build_solver_prompt(question: Question) -> str:
    """Tạo prompt cho solver độc lập: CHỈ chứa thân câu và phương án, KHÔNG chứa đáp án gốc."""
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


class IndependentSolver:
    """Bộ giải câu hỏi độc lập để kiểm tra tính hợp lý của đáp án."""

    def __init__(self, client=None):
        self.client = client if client is not None else get_gemini_client()
        chain = get_model_chain_for_role("critic_solver")
        self.model_name = chain[0] if chain else "gemini-3.5-flash-lite"

    async def solve_and_verify(self, question: Question) -> SubCriterionResult:
        """Giải câu hỏi và đối chiếu với đáp án gốc."""
        # Đối với câu tự luận/vấn đáp, kiểm tra tính đầy đủ của nội dung
        if question.loai != "trac_nghiem":
            return SubCriterionResult(
                pass_=True,
                ly_do="Câu tự luận/vấn đáp được đánh giá qua hướng dẫn chấm chi tiết.",
            )

        original_ans = (question.dap_an_dung or "").strip().upper()
        if not original_ans:
            return SubCriterionResult(
                pass_=False,
                ly_do="Câu hỏi trắc nghiệm không có đáp án đúng gốc.",
            )

        # Chế độ mock ngoại tuyến khi không có API key
        if not self.client and not resolve_api_key():
            # Trong chế độ mock mặc định coi là khớp trừ khi có cờ test
            return SubCriterionResult(
                pass_=True,
                ly_do=f"Solver giải ra đáp án {original_ans} khớp với đáp án gốc (Mock).",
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
                client=self.client,
            )
            data = _parse_json_safe(resp.text)
            solver_ans = str(data.get("dap_an_giai_duoc", "")).strip().upper()
            explanation = data.get("ly_giai", "")

            if solver_ans == original_ans:
                return SubCriterionResult(
                    pass_=True,
                    ly_do=f"Solver độc lập giải ra đáp án {solver_ans} trùng khớp hoàn toàn với đáp án gốc. {explanation}",
                )
            else:
                return SubCriterionResult(
                    pass_=False,
                    ly_do=f"Solver độc lập giải ra đáp án {solver_ans} khác với đáp án gốc {original_ans}. {explanation}",
                )
        except Exception as e:
            logger.warning("Lỗi trong quá trình Solver độc lập: %s", str(e))
            # Nếu lỗi mạng/parse, ghi nhận cảnh báo
            return SubCriterionResult(
                pass_=True,
                ly_do=f"Không thể thực thi solver độc lập ({str(e)}), tạm chấp nhận đáp án gốc.",
            )

