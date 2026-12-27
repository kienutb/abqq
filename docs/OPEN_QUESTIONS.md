# Open Questions & Confirmed Decisions — AQBB

Tài liệu ghi nhận các điểm chưa rõ, thông tin giả định và các quyết định nghiệp vụ/kỹ thuật đã được người dùng chốt theo nguyên tắc của `AGENTS.md` và `SPEC.md`.

- Nhãn `[CONFIRMED — 26/12/2026]`: Đã được chủ dự án xác nhận chính thức, bắt buộc triển khai theo đúng quyết định.
- Nhãn `[NEEDS_CONFIRMATION]`: Vẫn cần đối chiếu thêm với văn bản gốc của Nhà trường trước khi phát hành chính thức.

---

## 1. Danh sách câu hỏi nghiệp vụ, biểu mẫu và quyết định kỹ thuật

### Q-001: Quy ước giá trị cột "Loại câu" trong mẫu trắc nghiệm `Mau_TracNghiem.docx`
* **Mô tả:** Trong biểu mẫu trắc nghiệm mẫu của Trường, cột "Loại câu" đang để trống.
* **Trạng thái:** `[CONFIRMED — 26/12/2026]`
* **Quyết định chính thức:** **Mặc định để trống `""`** (khớp hoàn toàn biểu mẫu gốc của Trường). Chỉ điền giá trị khi giảng viên nhập tường minh trường `loai_cau` của câu hỏi. Cấu hình chuẩn trong `config/qd1059.yaml` hoặc cấu hình export: `export.default_mcq_loai_cau: ""`.
* **Ảnh hưởng:** `app/services/export/question_docx_exporter.py` (gỡ bỏ chuỗi hardcode `"Nhiều lựa chọn"`), `app/services/export/verifier.py`, `frontend/` (cột `Loại câu` tùy chọn để trống).

### Q-002: Quy ước "Mã mức độ" trong mã định danh câu hỏi (`C1-1-001`)
* **Mô tả:** Mẫu ghi chú của Trường viết "độ khó 1...". Cần xác nhận mã mức độ ở giữa là số thứ tự 6 mức Bloom (1–6) hay thang độ khó 3 mức.
* **Trạng thái:** `[CONFIRMED — 26/12/2026]` (mặc định triển khai theo `SPEC.md N14`; vẫn khuyến nghị đối chiếu quy chế khoa khi nghiệm thu thực tế).
* **Quyết định triển khai:** Dùng số thứ tự 6 mức nhận thức Bloom (`1`: Nhớ, `2`: Hiểu, `3`: Vận dụng, `4`: Phân tích, `5`: Đánh giá, `6`: Sáng tạo), đảm bảo ánh xạ 1–1 với ma trận Bloom. Thứ tự gồm 3 chữ số tăng dần toàn ngân hàng, bất biến, do backend cấp phát thread-safe trong cùng transaction.
* **Ảnh hưởng:** `app/services/authoring/id_generator.py`, `app/services/authoring/bank_importer.py` (sửa lỗi đánh số reset theo từng ô).

### Q-003: Cơ chế cố định vị trí phương án trong cột "Cố định" của mẫu trắc nghiệm
* **Mô tả:** Quy tắc N15 quy định cột "Cố định" liệt kê chữ cái phương án phải giữ nguyên vị trí khi xáo trộn đề (ví dụ phương án D là "Cả 3 đáp án trên đều đúng" hoặc "Không có phương án nào đúng").
* **Trạng thái:** `[CONFIRMED — 26/12/2026]` (theo quy tắc N10 và N15 trong `SPEC.md`).
* **Quyết định triển khai:** Phương án đặc biệt luôn đặt ở cuối (`D`), lưu vào `co_dinh` kèm mọi chữ cái mà nó tham chiếu; **bắt buộc thực thi giới hạn `max_fixed_option_percent: 0.10` (≤ 10% tổng số câu toàn ngân hàng)** ở cả Authoring, Critic Structural Validator và Auto-Repair (`RepairLLMOutput` phải hỗ trợ sửa trường `co_dinh`).
* **Ảnh hưởng:** `app/services/authoring/generator.py`, `app/services/authoring/bank_importer.py`, `app/services/critic/structural.py`, `app/services/critic/repairer.py`, `app/services/export/question_docx_exporter.py`.

### Q-004: Thang điểm và số lượng câu hỏi mặc định mỗi đề thi theo từng Khoa/Bộ môn
* **Mô tả:** QĐ-1059 không quy định cứng số câu mỗi đề mà chỉ quy định thời gian thi (Điều 10) và quy mô ngân hàng tối thiểu (Điều 25). Đề xuất mặc định: Trắc nghiệm 60 phút = 40 câu; Tự luận 60 phút = 4 câu × 2,5 điểm; 90/120 phút = 5 câu × 2,0 điểm; Kết hợp = 20 TN (4đ) + 3 TL (6đ); Vấn đáp = 2 câu/phiếu.
* **Trạng thái:** `[CONFIRMED — 26/12/2026]` (giữ đề xuất kèm provenance; `[NEEDS_CONFIRMATION]` khi đối chiếu bản gốc QĐ-1059 cấp Trường).
* **Quyết định triển khai:** Mọi tham số lấy từ `config/qd1059.yaml` (cấm hardcode trong `engine.py`), hiển thị rõ nhãn nguồn `qd1059 | mau_truong | gia_dinh | nguoi_dung`, bắt buộc giảng viên bấm xác nhận mới có hiệu lực (N12), và cảnh báo rõ nếu chọn thời gian `"Khác"`.
* **Ảnh hưởng:** `app/services/policy/engine.py`, `app/api/routes/exam_policy.py`, `frontend/` màn hình Chính sách thi.

### Q-005: Mô hình vòng đời trạng thái câu hỏi (Question Lifecycle Status)
* **Mô tả:** Trong `SPEC.md`, `Question.status` gồm `draft | repaired | approved | flagged`, trong khi N21 và `AGENTS.md` yêu cầu thêm trạng thái khóa (`locked`) và lưu trữ (`archived`).
* **Trạng thái:** `[CONFIRMED — 26/12/2026]`
* **Quyết định triển khai:**
  - `status: Literal["draft", "repaired", "approved", "flagged", "archived"]`
  - `is_locked: bool = False` (tách biệt độc lập; khóa câu hỏi chặn tuyệt đối sửa/lưu trữ qua mọi API và Agent, trừ thao tác mở khóa có quyền hợp lệ và không áp dụng ghi đè khi chạy `/critic/run`).
* **Ảnh hưởng:** `app/schemas/question.py`, `app/models/question.py`, `app/api/routes/questions.py`, `app/api/routes/bank.py`, `app/services/agent/proposal_engine.py`.

### Q-006: Xử lý các hình thức thi chưa có biểu mẫu Word chính thức
* **Mô tả:** QĐ-1059 đề cập Thực hành, Tiểu luận, Bài tập lớn, Đồ án nhưng Nhà trường chưa cung cấp mẫu Word tương ứng.
* **Trạng thái:** `[CONFIRMED — 26/12/2026]`
* **Quyết định triển khai:** Khi phát hiện đề cương thuộc các hình thức này, hiển thị thông báo rõ ràng chưa hỗ trợ xuất mẫu tự động và hướng dẫn giảng viên lựa chọn trong 4 hình thức đang hỗ trợ (`trac_nghiem`, `tu_luan`, `tn_ket_hop_tl`, `van_dap`).
* **Ảnh hưởng:** `app/services/ingestion/parser.py`, `app/services/policy/engine.py`, `frontend/`.

### Q-007: Xác thực & Phân quyền đa vai trò (Multi-Role Auth & RBAC)
* **Mô tả:** Trước đây toàn bộ 80 endpoint không có xác thực, `user_id` bị hardcode là `"giang_vien"`, `"hoi_dong"`, `"admin"`.
* **Trạng thái:** `[CONFIRMED — 26/12/2026]`
* **Quyết định triển khai:** Triển khai đăng nhập local đa vai trò lưu SQLite (Alembic migration) với 3 vai trò hệ thống (`giang_vien`, `hoi_dong`, `admin`), mật khẩu băm an toàn (`argon2`/`bcrypt`), JWT access token (HttpOnly cookie + hỗ trợ `Authorization: Bearer` cho API/test) kèm kiểm tra header CSRF khi dùng cookie. Phân công vai trò theo học phần qua bảng `course_members` (`chu_tri | bien_soan | chu_tich | phan_bien | thu_ky | uy_vien`). Tài khoản mẫu (`[DEMO]`) chỉ được seed khi `SEED_DEMO_USERS=true` ở môi trường phát triển.
* **Ảnh hưởng:** `app/core/security.py`, `app/models/user.py`, `app/api/routes/auth.py`, `app/api/routes/users.py`, toàn bộ route ghi dữ liệu, `AuditLogModel`, `EditProposalModel`, `frontend/` (màn hình Đăng nhập, Quản lý người dùng/phân công và ẩn/khóa nút theo quyền).

### Q-008: Triển khai trọn bộ 4 biểu mẫu hồ sơ nghiệm thu (`BM-NHCHT-01..04`)
* **Mô tả:** Ngoài `BM-NHCHT-01`, thư mục `templates/` còn có sẵn 3 biểu mẫu gốc của Trường: `BM-NHCHT-02_PhieuNhanXet.docx`, `BM-NHCHT-03_BienBanHoiDongNghiemThu.docx`, `BM-NHCHT-04_BaoCaoChinhSua.docx`.
* **Trạng thái:** `[CONFIRMED — 26/12/2026]`
* **Quyết định triển khai:** Triển khai đầy đủ cả 4 biểu mẫu bằng `docxtpl` Jinja2 templates (`templates/BM-01.template.docx`, `templates/BM-02.template.docx`, `templates/BM-03.template.docx`, `templates/BM-04.template.docx`), giữ nguyên vẹn file gốc của Trường trong `templates/`. Mọi phép tính cộng điểm BM-02 (thang 100: 30/30/20/10/10) và trung bình cộng điểm BM-03 (từ các phiếu BM-02 đã nộp) **phải thực hiện bằng code thuần Python (N5)**. Mọi file Word/ZIP xuất ra bắt buộc đặt metadata `core_properties.author = "Phan Trung Kiên"` và `core_properties.last_modified_by = "Phan Trung Kiên"`.
* **Ảnh hưởng:** `app/models/acceptance.py`, `app/schemas/acceptance.py`, `app/services/acceptance/*`, `app/services/export/*`, `app/api/routes/acceptance.py`, `app/api/routes/export.py`, `frontend/` màn hình Hội đồng & Nghiệm thu + Xuất bản.

### Q-009: Lựa chọn chuỗi model Gemini thực nghiệm khả dụng tốt nhất
* **Mô tả:** Kết quả kiểm tra trực tiếp trên API key hiện tại ngày `26/12/2026` cho thấy nhiều model cũ trong `config/models.yaml` trả lỗi 404/429/504/503.
* **Trạng thái:** `[CONFIRMED — 26/12/2026]`
* **Quyết định triển khai (dựa trên benchmark thực tế ngày 26/12/2026):**
  - Model khả dụng và nhanh nhất đã kiểm chứng `PASS`: `gemini-helium` (`2.04s`, năng lực cao), `gemini-3.5-flash-lite` (`0.73s`), `gemini-3.1-flash-lite` (`0.60s`), `gemini-embedding-2` (`0.44s`, `dim=3072`), `gemini-embedding-001` (`0.37s`, `dim=3072`). `gemini-3.6-flash` chỉ giữ ở cuối chuỗi fallback (từng gặp 503 tạm thời).
  - Tuyệt đối **không đưa vào chuỗi active** các model đã lỗi `404`/`429`/`504`/timeout trong benchmark (`gemini-2.5-pro`, `gemini-2.5-flash`, `gemini-2.5-flash-lite`, `gemini-4-argon`, `gemini-4-neon`, `gemini-4-carbon`, `gemini-omni-1.2-flash`, `gemini-omni-flash-preview`, `gemini-4-helium`, `gemini-4-hydrogen`, `gemini-3.8-flash`, `gemini-3.7-flash`, `gemini-3.5-flash`).
  - Phân vai chuẩn trong `config/models.yaml`:
    - `question_generator`, `critic_repairer`, `edit_agent`: primary `gemini-helium` → fallbacks `["gemini-3.5-flash-lite", "gemini-3.1-flash-lite", "gemini-3.6-flash"]`.
    - `syllabus_parser`, `critic_solver`, `critic_evaluator`: primary `gemini-3.5-flash-lite` → fallbacks `["gemini-helium", "gemini-3.1-flash-lite", "gemini-3.6-flash"]`.
    - `embedding`: primary `gemini-embedding-2` (`dim=3072`) → fallback `["gemini-embedding-001"]` (`dim=3072`).
* **Ảnh hưởng:** `config/models.yaml`, `app/core/config.py`, `app/core/llm_client.py`, `app/services/material/retriever.py`, `app/services/critic/duplicate.py`.
