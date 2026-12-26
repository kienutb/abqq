# Wave 4 — Tích hợp Cuối & Nghiệm thu AQBB v2

Nhánh tích hợp `chore/multi-machine` (đã merge `feat/codex/ui-v2` tại `8d1e488` sau khi review chéo read-only đạt `0 BLOCKER`, `0 HIGH`).

## Đã hoàn tất & Kiểm chứng cục bộ (PASS)
- [x] Review chéo read-only nhánh `feat/codex/ui-v2` (`2335035`): `0 BLOCKER`, `0 HIGH`, `1 MEDIUM` + `2 LOW` đã xử lý gọn ngay trong Wave 4 (`frontend/src/App.tsx`, `SyllabusView.tsx`, `Bank.tsx`).
- [x] Merge `feat/codex/ui-v2` (`8d1e488`) vào `chore/multi-machine`.
- [x] Cập nhật `app/main.py` phục vụ React SPA `frontend/dist` (tách riêng `/api`, `/docs`, `/redoc`, `/openapi.json`, `/health`, đăng ký đầy đủ `RequestValidationError` & `StarletteHTTPException` trả `ApiErrorEnvelope`).
- [x] Xóa `static/index.html` khỏi repo hoạt động (`git rm static/index.html`); giữ nguyên `D:\coding\aqbb\.venv` cũ trên đĩa nhưng không sử dụng.
- [x] Cập nhật `Dockerfile` multi-stage (`node:22-alpine` build `frontend/dist` + `python:3.13-slim` kèm `config/`, `alembic*`, `templates/`, `frontend/dist`) và `run.bat` (bỏ `--reload-dir static`).
- [x] Kiểm chứng cục bộ:
  - `test.bat` (`173/173` Python pytest + `npm --prefix frontend run build`): PASS.
  - `npm --prefix frontend test` (Vitest + RTL + MSW): **13/13 PASS**.
  - `alembic upgrade head` trên SQLite sạch: PASS (`19` bảng).
  - Live Uvicorn smoke test trên `frontend/dist`: `/api/v1/health` `200 OK` (`database: healthy`, `faiss_available: true`), `/` và `/courses/1/council` `200 OK` HTML SPA, `/api/v1/nonexistent-wave4` `404 NOT_FOUND` JSON `ApiErrorEnvelope`.
  - E2E trên cả 2 tệp đề cương thật trong `samples/` (`ĐỀ CƯƠNG CHI TIẾT HỌC PHẦN - NLHDH.docx` → `ICT0093`, `DE CUONG CHI TIET HOC PHAN - KTDT-DTS.pdf` → `ICT0045`): xuất đủ `acceptance-bundle` ZIP (6 tệp `.docx`/học phần gồm `BM-01`, `BM-02 x2`, `BM-03`, `BM-04`, `Mau_TracNghiem`), xác nhận `Author = "Phan Trung Kiên"`, `Last Modified By = "Phan Trung Kiên"`, `"Loại câu" = ""`, không sót tag Jinja, đạt `verify_bm01_docx` & `verify_mcq_docx`.

## 2 Hard Gate Môi trường còn chờ thiết lập trên máy (`PENDING_ENV`)
- [ ] **Hard Gate 1 — Live Gemini API E2E thật:** Cần điền `GEMINI_API_KEY` hợp lệ vào `.env` (hiện đang để trống) rồi chạy kiểm thử sinh câu hỏi, Critic Solver/Bloom, File API PDF và Embedding thật trên 2 tệp `samples/`.
- [ ] **Hard Gate 2 — Docker Build & Container `/api/v1/health` Smoke Test:** Cần cài đặt & khởi chạy Docker Desktop (hoặc WSL + Docker Engine) trên máy để chạy `docker build -t aqbb:v2 .` và smoke test container trên cổng `9000`.
