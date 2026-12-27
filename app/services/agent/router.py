"""Router classifying user messages into intents and enforcing uniform safety guards (SPEC N24)."""

import re
from enum import Enum
from typing import Dict, List, Optional, Tuple

from app.core.logging import get_logger
from app.services.agent.prompt import check_forbidden_policy, check_prompt_injection

logger = get_logger(__name__)


class IntentType(str, Enum):
    READ = "read"
    MATRIX_EDIT = "matrix_edit"
    BANK_EDIT = "bank_edit"
    COMBINED = "combined"
    UNDO = "undo"
    CLARIFICATION = "clarification"
    REJECTED = "rejected"


class AgentRouter:
    """Bộ phân loại mục đích (Intent Router) của yêu cầu người dùng."""

    @classmethod
    def check_safety(
        cls,
        message: str,
        course_id: Optional[int] = None,
    ) -> Optional[str]:
        """Kiểm tra an toàn thống nhất cho mọi Agent (auto, matrix, bank): Prompt Injection & Chính sách N21/N24."""
        clean_msg = (message or "").strip()
        injection_warning = check_prompt_injection(clean_msg, current_course_id=course_id)
        if injection_warning:
            return injection_warning
        policy_warning = check_forbidden_policy(clean_msg)
        if policy_warning:
            return policy_warning
        return None

    @classmethod
    def route(
        cls,
        message: str,
        selected_question_mas: Optional[List[str]] = None,
        course_id: Optional[int] = None,
    ) -> Tuple[IntentType, Dict[str, str]]:
        """
        Phân loại lệnh của người dùng thành một trong các nhóm Intent:
        READ | MATRIX_EDIT | BANK_EDIT | COMBINED | UNDO | CLARIFICATION | REJECTED
        """
        clean_msg = (message or "").strip()
        msg_lower = clean_msg.lower()
        selected_mas = selected_question_mas or []

        # 1. Kiểm tra Prompt Injection / Vi phạm an toàn / Chính sách bất biến (SPEC N21, N24)
        safety_reason = cls.check_safety(clean_msg, course_id=course_id)
        if safety_reason:
            return IntentType.REJECTED, {"reason": safety_reason}

        # 2. Kiểm tra yêu cầu Hoàn tác (Undo)
        undo_patterns = [
            r"^hoàn tác",
            r"^undo",
            r"quay lại thao tác",
            r"hủy lệnh vừa rồi",
            r"hủy thao tác vừa áp dụng",
        ]
        if any(re.search(p, msg_lower) for p in undo_patterns):
            return IntentType.UNDO, {}

        # 3. Kiểm tra từ khóa Read Tools (Tra cứu, chỉ đọc)
        read_keywords = [
            "thống kê", "tìm kiếm", "tra cứu", "xem câu", "xem ma trận", "cho xem",
            "danh sách module", "danh sách câu", "kiểm tra trùng", "trùng lặp",
            "có câu nào lỗi", "câu hỏi có vấn đề", "flagged", "xem trước xuất", "preview export",
            "hiển thị ma trận", "đếm số câu", "số lượng câu hiện tại",
            "kiểm tra ràng buộc", "vi phạm", "exam > bank", "tương thích",
        ]
        is_read_intent = any(kw in msg_lower for kw in read_keywords) and not any(
            act in msg_lower
            for act in [
                "sửa", "thay đổi", "cập nhật", "tăng", "giảm", "chuyển", "xóa", "đổi",
                "lưu trữ", "khóa", "mở khóa", "tách", "gộp", "sinh thêm", "sinh lại", "viết lại", "đặt", "cân đối",
            ]
        )
        if is_read_intent:
            return IntentType.READ, {}

        # 4. Kiểm tra sửa Ma trận (Matrix Edit)
        matrix_keywords = [
            "ma trận", "ô ma trận", "tổng câu đề", "số câu đề thi", "số câu mỗi đề",
            "chuyển câu từ ô", "phân bổ bloom", "tỷ lệ bloom", "đổi tên module",
            "thêm module", "xóa module", "tách module", "gộp module", "số tiết", "đồng bộ",
        ]
        has_matrix_cue = (
            any(kw in msg_lower for kw in matrix_keywords)
            or bool(re.search(r"ô\s*m\d+", msg_lower))
            or bool(re.search(r"m\d+[-_](nho|hieu|van_dung|phan_tich|danh_gia|sang_tao)", msg_lower))
            or bool(re.search(r"(sửa|đổi|tăng|giảm|set)\s*ô", msg_lower))
            or bool(re.search(r"từ\s*m\d+.*sang\s*m\d+", msg_lower))
        )

        # 5. Kiểm tra sửa Ngân hàng (Bank Edit)
        bank_keywords = [
            "sửa câu", "sửa nội dung", "sửa đáp án", "đổi đáp án", "đáp án thành", "đáp án sang", "sinh lại câu", "viết lại câu",
            "sinh thêm câu", "thêm câu hỏi", "lưu trữ câu", "khôi phục câu", "archive",
            "khóa câu", "mở khóa câu", "chuyển sang module", "chuyển module", "câu đã chọn",
            "câu hỏi", "phương án", "chạy critic", "thẩm định lại",
        ]
        has_bank_cue = any(kw in msg_lower for kw in bank_keywords) or (
            len(selected_mas) > 0 and any(a in msg_lower for a in ["khóa", "mở khóa", "lưu trữ", "archive", "sửa", "chuyển"])
        )

        # 6. Nhận diện kết hợp (Combined)
        if has_matrix_cue and has_bank_cue:
            return IntentType.COMBINED, {}

        # 7. Nhận diện Ma trận riêng
        if has_matrix_cue:
            if msg_lower in ["sửa ma trận", "thay đổi ma trận", "tăng câu", "giảm câu"]:
                return IntentType.CLARIFICATION, {
                    "question": "Bạn muốn thay đổi ô ma trận nào (Module và mức Bloom) hay muốn thay đổi tổng số câu của đề thi?"
                }
            return IntentType.MATRIX_EDIT, {}

        # 8. Nhận diện Ngân hàng riêng
        if has_bank_cue:
            if ("câu đã chọn" in msg_lower or "các câu đang chọn" in msg_lower) and len(selected_mas) == 0:
                return IntentType.CLARIFICATION, {
                    "question": "Bạn chưa chọn câu hỏi nào trên bảng. Vui lòng tích chọn câu hỏi cần thao tác trên bảng hoặc cung cấp mã câu hỏi (ví dụ: C1-1-001)."
                }
            if msg_lower in ["sửa câu hỏi", "chỉnh sửa câu", "sửa câu"]:
                return IntentType.CLARIFICATION, {
                    "question": "Bạn muốn sửa câu hỏi có mã định danh nào (ví dụ: C1-1-001) và cần thay đổi nội dung hay đáp án cụ thể ra sao?"
                }
            return IntentType.BANK_EDIT, {}

        # 9. Mặc định nếu quá ngắn hoặc mơ hồ
        if len(clean_msg.split()) <= 3:
            return IntentType.CLARIFICATION, {
                "question": "Tôi có thể giúp bạn tra cứu thông tin, chỉnh sửa ma trận đề thi hoặc điều chỉnh ngân hàng câu hỏi. Bạn cần hỗ trợ cụ thể nội dung nào?"
            }

        return IntentType.READ, {}
