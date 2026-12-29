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

## 2 Hard Gate Môi trường — Đã hoàn tất nghiệm thu (PASS — 27/12/2026)
- [x] **Hard Gate 1 — Live Gemini API E2E thật (PASS):** Kiểm chứng thực tế trên pool 3 key (`round_robin`, `0` lỗi 429) với cả 2 đề cương mẫu (`samples/ĐỀ CƯƠNG CHI TIẾT HỌC PHẦN - NLHDH.docx` → `ICT0093`, `samples/DE CUONG CHI TIET HOC PHAN - KTDT-DTS.pdf` → `ICT0045`):
  - Gemini File API PDF upload → trích xuất `11817` ký tự / `10` bảng (`gemini-3.5-flash-lite`) → xóa file tạm `200 OK`.
  - `SyllabusParser` live (`force_fallback=False`) trích xuất đủ CLO và module cho cả 2 học phần.
  - Vá lỗi batch embedding trong `app/services/material/embeddings.py` (bọc từng văn bản thành `types.Content(parts=[types.Part.from_text(...)])` cho `gemini-embedding-2` với `google-genai 3.12.0`) và thêm test hồi quy trong `tests/test_material_rag.py`; kiểm chứng thực tế `dim=3072`, `sim(paraphrase)=0.9085 > sim(unrelated)=0.6241`, 0 cảnh báo thiếu vector.
  - Sinh câu hỏi live + chạy 4 lớp `CriticPipeline` thật (Structural + FAISS/Embedding Duplicate + Independent Solver + Bloom Evaluator): `6/6` câu trên cả 2 học phần đạt `approved` ở vòng `0`.
- [x] **Hard Gate 2 — Docker Build & Container Smoke Test (PASS):** Build thành công multi-stage image `aqbb:v2` (`776MB`, `node:22-alpine` + `python:3.13-slim`, kèm bản vá `embeddings.py`); kiểm chứng container trên cổng `9000` (`GET /api/v1/health` `200 OK` với `database: healthy`, `faiss_available: true`; `GET /health` `200 OK`; SPA `/` và `/courses/1/council` `200 OK`; `GET /api/v1/nonexistent-docker-smoke` trả `404 NOT_FOUND` đúng `ApiErrorEnvelope`) và dọn sạch container.
- [x] **Hồi quy toàn hệ thống sau bản vá (`test.bat`):** `tsc && vite build` PASS, **14/14** Vitest PASS, **181/181** Python pytest PASS.

- Sơ đồ [kiến trúc, khởi động Windows và quy trình nghiệp vụ](docs/aqbb-flow.html) trên nhánh main.

## Hợp nhất bản máy nhà + Dashboard Ngân hàng câu hỏi thi (29/12/2026)
- [x] Đồng bộ 46 tệp tính năng từ máy nhà (`0004_course_multi_version`, `0005_revision_snapshots`, `0006_revision_targets`, Form Importer BM-02..04, Revision Snapshots & Targets, `docs/aqbb-flow.html`).
- [x] Vá `0004_course_multi_version.py` tắt/bật `PRAGMA foreign_keys` quanh `batch_alter_table` trên SQLite (tránh CASCADE mất dữ liệu bảng con) và xử lý cả index `ix_courses_ma_hoc_phan` non-unique.
- [x] Cô lập thư mục xuất Word/ZIP theo `data/banks/<mã_học_phần>_NH<id>/` (`get_bank_export_dir`).
- [x] Chuyển Dashboard, topbar, sidebar workspace, admin phân công và tìm kiếm không dấu sang **Ngân hàng câu hỏi thi** (hiển thị & tìm theo `version_label`, `#id`, `ma_hoc_phan`).
- [x] Đồng bộ `docs/openapi.json` (`121` paths, `133` schemas), `frontend/src/types/index.ts`, `frontend/src/schema.json` và `SPEC.md`.
