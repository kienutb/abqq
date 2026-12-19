"""Shared Gemini LLM planning helper for Chat Agents (AgentPlanner, MatrixEditAgent, QuestionBankAgent)."""

import json
import re
from typing import Any, Dict, List, Optional
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.core.llm_client import build_generation_config, generate_content_with_fallback, resolve_api_key
from app.core.logging import get_logger
from app.services.agent.tools import TOOL_REGISTRY

logger = get_logger(__name__)


class AgentToolCallLLMOutput(BaseModel):
    """Schema JSON cho từng hành động tool của Chat Agent."""
    tool: str = Field(..., description="Tên tool hợp lệ nằm trong danh sách được phép")
    args_json: str = Field(default="{}", description="Chuỗi JSON object chứa các tham số hợp lệ của tool")


class AgentDecisionLLMOutput(BaseModel):
    """Schema Structured Output cho quyết định phản hồi của Chat Agent."""
    mode: str = Field(..., description="Một trong 3 giá trị: tool_calls, answer, clarification")
    reply: str = Field(..., description="Câu trả lời tiếng Việt ngắn gọn, rõ ràng cho giảng viên")
    tool_actions: List[AgentToolCallLLMOutput] = Field(default_factory=list)


def _describe_tools(allowed_tools: List[str]) -> str:
    """Mô tả ngắn gọn danh sách tool được phép và schema tham số của từng tool."""
    lines: List[str] = []
    for name in allowed_tools:
        meta = TOOL_REGISTRY.get(name)
        if not meta:
            continue
        schema_cls = meta.get("args_schema")
        fields_desc = []
        if schema_cls and hasattr(schema_cls, "model_fields"):
            for fname, finfo in schema_cls.model_fields.items():
                req = "*" if finfo.is_required() else ""
                desc = finfo.description or ""
                fields_desc.append(f"{fname}{req} ({desc})")
        lines.append(f"- `{name}`: {meta.get('description', '')} | Args: {', '.join(fields_desc) or 'không có'}")
    return "\n".join(lines)


def _extract_json_object(raw_text: str) -> Dict[str, Any]:
    """Tách và parse JSON an toàn ngay cả khi LLM bọc markdown code fence."""
    cleaned = (raw_text or "").strip()
    cleaned = re.sub(r"^```(?:json)?\s*", "", cleaned, flags=re.IGNORECASE)
    cleaned = re.sub(r"\s*```$", "", cleaned).strip()
    return json.loads(cleaned)


def plan_with_gemini_agent(
    system_prompt: str,
    user_message: str,
    compact_context: Dict[str, Any],
    allowed_tools: List[str],
    client: Any = None,
) -> Optional[Dict[str, Any]]:
    """Gọi Gemini model vai trò `edit_agent` để suy luận tool calls hoặc trả lời tiếng Việt tự nhiên.

    Trả về dict: {"mode": "tool_calls"|"answer"|"clarification", "reply": str, "tool_actions": [...]}
    hoặc None nếu không có API key / LLM không khả dụng (để fallback an toàn).
    """
    if client is None and not resolve_api_key():
        return None

    tools_spec = _describe_tools(allowed_tools)
    prompt = (
        f"{system_prompt}\n\n"
        f"NGỮ CẢNH HỌC PHẦN HIỆN TẠI (JSON):\n{json.dumps(compact_context, ensure_ascii=False)}\n\n"
        f"DANH SÁCH CÔNG CỤ ĐƯỢC PHÉP SỬ DỤNG:\n{tools_spec}\n\n"
        f"YÊU CẦU CỦA GIẢNG VIÊN:\n\"\"\"\n{user_message}\n\"\"\"\n\n"
        "HƯỚNG DẪN PHẢN HỒI BẮT BUỘC (CHỈ TRẢ VỀ ĐÚNG 1 OBJECT JSON):\n"
        "1. NẾU giảng viên hỏi KIỂM TRA / ĐÁNH GIÁ / NHẬN XÉT chất lượng câu hỏi hoặc tính hợp lý của đáp án/hướng dẫn chấm (vd: 'câu C1-1-001 đáp án hợp lý chưa?', 'kiểm tra các câu hỏi đã ổn chưa'):\n"
        "   - Hãy chọn `mode = \"answer\"` (`tool_actions = []`) và PHÂN TÍCH TRỰC TIẾP nội dung từ `referenced_questions` / `sample_questions` trong ngữ cảnh (đối với `tu_luan`/`van_dap`, xem kỹ danh sách `huong_dan_cham` và `diem`; đối với `trac_nghiem`, xem `phuong_an` và `dap_an_dung`).\n"
        "   - Chỉ chọn `run_critic` nếu giảng viên yêu cầu chạy lại trạng thái thẩm định hàng loạt cho câu draft/repaired.\n"
        "2. NẾU giảng viên yêu cầu SỬA / ĐỔI / CẬP NHẬT / KHÓA / MỞ KHÓA / LƯU TRỮ / TẠO MỚI dữ liệu:\n"
        "   - Chọn `mode = \"tool_calls\"` và liệt kê tối đa 5 tool trong `tool_actions`. Khi dùng `update_question`, phải truyền rõ các trường cần đổi (`noi_dung`, `dap_an_dung`, `phuong_dan`, `giai_thich`, hoặc `huong_dan_cham` cho tự luận/vấn đáp).\n"
        "   - Lưu ý: các tool sửa dữ liệu đều chạy qua cơ chế Dry-run tạo EditProposal, KHÔNG tự ghi đè DB.\n"
        "3. NẾU giảng viên hỏi tra cứu, giải thích, tư vấn nghiệp vụ mà không cần đổi dữ liệu: chọn `mode = \"answer\"`, trả lời chi tiết, chính xác theo ngữ cảnh (không tự bịa số liệu).\n"
        "4. NẾU yêu cầu thiếu thông tin quan trọng (chưa rõ module nào, mức Bloom nào, hoặc chưa rõ mã câu hỏi): chọn `mode = \"clarification\"` và hỏi lại 1 câu rõ ràng.\n\n"
        "ĐỊNH DẠNG JSON:\n"
        "{\n"
        '  "mode": "tool_calls | answer | clarification",\n'
        '  "reply": "Câu trả lời tiếng Việt ngắn gọn, rõ ràng cho giảng viên",\n'
        '  "tool_actions": [\n'
        '    {"tool": "<ten_tool_hop_le>", "args_json": "{\\"tham_so\\": \\"gia_tri\\"}"}\n'
        "  ]\n"
        "}"
    )

    try:
        resp, used_model = generate_content_with_fallback(
            role="edit_agent",
            contents=prompt,
            config=build_generation_config(
                "edit_agent",
                response_mime_type="application/json",
                response_schema=AgentDecisionLLMOutput,
            ),
            client=client,
        )
        raw = getattr(resp, "text", "") or ""
        parsed = _extract_json_object(raw)
        mode = str(parsed.get("mode", "answer")).strip().lower()
        if mode not in {"tool_calls", "answer", "clarification"}:
            mode = "answer"

        validated_actions: List[Dict[str, Any]] = []
        for act in (parsed.get("tool_actions") or [])[:5]:
            if not isinstance(act, dict):
                continue
            t_name = str(act.get("tool", "")).strip()
            if t_name not in allowed_tools or t_name not in TOOL_REGISTRY:
                continue
            raw_args: Any = act.get("args")
            if raw_args is None and "args_json" in act:
                try:
                    raw_args = json.loads(act.get("args_json") or "{}")
                except Exception:
                    raw_args = {}
            if raw_args is None:
                raw_args = {}
            if not isinstance(raw_args, dict):
                continue
            schema_cls = TOOL_REGISTRY[t_name].get("args_schema")
            try:
                if schema_cls:
                    clean_args = schema_cls.model_validate(raw_args).model_dump()
                else:
                    clean_args = raw_args
                validated_actions.append({"tool": t_name, "args": clean_args})
            except Exception as arg_err:
                logger.warning("Bỏ qua tool '%s' do args không hợp lệ từ LLM: %s", t_name, str(arg_err))

        reply_txt = str(parsed.get("reply") or "").strip()
        logger.info("Chat Agent Gemini (%s) trả về mode=%s, %d tool_actions.", used_model, mode, len(validated_actions))
        return {
            "mode": mode,
            "reply": reply_txt,
            "tool_actions": validated_actions,
            "model_used": used_model,
        }
    except Exception as exc:
        logger.warning("Không thể suy luận lệnh qua Gemini Chat Agent: %s", str(exc)[:200])
        return None
