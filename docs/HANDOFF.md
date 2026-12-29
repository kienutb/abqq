# Bàn giao AQBB

- **Phiên Antigravity:** Hoàn tất toàn trình **AQBB v2 (Waves 0–4 + Multi-API-Key Pool + Hard Gates 1 & 2 PASS)** — Đã phát hành lên `main`
- **Nhánh hiện tại:** `main` (đồng bộ từ `chore/multi-machine`, đã push lên `origin/main` và `origin/chore/multi-machine`)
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
| **Hard Gates 1 & 2** | Commit hiện tại | Live Gemini API E2E (pool 3 key, File API PDF, `SyllabusParser`, Embedding, Authoring + 4-layer Critic), vá lỗi batch `gemini-embedding-2` (`types.Content`) + test hồi quy, build & smoke test Docker `aqbb:v2` | **181/181 pytest**, **14/14 Vitest**, `tsc && vite build` PASS, Docker `aqbb:v2` (`776MB`) PASS |

---

## 2. Hai Hard Gate Môi trường (ĐÃ PASS — 27/12/2026)

1. **Hard Gate 1 — Live Gemini API E2E (`samples/ĐỀ CƯƠNG CHI TIẾT HỌC PHẦN - NLHDH.docx` & `samples/DE CUONG CHI TIET HOC PHAN - KTDT-DTS.pdf`) — PASS:**
   - Pool 3 API key (`round_robin`, `0` lỗi 429, tự phục hồi lỗi tạm thời `503 UNAVAILABLE` qua chuỗi fallback).
   - Gemini File API PDF upload → trích xuất `11817` ký tự / `10` bảng (`gemini-3.5-flash-lite`) → xóa file tạm `200 OK`; `SyllabusParser` live (`force_fallback=False`) trích xuất đủ CLO và module cho `ICT0093` (3 CLO, 6 module) và `ICT0045` (4 CLO, 6 module).
   - Đã vá lỗi batch embedding trong `app/services/material/embeddings.py` (bọc từng văn bản thành `types.Content(parts=[types.Part.from_text(...)])` cho `gemini-embedding-2` trên `google-genai 3.12.0`); kiểm chứng `dim=3072`, `sim(paraphrase)=0.9085 > sim(unrelated)=0.6241`, 0 cảnh báo thiếu vector.
   - Sinh câu hỏi live + 4 lớp `CriticPipeline` thật (Structural + Embedding Duplicate + Solver + Bloom): `6/6` câu đạt `approved` ngay ở vòng `0`.
2. **Hard Gate 2 — Docker Image Build & Container Smoke Test — PASS:**
   - Build thành công multi-stage image `aqbb:v2` (`776MB`, `node:22-alpine` + `python:3.13-slim`, kèm bản vá `embeddings.py`).
   - Smoke test container trên cổng `9000`: `/api/v1/health` `200 OK` (`database: healthy`, `faiss_available: true`), `/health` `200 OK`, SPA `/` và `/courses/1/council` `200 OK`, `/api/v1/nonexistent-docker-smoke` trả `404 NOT_FOUND` chuẩn `ApiErrorEnvelope`; container đã dừng và dọn sạch.
   - Lệnh kiểm tra lại khi cần:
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
- Chạy kiểm thử toàn hệ thống offline: chạy `.\test.bat` (React `tsc && vite build` + `14/14` Vitest + `181/181` Python pytest).
- Worktree tạm `D:\coding\aqbb\.worktrees\codex-ui` đã được dọn sạch sau khi merge hoàn tất.

- Sơ đồ [kiến trúc, khởi động Windows và quy trình nghiệp vụ](aqbb-flow.html) trên nhánh main.

---

## 4. Cập nhật mới nhất (29/12/2026)

- Đã hợp nhất toàn bộ phần việc trên máy nhà sau `31ffa52` (`0004_course_multi_version` → `0006_revision_targets`, Form Importer BM-02..04, Revision Snapshots & Targets, `docs/aqbb-flow.html`) lên `main`.
- Đã vá an toàn `PRAGMA foreign_keys=OFF/ON` trong `alembic/versions/0004_course_multi_version.py`, cô lập thư mục xuất `data/banks/<mã_học_phần>_NH<id>/`, và chuyển Dashboard/topbar/sidebar/admin sang ngữ nghĩa **Ngân hàng câu hỏi thi** kèm `version_label`.
- Schema hiện tại trên `data/aqbb.db`: **`0006_revision_targets (head)`** (`23` bảng, giữ nguyên 4 bản ghi ngân hàng, 3 tài khoản demo và 2 Gemini API key).
