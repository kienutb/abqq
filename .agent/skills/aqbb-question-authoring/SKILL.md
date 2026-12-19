---
name: aqbb-question-authoring
description: Sinh câu hỏi theo ô ma trận, CLO, Bloom và nguồn tài liệu.
---
# Question Authoring
- Sinh theo từng ô module × Bloom × loại câu.
- Prompt đầu vào chỉ chứa ngữ liệu cần thiết và câu hiện có liên quan.
- Trắc nghiệm: 4 phương án A-D, đúng duy nhất một đáp án; distractor hợp lý.
- Tự luận/vấn đáp: đề rõ, đáp án/hướng dẫn chấm chi tiết, tổng điểm ý bằng điểm câu.
- Mỗi câu gắn module_id, clo_ids, bloom, source_refs, loại câu.
- CLO của câu phải nằm trong CLO của module.
- Mã câu do backend cấp sau sinh; không để LLM tạo mã.
- Không có tài liệu bổ sung thì nguồn mặc định là đề cương.
- Sinh thiếu thì sinh bù; không tự nâng trạng thái approved.
- Các câu hỏi không được trùng lặp.
