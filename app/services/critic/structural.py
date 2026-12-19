"""Structural technical validator for Question objects (Pure Python, SPEC N9, N10, N11, N15, N16)."""

from typing import List, Optional
from app.schemas.critic import SubCriterionResult
from app.schemas.question import Question


def validate_question_structure(
    question: Question,
    module_clos: Optional[List[str]] = None,
) -> SubCriterionResult:
    """Kiểm tra toàn diện cấu trúc kỹ thuật của một câu hỏi bằng code thuần túy."""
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
        # Trắc nghiệm: 4 phương án A-D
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

        # Kiểm tra phương án cố định "Cả 3..." (SPEC N15)
        for opt in opts:
            t_low = opt.text.lower()
            if "cả 3 đáp án" in t_low or "cả ba đáp án" in t_low or "tất cả các đáp án trên" in t_low:
                if opt.key != "D":
                    errors.append(f"Phương án dạng '{opt.text}' phải được đặt ở vị trí D (hiện ở {opt.key}).")
                if not question.co_dinh or opt.key not in question.co_dinh:
                    errors.append(f"Phương án '{opt.text}' ở vị trí {opt.key} phải được ghi nhận vào danh sách co_dinh (SPEC N15).")

    elif question.loai in {"tu_luan", "van_dap"}:
        # Tự luận/vấn đáp: điểm và rubric (SPEC N16)
        if question.diem is None or question.diem <= 0:
            errors.append("Câu tự luận/vấn đáp phải có điểm tối đa lớn hơn 0.")
        
        rubric = question.huong_dan_cham or []
        if not rubric:
            errors.append("Câu tự luận/vấn đáp bắt buộc phải có hướng dẫn chấm chi tiết.")
        else:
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

