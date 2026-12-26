# Kế hoạch Hoàn thiện AQBB theo Mô hình Multi-Agent (`/teamwork` + Codex UI)

> **Ngày lập kế hoạch:** `26/12/2026`  
> **Thư mục dự án gốc:** `D:\coding\aqbb` (nền nhánh **`chore/multi-machine`**, commit **`cff9f33`** — P0.0)  
> **Chuẩn đối chiếu:** `SPEC.md`, `AGENTS.md`, `docs/API_CONTRACT.md`, `docs/OPEN_QUESTIONS.md`, `docs/ARCHITECTURE_DECISIONS.md`  
> **Mô hình phối hợp:** **Antigravity `/teamwork`** (Backend, AI Pipeline, LangGraph, `docxtpl` BM-01..04, Security & QA) **∥ Codex** (Độc quyền toàn bộ UI `frontend/` trên git worktree con `D:\coding\aqbb\.worktrees\codex-ui`).

---

## 1. Bốn Quyết định Sản phẩm Đã Chốt (26/12/2026)

1. **Xác thực & Phân quyền đa vai trò (Multi-Role RBAC):** 3 vai trò hệ thống (`giang_vien`, `hoi_dong`, `admin`) + phân công cấp học phần (`course_members`: `chu_tri`, `bien_soan`, `chu_tich`, `phan_bien`, `thu_ky`, `uy_vien`), lưu SQLite + Alembic, JWT HttpOnly Cookie (+ CSRF) và Bearer token.
2. **Chuỗi Model Gemini thực nghiệm khả dụng tốt nhất (benchmark trực tiếp 26/12/2026):**
   - `question_generator`, `critic_repairer`, `edit_agent`: primary **`gemini-helium`** (`2.04s`) → fallbacks `["gemini-3.5-flash-lite", "gemini-3.1-flash-lite", "gemini-3.6-flash"]`.
   - `syllabus_parser`, `critic_solver`, `critic_evaluator`: primary **`gemini-3.5-flash-lite`** (`0.73s`) → fallbacks `["gemini-helium", "gemini-3.1-flash-lite", "gemini-3.6-flash"]`.
   - `embedding`: primary **`gemini-embedding-2`** (`0.44s`, `dim=3072`) → fallback `["gemini-embedding-001"]` (`0.37s`, `dim=3072`).
   - *Loại bỏ hoàn toàn khỏi chuỗi active:* các model đã lỗi `404`/`429`/`504`/timeout trong benchmark (`gemini-2.5-pro`, `gemini-2.5-flash`, `gemini-2.5-flash-lite`, `gemini-4-argon`, `gemini-4-neon`, `gemini-4-carbon`, `gemini-omni-*`, `gemini-4-helium`, `gemini-4-hydrogen`, `gemini-3.8-flash`, `gemini-3.7-flash`, `gemini-3.5-flash`).
3. **Triển khai trọn bộ 4 biểu mẫu hồ sơ nghiệm thu bằng `docxtpl`:** `BM-NHCHT-01`, `BM-NHCHT-02` (Phiếu nhận xét), `BM-NHCHT-03` (Biên bản họp HĐ, tự tính TB cộng từ BM-02 bằng code thuần Python), `BM-NHCHT-04` (Báo cáo chỉnh sửa, khởi tạo từ góp ý BM-02/03), kèm metadata `Author` & `Last Modified By` = `"Phan Trung Kiên"` trên mọi file Word xuất ra.
4. **Cột `"Loại câu"` trong `Mau_TracNghiem.docx` mặc định để trống `""`** (khớp mẫu Trường); mã mức độ trong `C1-1-001` là mức Bloom `1..6`.

---

## 2. Nền tảng Commit `cff9f33` (Đã có sẵn tại `D:\coding\aqbb`) & Danh mục Lỗi Gốc Cần Xử lý

### Đã hoàn tất ở `cff9f33` (P0.0 — giữ nguyên và kế thừa)
- Đã cài `frontend/node_modules` + `frontend/package-lock.json`, sửa lỗi compile `tsc` ban đầu trong `frontend/src/types/index.ts` và các component liên quan.
- Đã sửa proxy `frontend/vite.config.ts` trỏ về cổng `9000` qua biến `AQBB_API_TARGET` (mặc định `http://127.0.0.1:9000`).
- Đã thêm `scripts/test_offline.py` (chạy isolated pytest đạt `159/159`), `setup.bat`, `test.bat`, `sync.bat`, `.github/workflows/checks.yml`, `PLAN.md`, `CURRENT_TASK.md`, `docs/HANDOFF.md`.

### Danh mục lỗi gốc còn tồn tại (Baseline Audit Registry — không sửa ở `cff9f33`)

| Nhóm | Số lỗi | Các lỗi trọng yếu bắt buộc xử lý triệt để |
| :--- | :---: | :--- |
| **Core, DB & Deploy** | 6 | (1) `calculator.py:440` thiếu import `Any` (crash Python 3.11–3.13); (2) Chưa có Alembic migrations; (3) SQLite thiếu `PRAGMA foreign_keys=ON` & WAL; (4) `Dockerfile` thiếu `COPY config/` & UI, `docker-compose.yml` sai tên biến `ALLOWED_ORIGINS` vs `CORS_ORIGINS`; (5) `SecretMaskingFilter` không che `record.args` & traceback; (6) `llm_client.py` thiếu log duration, backoff retry khi lỗi parse JSON, thread-safe `_LAST_WORKING_MODEL`. |
| **Auth & Security** | 5 | (7) Zero Auth/RBAC trên 80 endpoint (`user_id` hardcode); (8) Path Traversal ở `POST /syllabus/sample` (`Path("samples") / sample_name`); (9) Cross-course IDOR ở `proposals/{id}/apply|reject` và `agent/history`; (10) `PUT /questions/{id}` vượt khóa `is_locked` & tự set `status="approved"`; (11) `GET /council` bịa dữ liệu hội đồng giả (vi phạm N8). |
| **Syllabus, Policy, Modules & Matrix** | 8 | (12) `SyllabusModel` thiếu cột `hinh_thuc_thi` & `thoi_gian_thi_phut`; (13) `POST /exam-policy/confirm` silent no-op nếu chưa `PUT`; (14) `policy/engine.py` hardcode hệ số `50/3/10` thay vì `qd1059.yaml` + thiếu validate Điều 10 & `"Khác"`; (15) Upload trùng `ma_hoc_phan` ghi đè thầm lặng; (16) `remove_module` chia đều thay vì theo tỉ lệ (N17); (17) `merge_modules` làm mồ côi câu hỏi & chunks, `split_module` chỉ tách 2 phần, `_get_next_knowledge_code` tái sử dụng mã `C#`; (18) Lỗi toán học **N6** (`exam_matrix` làm tròn từng hàng ép Phân tích/Đánh giá/Sáng tạo về `0` rồi scale lên `bank_matrix`); (19) `bm01_importer.py` lệch hàng theo vị trí & `recalculate_matrix_totals` không cập nhật `tong_cot`. |
| **Ingestion, RAG, Authoring, Critic & Backup** | 8 | (20) PDF không dùng Gemini File API (PDF scan HTTP 400), blocking I/O trong `async def`; (21) Zero Gemini Embeddings / Zero FAISS, rò rỉ chunk giữa các module trong `retriever.py`; (22) `generator.py` chèn silent fake OS questions cho mọi môn; (23) `POST /questions/generate-bank` xóa vật lý câu chưa khóa & tự duyệt `approved` bỏ qua Critic; (24) `tn_ket_hop_tl` chưa sinh phần tự luận, race-condition cấp mã `id_generator.py`, `bank_importer.py` reset seq theo ô, chưa enforce N10 ≤10% & chặn âm điểm N16; (25) `critic/summary` luôn báo `0` lỗi do `pass_` vs `pass`, Solver fail-open khi lỗi API, `/critic/run` sửa cả câu `is_locked=True`; (26) `test_bank_replenish_endpoint` treo khi chạy không isolated (cần xác nhận & khắc phục triệt để với mock/timeout); (27) `backup/service.py` mutate dict đầu vào, rò rỉ `CriticReportModel`, bỏ sót `proposals`/`audit_logs`/`materials`, rủi ro mass-assignment. |
| **Export & Templates** | 4 | (28) Chưa dùng `docxtpl` với `BM-01.template.docx`, lỗi CLO ≥ 3, ghi đè mất tiêu đề Mục 4, mất Phản biện, còn ghi chú dữ liệu mẫu, thiếu metadata `"Phan Trung Kiên"`; (29) `verifier.py` bỏ qua `expected_total_questions` & không gọi `verify_mcq_docx`/`verify_essay_docx`/N13; (30) Hardcode `"Nhiều lựa chọn"` thay vì để trống; (31) Chưa cài đặt `BM-NHCHT-02/03/04`. |
| **AI Edit Agent** | 4 | (32) Zero LangGraph checkpoint/interrupt, zero native Gemini function calling (regex cướp lệnh); (33) 6 tool hỏng/stub (`module_ops`, `set_bloom_distribution`, `set_exam_size`, `regenerate_question`, `add_questions` crash khi `count > 1`, `run_critic` giả) + `KeyError` (`get_matrix`, `find_issues`) + `AttributeError` (`bank_agent`); (34) `apply_proposal` chặn `unlock_question`, thiếu xác nhận lớp 2 N19, `_analyze_matrix_impact` so nhầm với `exam_matrix`; (35) `matrix_agent`/`bank_agent` bỏ qua Prompt Injection, LIFO Undo kiểm tra `created_at` thay vì `applied_at` & thiếu snapshot `modules`/`exam_config`/`tong_cot`/`bank_version`. |
| **Frontend Split-Brain & UX** | 4 | (36) `app/main.py` phục vụ `static/index.html` (6.161 dòng, bug diff `undefined`, giả badge `PASS`, hardcode council); (37) Bẫy khóa Tab 1 (`SyllabusView.tsx:79`), `CriticView.tsx:80` gọi `/questions` thiếu `critic`; (38) `ExamConfig` & schemas TS mới rút gọn tối thiểu ở `cff9f33`, thiếu Tailwind/Router/TanStack Query/Vitest; (39) Thiếu 18 endpoint của `static/index.html` + 15 endpoint thiếu cả 2 UI (Restore, Proposal History, LIFO Undo, Matrix Reject) + thiếu màn hình Auth/RBAC & BM-02/03/04. |

---

## 3. Phân công Đội ngũ & Quyền Sở hữu File (Chống Xung đột Merge)

> **Quy tắc bất biến:** Mỗi worker chỉ sửa trong phạm vi thư mục được cấp. Không worker Antigravity nào được sửa `frontend/**` trước Wave 4. Codex tuyệt đối không sửa `app/**`, `config/**`, `tests/**`, `static/**`.

| Vai trò | Công cụ / Worktree | Nhánh Git | Phạm vi File ĐƯỢC PHÉP SỬA |
| :--- | :--- | :--- | :--- |
| **Coordinator (Teamwork Lead)** | Antigravity `/teamwork` tại `D:\coding\aqbb` | `chore/multi-machine` → tích hợp từng Wave | `docs/*`, `prompts/*`, `PLAN.md`, `CURRENT_TASK.md`, merge PR, điều phối gate |
| **AG-W1** (`Core, Auth/RBAC, Policy, Modules & Matrix`) | Teamwork worker / `D:\coding\aqbb\.worktrees\ag-w1` | `feat/ag/core-rbac-matrix` | `app/core/*`, `app/models/*`, `app/schemas/*`, `alembic.ini`, `alembic/*`, `app/api/middleware.py`, `app/api/router.py`, `app/api/routes/{auth,users,health,dashboard,syllabus,exam_policy,modules,matrix,council,audit}.py`, `app/services/{auth,policy,module_ops,matrix}/*`, `config/{qd1059,bloom}.yaml` |
| **AG-W2** (`Ingestion File API, FAISS RAG, Authoring, Critic, Bank & Backup`) | Teamwork worker / `D:\coding\aqbb\.worktrees\ag-w2` | `feat/ag/rag-authoring-critic` | `app/services/{ingestion,material,authoring,critic,bank,backup}/*`, `app/api/routes/{material,questions,critic,bank,backup}.py`, `config/{models,critic_thresholds}.yaml` |
| **AG-W3** (`LangGraph Edit Agent`) | Teamwork worker / `D:\coding\aqbb\.worktrees\ag-w3` | `feat/ag/langgraph-agent` | `app/services/agent/*`, `app/api/routes/{agent_chat,agent_proposals}.py` |
| **AG-W4** (`Acceptance BM-02..04 & docxtpl Export BM-01..04`) | Teamwork worker / `D:\coding\aqbb\.worktrees\ag-w4` | `feat/ag/acceptance-export` | `app/services/{acceptance,export}/*`, `app/api/routes/{acceptance,export}.py`, `templates/BM-0*.template.docx` |
| **AG-QA** (`Tests, Hardening, Deploy & Codex Cross-Reviewer`) | Teamwork worker / `D:\coding\aqbb\.worktrees\ag-qa` | `feat/ag/qa-integration` | `tests/**`, `scripts/test_offline.py`, `test.bat`, `setup.bat`, `Dockerfile`, `docker-compose.yml`, `run.bat`, `app/main.py` (chỉ Wave 4 SPA mount) + review **read-only** `D:\coding\aqbb\.worktrees\codex-ui` |
| **Codex** (`UI v2 Engineer`) | Codex CLI / **`D:\coding\aqbb\.worktrees\codex-ui`** | **`feat/codex/ui-v2`** | **`frontend/**`**, `docs/UI_CHANGELOG.md` |

---

## 4. Thiết lập Môi trường Python & Git Worktrees (Máy 1 — PowerShell 5.1)

Tuân thủ rule Máy 1: **không tạo `.venv` mới trong thư mục dự án**, dùng chung `D:\.uv-cache` và Python `3.13.18` tại `D:\.venvs\aqbb` (chuyển dần khỏi `D:\coding\aqbb\.venv` Python 3.14 cũ); các git worktree song song đặt trong thư mục con `D:\coding\aqbb\.worktrees\` (đã ignore trong `.gitignore`).

```powershell
# 1. Tạo venv chuẩn dự án tại D:\.venvs\aqbb bằng uv (Python 3.13.18)
$env:UV_CACHE_DIR = "D:\.uv-cache"
$env:UV_PYTHON_INSTALL_DIR = "D:\.venvs\python"
$env:UV_LINK_MODE = "hardlink"
uv venv "D:\.venvs\aqbb" --python "D:\.venvs\python\cpython-3.13-windows-x86_64-none\python.exe"
uv pip install --python "D:\.venvs\aqbb\Scripts\python.exe" -r "D:\coding\aqbb\requirements.txt" faiss-cpu pwdlib[argon2] pyjwt alembic

# 2. Tạo git worktree con bên trong D:\coding\aqbb\.worktrees\ cho Codex (UI) và các worker AG
Set-Location "D:\coding\aqbb"
git fetch origin --prune
New-Item -ItemType Directory -Force -Path ".worktrees" | Out-Null
git worktree add "D:\coding\aqbb\.worktrees\codex-ui" -b feat/codex/ui-v2
# (Tùy chọn khi chạy song song các worker AG ở Wave 1-2)
git worktree add "D:\coding\aqbb\.worktrees\ag-w1" -b feat/ag/core-rbac-matrix
git worktree add "D:\coding\aqbb\.worktrees\ag-w2" -b feat/ag/rag-authoring-critic
git worktree add "D:\coding\aqbb\.worktrees\ag-w3" -b feat/ag/langgraph-agent
git worktree add "D:\coding\aqbb\.worktrees\ag-w4" -b feat/ag/acceptance-export
```

---

## 5. Lộ trình Triển khai 5 Wave

### Wave 0 — Nền tảng, Alembic, Model Chain & Đóng băng Contract *(Tuần tự, làm trước)*
**Chủ trì:** Teamwork Lead (+ hỗ trợ AG-W1 / AG-W2)
1. Khởi tạo `D:\.venvs\aqbb` (Python 3.13.18) + bổ sung dependencies vào `requirements.txt` (`faiss-cpu`, `pwdlib[argon2]`, `pyjwt`, `langgraph-checkpoint-sqlite`, `docxtpl`). Cập nhật `run.bat`, `setup.bat`, `test.bat` ưu tiên `D:\.venvs\aqbb\Scripts\python.exe` (giữ và bảo toàn `scripts/test_offline.py` cùng `.github/workflows/checks.yml`).
2. Sửa blocker ngay:
   - Thêm `Any` vào `app/services/matrix/calculator.py:5`.
   - Cập nhật `config/models.yaml`, `app/core/config.py`, `app/core/llm_client.py` theo chuỗi model benchmark ngày 26/12/2026 (Decision 2). Bổ sung log duration (`elapsed_ms`), exponential backoff retry khi lỗi JSON/429/503, lock thread-safe cho `_LAST_WORKING_MODEL`, và `DEBUG=False` mặc định.
   - Thiết lập **Alembic** (`alembic.ini`, `alembic/env.py`, migration khởi tạo `0001_baseline` + `0002_auth_syllabus_acceptance`), bật SQLite `PRAGMA foreign_keys=ON`, `journal_mode=WAL`, `busy_timeout=5000` trong `app/core/database.py`.
   - Sửa `Dockerfile` (bổ sung `COPY config/ ./config/` + multi-stage Node build `frontend/dist`) và sửa `ALLOWED_ORIGINS` → `CORS_ORIGINS` trong `docker-compose.yml`.
3. Cập nhật đồng bộ `PLAN.md`, `CURRENT_TASK.md`, `docs/HANDOFF.md` theo kế hoạch v2 (không bỏ mất bằng chứng P0.0 ở `cff9f33`).
4. Chạy smoke check tạo schema Alembic trên DB rỗng, commit nền tảng Wave 0, **xuất `docs/openapi.json`** từ FastAPI app sau khi đăng ký stub/schema v2 và tạo worktree `D:\coding\aqbb\.worktrees\codex-ui`.

**Exit Gate Wave 0:**
- `D:\.venvs\aqbb\Scripts\python.exe -c "import app.main"` chạy sạch không `NameError` trên Python 3.13.18.
- `alembic upgrade head` thành công trên DB SQLite sạch.
- `docs/openapi.json` khớp 100% `docs/API_CONTRACT.md`.

---

### Wave 1 — Song song: `AG-W1` + `AG-W2` ∥ `Codex UI-1`

#### `AG-W1` — Core, Auth/RBAC, Syllabus, Policy, Modules & Matrix
- Tạo `app/models/user.py` (`UserModel`, `CourseMemberModel`), `app/models/acceptance.py` (`CouncilReviewBM02Model`, `CouncilMinutesBM03Model`, `RevisionReportBM04Model`), cập nhật `SyllabusModel` thêm `hinh_thuc_thi`, `thoi_gian_thi_phut`; thêm `UniqueConstraint("course_id", "module_code")`, `UniqueConstraint("course_id", "ma_kien_thuc")`, `UniqueConstraint("course_id", "matrix_type")`; thêm `needs_regen` vào `QuestionModel`; thêm `applied_at` vào `EditProposalModel`; thêm `bloom_distribution` theo học phần.
- Cài đặt `app/core/security.py`, `app/api/routes/{auth,users,audit}.py` (JWT HttpOnly Cookie + Bearer + CSRF + RBAC dependency `require_course_role(...)`).
- Sửa `app/core/errors.py` (chuẩn hóa `RequestValidationError` & `HTTPException` về `ApiErrorEnvelope`), `app/core/logging.py` (mask cả `record.args` & `exc_info`).
- Sửa `exam_policy` (đọc `config/qd1059.yaml`, Điều 10 + cảnh báo `"Khác"`, Điều 9.2 đa hình thức, sửa silent no-op `/confirm`), `modules` (`remove` chia theo tỉ lệ N17, `split` ≥2 phần + gán lại câu, `merge` chuyển `QuestionModel` & `MaterialChunkModel`, không tái sử dụng `C#`, gắn `needs_regen` cho câu `draft`).
- Sửa `matrix` (thuật toán phân bổ 2 chiều đảm bảo tổng cột Bloom đạt chuẩn N6 thay vì ép về `0`, tách rõ `tn_ket_hop_tl`, sửa `recalculate_matrix_totals` trả `tong_cot`, sửa lệch dòng `bm01_importer.py`, thêm `PUT /matrix/bloom-distribution`, `POST /matrix/reject` nhận body `reason`).
- Sửa `GET /council` bỏ dữ liệu giả (N8), vá Path Traversal `/syllabus/sample`, chặn ghi đè thầm lặng khi upload trùng `ma_hoc_phan`.

#### `AG-W2` — Ingestion File API, FAISS RAG, Authoring, Critic, Bank & Backup
- Nâng cấp `app/services/ingestion/` dùng **Gemini File API** cho PDF (kèm `asyncio.to_thread` không chặn event loop), gỡ logic bịa 2 CLO / 3 module giả trong fallback parser, bổ sung magic-byte check (`%PDF-`, `PK\x03\x04`) và stream size limit 30MB.
- Nâng cấp `app/services/material/`: trích xuất vector bằng **`gemini-embedding-2`** (fallback `gemini-embedding-001`), lưu vào `MaterialChunkModel.embedding` + **index `faiss-cpu`** theo `course_id` (fallback BM25 có gắn `retrieval_mode="bm25"` cảnh báo rõ khi offline); sửa lỗi rò rỉ chunk chéo module; đọc bảng + speaker notes PPTX và giữ vị trí bảng DOCX; thêm API `PUT /materials/{mid}/chunks/{cid}` gỡ `needs_review`.
- Sửa `app/services/authoring/`: **xóa bỏ 100% fake OS mock fallback** (lỗi LLM trả `LLM_UNAVAILABLE` rõ ràng); sửa `generate-bank` bỏ xóa vật lý & lưu `status="draft"` qua Critic; hỗ trợ đầy đủ `tn_ket_hop_tl`; khóa transaction cấp mã thread-safe trong `id_generator.py` và sửa `bank_importer.py` đánh seq toàn ngân hàng (N14); enforce N10 `<= 10%` và chặn âm điểm rubric N16.
- Sửa `app/services/critic/`: thêm `serialize_by_alias=True` sửa bug `pass_` vs `pass`; nâng cấp `DuplicateDetector` dùng **Gemini Embeddings + FAISS** (bỏ câu `archived`); chuyển Solver sang **fail-closed** + bổ sung đánh giá Tự luận/Vấn đáp; thêm `co_dinh` vào `RepairLLMOutput`; chặn sửa câu `is_locked=True` trong `/critic/run`; điều tra & sửa triệt để lỗi treo `test_bank_replenish_endpoint`.
- Sửa `app/services/bank/` & `backup/`: đồng bộ `PUT /questions/{id}` qua kiểm tra `is_locked`, chuẩn hóa 100.0% Mục 6 ở `get_bank_actual_matrix`, thêm `POST /bank/questions/{code}/reassign-module`; sửa `restore_course_backup` (không mutate input, xóa `CriticReportModel` sạch, khôi phục cả `proposals`/`audit_logs`/`materials`/`acceptance`, whitelist schema chống mass-assignment).

#### `Codex UI-1` *(Song song trên `D:\coding\aqbb\.worktrees\codex-ui`)*
- Cài `tailwindcss`, `react-router-dom`, `@tanstack/react-query`, `vitest`, `@testing-library/react`, `msw`; giữ tương thích proxy `AQBB_API_TARGET` → port `9000` trong `vite.config.ts`.
- Đồng bộ đầy đủ `frontend/src/types/index.ts` từ `docs/openapi.json` (mở rộng `ExamConfig` tối thiểu từ `cff9f33`), xây `src/api/client.ts` (cookie + `X-CSRF-Token` + parse `ApiErrorEnvelope`).
- Xây Design System học thuật tiếng Việt (Layout, Course Switcher, Toast, Accessible Modal, Role Guard, Empty/Loading/Error states).
- Hoàn thiện: **Login & Profile / User Management (ADMIN)**, **Dashboard đa học phần + Restore Backup JSON**, **Syllabus Upload/Sample/Edit toàn phần (fix bug kẹt Tab 1)**.

**Exit Gate Wave 1:** Backend `AG-W1` + `AG-W2` pass unit/integration test (`scripts/test_offline.py` < 30s, không treo); `Codex UI-1` pass `npm run build` (`tsc --noEmit` 0 lỗi) + Vitest UI-1.

---

### Wave 2 — Song song: `AG-W3` + `AG-W4` ∥ `Codex UI-2`

#### `AG-W3` — LangGraph Edit Agent & Native Gemini Function Calling
- Xây workflow **LangGraph** thực thụ dùng `SqliteSaver` checkpointer + `interrupt()` tại bước chờ giảng viên xác nhận `EditProposal` (N19).
- Thay regex cướp lệnh & JSON 1 lượt bằng **Gemini Native Function Calling** đa bước (`google.genai.types.Tool`, `function_declarations`), dùng model `gemini-helium`.
- Sửa toàn bộ 6 tool gãy/stub (`module_ops`, `set_bloom_distribution`, `set_exam_size`, `regenerate_question` gọi Generator thật, `add_questions` gọi Generator thật + `db.flush()`, `run_critic` gọi `CriticPipeline` thật) + sửa `KeyError` (`get_matrix`, `find_issues`) và `AttributeError` (`bank_agent`).
- Sửa `apply_proposal`: miễn check khóa cho `unlock_question`, bắt buộc `confirm_large_batch=true` khi `>=10` câu hoặc có `archive` (N19), chạy Critic thật, sửa `_analyze_matrix_impact` đối chiếu `bank_matrix`, kiểm tra `prop.course_id == course_id` (vá IDOR).
- Lưu lịch sử chat vào SQLite cô lập theo `course_id`, áp dụng hàng rào Prompt Injection cho mọi agent (`auto`/`matrix`/`bank`), và sửa LIFO Undo dùng `applied_at` + snapshot đầy đủ `modules`/`exam_config`/`tong_cot`/`bank_version`/`clo_ids`.

#### `AG-W4` — Acceptance Workflow (`BM-02/03/04`) & `docxtpl` Exporters (`BM-01..04`)
- Tạo `templates/BM-02.template.docx`, `templates/BM-03.template.docx`, `templates/BM-04.template.docx` (Jinja2 `docxtpl`) dựa trên đúng bố cục file gốc trong `templates/` (giữ file gốc bất biến).
- Xây `app/services/acceptance/` + `app/api/routes/acceptance.py`: CRUD + submit BM-02 (backend cộng `tong_diem` thang 100), tính trung bình cộng tự động BM-03 từ BM-02 đã nộp (cho phép override kèm lý do), khởi tạo BM-04 từ góp ý BM-02 Mục 4 + BM-03 Mục 8 + liên kết `EditProposal`.
- Viết lại `app/services/export/bm01_exporter.py` dùng **`docxtpl`** trên `BM-01.template.docx` (`show_sample_note=False`, CLO động, GV động, HĐ động, Mục 5 tên module thật, Mục 6 tổng chuẩn 100.0%, bảng chữ ký đầy đủ).
- Bổ sung exporter `docxtpl` cho `BM-02`, `BM-03`, `BM-04` và gói `acceptance-bundle` ZIP (BM-01..04 + Word câu hỏi).
- Sửa `question_docx_exporter.py`: cột `"Loại câu"` mặc định `""` (Q-001), tách riêng TN & TL khi xuất `tn_ket_hop_tl`, **gắn metadata `author = "Phan Trung Kiên"` và `last_modified_by = "Phan Trung Kiên"`** cho mọi file `.docx` xuất ra.
- Viết lại `app/services/export/verifier.py`: kiểm chứng thật số module, tổng hàng/cột, tổng 100%, `expected_total_questions`, chạy cả `verify_mcq_docx`/`verify_essay_docx`, và kiểm tra đủ tiêu chí **Điều 24.2 QĐ-1059 (N13)**.

#### `Codex UI-2` *(Song song trên `D:\coding\aqbb\.worktrees\codex-ui`)*
- Hoàn thiện: **Policy & Full N17 Module Manager** (4 hình thức, Điều 10 + `"Khác"`, Điều 25.5, Điều 24.2, Provenance badges, 5 modal N17 gồm split ≥2 phần & merge & remove xử lý câu hỏi/mở khóa/chia giờ tỉ lệ + `nguon_chuong` + live validation).
- **Dual Matrix & 3-step Review** (hiển thị song song `exam_matrix` & `bank_matrix`, debounce `PUT /matrix/cell` + `auto_sync`, manual sync, upload BM-01 modal, chỉnh tỷ lệ Bloom, nút Gửi duyệt / Duyệt / **Từ chối kèm lý do**).
- **Materials RAG** (upload đa tệp, xem chunk + **gán lại module gỡ `needs_review`**, sandbox RAG hiển thị `faiss` vs `bm25`).
- **Question Authoring** (chọn `source_mode`, tiến độ từng ô, hiển thị MCQ `co_dinh` & Essay/Oral barem, modal tải ngân hàng có sẵn + recalibrate).

**Exit Gate Wave 2:** `AG-W3` pass test LangGraph interrupt/LIFO undo/injection; `AG-W4` pass golden XML/tổng bảng/metadata `"Phan Trung Kiên"` cho đủ 4 mẫu BM-01..04 + MCQ/Essay; `Codex UI-2` pass `tsc --noEmit`, `vite build`, Vitest UI-2.

---

### Wave 3 — Song song: `AG-QA` (Test Suite + Cross-Review) ∥ `Codex UI-3`

#### `Codex UI-3` *(Hoàn tất toàn bộ UI trên `D:\coding\aqbb\.worktrees\codex-ui`)*
- **Critic & Auto-Repair**: đọc `/bank/questions` (có `critic` thật), breakdown 4 tiêu chí, chạy chọn lọc, modal sửa tay đầy đủ MCQ + Tự luận/Vấn đáp.
- **Bank Management**: bảng Mục 6 có dòng `Tổng cộng` (`col_totals`), bộ lọc đầy đủ + **phân trang thực**, **checkbox đa chọn** đẩy `selectedQuestionMas` sang AI Drawer, modal sửa trực tiếp tôn trọng `is_locked`, duyệt/từ chối/khóa/mở khóa (nhập lý do)/lưu trữ/khôi phục/chuyển module/sinh bù.
- **Council & Acceptance (`BM-02 / BM-03 / BM-04`)**:
  - Tab Hội đồng độc lập (đủ 9 trường, không khóa sau duyệt ma trận).
  - Form **BM-02** (từng thành viên HĐ chấm điểm thang 100, tự hiển thị tổng backend + chọn kết luận).
  - Màn hình **BM-03** (Biên bản họp HĐ: nút Tính TB từ BM-02, xem điểm TB 5 tiêu chí, override có lý do, chốt kết luận).
  - Màn hình **BM-04** (Báo cáo chỉnh sửa: nút Khởi tạo từ góp ý BM-02/03, bảng giải trình động, Duyệt Chủ tịch HĐ).
- **Export & Backup**: N13 + Golden Verifier panel, tải BM-01, BM-02 từng phiếu, BM-03, BM-04, Word câu hỏi, bảng & ZIP theo Module×Bloom, **Acceptance Bundle ZIP**, Backup JSON SHA-256.
- **Dual-Agent Drawer (N18–N25)**: chuyển `Agent Ma trận`/`Agent Ngân hàng`, banner các câu đang chọn, nạp lịch sử chat từ DB, **thẻ `EditProposal` chuẩn SPEC** (diff ma trận tô màu theo `exam`/`bank`, diff câu hỏi 2 cột Trước/Sau + Critic badge, xác nhận lớp 2 khi ≥10 câu hoặc có archive, Áp dụng/Sửa lại/Hủy), và **tab Lịch sử + Hoàn tác LIFO**.
- **Audit Log Viewer**: xem lịch sử thao tác theo học phần.

#### `AG-QA` *(Kiểm thử toàn diện & Review chéo nhánh Codex)*
- Mở rộng bộ test `pytest` nghiêm ngặt cho toàn bộ N1–N25, Auth/RBAC matrix (GV/HĐ/ADMIN), IDOR, Path Traversal, Prompt Injection, Secret Masking, LangGraph interrupt & LIFO undo, FAISS/BM25 fallback, golden DOCX kiểm tra cả BM-01..04 + metadata `"Phan Trung Kiên"` + cột `"Loại câu"` trống.
- Thực hiện **review chéo read-only** trên `D:\coding\aqbb\.worktrees\codex-ui` (kiểm tra contract parity, XSS/CSRF handling, a11y, responsive, không còn bug cũ của `static/index.html`, chạy `npm run build` & `vitest`), xuất fix prompt nếu có BLOCKER/HIGH/MEDIUM.

---

### Wave 4 — Tích hợp Cuối, Bỏ `static/index.html` & Nghiệm thu Thật
1. Merge tuần tự: `AG-W1` → `AG-W2` → `AG-W3` → `AG-W4` → `AG-QA` → **`feat/codex/ui-v2`**.
2. Cập nhật `app/main.py` phục vụ `frontend/dist` (SPA fallback loại trừ `/api`, `/docs`, `/redoc`, `/openapi.json`, `/health`); cập nhật `run.bat` và `Dockerfile` multi-stage; **loại bỏ (hoặc lưu trữ riêng ngoài route `/`) `static/index.html`**.
3. Chạy E2E thật trên trình duyệt (với đề cương thật trong `samples/`: `ĐỀ CƯƠNG CHI TIẾT HỌC PHẦN - NLHDH.docx` và `DE CUONG CHI TIET HOC PHAN - KTDT-DTS.pdf`) với 3 vai trò (`admin`, `giang_vien`, `hoi_dong`): Upload → Policy → Module N17 → Matrix (Gửi duyệt → Duyệt) → RAG FAISS → Generate → Critic → Bank → AI Chat Proposal + Undo → BM-02 (2 phiếu) → BM-03 (TB cộng tự động) → BM-04 → Verify N13 → Export Bundle ZIP → Backup & Restore.
4. Kiểm tra thực tế từng file `.docx` xuất ra (mở kiểm tra bảng, tổng 100%, cột `"Loại câu"` trống, metadata `"Phan Trung Kiên"`), build & smoke test Docker image.
5. Cập nhật trung thực `docs/IMPLEMENTATION_STATUS.md`, `docs/ACCEPTANCE_REPORT.md`, `docs/SECURITY_CHECKLIST.md`, `docs/HANDOFF.md` và `PLAN.md`.

---

## 6. Giao thức Review Chéo & Tiêu chí Hoàn thành (Definition of Done)

- **Review chéo Antigravity ↔ Codex:** Review chỉ đọc (không sửa trực tiếp worktree bên kia), phân loại `BLOCKER / HIGH / MEDIUM / LOW`, chỉ merge khi `0 BLOCKER` và `0 HIGH`.
- **Definition of Done toàn hệ thống:**
  - `scripts/test_offline.py` / `pytest` (Python `3.13.18` tại `D:\.venvs\aqbb`) PASS 100% không treo, không skip lỗi nghiêm trọng.
  - `frontend`: `tsc --noEmit`, `vite build`, `vitest` PASS 100%.
  - `alembic upgrade head` sạch trên DB mới; Docker image build & `/api/v1/health` trả `200 OK`.
  - Đủ 25/25 quy tắc `N1..N25` + Auth/RBAC + xuất đúng cả 4 biểu mẫu `BM-NHCHT-01..04` + Word câu hỏi (cột `"Loại câu"` trống, metadata `"Phan Trung Kiên"`).
  - Không còn fake fallback câu hỏi OS, không còn dữ liệu hội đồng giả, không còn `static/index.html` split-brain.
