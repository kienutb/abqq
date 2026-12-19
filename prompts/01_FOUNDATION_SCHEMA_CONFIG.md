# Prompt 01 — Nền tảng, schema, cấu hình và database

Đọc và tuân thủ `SPEC.md`, `AGENTS.md` cùng các skill liên quan (`aqbb-product-guardrails`, `aqbb-testing-security`).
Tạo skeleton backend/frontend theo kiến trúc trong SPEC. Triển khai:
- Pydantic v2 models cho Syllabus, ExamConfig, Module, Matrix, Question, CriticReport, EditProposal và các model phụ.
- SQLAlchemy models, migration framework, SQLite cho dev; cấu hình để chuyển PostgreSQL.
- YAML config cho quy tắc thi, Bloom, model roles, critic thresholds, limits.
- Settings đọc biến môi trường; `.env.example`, `.gitignore`; tuyệt đối không lưu secret.
- Logging có correlation id, không log API key.
- Health endpoint, cấu trúc lỗi API, pytest setup, frontend shell.
Chưa gọi Gemini và chưa triển khai nghiệp vụ sinh câu.
Viết unit tests cho schema/config/db. Báo cáo kết quả theo cấu trúc mục 12 trong `AGENTS.md` (kèm cây thư mục, lệnh chạy và test).
