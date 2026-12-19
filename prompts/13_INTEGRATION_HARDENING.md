# Prompt 13 — Tích hợp, bảo mật, kiểm thử và bàn giao

Đọc và tuân thủ `SPEC.md`, `AGENTS.md` cùng skill `aqbb-testing-security`.
Rà soát toàn hệ thống từ đầu đến cuối:
- Upload đề cương → parse → người dùng xác nhận → exam policy → module/matrix → generate → critic → duyệt → export → lưu phiên bản.
- E2E bằng mock LLM; integration thật opt-in.
- Kiểm thử phân quyền, prompt injection, file upload, secret handling, rate limits, retries, cache, transaction, backup/restore.
- Chạy lint, type check, pytest, frontend tests, e2e.
- Docker Compose/dev setup, migration, `.env.example`, README cài đặt và vận hành.
- Tạo báo cáo coverage, test results, known limitations, open questions và checklist nghiệm thu.
Không đánh dấu Done nếu còn lỗi test hoặc thiếu tiêu chí trong SPEC. Báo cáo kết quả theo cấu trúc mục 12 trong `AGENTS.md`.
