"""Structural technical validator for Question objects (Pure Python, SPEC N9, N10, N11, N15, N16)."""

from typing import Any, List, Optional
from app.core.config import get_app_config
from app.schemas.critic import SubCriterionResult
from app.schemas.question import Question

FIXED_OPTION_MARKERS = (
    "cả 3 đáp án",
    "cả ba đáp án",
    "tất cả các đáp án trên",
    "tất cả đều đúng",
    "tất cả đều sai",
    "không có phương án",
    "không có đáp án nào",
)


def is_fixed_option_question(q: Any) -> bool:
    """Kiểm tra câu hỏi có sử dụng phương án cố định vị trí theo N10/N15 hay không."""
    co_dinh = getattr(q, "co_dinh", None)
    if co_dinh and len(co_dinh) > 0:
        return True
    opts = getattr(q, "phuong_an", None) or []
    for opt in opts:
        text = opt.get("text", "") if isinstance(opt, dict) else getattr(opt, "text", "")
        t_low = (text or "").lower()
        if any(marker in t_low for marker in FIXED_OPTION_MARKERS):
            return True
    return False


def get_max_fixed_option_percent() -> float:
    app_cfg = get_app_config()
    return float(
        (app_cfg.critic_thresholds or {}).get("thresholds", {}).get("max_fixed_option_percent", 0.10)
    )


def validate_question_structure(
    question: Question,
    module_clos: Optional[List[str]] = None,
    bank_questions: Optional[List[Question]] = None,
) -> SubCriterionResult:
    """Kiểm tra toàn diện cấu trúc kỹ thuật của một câu hỏi bằng code thuần túy (N9, N10, N11, N15, N16)."""
    errors: List[str] = []

    # 1. Kiểm tra nội dung thân câu hỏi
    if not question.noi_dung or len(question.noi_dung.strip()) < 10:
        errors.append("Nội dung thân câu hỏi quá ngắn hoặc bị bỏ trống.")

    # 2. Kiểm tra CLO liên kết (SPEC N11)
    if not question.clo_ids:
        errors.append("Câu hỏi chưa được gán bất kỳ chuẩn đầu ra (CLO) nào.")
    elif module_clos:
        invalid_clos = [c for c in question.clo_ids if c not in module_clos]
        if invalid_clos:
            errors.append(f"CLO {invalid_clos} không thuộc danh sách CLO của module {question.module_id}.")

    # 3. Kiểm tra nguồn tham chiếu (SPEC N9)
    if not question.source_refs or len(question.source_refs) == 0:
        errors.append("Câu hỏi thiếu thông tin nguồn tham chiếu (source_refs).")

    # 4. Kiểm tra theo loại câu hỏi
    if question.loai == "trac_nghiem":
        opts = question.phuong_an or []
        if len(opts) != 4:
            errors.append(f"Câu trắc nghiệm phải có chính xác 4 phương án A, B, C, D (hiện có {len(opts)}).")
        else:
            keys = {opt.key.strip().upper() for opt in opts}
            if keys != {"A", "B", "C", "D"}:
                errors.append(f"Ký tự các phương án phải đủ A, B, C, D (nhận được {keys}).")
            for opt in opts:
                if not opt.text.strip():
                    errors.append(f"Phương án {opt.key} có nội dung bị rỗng.")

        ans = (question.dap_an_dung or "").strip().upper()
        if ans not in {"A", "B", "C", "D"}:
            errors.append(f"Đáp án đúng phải là một trong các chữ cái A, B, C, D (nhận được: '{ans}').")

        # Kiểm tra phương án cố định vị trí (SPEC N15)
        for opt in opts:
            t_low = opt.text.lower()
            if any(marker in t_low for marker in FIXED_OPTION_MARKERS):
                if opt.key.strip().upper() != "D":
                    errors.append(f"Phương án dạng '{opt.text}' phải được đặt ở vị trí D (hiện ở {opt.key}).")
                if not question.co_dinh or opt.key.strip().upper() not in [c.strip().upper() for c in question.co_dinh]:
                    errors.append(f"Phương án '{opt.text}' ở vị trí {opt.key} phải được ghi nhận vào danh sách co_dinh (SPEC N15).")

        # Kiểm tra giới hạn tỷ lệ câu cố định toàn ngân hàng (SPEC N10 <= 10%)
        if bank_questions and is_fixed_option_question(question):
            active_qs = [
                q for q in bank_questions
                if str(getattr(q.status, "value", q.status)).lower() != "archived" and q.id != question.id
            ]
            total_scope = len(active_qs) + 1
            fixed_count = sum(1 for q in active_qs if is_fixed_option_question(q)) + 1
            max_pct = get_max_fixed_option_percent()
            if (fixed_count / total_scope) > max_pct + 1e-9:
                errors.append(
                    f"Tỷ lệ câu hỏi dùng phương án cố định (co_dinh) vượt ngưỡng {int(max_pct * 100)}% "
                    f"({fixed_count}/{total_scope} câu) theo quy tắc N10."
                )

    elif question.loai in {"tu_luan", "van_dap"}:
        # Tự luận/vấn đáp: điểm và rubric (SPEC N16)
        if question.diem is None or question.diem <= 0:
            errors.append("Câu tự luận/vấn đáp phải có điểm tối đa lớn hơn 0.")

        rubric = question.huong_dan_cham or []
        if not rubric:
            errors.append("Câu tự luận/vấn đáp bắt buộc phải có hướng dẫn chấm chi tiết.")
        else:
            if any(r.diem <= 0 for r in rubric):
                errors.append("Mỗi ý trong hướng dẫn chấm phải có điểm lớn hơn 0 (SPEC N16).")
            total_rubric = sum(r.diem for r in rubric)
            expected_score = question.diem or 0.0
            if abs(total_rubric - expected_score) > 0.05:
                errors.append(
                    f"Tổng điểm các ý trong hướng dẫn chấm ({total_rubric}) không khớp với điểm của câu ({expected_score}) (SPEC N16)."
                )

    if errors:
        return SubCriterionResult(
            pass_=False,
            ly_do="; ".join(errors),
        )
    return SubCriterionResult(
        pass_=True,
        ly_do="Cấu trúc câu hỏi hợp lệ theo chuẩn quy chế.",
    )
