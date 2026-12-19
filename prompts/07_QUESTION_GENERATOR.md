# Prompt 07 — Question Generator

Đọc và tuân thủ `SPEC.md`, `AGENTS.md` cùng skill `aqbb-question-authoring`.
Triển khai sinh câu theo từng ô ma trận:
- Đầu vào: học phần, module, CLO, Bloom, loại câu, số lượng, điểm, context tài liệu và câu hiện có.
- Dùng Gemini structured output với schema riêng cho MCQ và tự luận/vấn đáp.
- Giới hạn concurrency, retry/backoff, cache theo hash prompt/context/model.
- Kiểm tra đủ số câu, module/CLO/Bloom hợp lệ, bốn phương án, một đáp án, hướng dẫn chấm và tổng điểm.
- Sinh thiếu thì bù có giới hạn; mã câu do backend cấp sau sinh.
- Lưu trạng thái draft và source_refs.
- Chạy song song theo ô nhưng đảm bảo transaction và không cấp trùng mã khi concurrency.
Tạo mock tests; integration test thật phải opt-in. Báo cáo kết quả theo cấu trúc mục 12 trong `AGENTS.md`.
