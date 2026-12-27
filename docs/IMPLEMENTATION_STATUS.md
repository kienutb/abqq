# Kế hoạch triển khai và Trạng thái dự án (Implementation Status) — AQBB

Tài liệu này theo dõi tiến độ chi tiết từng giai đoạn phát triển dự án AQBB theo lộ trình 15 bước (Prompt 00 đến Prompt 14).

---

## Kết quả sau Wave 4 & Nghiệm thu Toàn trình (27/12/2026 — Phát hành AQBB v2)

Theo dõi ưu tiên tại [PLAN.md](../PLAN.md) và biên bản nghiệm thu chi tiết tại [ACCEPTANCE_REPORT.md](ACCEPTANCE_REPORT.md).

- **Backend (Waves 0–3 + Multi-API-Key Pool):** Đã hoàn tất 100% trên `D:\.venvs\aqbb` (Python `3.13.18`), Alembic 21 bảng (`0003_gemini_api_keys`, `foreign_keys=ON`, `WAL`), chuỗi model Gemini Q-009 (`gemini-helium`, `gemini-3.5-flash-lite`, `gemini-embedding-2`), quay vòng đa API key `GeminiKeyPool` mã hóa Fernet + giao diện Admin `/admin/llm-keys`, Auth/RBAC/CSRF, FAISS RAG, Critic fail-closed, LangGraph `AsyncSqliteSaver` + `interrupt()` + LIFO Undo, và `docxtpl` `BM-NHCHT-01..04` (metadata `"Phan Trung Kiên"`, cột `"Loại câu"` trống `""`). Đạt **181/181 pytest** và **106** path / **113** schema OpenAPI (phủ 105/105 endpoint của `docs/API_CONTRACT.md` + 9 endpoint quản trị API key).
- **Frontend SPA v2 & Tích hợp (Wave 3–4):** Nhánh `feat/codex/ui-v2` (`2335035`) qua review chéo read-only (`0 BLOCKER`, `0 HIGH`) và đã merge (`8d1e488`). Đã gỡ bỏ `static/index.html`, chuyển `app/main.py` phục vụ trực tiếp `frontend/dist`, nâng cấp `Dockerfile` multi-stage Node 22 + Python 3.13. Đạt **14/14 Vitest** và `tsc && vite build` sạch.
- **Hard Gates 1 & 2 (ĐÃ PASS — 27/12/2026, commit `7883399`):**
  - **Hard Gate 1 (Live Gemini API E2E thật):** Chạy thực tế trên pool 3 key (`round_robin`, `0` lỗi 429) với `NLHDH.docx` (`ICT0093`) và `KTDT-DTS.pdf` (`ICT0045`): File API PDF (`11.817` ký tự / `10` bảng), `SyllabusParser` live, `gemini-embedding-2` `dim=3072` (sau bản vá `types.Content`), sinh câu hỏi live + 4 lớp Critic đạt `6/6 approved` vòng `0`, xuất đủ 12/12 `.docx` chuẩn metadata `"Phan Trung Kiên"` và `"Loại câu" = ""`.
  - **Hard Gate 2 (Docker Build & Smoke Test):** Build thành công multi-stage image `aqbb:v2` (`776MB`), kiểm chứng container cổng `9000` (`/api/v1/health` `200 OK`, `/health` `200 OK`, React SPA `/` & `/courses/1/council` `200 OK`, `404 NOT_FOUND` đúng `ApiErrorEnvelope`).

## Kết quả sau P0.0

Theo dõi ưu tiên tại [PLAN.md](../PLAN.md). Đã sửa lỗi TypeScript, khóa phiên bản và đổi proxy Vite sang 9000. setup.bat và test.bat đạt trên Windows với 159 kiểm thử Python và bản build React. Chờ xác minh CI và luồng trình duyệt.

## Mốc ban đầu 21a7de5 trước P0.0

**Chưa đủ bằng chứng phát hành.** Các bảng 00–14 bên dưới ghi nhận báo cáo ở thời điểm triển khai. Dùng kết quả mới dưới đây để quyết định công việc tiếp theo.

| Kiểm tra trên Windows | Kết quả |
|---|---|
| Python 3.14, pytest, SQLite riêng, không khóa Gemini | Lần đầu 158 đạt, 1 lỗi do test đòi khóa cục bộ bắt đầu bằng AQ. Sau khi giả lập Settings và kiểm tra thứ tự tham số → biến môi trường → Settings, 159/159 đạt. |
| FastAPI TestClient | GET /, /health, /api/v1/health và /docs đều trả 200. Chưa kiểm tra tương tác trình duyệt. |
| Node 26.1.0, npm run build | TypeScript dừng trước Vite. Chưa thể xác nhận bản phát hành React. |
| Luồng thực tế | test_e2e_real_flow.py dùng DOCX thật nhưng đi từ duyệt ma trận tới xuất BM-01 và sao lưu. Cần kiểm chứng riêng bước sinh, thẩm định và xuất danh sách câu hỏi với Gemini. |

### Thứ tự thực hiện đề xuất

1. **P0 — Khôi phục build React (01, 05).** Đối chiếu OpenAPI với frontend/src/types/index.ts, sửa int và các kiểu ExamConfig, ModuleItem còn thiếu. Kiểm tra khóa BloomLevel và xử lý biến thừa mà vẫn giữ kiểm tra kiểu nghiêm ngặt. Chốt khi npm run build thành công từ bản cài sạch. Lưu lockfile và chạy build cùng pytest trong CI.
2. **P0 — Thống nhất giao diện (02–05).** Giữ dashboard tĩnh hoạt động trong khi đối chiếu chức năng với React theo SPEC. Cấu hình đích proxy Vite qua biến môi trường, mặc định 9000. Kiểm tra upload → xác nhận → sửa module → duyệt ma trận trên trình duyệt. Chỉ chuyển trang gốc sang React khi toàn bộ luồng đến xuất Word đã đạt và có cách quay lại dashboard cũ.
3. **P1 — Đo trước khi tối ưu (06–08).** Dùng cùng đề cương và tập câu hỏi đối chứng, ghi thời gian từng bước, token, lượt retry, cache hit và số câu đạt ngay lần đầu. Đo riêng lần chạy có và không có cache. So sánh BM25 hiện tại trong app/services/material/retriever.py với Gemini embedding + FAISS theo SPEC bằng tỷ lệ tìm đúng nguồn trong top 5 và độ trễ. Chỉ tăng mức song song khi không tăng lỗi giới hạn API, trùng mã hoặc sai số lượng theo ô.
4. **P1 — Kiểm chứng quy trình duyệt và khôi phục (09–12).** Đối chiếu yêu cầu checkpoint LangGraph và xuất docxtpl với mã thực thi, vì khai báo thư viện chưa chứng minh đã tích hợp. Thử khởi động lại khi chờ duyệt, hủy đề xuất, áp dụng và hoàn tác. Xác nhận không ghi trước khi duyệt, không sửa câu khóa và không mất lịch sử. Ghi quyết định kiến trúc trước khi thay đổi lưu trữ.
5. **P2 — Nghiệm thu lại (13–14).** Chạy luồng có Gemini riêng trên tài liệu đã được phép sử dụng. Kiểm tra ma trận đề không vượt ngân hàng từng ô, tổng tỷ lệ 100%, số câu duyệt khớp Mục 6 và đáp án khớp Word. Mở cả hai tệp, kiểm tra ngắt trang và bảng theo mẫu gốc. Thử phục hồi bản sao vào thư mục mới. Ghi commit, lệnh, kết quả và lỗi còn lại vào ACCEPTANCE_REPORT.md trước khi kết luận đạt.

**NEEDS_CONFIRMATION** — Đối chiếu QĐ-1059 và mẫu gốc với đơn vị phụ trách về loại câu, mã mức độ, cột cố định, thang điểm và số câu mặc định. Theo dõi tại [OPEN_QUESTIONS.md](OPEN_QUESTIONS.md). Giữ nguyên SPEC và quy tắc nghiệp vụ trong đợt rà soát này.

## Hồ sơ triển khai trước đợt rà soát

## 1. Bounded Contexts & Kiến trúc hệ thống

```
+----------------------------------------------------------------------------------------------------+
|                                      FRONTEND (React + Vite + TS)                                  |
|   +-------------------+  +---------------------+  +--------------------+  +--------------------+   |
|   | 1. Upload & Parse |  | 2. Policy & Module  |  | 3. Matrix Review   |  | 4. Bank Management |   |
|   |    Correction UI  |  |    Configuration UI |  |    Interactive UI  |  |    & Critic Review |   |
|   +-------------------+  +---------------------+  +--------------------+  +--------------------+   |
|                                                     |                                              |
|                                                     +-------> [ Chat Edit Agent Assistant UI ]     |
+------------------------------------------------------------------|---------------------------------+
                                                                   | REST API & SSE / WebSocket
+------------------------------------------------------------------v---------------------------------+
|                                      BACKEND (FastAPI + Pydantic v2)                               |
|                                                                                                    |
|  [ Ingestion Context ]                 [ Policy & Matrix Context ]    [ Generation Context ]       |
|  - SyllabusParser (PDF/DOCX)           - ExamPolicy Engine            - QuestionGenerator (Gemini) |
|  - MaterialExtractor (RAG / FAISS)     - ModuleOps (Deterministic)    - Batch Executor             |
|                                        - MatrixCalculator (Pure Py)   - Semaphore & Prompt Cache   |
|                                                                                                    |
|  [ Quality Critic Context ]            [ Bank Management Context ]    [ Edit Agent Assistant ]     |
|  - Independent Solver                  - Bank Repository              - LangGraph Workflow         |
|  - Embedding Anti-duplicate            - Unique Immutable Code Gen    - Read / Matrix / Bank Tools |
|  - Bloom Cognitive Classifier          - Soft-delete (Archive)        - Dry-run & EditProposal     |
|  - Structural Code Validator           - Course-level Auth/Isolation  - User Interrupt & Undo      |
|  - Auto-repair Loop (<= 3 turns)                                                                   |
|                                                                                                    |
|  [ Exporter Context ]                  [ Persistence & Infrastructure ]                            |
|  - docxtpl BM-01 Renderer              - SQLite (Dev) / PostgreSQL (Prod) via SQLAlchemy           |
|  - Word Test Paper Generator           - Alembic Migrations & Structured File Store (`data/banks`) |
|  - Post-export Code Validator          - YAML Configurations (`config/`) & Environment Settings     |
+----------------------------------------------------------------------------------------------------+
```

---

## 2. Kế hoạch triển khai chi tiết từng Task (Roadmap 00 - 14)

| Mã Task | Tên Task & Mục tiêu | Đầu vào | Đầu ra | Chiến lược Kiểm thử | Trạng thái |
| :--- | :--- | :--- | :--- | :--- | :---: |
| **Prompt 00** | **Khởi động dự án & Lập kế hoạch kiến trúc**<br>Đọc đặc tả, phân rã bounded context, lập tài liệu ADR, câu hỏi mở và lộ trình. | `SPEC.md`, `AGENTS.md`, Skills | `docs/ARCHITECTURE_DECISIONS.md`<br>`docs/OPEN_QUESTIONS.md`<br>`docs/IMPLEMENTATION_STATUS.md` | Rà soát chéo đặc tả, kiểm tra nhận diện Skills | **Hoàn thành** |
| **Prompt 01** | **Nền tảng, Schema, Cấu hình và Database**<br>Khung ứng dụng, Pydantic v2 schemas, SQLAlchemy models, migration, config YAML. | `SPEC.md`, configs mẫu | Skeleton backend/frontend, models Pydantic, SQLite DB schema, `.env.example`, health check. | Unit test cho schemas, validate config, test DB CRUD/migration (13 tests pass) | **Hoàn thành** |
| **Prompt 02** | **Upload và Syllabus Parser**<br>Tiếp nhận PDF/DOCX đề cương, parse structured data (CLO, tín chỉ, chương, hình thức thi). | Đề cương PDF/DOCX thật trong `samples/` | JSON Syllabus hợp lệ, cơ chế lưu file an toàn, UI xem/sửa thông tin trích xuất. | Unit & integration tests (19 tests pass): MIME/size/path traversal, trích xuất bảng DOCX, PDF text layer, fallback parser, API flow. | **Hoàn thành** |
| **Prompt 03** | **Exam Policy và Quản lý Module**<br>Đề xuất chính sách thi (thời gian, quy mô tối thiểu theo QĐ-1059), các hàm module_ops thuần. | Syllabus đã xác nhận, `config/qd1059.yaml` | Cấu hình ExamConfig được xác nhận, danh sách module chuẩn hóa có truy vết `nguon_chuong`. | Unit & integration tests (31 tests pass): tính quy mô ngân hàng QĐ-1059, lý do ngoại lệ, rename/add/remove/split/merge, CLO coverage, matrix invalidation. | **Hoàn thành** |
| **Prompt 04** | **Matrix Calculator (Thuật toán xác định)**<br>Tính toán `bank_matrix` và `exam_matrix` bằng Largest Remainder thuần Python. | ExamConfig, modules, `config/bloom.yaml` | Hai ma trận chuẩn số nguyên, tổng hàng/cột và tỷ lệ đúng 100.0%. | Unit & integration tests (37 tests pass): Largest Remainder tie-break, chuẩn hóa 100.0% tỷ lệ, tính lại tổng khi sửa ô, kiểm tra exam <= bank, API generate & approve. | **Hoàn thành** |
| **Prompt 05** | **Giao diện duyệt Module & Ma trận**<br>Giao diện tương tác điều chỉnh module, sửa ô ma trận có validate, nhập thông tin hội đồng. | API ma trận và module | UI React tiếng Việt: bảng module, bảng ma trận có tô màu, form hội đồng, trạng thái duyệt 3 bước. | Unit & integration tests (41 tests pass): CRUD hội đồng nghiệm thu, workflow draft->pending_review->approved, gatekeeper chặn duyệt khi exam > bank, invalidation về draft khi sửa module. | **Hoàn thành** |
| **Prompt 06** | **Material Extractor tùy chọn (RAG)**<br>Tiếp nhận tài liệu bài giảng/giáo trình (PDF/DOCX/PPTX), chunking có metadata, gán module/CLO, BM25 hybrid retrieval, fallback đề cương an toàn. | Tài liệu tham khảo PDF/DOCX/PPTX | API tra cứu `retrieve(module_id, clo_ids, query, top_k)` trả context và source_refs; UI quản lý tài liệu. | Unit & integration tests (49 tests pass): trích xuất PPTX/DOCX/PDF, so khớp module, BM25 ranker, fallback về đề cương chi tiết khi không có tài liệu, multi-tenancy isolation, API upload/list/retrieve/delete. | **Hoàn thành** |
| **Prompt 07** | **Question Generator**<br>Sinh câu hỏi theo từng ô ma trận (Module × Bloom), cấp mã tự động bất biến bởi backend (`C[m]-[bloom]-[seq]`), kiểm soát concurrency, retry/backoff, cache, auto-replenish. | Ma trận đã duyệt, schema MCQ & Tự luận | Danh sách câu hỏi draft có mã duy nhất `C[m]-[bloom]-[seq]`, source_refs chuẩn; UI theo dõi tiến độ ô ma trận. | Unit & integration tests (57 tests pass): cấp phát mã thread-safe, concurrency race-condition check, post-validation MCQ/Essay, API generate-cell, generate-bank, progress tracker. | **Hoàn thành** |
| **Prompt 08** | **Critic Engine & Auto-Repair**<br>Pipeline 4 lớp: solver độc lập không nhìn đáp án gốc, chống trùng lặp cosine, phân loại nhận thức Bloom, kiểm tra cấu trúc bằng code. Vòng lặp Auto-Repair tối đa 3 vòng. | Câu hỏi sinh thô | Báo cáo CriticReport, câu hỏi `approved` khi đạt cả 4 tiêu chuẩn hoặc `flagged` sau 3 vòng tự sửa; UI sửa tay. | Unit & integration tests (64 tests pass): independent solver mock, duplicate detector threshold 0.85, bloom evaluator heuristic/LLM, structural validator, auto-repair loop, max loops flagged, API batch/manual-edit. | **Hoàn thành** |
| **Prompt 09** | **Quản lý Ngân hàng câu hỏi & Duyệt**<br>Quản lý vòng đời câu hỏi (draft, repaired, approved, flagged, archived), khóa câu hỏi (SPEC N21), soft-delete không xóa vật lý (SPEC N14), đối chiếu ma trận thực tế Mục 6 BM-01 (SPEC N7), tự động sinh bù câu thiếu. | Dữ liệu ngân hàng câu hỏi | UI ngân hàng đầy đủ công cụ duyệt/khóa/lưu trữ/sửa tay/sinh bù; API quản lý vòng đời câu hỏi; dashboard tiến độ Mục 6 BM-01. | Unit & integration tests (70 tests pass): bảo vệ khóa câu hỏi `is_locked`, soft-delete và restore bảo toàn mã vĩnh viễn, ma trận thực tế chỉ đếm câu `approved`, duyệt/từ chối thủ công, tìm kiếm/phân trang, sinh bù câu thiếu. | **Hoàn thành** |
| **Prompt 10** | **Xuất BM-NHCHT-01 và Mẫu Word câu hỏi**<br>Điền dữ liệu vào template chuẩn DOCX bằng `python-docx`, hậu kiểm số liệu bằng golden validator độc lập. | Ngân hàng đã duyệt, templates gốc trong `templates/` | File Word BM-01 hoàn chỉnh, Word trắc nghiệm, Word tự luận/vấn đáp đúng mẫu Trường, gói ZIP kết hợp. | Golden tests so sánh cấu trúc DOCX, kiểm tra lại số liệu bảng bằng code parser (76/76 tests pass): điền Mục 1-4, ma trận Mục 5 & 6, MCQ 6 cột, tự luận barem điểm '2,0 điểm', API verify & audit log. | **Hoàn thành** |
| **Prompt 11** | **Edit Agent Tools & EditProposal Engine**<br>Xây dựng hệ thống công cụ (Read, Matrix, Bank, System tools), dry-run, apply và undo. | CSDL ma trận và ngân hàng | Engine EditProposal độc lập: dry-run trên clone/savepoint, diff engine, undo stack, transaction commit. | Tests chứng minh dry-run 100% không ghi DB, test rollback khi lỗi, test undo LIFO ngược, test khóa câu hỏi, soft-delete, audit log (83/83 tests pass). | **Hoàn thành** |
| **Prompt 12** | **AI Edit Agent & Giao diện Chat**<br>Tích hợp LangGraph + Gemini function calling, UI khung chat, thẻ xem trước proposal. | Edit tools, API chat | Khung chat hội thoại tiếng Việt, thẻ xem trước diff ma trận/câu hỏi, nút Áp dụng/Hủy/Undo. | Test prompt injection, test phân loại router, test từ chối lệnh vi phạm quy chế (sửa câu locked, xóa vĩnh viễn), test chat E2E (91/91 tests pass). | **Hoàn thành** |
| **Prompt 13** | **Tích hợp toàn diện, Bảo mật & Hardening**<br>Rà soát luồng E2E, bảo mật, xử lý lỗi, backup/restore, đóng gói Docker/dev environment. | Toàn bộ mã nguồn và tài liệu | Hệ thống hoàn chỉnh chạy E2E, script kiểm thử tự động, checklist bảo mật, docs vận hành, Dockerfile, docker-compose.yml, backup service. | E2E test từ upload đến export & backup (98/98 tests pass), test bảo mật (OWASP, prompt injection, file upload, tamper-evident SHA-256 backup). | **Hoàn thành** |
| **Prompt 14** | **Nghiệm thu độc lập theo SPEC (QA Lead)**<br>Rà soát độc lập từng tiêu chí SPEC, lập ma trận truy vết yêu cầu (Traceability Matrix). | Toàn bộ hệ thống và tài liệu nghiệm thu | `docs/ACCEPTANCE_REPORT.md` đánh giá chi tiết Pass/Partial/Fail từng yêu cầu N1-N25; bộ kiểm thử `tests/test_qa_spec_acceptance.py`. | Chạy toàn bộ test suite (99/99 tests pass 100%), nghiệm thu toàn trình trên dữ liệu đề cương và biểu mẫu thật, đạt chuẩn 25/25 tiêu chí N1-N25. | **Hoàn thành** |

---

## 3. Phân tích Phụ thuộc và Rủi ro kỹ thuật

### Phụ thuộc chính:
1. **Phụ thuộc vào mẫu DOCX gốc:** Biểu mẫu BM-01 có cấu trúc bảng merge phức tạp, cần bảo tồn định dạng qua `docxtpl` và `python-docx`. *(Đã giải quyết bằng cách copy mẫu thật vào `templates/`)*.
2. **Phụ thuộc vào Gemini Structured Output:** Cần Pydantic schema chặt chẽ để đảm bảo LLM luôn trả JSON đúng cấu trúc ở các node trích xuất và sinh câu hỏi.
3. **Phụ thuộc vào tính toàn vẹn của Ma trận:** Thuật toán phân bổ Largest Remainder phải là nguồn quyết định duy nhất về số lượng, không bị ghi đè bởi bất kỳ thao tác thủ công nào vi phạm ràng buộc.

### Rủi ro và biện pháp giảm thiểu:
- **Rủi ro 1: Lệch tổng ma trận hoặc làm tròn số nguyên:** 
  *Biện pháp:* Cài đặt Largest Remainder Method với cơ chế tie-break cố định; kiểm thử bằng property-based testing.
- **Rủi ro 2: AI tự ý ghi đè dữ liệu hoặc xóa câu hỏi đã khóa:**
  *Biện pháp:* Khóa quyền ghi trực tiếp của Agent; toàn bộ thao tác bắt buộc qua `EditProposal` và người dùng bấm xác nhận; câu hỏi `is_locked = True` bị chặn sửa đổi ở tầng backend logic.
- **Rủi ro 3: Prompt Injection từ tài liệu tải lên:**
  *Biện pháp:* Xử lý nội dung đề cương và tài liệu tham khảo hoàn toàn như dữ liệu phi cấu trúc (untrusted data); tách biệt chỉ dẫn hệ thống (System Prompt) và dữ liệu người dùng; không thực thi bất kỳ yêu cầu thay đổi quy chế nào nằm trong văn bản tải lên.
