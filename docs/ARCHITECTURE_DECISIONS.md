# Architecture Decision Records (ADRs) — AQBB

Tài liệu ghi nhận các quyết định kiến trúc quan trọng cho dự án AQBB (Assessment Question Bank Builder), tuân thủ `SPEC.md` và `AGENTS.md`.

---

## ADR-001: Tách biệt tính toán tất định (Deterministic Code) và Trí tuệ nhân tạo (LLM)
* **Bối cảnh:** Việc xây dựng ma trận thi, phân bổ số câu, tính tổng hàng/cột, tỉ lệ phần trăm, sinh mã định danh câu hỏi đòi hỏi tính chính xác toán học tuyệt đối (100.0%) và tính nhất quán. LLM thường mắc lỗi tính toán số học, làm tròn và ảo giác (hallucination).
* **Quyết định:** Mọi phép tính số học, tỷ lệ, cấp mã câu hỏi và kiểm tra ràng buộc được thực hiện bằng Python thuần (thuật toán Largest Remainder - Hamilton/Hare method). LLM (Google Gemini) chỉ được sử dụng cho việc đọc hiểu ngữ liệu, trích xuất cấu trúc văn bản, sinh câu hỏi thô và thẩm định ngữ nghĩa.
* **Hệ quả:** Loại bỏ hoàn toàn lỗi lệch tổng ma trận, đảm bảo tính tái lập (reproducibility) và dễ dàng kiểm thử đơn vị tự động.

---

## ADR-002: Mô hình hai ma trận độc lập (`bank_matrix` và `exam_matrix`)
* **Bối cảnh:** Quy chế đào tạo và mẫu BM-NHCHT-01 phân biệt rõ giữa cơ cấu của một đề thi cụ thể (mục 5) và quy mô của toàn bộ ngân hàng câu hỏi (mục 6).
* **Quyết định:** Hệ thống mô hình hóa hai ma trận riêng biệt nhưng cùng schema:
  - `exam_matrix`: Ma trận cấu trúc của 1 đề thi (ví dụ 40 câu trắc nghiệm).
  - `bank_matrix`: Ma trận kế hoạch cho toàn bộ ngân hàng (ví dụ 150 câu cho học phần 3 tín chỉ).
  - Ràng buộc: Với mọi ô `(module, bloom)`, số lượng câu trong `exam_matrix` không được vượt quá `bank_matrix`.
* **Hệ quả:** Dữ liệu chuẩn hóa đúng nghiệp vụ khảo thí của Trường, tránh việc gộp nhầm kế hoạch đề thi với tổng số câu trong kho.

---

## ADR-003: Mẫu thiết kế `EditProposal` cho AI Edit Agent
* **Bối cảnh:** Giảng viên cần trợ lý hội thoại để điều chỉnh ma trận và ngân hàng câu hỏi bằng ngôn ngữ tự nhiên. Tuy nhiên, việc cho phép LLM ghi trực tiếp vào cơ sở dữ liệu vi phạm nguyên tắc toàn vẹn và an toàn dữ liệu.
* **Quyết định:** 
  - AI Agent (Gemini Function Calling + LangGraph) chỉ có quyền gọi các công cụ đọc và chuẩn bị thay đổi.
  - Mọi thao tác ghi phải tạo một đối tượng `EditProposal` thực thi trên bản sao dữ liệu (Dry-run), tính toán bản diff trước/sau, cảnh báo tác động và chạy critic sơ bộ.
  - Sử dụng cơ chế Interrupt của LangGraph: Chỉ áp dụng (apply) thay đổi vào cơ sở dữ liệu thật sau khi người dùng bấm xác nhận rõ ràng trên giao diện.
  - Áp dụng giao dịch nguyên khối (all-or-nothing transaction) kèm khả năng Hoàn tác (Undo) theo thứ tự ngược.
* **Hệ quả:** Giữ quyền kiểm soát tối cao cho con người (Human-in-the-loop), chống prompt injection và ngăn chặn sửa đổi ngoài ý muốn.

---

## ADR-004: Mã câu hỏi bất biến và cơ chế Soft Deletion (Lưu trữ)
* **Bối cảnh:** Các câu hỏi sau khi phát hành hoặc thẩm định nếu bị xóa vật lý hoặc thay đổi mã định danh sẽ làm đứt gãy tính truy vết trong biểu mẫu và đề thi.
* **Quyết định:**
  - Mã câu hỏi có định dạng bất biến: `[Mã kiến thức]-[Mã mức độ]-[Thứ tự]` (ví dụ `C1-1-001`). Mã này do backend sinh tự động và không bao giờ thay đổi, kể cả khi module bị tách, gộp hoặc đổi tên.
  - Không xóa vật lý câu hỏi trong các quy trình nghiệp vụ thông thường. Thao tác "xóa" tương đương với chuyển trạng thái sang `archived`. Mã của câu đã lưu trữ không được tái cấp cho câu mới.
  - Câu hỏi đã khóa (`is_locked = True`) tuyệt đối không thể bị chỉnh sửa hay xóa bởi AI Agent hoặc thao tác vô tình.
* **Hệ quả:** Bảo toàn toàn vẹn lịch sử dữ liệu và đáp ứng tiêu chuẩn kiểm định chất lượng giáo dục.

---

## ADR-005: Quy trình Thẩm định 4 lớp (Critic Pipeline) với Independent Solver
* **Bối cảnh:** Câu hỏi do AI sinh có thể có đáp án sai, phân loại sai mức Bloom, trùng lặp ý tưởng hoặc vi phạm quy cách sư phạm.
* **Quyết định:** Thiết lập quy trình thẩm định 4 lớp độc lập:
  1. *Giải độc lập (Independent Solver):* Một lượt gọi mô hình giải câu hỏi mà không được truyền đáp án gốc để đối chiếu tính duy nhất và đúng đắn.
  2. *Chống trùng lặp (Anti-duplication):* Sử dụng embedding và cosine similarity so với toàn bộ câu hỏi trong ngân hàng và mẻ sinh hiện tại.
  3. *Chuẩn hóa mức Bloom (Bloom Verifier):* Đánh giá lại mức nhận thức dựa trên bản chất yêu cầu câu hỏi, không chỉ bám vào động từ hành vi.
  4. *Kiểm tra cấu trúc bằng code (Structural Validator):* Kiểm tra số lượng phương án (4 lựa chọn A-D), đáp án duy nhất, hướng dẫn chấm và thang điểm từng ý.
  - Vòng lặp: Tự động sửa chữa (Auto-repair) tối đa 3 vòng. Nếu sau 3 vòng vẫn không đạt, đánh dấu `flagged` để giảng viên xử lý thủ công.
* **Hệ quả:** Đảm bảo chất lượng học thuật cao cho ngân hàng câu hỏi mà không phụ thuộc vào sự phán đoán một chiều của mô hình sinh.

---

## ADR-006: Xuất biểu mẫu Word bằng kỹ thuật điền mẫu (Template Injection) và Hậu kiểm
* **Bối cảnh:** Biểu mẫu BM-NHCHT-01 và các mẫu đề thi của Trường có quy cách phức tạp (font chữ, lề, tiêu đề, bảng biểu, merge cell). Tự dựng file DOCX từ đầu dễ gây vỡ bố cục.
* **Quyết định:**
  - Sử dụng các file mẫu DOCX thật của Trường (`templates/BM-NHCHT-01_NHCHT.docx`, `Mau_TracNghiem.docx`, `Mau_TuLuan_VanDap.docx`) kết hợp thư viện `docxtpl` và `python-docx`.
  - Giữ nguyên toàn bộ cấu trúc bảng và định dạng của mẫu gốc.
  - Sau khi render file, chạy một bước hậu kiểm (Post-export verification) bằng code để đọc lại file DOCX, kiểm tra lại số dòng, các phép cộng tổng và mã câu hỏi trước khi trả về cho người dùng.
* **Hệ quả:** Đảm bảo 100% tuân thủ thể thức văn bản hành chính của Nhà trường.

---

## ADR-007: Xác thực & Phân quyền Đa vai trò (Multi-Role RBAC & Course Assignment)
* **Bối cảnh:** Đợt rà soát toàn diện (26/12/2026) phát hiện toàn bộ 80 API endpoint chưa có xác thực/phân quyền (`user_id` hardcode `"giang_vien"`, `"hoi_dong"`, `"admin"`), tồn tại lỗ hổng cross-course IDOR ở `proposals/{id}/apply|reject` và `agent/history`, và lỗ hổng vượt khóa câu hỏi ở `PUT /questions/{id}`.
* **Quyết định:**
  - Triển khai xác thực local lưu SQLite (quản lý qua **Alembic migrations**) với bảng `users` (`role`: `giang_vien | hoi_dong | admin`) và bảng `course_members` (gán vai trò theo học phần: `chu_tri | bien_soan | chu_tich | phan_bien | thu_ky | uy_vien`).
  - Mật khẩu băm bằng `argon2` hoặc `bcrypt`. Phiên đăng nhập sử dụng JWT access token lưu trong `HttpOnly` cookie (kèm kiểm tra `X-CSRF-Token` chống CSRF khi xác thực bằng cookie) và hỗ trợ `Authorization: Bearer <token>` cho kiểm thử/API client.
  - Mọi endpoint ghi dữ liệu phải kiểm tra đồng thời vai trò hệ thống, tư cách thành viên học phần (chống IDOR) và trạng thái khóa `is_locked`. Toàn bộ `AuditLogModel` và `EditProposalModel` ghi `user_id`/`user_name` thật từ phiên đăng nhập.
  - Cấm tự tạo dữ liệu giả ở môi trường thực; tài khoản thử nghiệm (`[DEMO]`) chỉ được seed khi `SEED_DEMO_USERS=true` trong cấu hình phát triển.
* **Hệ quả:** Tuân thủ đầy đủ `AGENTS.md §8`, `SPEC N8` và `SPEC N24`; mở đường triển khai quy trình phản biện/nghiệm thu nhiều thành viên (BM-02, BM-03, BM-04).

---

## ADR-008: Chuẩn hóa Trọn bộ Hồ sơ Nghiệm thu (`BM-NHCHT-01..04`) bằng `docxtpl` & Metadata Thống nhất
* **Bối cảnh:** Mã nguồn cũ dùng raw `python-docx` thay vì `docxtpl`, bỏ qua `templates/BM-01.template.docx`, làm hỏng CLO ≥ 3, ghi đè mất tiêu đề Mục 4, giữ nguyên ghi chú dữ liệu mẫu, không kiểm tra tổng thực tế trong `verifier.py`, và chưa triển khai 3 biểu mẫu đã có sẵn (`BM-NHCHT-02`, `BM-NHCHT-03`, `BM-NHCHT-04`).
* **Quyết định:**
  - Chuẩn hóa bộ Jinja2 templates `templates/BM-01.template.docx`, `templates/BM-02.template.docx`, `templates/BM-03.template.docx`, `templates/BM-04.template.docx` (giữ nguyên file gốc của Trường trong `templates/` làm bản tham chiếu bất biến).
  - Toàn bộ exporter dùng `docxtpl`, luôn tắt ghi chú dữ liệu mẫu (`show_sample_note=False`), render động N CLO / N giảng viên / N thành viên hội đồng / N dòng giải trình, và **gắn metadata `Author` + `Last Modified By` = `"Phan Trung Kiên"`** cho mọi file `.docx` xuất ra.
  - Cột `"Loại câu"` của `Mau_TracNghiem.docx` mặc định để trống `""` (theo xác nhận Q-001).
  - Mọi phép tính bảng điểm BM-02 (thang 100: 30/30/20/10/10), điểm trung bình cộng BM-03 (tính từ các phiếu BM-02 đã nộp), tổng hàng/cột và tỷ lệ 100.0% ở BM-01 (Mục 5 & Mục 6) đều do **code thuần Python** thực hiện (SPEC N5).
  - `verifier.py` hậu kiểm độc lập bắt buộc kiểm chứng số module, tổng từng hàng/cột, tổng 100.0%, đối chiếu chính xác `expected_total_questions`, kiểm tra file MCQ/Essay/Oral tương ứng và kiểm tra đủ tiêu chí **Điều 24.2 QĐ-1059 (N13)**.
* **Hệ quả:** Xuất trọn bộ hồ sơ nghiệm thu đúng thể thức Trường Đại học Tây Bắc, không còn lỗi vỡ layout hay lệch số học.

---

## ADR-009: Định tuyến Model Gemini Thực nghiệm, Vector RAG (`FAISS`) & LangGraph Edit Agent
* **Bối cảnh:** Benchmark thực tế ngày `26/12/2026` chỉ ra nhiều model cũ/thử nghiệm gặp lỗi `404`, `429`, `504`, `503`; đồng thời các phân hệ RAG, Chống trùng lặp, Ingestion PDF và Edit Agent chưa bám sát công nghệ đặc tả trong `SPEC.md` (thiếu Gemini File API, thiếu Embedding + FAISS, thiếu LangGraph checkpoint/interrupt và native function calling).
* **Quyết định:**
  - Cập nhật `config/models.yaml` theo chuỗi model đã benchmark `PASS` trực tiếp ngày `26/12/2026`:
    - Sinh câu hỏi / tự sửa / edit agent: `gemini-helium` → `["gemini-3.5-flash-lite", "gemini-3.1-flash-lite", "gemini-3.6-flash"]`.
    - Parse đề cương / solver / bloom evaluator: `gemini-3.5-flash-lite` → `["gemini-helium", "gemini-3.1-flash-lite", "gemini-3.6-flash"]`.
    - Embedding: `gemini-embedding-2` (`dim=3072`) → `["gemini-embedding-001"]` (`dim=3072`).
  - Nâng cấp Ingestion PDF dùng **Gemini File API** cho PDF scan/bảng phức tạp (thực thi qua `asyncio.to_thread` để không chặn event loop).
  - Triển khai **Vector RAG + Chống trùng lặp bằng `gemini-embedding-2` + `faiss-cpu`** (fallback BM25 có cảnh báo tường minh khi offline, **tuyệt đối không chèn câu hỏi Hệ điều hành giả** và **không fail-open Solver** khi lỗi API).
  - Nâng cấp AI Edit Agent dùng **LangGraph** (SQLite checkpointer + `interrupt()` tại bước duyệt `EditProposal`) kết hợp **Gemini Native Function Calling** đa bước, chạy `CriticPipeline` thật và lưu lịch sử chat/LIFO undo theo `applied_at` trong SQLite cô lập theo `course_id`.
* **Hệ quả:** Đạt độ chính xác ngữ nghĩa và độ ổn định API cao nhất, đúng 100% kiến trúc trong `SPEC.md` và loại bỏ toàn bộ stub/silent fallback nguy hiểm.

---

## ADR-010: Hợp nhất React/TS/Tailwind SPA & Mô hình Multi-Agent Teamwork + Codex UI
* **Bối cảnh:** Dự án đang bị "split-brain UI" giữa `static/index.html` (6.161 dòng monolith đang phục vụ tại `/`) và `frontend/` (React + TS ở mốc `cff9f33` đã khôi phục build nhưng vẫn thiếu 33 API endpoint và còn nhiều lỗi runtime/UX).
* **Quyết định:**
  - Chọn **`frontend/` (React 18 + TypeScript 5.6 strict + Tailwind CSS + React Router v6 + TanStack Query + Lucide React + Vitest/RTL)** làm giao diện duy nhất, build vào `frontend/dist/` và phục vụ trực tiếp qua FastAPI (SPA fallback, bỏ phục vụ `static/index.html` sau Wave 4).
  - Phát triển song song theo mô hình **Contract-First**: Antigravity `/teamwork` phụ trách Backend/AI/Export/Tests (chia lane AG-W1..W4 + AG-QA theo quyền sở hữu file độc lập), **Codex** phụ trách độc quyền toàn bộ `frontend/**` trên git worktree con của dự án (`D:\coding\aqbb\.worktrees\codex-ui`, nhánh `feat/codex/ui-v2`, đã đưa vào `.gitignore`), giao tiếp qua hợp đồng đóng băng `docs/API_CONTRACT.md` và `docs/openapi.json`.
  - Môi trường Python chuẩn hóa sang venv ngoài `D:\.venvs\aqbb` (Python `3.13.18`, `uv` cache `D:\.uv-cache`), chuyển dần khỏi `D:\coding\aqbb\.venv` cũ (Python 3.14) trong Wave 0 và tuyệt đối không tạo mới `.venv` trong `D:\coding\aqbb`.
* **Hệ quả:** Chấm dứt hoàn toàn split-brain UI, tăng tốc độ phát triển gấp 3–4 lần mà không phát sinh xung đột merge.
