# Nhật ký thay đổi

## Chưa phát hành

- **Rà soát toàn bộ chức năng dùng AI & Đối chiếu file câu hỏi ở bước Chỉnh sửa sau nghiệm thu:**
  - Chuyển `upload_syllabus_endpoint` và `load_sample_syllabus_endpoint` (`app/api/routes/syllabus.py`) sang `await extract_document_text_async(...)` và `await parser.parse_async(...)` để không block event loop khi dùng Gemini File API.
  - Đồng bộ chặn Prompt Injection (`AgentRouter.check_safety` → `422 PROMPT_INJECTION_BLOCKED`) cho `ai_suggest_question_revision` và `ai_assist_acceptance_form`.
  - Bổ sung `revision_targets`, `revision_snapshots_count` và `has_pre_revision_baseline` vào snapshot tư vấn `revision-report` (`app/services/agent/advisors.py`) kèm thông báo rõ khi thiếu `GEMINI_API_KEY`.
  - Thêm API `POST /api/v1/courses/{course_id}/acceptance/revision-questions/compare-file` và hộp thoại **Tải file câu hỏi để đối chiếu** (`CompareQuestionsFileModal`): đọc `.docx/.xlsx/.csv/.json/.txt` (tái sử dụng `parse_question_bank_bytes`), ghép cặp `ma` → `exact_stem` → `similar_stem`, so sánh không báo khác giả, tự thêm câu khác vào `RevisionTargetModel` (không tự ghi đè ngân hàng cũ), và cho phép bấm **Áp dụng từ tệp** với câu chưa khóa.
  - Đồng bộ `docs/openapi.json` (`122` paths / `136` schemas), `frontend/src/types/index.ts`, `frontend/src/schema.json`; bổ sung `tests/test_revision_file_compare.py` và test Vitest (`220` pytest + `38` Vitest PASS).

- **Hợp nhất bản máy nhà (`0004`–`0006`) + Quản lý theo Ngân hàng câu hỏi thi & cô lập xuất file:**
  - Áp dụng chuỗi migration `0004_course_multi_version` (vá an toàn `PRAGMA foreign_keys=OFF/ON` khi recreate bảng SQLite), `0005_revision_snapshots` và `0006_revision_targets`: hỗ trợ đa phiên bản ngân hàng cùng `ma_hoc_phan` (`UNIQUE(ma_hoc_phan, bank_version)`, `version_label`), `sibling_versions` và `RevisionSnapshot`/`RevisionTarget`.
  - Bổ sung bộ import biểu mẫu nghiệm thu không ghi đè (`BM-02/03/04` + AI điền sẵn: `form_importer.py`, `FormImportControls.tsx`) và luồng chỉnh sửa sau nghiệm thu kèm baseline/checkpoint (`revision_snapshots.py`, `revision_questions.py`, `RevisionView.tsx`, `RevisionQuestionsSection.tsx`).
  - Cô lập thư mục xuất Word/ZIP theo từng phiên bản ngân hàng (`data/banks/<mã_học_phần>_NH<id>/` qua `get_bank_export_dir`) và cập nhật `SPEC.md`.
  - Chuyển toàn bộ Dashboard, thanh điều hướng trên, sidebar workspace, phân công admin và tìm kiếm không dấu sang ngữ nghĩa **Ngân hàng câu hỏi thi** (hiển thị & tìm được theo `version_label`, `#id`, `ma_hoc_phan`, `ten_hoc_phan`); đồng bộ `docs/openapi.json` (`121` paths / `133` schemas).
  - Bổ sung sơ đồ [docs/aqbb-flow.html](docs/aqbb-flow.html) và bộ kiểm thử mới (`test_course_versions_and_intake.py`, `test_form_importers.py`, `test_revision_snapshots.py`, mở rộng `App.test.tsx`).

- Bảo vệ thao tác xác nhận, hủy và hoàn tác đề xuất khi nhiều người cùng thao tác. Trả lỗi 409 khi tranh chấp ghi, tránh tăng phiên bản hoặc ghi nhật ký thành công hai lần.

- Ngăn đề xuất cũ ghi đè trường câu hỏi hoặc ô ma trận đã thay đổi sau khi xem trước, kể cả ô đích khi chuyển câu giữa hai ô. Giữ trạng thái mở của góp ý sau hoàn tác, bảo toàn giải trình thủ công và tránh tạo dòng trùng khi đồng bộ BM-04.

- Trợ lý tự chuyển theo 13 công đoạn. Mười một vai trò tư vấn dùng dữ liệu đã lưu. Ma trận và Ngân hàng tiếp tục dùng đề xuất có xác nhận. Bản nháp được giữ riêng trong phiên và các tab đồng bộ khi đổi tài khoản.
- Áp dụng hoặc hoàn tác đề xuất và cập nhật góp ý BM-04 trong cùng giao dịch. Nếu liên kết thất bại, dữ liệu ngân hàng giữ nguyên.

- **Luồng khép kín chỉnh sửa sau ý kiến thẩm định Hội đồng (`BM-02/BM-03 -> BM-04 <-> AI EditProposal`):**
  - Mở rộng `RevisionItemBM04` thêm `related_question_mas`, `linked_proposal_ids`, `status` (`open`/`in_progress`/`resolved`), nâng cấp `POST /acceptance/revision-report/init-from-reviews` sang chế độ gộp bảo toàn giải trình cũ và tự trích xuất mã câu hỏi `C#-#-###`.
  - Bổ sung `POST /acceptance/revision-report/link-proposal` và mở rộng `ApplyProposalRequest.revision_item_tt` để tự động gắn kết, điền giải trình BM-04 khi áp dụng đề xuất AI và tự mở lại trạng thái khi hoàn tác LIFO.
  - Nâng cấp tab **BM-04 · Giải trình** (`Council.tsx`) và `AgentChatDrawer.tsx` hỗ trợ chip nhảy thẳng sang Ngân hàng câu hỏi, nút **Nhờ AI đề xuất sửa** mở sẵn khung chat với ngữ cảnh mục BM-04, và nút **Gắn Proposal** trực tiếp; bổ sung kiểm thử `tests/test_post_review_revision.py` và Vitest.
- **Hoàn tất Nghiệm thu Hard Gates 1 & 2 và Phát hành AQBB v2 lên `main`:**
  - Vá lỗi batch `gemini-embedding-2` trên `google-genai 3.12.0` (`app/services/material/embeddings.py` bọc từng chuỗi bằng `types.Content`) kèm test hồi quy (`tests/test_material_rag.py`), nâng bộ kiểm thử lên **181/181 pytest + 14/14 Vitest**.
  - Nghiệm thu thực tế **Hard Gate 1 (Live Gemini API E2E 3-key pool trên `NLHDH.docx` & `KTDT-DTS.pdf`)** và **Hard Gate 2 (Docker multi-stage `aqbb:v2` `776MB` + smoke test cổng `9000`)** đều PASS 100%.
  - Bổ sung tự động chạy `alembic upgrade head` vào `run.bat`, đồng bộ toàn bộ hồ sơ nghiệm thu (`ACCEPTANCE_REPORT.md`, `IMPLEMENTATION_STATUS.md`, `PLAN.md`, `HANDOFF.md`) và merge phát hành vào `main`.
- **Quay vòng nhiều Gemini API Key & Giao diện Quản trị Admin (`/admin/llm-keys`):**
  - Xây dựng bộ điều phối `GeminiKeyPool` thread-safe trong `app/core/llm_client.py` (hỗ trợ `round_robin` / `failover`, cooldown exponential khi `429`, đánh dấu `invalid` khi `401/403`, ưu tiên xoay key khỏe trên cùng model trước khi hạ cấp model, key affinity cho Gemini File API `extractors.py` và embedding `embeddings.py`).
  - Thêm mã hóa Fernet tại nghỉ (`app/core/crypto.py`), bảng `gemini_api_keys` & `system_settings` kèm Alembic migration `0003_gemini_api_keys`, mở rộng `SecretMaskingFilter` che toàn bộ danh sách key trong pool, và nâng cấp `/api/v1/health` báo cáo số key sẵn sàng.
  - Bổ sung bộ API quản trị `ADMIN` (`/api/v1/admin/llm-keys/**`: thêm đơn, nhập hàng loạt, sửa/bật-tắt/xoay key, kiểm tra kết nối trực tiếp, reset cooldown, cấu hình chiến lược) và giao diện quản trị React tại `/admin/llm-keys` (`frontend/src/components/AdminLlmKeys.tsx`), kèm 7 pytest (`tests/test_llm_key_rotation.py`) + 1 Vitest.
- **Wave 4 — Tích hợp React SPA v2 & Nghiệm thu (`chore/multi-machine`):**
  - Review chéo read-only (`0 BLOCKER`, `0 HIGH`) và merge nhánh `feat/codex/ui-v2` (`8d1e488`, 13 màn hình React/Tailwind/Router/TanStack Query/Vitest 13/13 PASS) kèm hoàn thiện modal sửa user (`initial={u}`), danh sách 7 đề cương mẫu và chip CLO khi chuyển module.
  - Chuyển `app/main.py` phục vụ trực tiếp `frontend/dist` (SPA fallback loại trừ `/api`, `/docs`, `/redoc`, `/openapi.json`, `/health`; đăng ký đầy đủ `RequestValidationError` & `StarletteHTTPException` trả `ApiErrorEnvelope`) và xóa hoàn toàn `static/index.html`.
  - Nâng cấp `Dockerfile` sang multi-stage (`node:22-alpine` build `frontend/dist` + `python:3.13-slim`) và cập nhật `run.bat`.
  - Xác minh live Uvicorn smoke test (`200 OK` `/api/v1/health` + SPA) và E2E xuất trọn bộ `acceptance-bundle` (`BM-01..04` + `Mau_TracNghiem`, `Author`/`Last Modified By = "Phan Trung Kiên"`, `"Loại câu" = ""`) trên cả 2 tệp mẫu thật `NLHDH.docx` & `KTDT-DTS.pdf`; cập nhật `docs/ACCEPTANCE_REPORT.md`, `docs/IMPLEMENTATION_STATUS.md`, `docs/HANDOFF.md`, `PLAN.md`, `CURRENT_TASK.md`.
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
