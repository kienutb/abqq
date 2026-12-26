# Nhật ký thay đổi

## Chưa phát hành

- **Wave 0–3 Backend v2 (`chore/multi-machine`):**
  - Chuyển môi trường chuẩn sang `D:\.venvs\aqbb` (Python 3.13.18, `uv` + cache `D:\.uv-cache`), cấu hình Alembic (`0001_baseline`, `0002_wave1_v2_schema`) + SQLite `PRAGMA foreign_keys=ON`/`WAL`, đóng băng `docs/openapi.json` khớp 105/105 endpoint của `docs/API_CONTRACT.md`.
  - Cập nhật chuỗi model Gemini chuẩn benchmark Q-009 (`gemini-helium`, `gemini-3.5-flash-lite`, `gemini-embedding-2`) và xóa toàn bộ model lỗi/mock OS giả.
  - Bổ sung Auth & RBAC đa vai trò (`giang_vien`, `hoi_dong`, `admin` + `course_members`), JWT HttpOnly Cookie + CSRF + Bearer, chuẩn hóa `ApiErrorEnvelope`, che log `args`/`exc_info`, vá Path Traversal & IDOR.
  - Hoàn thiện `exam_policy` (QĐ-1059), `modules` (N17 5 thao tác + `needs_regen` + mã `C#` đơn điệu), `matrix` 2D (N6 + `tn_ket_hop_tl` + `bm01_importer`), Gemini File API PDF, `gemini-embedding-2` + `faiss-cpu` RAG & chống trùng lặp, Critic/Solver fail-closed, sửa treo `test_bank_replenish_endpoint`, và Backup/Restore SHA-256 an toàn FK.
  - Nâng cấp AI Edit Agent lên LangGraph `AsyncSqliteSaver` + `interrupt()` + Gemini Native Function Calling, sửa 6 tool + `unlock_question`, xác nhận lớp 2 N19, LIFO Undo theo `applied_at` và phòng chống Prompt Injection trên toàn bộ agent.
  - Triển khai trọn bộ 4 biểu mẫu `BM-NHCHT-01..04` bằng `docxtpl` + quy trình nghiệm thu `BM-02 -> BM-03 -> BM-04`, gắn metadata `Author`/`Last Modified By = "Phan Trung Kiên"`, cột `"Loại câu"` trống `""`, và hậu kiểm thật `verifier.py` (N13 + `acceptance-bundle` ZIP).
  - Bổ sung bộ test nghiệm thu Wave 3 (`tests/test_wave3_acceptance_qa.py`, nâng tổng suite lên 173/173 PASS) và sửa chuẩn hóa Bloom idempotent trong `app/services/authoring/bank_importer.py`.
- Chuẩn hóa Windows với Python 3.14, Node.js 26, bộ phiên bản thư viện cố định và ba script setup, sync, test.
- Thêm hướng dẫn chuyển máy và workflow GitHub Actions.
- Tách kiểm thử Python khỏi dữ liệu cục bộ và khóa Gemini của máy.
- Sửa lỗi kiểu dữ liệu khiến React không build được. Vite mặc định chuyển API tới FastAPI cổng 9000.
