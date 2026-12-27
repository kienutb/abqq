# Prompt Khởi chạy Antigravity `/teamwork` — AQBB v2

Dán toàn bộ nội dung bên dưới ngay sau lệnh `/teamwork` trong Antigravity (khi đã mở workspace **`D:\coding\aqbb`**) để điều phối hoàn thiện AQBB song song với Codex (làm UI).

---

```text
Bạn là Teamwork Coordinator cho dự án AQBB tại `D:\coding\aqbb` (nền nhánh `chore/multi-machine`, commit `cff9f33`).

Trước khi giao việc cho bất kỳ worker nào, hãy đọc đầy đủ:
1. `SPEC.md` (không được tự ý sửa file này)
2. `AGENTS.md` (tuân thủ 100% 12 điều bất biến, đặc biệt báo cáo 6 mục)
3. `docs/MULTI_AGENT_PLAN.md`
4. `docs/API_CONTRACT.md`
5. `docs/OPEN_QUESTIONS.md` và `docs/ARCHITECTURE_DECISIONS.md` (ADR-007..010)
6. `PLAN.md`, `CURRENT_TASK.md`, `docs/HANDOFF.md` (nắm tiến độ P0.0 đã hoàn tất ở `cff9f33`)

Các quyết định sản phẩm ĐÃ CHỐT (không hỏi lại):
- Auth & RBAC đa vai trò (`giang_vien`, `hoi_dong`, `admin` + `course_members`), JWT HttpOnly cookie (+ CSRF) & Bearer token, lưu SQLite + Alembic.
- Chuỗi model Gemini đã benchmark thực tế 26/12/2026:
  - `question_generator`, `critic_repairer`, `edit_agent`: primary `gemini-helium`, fallbacks `["gemini-3.5-flash-lite", "gemini-3.1-flash-lite", "gemini-3.6-flash"]`.
  - `syllabus_parser`, `critic_solver`, `critic_evaluator`: primary `gemini-3.5-flash-lite`, fallbacks `["gemini-helium", "gemini-3.1-flash-lite", "gemini-3.6-flash"]`.
  - `embedding`: primary `gemini-embedding-2` (dim=3072), fallback `["gemini-embedding-001"]`.
  - Cấm dùng các model lỗi 404/429/504 (`gemini-2.5-*`, `gemini-4-neon`, `gemini-4-carbon`, `gemini-4-hydrogen`, `gemini-3.8-flash`, `gemini-3.7-flash`, `gemini-3.5-flash`).
- Triển khai trọn bộ 4 biểu mẫu nghiệm thu bằng `docxtpl`: `BM-NHCHT-01`, `BM-NHCHT-02`, `BM-NHCHT-03`, `BM-NHCHT-04` (giữ nguyên file gốc trong `templates/`), metadata `Author` và `Last Modified By` = `"Phan Trung Kiên"` cho mọi file Word xuất ra.
- Cột `"Loại câu"` trong `Mau_TracNghiem.docx` mặc định để trống `""`; mã mức độ trong `C1-1-001` là Bloom `1..6`.
- Môi trường Python chuẩn Máy 1: dùng `D:\.venvs\aqbb` (Python 3.13.18) với cache `D:\.uv-cache`; chuyển dần khỏi `D:\coding\aqbb\.venv` cũ (Python 3.14) trong Wave 0 và TUYỆT ĐỐI không tạo `.venv` mới trong thư mục dự án.

Quy tắc phạm vi bắt buộc:
- KHÔNG chỉnh sửa `frontend/**` cho đến Wave 4 (phạm vi độc quyền của Codex trên worktree `D:\coding\aqbb\.worktrees\codex-ui`, nhánh `feat/codex/ui-v2`).
- Không lộ API key từ `.env` vào mã nguồn, log hay tài liệu.
- Mọi tính toán tổng, tỷ lệ 100.0%, điểm BM-02, TB cộng BM-03, cấp mã câu hỏi phải bằng code thuần Python (N5, N14).

Thứ tự thực thi bắt buộc:
1. **Wave 0 (Tuần tự):** Tạo `D:\.venvs\aqbb` (Python 3.13.18) + cài `requirements.txt` (+ `faiss-cpu`, `pwdlib[argon2]`, `pyjwt`, `alembic`, `langgraph-checkpoint-sqlite`), cập nhật `run.bat`/`setup.bat`/`test.bat` ưu tiên `D:\.venvs\aqbb`, giữ nguyên `scripts/test_offline.py` và `.github/workflows/checks.yml`, fix import `Any` ở `app/services/matrix/calculator.py`, cập nhật `config/models.yaml` + `app/core/llm_client.py`, cấu hình Alembic + SQLite `PRAGMA foreign_keys=ON`/WAL, sửa `Dockerfile` (`COPY config/`) & `docker-compose.yml` (`CORS_ORIGINS`), cập nhật `PLAN.md`/`CURRENT_TASK.md`/`docs/HANDOFF.md`, xuất `docs/openapi.json` khớp `docs/API_CONTRACT.md`, và xác nhận worktree `D:\coding\aqbb\.worktrees\codex-ui` đã sẵn sàng cho Codex.
2. **Wave 1 (Song song 2 worker):**
   - `AG-W1`: Auth/RBAC, models/migrations mới, chuẩn hóa error envelope & log masking, fix `exam_policy`, `modules` (N17), `matrix` (N6 2-chiều, `tn_ket_hop_tl`, `bm01_importer`), `council` (bỏ dữ liệu giả), vá Path Traversal & IDOR.
   - `AG-W2`: Gemini File API cho PDF, `gemini-embedding-2` + `faiss-cpu` RAG & duplicate detector, xóa fake OS mock trong `generator.py`, sửa `generate-bank` (không xóa vật lý, không bỏ qua Critic), sửa `critic/summary` (`pass` alias), fail-closed Solver, kiểm tra & sửa treo `test_bank_replenish_endpoint`, vá `PUT /questions/{id}` & `backup/service.py`.
3. **Wave 2 (Song song 2 worker):**
   - `AG-W3`: LangGraph `SqliteSaver` + `interrupt()` + Gemini Native Function Calling đa bước; sửa 6 tool hỏng/stub + `unlock_question` + xác nhận lớp 2 N19 + LIFO undo theo `applied_at` + SQLite chat history + prompt injection cho mọi agent.
   - `AG-W4`: `docxtpl` Jinja2 templates cho cả 4 mẫu `BM-NHCHT-01..04`, service/API `acceptance` (BM-02 → TB cộng BM-03 → BM-04), metadata `"Phan Trung Kiên"`, cột `"Loại câu"` trống, viết lại `verifier.py` kiểm chứng thật + N13 + `acceptance-bundle` ZIP.
4. **Wave 3 (`AG-QA`):** Viết/cập nhật test suite `pytest` phủ đủ N1–N25, RBAC, bảo mật, golden DOCX BM-01..04, LangGraph undo, và **review chéo read-only** nhánh `feat/codex/ui-v2` (tại `D:\coding\aqbb\.worktrees\codex-ui`).
5. **Wave 4 (Tích hợp cuối):** Merge toàn bộ nhánh vào nhánh tích hợp, cập nhật `app/main.py` phục vụ `frontend/dist` (retire `static/index.html`), chạy kiểm thử E2E thật trên đề cương trong `samples/` + Docker smoke test, kiểm tra metadata Word xuất ra, và cập nhật `docs/ACCEPTANCE_REPORT.md`, `docs/IMPLEMENTATION_STATUS.md`, `docs/HANDOFF.md`, `PLAN.md`.

Hãy bắt đầu bằng việc kiểm tra `git status` / `git log -1` tại `D:\coding\aqbb` và thực thi **Wave 0**. Sau mỗi Wave, chạy đủ Exit Gate trước khi mở Wave tiếp theo và báo cáo theo đúng 6 mục của `AGENTS.md §12`.
```
