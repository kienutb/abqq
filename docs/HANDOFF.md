# Bàn giao AQBB

- **Phiên Antigravity:** Waves 0–3 Backend QA Hoàn tất (Tạm dừng trước Wave 4 chờ Codex UI)
- **Nhánh hiện tại:** `chore/multi-machine` (chưa push remote, cục bộ đang dẫn trước `origin/chore/multi-machine`)
- **Môi trường Python chuẩn:** `D:\.venvs\aqbb\Scripts\python.exe` (Python `3.13.18`, cache `D:\.uv-cache`; không tạo `.venv` mới trong repo)

---

## 1. Tiến độ đã hoàn tất & Kiểm chứng (Waves 0–3 Backend)

| Mốc | Commit | Tóm tắt kết quả | Kiểm chứng |
| :--- | :--- | :--- | :--- |
| **P0.0** | `cff9f33` | Chuẩn hóa Windows, isolated pytest, Vite proxy cổng 9000 | 159/159 PASS |
| **Wave 0** | `ffa9537` | Venv `D:\.venvs\aqbb` (Python 3.13.18), sửa thiếu `Any`, chuỗi model Gemini Q-009 (`gemini-helium`, `gemini-3.5-flash-lite`, `gemini-embedding-2`), Alembic `0001_baseline` + SQLite PRAGMAs (`foreign_keys=ON`, `WAL`), Docker port 9000, đóng băng `docs/openapi.json` | 159/159 PASS |
| **Wave 1** | `62e3e38` | Merge `feat/ag/core-rbac-matrix` (`AG-W1`: Auth/RBAC/CSRF, migration `0002`, ApiErrorEnvelope, log masking `args`/`exc_info`, `exam_policy`, `modules` N17, `matrix` 2D N6 + `tn_ket_hop_tl` + `bm01_importer`, `council` bỏ dữ liệu giả, vá Path Traversal/IDOR) và `feat/ag/rag-authoring-critic` (`AG-W2`: Gemini File API PDF, `gemini-embedding-2` + `faiss-cpu` RAG/trùng lặp, xóa fake OS mock, Critic/Solver fail-closed, sửa `critic/summary` `pass` alias, sửa treo `test_bank_replenish_endpoint`, vá `PUT /questions/{id}` & `backup/service.py`) | 164/164 PASS |
| **Wave 2** | `cfe34d0` | Merge `feat/ag/langgraph-agent` (`AG-W3`: LangGraph `AsyncSqliteSaver` + `interrupt()` + Gemini Native Function Calling, sửa 6 tool + `unlock_question`, N19 confirm lớp 2, LIFO Undo theo `applied_at`, SQLite chat history, Prompt Injection toàn diện) và `feat/ag/acceptance-export` (`AG-W4`: `docxtpl` `BM-01..04`, API `acceptance` BM-02→BM-03→BM-04, metadata `"Phan Trung Kiên"`, cột `"Loại câu"` `""`, `verifier.py` N13 + `acceptance-bundle` ZIP) | 164/164 PASS |
| **Wave 3 (Backend QA)** | Wave 3 commit | Thêm `tests/test_wave3_acceptance_qa.py` (9 bài kiểm thử tích hợp/nghiệm thu lớn), sửa bug chuẩn hóa Bloom trong `app/services/authoring/bank_importer.py`, cập nhật `docs/SECURITY_CHECKLIST.md`, rà soát tĩnh (0 stub `501`, 0 model cấm, 0 mock OS giả, 0 khóa thật) | **173/173 PASS**, `alembic upgrade head` sạch (19 bảng), OpenAPI 105/105, `test.bat` PASS |

---

## 2. Trạng thái Worktree Codex UI (Kiểm tra Read-Only)

- **Đường dẫn:** `D:\coding\aqbb\.worktrees\codex-ui` (nhánh `feat/codex/ui-v2`)
- **Trạng thái ngày 26/12/2026:** Cây làm việc sạch, `HEAD = ffa9537` (**0 commit** sau Wave 0; `frontend/**` trên cả `chore/multi-machine` và `feat/codex/ui-v2` chưa có thay đổi UI v2 nào).
- **Hợp đồng cho Codex:** `docs/API_CONTRACT.md` và `docs/openapi.json` đã đồng bộ 100% với backend thật (không còn route `501 NOT_IMPLEMENTED`). Codex có thể đối chiếu và kiểm thử trực tiếp với server backend hiện tại (`run.bat`, cổng `9000`).

---

## 3. Bước tiếp theo (Sau khi Codex hoàn tất `feat/codex/ui-v2`)

1. **Hoàn tất nửa sau Wave 3 (Cross-Review Read-Only):** Kiểm tra read-only `D:\coding\aqbb\.worktrees\codex-ui` (`tsc --noEmit`, `vite build`, `vitest`, đối chiếu `docs/API_CONTRACT.md`, bảo mật XSS/CSRF/RBAC, đảm bảo `0 BLOCKER`, `0 HIGH`).
2. **Thực thi Wave 4 (Tích hợp cuối & Nghiệm thu thật):**
   - Merge `feat/codex/ui-v2` vào `chore/multi-machine`.
   - Cập nhật `app/main.py` phục vụ `frontend/dist` và xóa `static/index.html` khỏi repo hoạt động.
   - Chạy **Hard Gate 1:** E2E thật với Gemini API trên đề cương `samples/` (`ĐỀ CƯƠNG CHI TIẾT HỌC PHẦN - NLHDH.docx` và `DE CUONG CHI TIET HOC PHAN - KTDT-DTS.pdf`), kiểm tra metadata `"Phan Trung Kiên"` và cột `"Loại câu"` `""` trên các file `.docx` xuất ra.
   - Chạy **Hard Gate 2:** Build Docker image & smoke test `/api/v1/health` (`200 OK`).
   - Cập nhật cuối `docs/ACCEPTANCE_REPORT.md`, `docs/IMPLEMENTATION_STATUS.md`, `docs/HANDOFF.md`, `PLAN.md`.
