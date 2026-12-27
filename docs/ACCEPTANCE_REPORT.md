# BIÊN BẢN NGHIỆM THU ĐỘC LẬP THEO ĐẶC TẢ SPEC.md (ACCEPTANCE REPORT — AQBB v2)

- **Dự án:** AQBB (Assessment Question Bank Builder — v2.0.0)
- **Nhánh / Mốc tích hợp:** `chore/multi-machine` (Waves 0–4, đã merge `feat/codex/ui-v2` tại `8d1e488`)
- **Căn cứ đánh giá:** `SPEC.md`, `AGENTS.md`, `docs/API_CONTRACT.md`, `docs/MULTI_AGENT_PLAN.md`, Quyết định 1059/QĐ-ĐHTB, Biểu mẫu `BM-NHCHT-01..04`
- **Ngày cập nhật:** 27/12/2026
- **Môi trường kiểm chứng:** Windows PowerShell 5.1 (`D:\.venvs\aqbb`, Python `3.13.18`, Node.js + Vite 5 + Vitest 2.1.9) & Máy Docker (Docker Engine + Live Gemini API 3-key pool)
- **Trạng thái tổng thể:** **ĐẠT CHUẨN PHÁT HÀNH 100% (PASS — 25/25 TIÊU CHÍ N1–N25, 181/181 PYTEST, 14/14 VITEST, HARD GATES 1 & 2 PASS)**

---

## 1. Tóm tắt Kết quả Kiểm chứng Thực tế (Waves 0–4 & Hard Gates 1–2)

| Hạng mục Kiểm chứng | Lệnh / Phạm vi thực thi | Kết quả thực tế | Trạng thái |
| :--- | :--- | :--- | :---: |
| **Backend Automated Test Suite (Isolated)** | `D:\.venvs\aqbb\Scripts\python.exe scripts\test_offline.py` | **181 passed, 0 failed** (không treo kể cả `test_bank_replenish_endpoint`) | **PASS** |
| **Frontend TypeScript + Vite Build** | `npm --prefix frontend run build` (`tsc && vite build`) | `0` lỗi TS, xuất `frontend/dist` (`317.08 kB`) | **PASS** |
| **Frontend Unit/Integration Tests** | `npm --prefix frontend test` (Vitest + RTL + MSW) | **14 passed, 0 failed** (Auth/CSRF, RBAC, Syllabus, N17, Matrix reject, Critic, Bank pagination/lock, N19/LIFO, BM-02..04, N13/ZIP, Admin LLM Key Rotation UI) | **PASS** |
| **Cross-Review `feat/codex/ui-v2`** | Review read-only commit `2335035` | `0 BLOCKER`, `0 HIGH` (`1 MEDIUM` + `2 LOW` đã vá ở Wave 4) | **PASS** |
| **Alembic Clean DB & SQLite PRAGMAs** | `alembic upgrade head` (`0003_gemini_api_keys`) | Tạo đủ **21 bảng**, `foreign_keys=1`, `journal_mode=wal`, `busy_timeout=5000` | **PASS** |
| **OpenAPI Contract Parity** | Đối chiếu `app.main.app.openapi()`, `docs/openapi.json`, `docs/API_CONTRACT.md` | Khớp **105/105** endpoint hợp đồng + 9 endpoint Admin LLM Keys (`106` paths, `113` schemas), `0` stub `501` | **PASS** |
| **Live Local Uvicorn SPA Smoke Test** | `uvicorn app.main:app` phục vụ `frontend/dist` | `/api/v1/health` `200 OK` (`faiss_available: true`), `/` & `/courses/1/council` `200 OK` SPA, `/api/v1/nonexistent` `404 ApiErrorEnvelope`, `static/index.html` đã xóa | **PASS** |
| **E2E Đề cương thật `samples/` & DOCX Metadata** | `ĐỀ CƯƠNG CHI TIẾT HỌC PHẦN - NLHDH.docx` (`ICT0093`) & `DE CUONG CHI TIET HOC PHAN - KTDT-DTS.pdf` (`ICT0045`) | Xuất trọn bộ `acceptance-bundle` ZIP (6 `.docx`/học phần: `BM-01`, `BM-02 x2`, `BM-03`, `BM-04`, `Mau_TracNghiem`); 100% `Author`/`Last Modified By = "Phan Trung Kiên"`, `"Loại câu" = ""`, 0 tag Jinja, đạt `verify_bm01_docx` & `verify_mcq_docx` | **PASS** |
| **Hard Gate 1: Live Gemini API E2E thật (`7883399`)** | Pool 3 API key (`round_robin`, `0` lỗi 429) trên `NLHDH.docx` & `KTDT-DTS.pdf` | File API PDF (`11.817` ký tự / `10` bảng), `SyllabusParser` live, `gemini-embedding-2` `dim=3072` (`sim(paraphrase)=0.9085 > sim(unrelated)=0.6241`), sinh câu hỏi live + 4 lớp Critic đạt `6/6 approved` vòng `0` | **PASS** |
| **Hard Gate 2: Docker Build & Smoke Test (`7883399`)** | `docker build -t aqbb:v2 .` + container cổng `9000` | Image multi-stage `776MB` (Node 22 + Python 3.13); `/api/v1/health` `200 OK` (`database: healthy`, `faiss_available: true`), `/health` `200 OK`, SPA `/` & `/courses/1/council` `200 OK`, `404 NOT_FOUND` đúng `ApiErrorEnvelope` | **PASS** |

---

## 2. Ma trận Truy vết Yêu cầu (Traceability Matrix: N1 – N25 & Mở rộng v2)

| Mã Tiêu chí | Yêu cầu cốt lõi | Thành phần Triển khai | Bằng chứng Kiểm thử | Kết quả |
| :---: | :--- | :--- | :--- | :---: |
| **N1** | Quy mô ngân hàng Điều 25 QĐ-1059 đọc từ `config/qd1059.yaml` + Điều 10 + cảnh báo `"Khác"` | `app/services/policy/engine.py`, `config/qd1059.yaml` | `test_exam_policy.py`, `test_qa_spec_acceptance.py` | **PASS** |
| **N2** | Thứ tự 6 mức Bloom (Nhớ → Sáng tạo) | `app/schemas/common.py`, `app/services/matrix/calculator.py` | `test_matrix.py`, `test_qa_spec_acceptance.py` | **PASS** |
| **N3–N6** | Hai ma trận cùng cấu trúc, phân bổ 2 chiều N6 (`[14,13,9,2,1,1]`), `tn_ket_hop_tl`, tổng & 100.0% tính bằng Python thuần | `app/services/matrix/calculator.py`, `bm01_importer.py` | `test_matrix.py`, `test_bm01_import.py`, `test_wave3_acceptance_qa.py` | **PASS** |
| **N7** | Mục 5 (kế hoạch `exam_matrix`) tách biệt Mục 6 (thực tế câu `approved`, chuẩn hóa 100.0%) | `app/services/bank/service.py`, `bm01_exporter.py` | `test_bank_management.py`, `test_docx_export.py` | **PASS** |
| **N8** | Thông tin hội đồng do người dùng nhập, không bịa dữ liệu mẫu | `app/api/routes/council.py`, `frontend/src/components/Council.tsx` | `test_matrix_review.py`, `test_wave3_acceptance_qa.py` | **PASS** |
| **N9** | Đề cương bắt buộc (PDF dùng Gemini File API), tài liệu tùy chọn RAG (`gemini-embedding-2` + `faiss-cpu`, fallback BM25 gắn nhãn rõ) | `app/services/ingestion/`, `app/services/material/` | `test_ingestion.py`, `test_material_rag.py`, `test_wave3_acceptance_qa.py` | **PASS** |
| **N10–N11** | MCQ 1 đáp án đúng, phương án cố định `<= 10%`, `co_dinh`, gán đủ `module_id`/`clo_ids`/`bloom` thuộc module | `app/services/authoring/generator.py`, `app/services/critic/` | `test_question_generator.py`, `test_wave3_acceptance_qa.py` | **PASS** |
| **N12** | Exam Policy hiển thị nguồn provenance (`qd1059`/`mau_truong`/`gia_dinh`/`nguoi_dung`) | `app/services/policy/engine.py`, `PolicyAndModuleView.tsx` | `test_exam_policy.py`, `App.test.tsx` | **PASS** |
| **N13** | Kiểm định Điều 24.2 QĐ-1059 và hậu kiểm thật `verify_bm01_docx`/`verify_mcq_docx`/`verify_essay_docx` trước xuất bản | `app/services/export/verifier.py`, `ExportView.tsx` | `test_docx_export.py`, `test_wave3_acceptance_qa.py`, `App.test.tsx` | **PASS** |
| **N14** | Cấp mã `C[m]-[bloom]-[seq]` thread-safe bất biến, giữ nguyên mã khi lưu trữ/chuyển module | `app/services/authoring/id_generator.py`, `bank_importer.py` | `test_question_generator.py`, `test_wave3_acceptance_qa.py` | **PASS** |
| **N15–N16** | Xuất `BM-NHCHT-01..04` bằng `docxtpl`, Word Trắc nghiệm (cột `"Loại câu"` rỗng `""`), Word Tự luận/Vấn đáp (rubric `> 0`), metadata `"Phan Trung Kiên"` | `app/services/export/{bm01,acceptance,question_docx}_exporter.py`, `templates/BM-0*.template.docx` | `test_docx_export.py`, `test_wave3_acceptance_qa.py`, E2E `samples/` | **PASS** |
| **N17** | 5 thao tác Module thuần (đổi tên, thêm, bớt chia giờ tỉ lệ, tách ≥2 phần + gán câu, gộp chuyển câu & chunks), mã `C#` không tái sử dụng, `needs_regen` trên draft | `app/services/module_ops/operations.py`, `PolicyAndModuleView.tsx` | `test_module_ops.py`, `test_wave3_acceptance_qa.py`, `App.test.tsx` | **PASS** |
| **N18–N19** | LangGraph `AsyncSqliteSaver` + `interrupt()` + Gemini Native Function Calling, Dry-run không ghi DB, xác nhận lớp 2 `confirm_large_batch` (`>=10` câu hoặc `archive`) | `app/services/agent/`, `AgentChatDrawer.tsx` | `test_agent_chat.py`, `test_agent_edit_proposals.py`, `test_wave3_acceptance_qa.py`, `App.test.tsx` | **PASS** |
| **N20** | Critic 4 lớp (Solver fail-closed, Duplicate FAISS, Bloom, Structural) + Auto-repair tối đa 3 vòng, `critic/summary` chuẩn alias `pass` | `app/services/critic/` | `test_critic_repair.py`, `test_wave3_acceptance_qa.py` | **PASS** |
| **N21** | Bảo vệ câu `is_locked=True` (kể cả `PUT /questions/{id}` và `/critic/run`), soft-delete `archived`, mở khóa cần quyền `admin`/`chu_tich` | `app/services/bank/`, `app/api/routes/questions.py` | `test_bank_management.py`, `test_wave3_acceptance_qa.py` | **PASS** |
| **N22** | Cảnh báo tác động thừa/thiếu theo `bank_matrix` khi sửa ma trận, không xóa câu `approved` | `app/services/agent/sandbox.py` | `test_agent_edit_proposals.py` | **PASS** |
| **N23** | AuditLog đầy đủ, Hoàn tác LIFO theo `applied_at`, Backup/Restore SHA-256 an toàn FK | `app/services/agent/proposal_engine.py`, `app/services/backup/service.py` | `test_agent_edit_proposals.py`, `test_security_hardening.py`, `test_wave3_acceptance_qa.py` | **PASS** |
| **N24** | Auth/RBAC đa vai trò (`giang_vien`, `hoi_dong`, `admin` + `course_members`), JWT cookie + CSRF, chống IDOR, Path Traversal, Prompt Injection đa agent, `SecretMaskingFilter` | `app/core/{security,logging,errors}.py`, `app/services/agent/router.py` | `test_security_hardening.py`, `test_wave3_acceptance_qa.py`, `App.test.tsx` | **PASS** |
| **N25** | Compact Context Builder tinh gọn + SQLite chat history cô lập theo `course_id` | `app/services/agent/planner.py`, `app/models/proposal.py` | `test_agent_chat.py`, `test_wave3_acceptance_qa.py` | **PASS** |
| **BM-02..04** | Quy trình nghiệm thu đầy đủ: Phiếu nhận xét BM-02 (Python cộng `tong_diem`) → Biên bản họp BM-03 (Python tính TB cộng, hỗ trợ override có lý do) → Báo cáo chỉnh sửa BM-04 → `acceptance-bundle` ZIP | `app/services/acceptance/`, `app/api/routes/acceptance.py`, `Council.tsx`, `ExportView.tsx` | `test_wave3_acceptance_qa.py`, `App.test.tsx`, E2E `samples/` | **PASS** |

---

## 3. Kết luận Nghiệm thu

- Toàn bộ kiến trúc Backend v2, Multi-API-Key Pool (`GeminiKeyPool` + Fernet + `/admin/llm-keys`), LangGraph Edit Agent, `docxtpl` `BM-NHCHT-01..04`, Auth/RBAC/CSRF và React SPA v2 (`frontend/dist`) đã tích hợp đồng bộ, xóa bỏ hoàn toàn `static/index.html`, đạt **181/181 pytest**, **14/14 Vitest**, **105/105 OpenAPI parity**, hậu kiểm sạch **12/12 tệp `.docx`** từ 2 đề cương thật, và vượt qua cả **Hard Gate 1 (Live Gemini API E2E)** lẫn **Hard Gate 2 (Docker `aqbb:v2` Build & Smoke Test)**.
- Hệ thống **ĐỦ ĐIỀU KIỆN PHÁT HÀNH CHÍNH THỨC (`main`)**.
