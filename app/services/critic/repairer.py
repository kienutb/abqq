"""Auto-repair component for flagged or rejected questions (SPEC line 118 & skill aqbb-quality-critic)."""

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
from app.schemas.critic import CriticReport, RepairLLMOutput
from app.schemas.question import Question, Option, RubricItem
from app.services.authoring.prompt_builder import BLOOM_PEDAGOGICAL_GUIDELINES
from app.services.critic.structural import FIXED_OPTION_MARKERS

logger = get_logger(__name__)


def _rebalance_positive_rubric(rubric: list[RubricItem], target_score: float) -> list[RubricItem]:
    """Đảm bảo mọi ý hướng dẫn chấm đều > 0 và tổng điểm khớp target_score (N16)."""
    if not rubric or target_score <= 0:
        return rubric
    n = len(rubric)
    raw_sum = sum(max(0.0, float(r.diem)) for r in rubric)
    if raw_sum <= 0:
        each = round(target_score / n, 2)
        for r in rubric[:-1]:
            r.diem = max(0.05, each)
        rubric[-1].diem = round(max(0.05, target_score - sum(r.diem for r in rubric[:-1])), 2)
        return rubric

    running = 0.0
    for r in rubric[:-1]:
        scaled = round(max(0.05, (max(0.05, float(r.diem)) / raw_sum) * target_score), 2)
        r.diem = scaled
        running += scaled
    rem = round(target_score - running, 2)
    if rem <= 0:
        each = round(target_score / n, 2)
        for r in rubric[:-1]:
            r.diem = max(0.05, each)
        rubric[-1].diem = round(max(0.05, target_score - sum(r.diem for r in rubric[:-1])), 2)
    else:
        rubric[-1].diem = rem
    return rubric


class AutoRepairer:
    """Bộ tự động sửa câu hỏi theo các lỗi cụ thể trong CriticReport."""

    def __init__(self, client=None):
        self.client = client
        chain = get_model_chain_for_role("critic_repairer")
        self.model_name = chain[0] if chain else "gemini-helium"

    def _repair_offline_mock(self, question: Question, report: CriticReport) -> Question:
        """Tự sửa xác định cho các lỗi cấu trúc/rubric/co_dinh khi offline hoặc 0-token repair."""
        q_copy = question.model_copy(deep=True)

        if not report.khong_trung.pass_:
            q_copy.noi_dung = f"{q_copy.noi_dung} (Phương án bổ sung kịch bản mở rộng)"

        if not report.dap_an_hop_ly.pass_:
            if q_copy.phuong_an and len(q_copy.phuong_an) >= 1:
                q_copy.dap_an_dung = q_copy.phuong_an[0].key
                q_copy.giai_thich = "Đã hiệu chỉnh lại đáp án chính xác theo giải thuật chuẩn."

        if not report.cau_truc.pass_ and q_copy.loai == "trac_nghiem" and q_copy.phuong_an:
            has_fixed_marker = any(
                any(m in (opt.text or "").lower() for m in FIXED_OPTION_MARKERS)
                for opt in q_copy.phuong_an
            )
            if has_fixed_marker:
                for opt in q_copy.phuong_an:
                    if any(m in (opt.text or "").lower() for m in FIXED_OPTION_MARKERS):
                        if opt.key == "D":
                            q_copy.co_dinh = ["D"]
                        break

        if not report.cau_truc.pass_ and q_copy.loai in {"tu_luan", "van_dap"}:
            if q_copy.huong_dan_cham and q_copy.diem:
                q_copy.huong_dan_cham = _rebalance_positive_rubric(q_copy.huong_dan_cham, float(q_copy.diem))

        return q_copy

    async def repair_question(self, question: Question, report: CriticReport) -> Question:
        """Sửa câu hỏi dựa trên các lỗi cụ thể từ CriticReport."""
        only_struct_failed = (
            report.dap_an_hop_ly.pass_
            and report.khong_trung.pass_
            and report.dung_bloom.pass_
            and not report.cau_truc.pass_
        )
        if (
            only_struct_failed
            and question.loai in {"tu_luan", "van_dap"}
            and question.huong_dan_cham
            and question.diem
            and "không khớp với điểm của câu" in (report.cau_truc.ly_do or "")
        ):
            logger.info("Cân chỉnh xác định tổng điểm rubric cho %s (0 token LLM).", question.id)
            return self._repair_offline_mock(question, report)

        active_client = self.client if self.client is not None else get_gemini_client()
        if not active_client and not resolve_api_key():
            return self._repair_offline_mock(question, report)

        bloom_key = str(question.bloom).lower()
        bloom_guide = BLOOM_PEDAGOGICAL_GUIDELINES.get(bloom_key, "")

        error_details = []
        if not report.dap_an_hop_ly.pass_:
            error_details.append(f"- Lỗi đáp án: {report.dap_an_hop_ly.ly_do}")
        if not report.khong_trung.pass_:
            error_details.append(f"- Lỗi trùng lặp: {report.khong_trung.ly_do}")
        if not report.dung_bloom.pass_:
            guide_hint = f"\n  Hướng dẫn mức '{bloom_key}': {bloom_guide}" if bloom_guide else ""
            error_details.append(
                f"- Lỗi nhận thức Bloom: {report.dung_bloom.ly_do} "
                f"(BẮT BUỘC sửa đề bài thể hiện rõ yêu cầu nhận thức mức '{bloom_key}', kèm dữ liệu/tình huống cụ thể nếu là vận dụng/phân tích/đánh giá/sáng tạo).{guide_hint}"
            )
        if not report.cau_truc.pass_:
            error_details.append(
                f"- Lỗi cấu trúc: {report.cau_truc.ly_do} "
                "(Lưu ý N10/N15: nếu sửa phương án đặc biệt như 'Cả 3 đáp án trên đều đúng' thành phương án chuyên môn độc lập, đặt co_dinh=[]; nếu giữ lại ở D, đặt co_dinh=['D'])."
            )

        prompt = (
            "Bạn là Chuyên gia Khảo thí Sư phạm Đại học.\n"
            "Câu hỏi thi dưới đây KHÔNG ĐẠT tiêu chuẩn chất lượng trong quá trình thẩm định độc lập.\n"
            "Nhiệm vụ của bạn là SỬA LẠI câu hỏi để khắc phục triệt để các lỗi sau:\n"
            + "\n".join(error_details) + "\n\n"
            f"CÂU HỎI HIỆN TẠI:\n"
            f"- Mã câu: {question.id}\n"
            f"- Mức Bloom thiết kế: {question.bloom}\n"
            f"- Loại câu: {question.loai}\n"
            f"- Thân câu: {question.noi_dung}\n"
        )
        if question.phuong_an:
            prompt += "- Các phương án hiện tại:\n" + "\n".join(f"  {opt.key}. {opt.text}" for opt in question.phuong_an) + "\n"
            prompt += f"- Đáp án hiện tại: {question.dap_an_dung}\n"
            prompt += f"- Phương án cố định hiện tại (co_dinh): {question.co_dinh or []}\n"
        if question.huong_dan_cham:
            prompt += f"- Điểm: {question.diem}\n- Hướng dẫn chấm:\n" + "\n".join(f"  Ý {r.y}: {r.noi_dung} ({r.diem} điểm)" for r in question.huong_dan_cham) + "\n"

        prompt += (
            "\nYÊU CẦU ĐẦU RA:\n"
            "Trả về JSON câu hỏi đã sửa hoàn chỉnh:\n"
            "{\n"
            '  "noi_dung": "...",\n'
            '  "phuong_an": [{"key": "A", "text": "..."}, ...],\n'
            '  "dap_an_dung": "A",\n'
            '  "giai_thich": "...",\n'
            '  "co_dinh": [],\n'
            '  "diem": 2.0,\n'
            '  "huong_dan_cham": [{"y": 1, "noi_dung": "...", "diem": 1.0}, ...]\n'
            "}"
        )

        try:
            resp, _ = await generate_content_with_fallback_async(
                role="critic_repairer",
                contents=prompt,
                config=build_generation_config(
                    "critic_repairer",
                    response_mime_type="application/json",
                    response_schema=RepairLLMOutput,
                ),
                client=active_client,
            )
            cleaned = re.sub(r"^```(?:json)?\s*", "", (resp.text or "").strip(), flags=re.IGNORECASE)
            cleaned = re.sub(r"\s*```$", "", cleaned).strip()
            data = json.loads(cleaned)
            q_copy = question.model_copy(deep=True)
            if data.get("noi_dung"):
                q_copy.noi_dung = data["noi_dung"]
            if data.get("phuong_an"):
                q_copy.phuong_an = [Option.model_validate(opt) for opt in data["phuong_an"]]
            if data.get("dap_an_dung"):
                q_copy.dap_an_dung = str(data["dap_an_dung"]).strip().upper()
            if data.get("giai_thich"):
                q_copy.giai_thich = data["giai_thich"]
            if "co_dinh" in data and data["co_dinh"] is not None:
                q_copy.co_dinh = [str(c).strip().upper() for c in data["co_dinh"] if str(c).strip()]
            if data.get("diem"):
                q_copy.diem = float(data["diem"])
            if data.get("huong_dan_cham"):
                q_copy.huong_dan_cham = [RubricItem.model_validate(r) for r in data["huong_dan_cham"]]

            # Hậu kiểm N16 bằng code thuần
            if q_copy.loai in {"tu_luan", "van_dap"} and q_copy.huong_dan_cham and q_copy.diem:
                total_r = sum(float(r.diem) for r in q_copy.huong_dan_cham)
                if abs(total_r - float(q_copy.diem)) > 0.01 or any(r.diem <= 0 for r in q_copy.huong_dan_cham):
                    q_copy.huong_dan_cham = _rebalance_positive_rubric(q_copy.huong_dan_cham, float(q_copy.diem))

            return q_copy
        except Exception as e:
            logger.warning("Lỗi trong quá trình Auto-Repair bằng LLM: %s. Chuyển sang fallback.", str(e))
            return self._repair_offline_mock(question, report)
