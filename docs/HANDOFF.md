# Bàn giao AQBB

- **Phiên Antigravity:** Hoàn tất tích hợp **Wave 4** (kế thừa Waves 0–3 Backend + Merge Codex UI v2)
- **Nhánh hiện tại:** `chore/multi-machine` (cục bộ, chưa push remote)
- **Môi trường Python chuẩn:** `D:\.venvs\aqbb\Scripts\python.exe` (Python `3.13.18`, cache `D:\.uv-cache`; không tạo `.venv` mới trong repo)

---

## 1. Tổng hợp tiến độ Waves 0–4

| Mốc | Commit | Nội dung chính | Kết quả kiểm chứng |
| :--- | :--- | :--- | :--- |
| **P0.0** | `cff9f33` | Chuẩn hóa Windows, isolated pytest, Vite proxy cổng 9000 | 159/159 PASS |
| **Wave 0** | `ffa9537` | Venv `D:\.venvs\aqbb` (Python 3.13.18), chuỗi model Gemini Q-009, Alembic + SQLite PRAGMAs, đóng băng `docs/openapi.json` | 159/159 PASS |
| **Wave 1** | `62e3e38` | `AG-W1` (Auth/RBAC/CSRF, migration `0002`, Policy, Modules N17, Matrix 2D N6) + `AG-W2` (File API PDF, `gemini-embedding-2` + FAISS RAG, Critic fail-closed, Backup/Restore) | 164/164 PASS |
| **Wave 2** | `cfe34d0` | `AG-W3` (LangGraph `AsyncSqliteSaver` + `interrupt()` + Gemini Native FC + LIFO Undo) + `AG-W4` (`docxtpl` `BM-01..04`, Acceptance `BM-02->BM-03->BM-04`, metadata `"Phan Trung Kiên"`) | 164/164 PASS |
| **Wave 3** | `a31ade7`, `2335035` | `AG-QA` (`test_wave3_acceptance_qa.py`, sửa `normalize_bloom_level`) + `Codex UI-1..3` trên `feat/codex/ui-v2` (review chéo read-only: **PASS**, `0 BLOCKER`, `0 HIGH`) | 173/173 pytest, 13/13 Vitest |
| **Wave 4** | Wave 4 commit | Merge `feat/codex/ui-v2` (`8d1e488`), xóa `static/index.html`, phục vụ React SPA `frontend/dist` qua `app/main.py`, `Dockerfile` multi-stage, xử lý 1 MEDIUM + 2 LOW từ review chéo, Uvicorn SPA smoke test & E2E trên 2 mẫu thật `samples/` | **173/173 pytest**, **13/13 Vitest**, `tsc && vite build` PASS, 12/12 `.docx` mẫu thật chuẩn metadata |

---

## 2. Hai Hard Gate Môi trường còn chờ (`PENDING_ENV`)

1. **Live Gemini API E2E (`samples/ĐỀ CƯƠNG CHI TIẾT HỌC PHẦN - NLHDH.docx` & `samples/DE CUONG CHI TIET HOC PHAN - KTDT-DTS.pdf`):**
   - Hiện `.env` đang để `GEMINI_API_KEY=` (trống). Sau khi nạp khóa thật vào `.env`, có thể chạy trực tiếp quy trình sinh câu hỏi, Critic Solver/Bloom và Gemini File API PDF.
2. **Docker Image Build & Container Smoke Test:**
   - `Dockerfile` đã nâng cấp multi-stage (`node:22-alpine` + `python:3.13-slim`), nhưng máy Windows hiện tại chưa cài Docker Desktop / WSL. Khi chạy trên máy có Docker:
     ```powershell
     docker build -t aqbb:v2 .
     docker run -d --rm -p 9000:9000 --name aqbb-smoke aqbb:v2
     Invoke-RestMethod http://127.0.0.1:9000/api/v1/health
     docker stop aqbb-smoke
     ```

---

## 3. Ghi chú vận hành nhanh trên Windows

- Khởi động hệ thống trọn bộ (Backend FastAPI + React SPA `frontend/dist` trên cổng `9000`): chạy `.\run.bat`.
- Cấu hình nhiều Gemini API key để quay vòng tự động: điền `GEMINI_API_KEYS=key1,key2,...` trong `.env` **hoặc** đăng nhập quyền `admin` vào trang **API Key** (`/admin/llm-keys`) để thêm đơn/nhập hàng loạt (mã hóa Fernet trong SQLite), kiểm tra kết nối và chọn chiến lược `round_robin` / `failover`.
- Chạy kiểm thử toàn hệ thống offline: chạy `.\test.bat` (React `tsc && vite build` + `14/14` Vitest + `180/180` Python pytest).
- Nhớ đồng bộ hoặc dọn worktree `D:\coding\aqbb\.worktrees\codex-ui` sau khi chốt phát hành nếu không cần chỉnh sửa UI song song nữa.
