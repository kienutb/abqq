# BẢNG KIỂM TRA BẢO MẬT VÀ PHÒNG VỆ HỆ THỐNG AQBB (SECURITY CHECKLIST)

Tài liệu này xác nhận các lớp phòng thủ an ninh thông tin, xác thực/phân quyền, toàn vẹn dữ liệu và phòng vệ AI được thiết lập và kiểm chứng tự động trong AQBB (cập nhật Wave 3 QA).

---

## 1. Xác thực, Phân quyền & Bảo vệ Phiên (Auth, RBAC, CSRF & Bootstrap)

- [x] **Mật khẩu Argon2 & JWT HS256:**
  - Mật khẩu người dùng được băm bằng Argon2 (`pwdlib.PasswordHash.recommended()`), không lưu plaintext.
  - Phiên đăng nhập sử dụng JWT HS256 (`PyJWT`), hỗ trợ cả `Authorization: Bearer <token>` và cookie `HttpOnly` (`aqbb_session`).
- [x] **Bảo vệ `SECRET_KEY` ở Production (`validate_production_security`):**
  - Chặn khởi động khi `APP_ENV=production` nếu `SECRET_KEY` rỗng, `< 32` ký tự hoặc còn giữ giá trị dev mặc định (`dev-only-change-in-production-aqbb-secret-key`).
- [x] **Bootstrap tài khoản an toàn (`SEED_DEMO_USERS`):**
  - Mặc định `SEED_DEMO_USERS=false`: chỉ tạo tài khoản quản trị khi khai báo `ADMIN_USERNAME` + `ADMIN_PASSWORD` (với `is_demo=False`), không tự động mở tài khoản demo.
  - Khi `SEED_DEMO_USERS=true`, các tài khoản mẫu được gắn cờ `is_demo=True` và tách biệt rõ.
- [x] **Phân quyền đa vai trò & Chống IDOR (`require_course_access` & `course_members`):**
  - Vai trò hệ thống: `giang_vien`, `hoi_dong`, `admin`.
  - Vai trò theo học phần (`course_members`): `chu_tri`, `bien_soan`, `chu_tich`, `phan_bien`, `thu_ky`, `uy_vien`.
  - Chặn truy cập chéo học phần (IDOR) với mã lỗi `FORBIDDEN` (`403`); `GET /api/v1/dashboard/stats` chỉ trả các học phần được phân công cho `giang_vien`/`hoi_dong`; `DELETE /api/v1/dashboard/courses/{id}` bắt buộc `admin` và `confirm_code`.
  - Kiểm soát khóa câu hỏi (`is_locked=True` trả `409 QUESTION_LOCKED` kể cả trên `PUT /questions/{id}`; không cho set trực tiếp `status="approved"` khi cập nhật; mở khóa yêu cầu `admin` hoặc `hoi_dong` `chu_tich`).
- [x] **Chống CSRF cho phiên Cookie:**
  - Mọi yêu cầu thay đổi trạng thái (`POST`, `PUT`, `PATCH`, `DELETE`) dùng cookie `aqbb_session` bắt buộc kèm cookie `aqbb_csrf` khớp header `X-CSRF-Token`, nếu thiếu hoặc sai trả `403 CSRF_INVALID` (Bearer API client được miễn).

---

## 2. Phòng chống Tấn công Tệp tải lên & Hệ thống tệp (File Upload & Path Traversal)

- [x] **Xác thực định dạng tệp & Magic Bytes:**
  - Kiểm tra phần mở rộng hợp lệ theo từng luồng nghiệp vụ và kiểm tra magic bytes (`.pdf`, `.docx`, `.xlsx`).
  - Tự động từ chối tệp thực thi nguy hiểm (`.exe`, `.bat`, `.cmd`, `.sh`, `.php`, `.py`, `.js`, `.vbs`, `.ps1`) với `ApiErrorEnvelope` (`400`/`422`).
- [x] **Chống Path Traversal (`sanitize_filename` & `/syllabus/sample` whitelist):**
  - `sanitize_filename()` loại bỏ `../`, `..\\`, đường dẫn tuyệt đối và ký tự điều khiển; tệp lưu trữ với tiền tố ngẫu nhiên `secrets.token_hex(...)`.
  - `POST /api/v1/syllabus/sample` đối chiếu danh sách tệp mẫu hợp lệ (`resolve().parent`), chặn payload `../../app/main.py`.
- [x] **Giới hạn kích thước tệp tải lên:**
  - Đọc stream theo chunk và chặn vượt ngưỡng (mặc định 30 MB tại upload routes / đề cương & tài liệu tham khảo) để ngăn cạn kiệt bộ nhớ.

---

## 3. Phòng chống Prompt Injection & Lạm dụng AI (AI Security & Guardrails)

- [x] **Hàng rào từ khóa & bọc dữ liệu không tin cậy (`INJECTION_PATTERNS`, `wrap_untrusted_text`):**
  - `AgentRouter` chặn Prompt Injection (`IntentType.REJECTED`), và các route chat `auto`, `matrix`, `bank` đều áp dụng kiểm tra injection.
  - Tài liệu và input người dùng được cô lập bằng `wrap_untrusted_text()` trước khi đưa vào prompt LLM.
- [x] **Không giao quyền ghi trực tiếp cho LLM (`EditProposal` & `interrupt()`):**
  - LangGraph Edit Agent (`StateGraph` + `AsyncSqliteSaver`) không có tool SQL trực tiếp; mọi chỉnh sửa đi qua `EditProposal` với `dry_run`, tạm dừng `interrupt()`, người dùng xác nhận `/proposals/{id}/apply` hoặc `/reject`, lưu audit log và hỗ trợ LIFO Undo theo `applied_at`.
  - Thao tác hàng loạt `>= 10` câu hoặc `archive` kích hoạt xác nhận N19 (`409 LARGE_BATCH_CONFIRM_REQUIRED`).
- [x] **Giới hạn bước thực thi & Fail-closed:**
  - Giới hạn `MAX_TOOL_CALLS` (SPEC N24).
  - Sinh câu hỏi trả `503 LLM_UNAVAILABLE` khi thiếu `GEMINI_API_KEY`; `IndependentSolver` fail-closed (`pass=False`) khi không gọi được LLM.

---

## 4. Bảo vệ Dữ liệu Bí mật & Che giấu Khóa (Secret Masking & Sanitization)

- [x] **Bộ lọc che dấu log (`SecretMaskingFilter`):**
  - Tự động che API Key (`AIza...`, `AQ....`) bằng `[MASKED_API_KEY]` và Bearer/JWT/password bằng `[MASKED_SECRET]` trên `record.msg`, `record.args` và `record.exc_info`.
- [x] **Quản lý biến môi trường an toàn:**
  - Cấu hình qua `.env` và `pydantic-settings`; `.env` nằm trong `.gitignore`.

---

## 5. Cô lập Dữ liệu, Sao lưu & Chống Giả mạo (Tenant Isolation & Tamper-evident Backup)

- [x] **Cô lập học phần & Khóa nghiệm thu (SPEC N21):**
  - Thực thể dữ liệu (`ModuleModel`, `MatrixModel`, `QuestionModel`, `EditProposalModel`, `AuditLogModel`, `AgentHistoryModel`, `Acceptance`) gắn `course_id` và kiểm tra quyền sở hữu.
  - Học phần khóa (`is_locked=True`) chặn can thiệp ma trận/ngân hàng với `409 COURSE_LOCKED`.
- [x] **Sao lưu SHA-256 & Khôi phục an toàn khóa ngoại (Backup/Restore):**
  - File backup JSON gắn `checksum_sha256` (chuẩn hóa `sort_keys=True`); mọi chỉnh sửa trái phép khi restore bị chặn với `BACKUP_TAMPERED`.
  - Khôi phục dữ liệu nghiệm thu (BM-02/03/04) xử lý an toàn khóa ngoại khi `reviewer_user_id` không tồn tại ở DB đích và nâng `bank_version`.

---

## 6. Danh mục Kiểm thử Bảo mật & Nghiệp vụ Tự động

Được kiểm chứng tự động qua `tests/test_security_hardening.py`, `tests/test_wave3_acceptance_qa.py` và các suite nghiệp vụ liên quan:
1. `tests/test_security_hardening.py::test_path_traversal_sanitization` & `test_auth_401_and_sample_path_traversal_blocked`: Chống path traversal tên tệp và `/syllabus/sample`, kiểm tra `401 UNAUTHORIZED`.
2. `tests/test_security_hardening.py::test_dangerous_file_type_rejection_in_upload`: Chặn `.exe`, `.sh`, `.py`, `.bat` với `ApiErrorEnvelope`.
3. `tests/test_security_hardening.py::test_secret_masking_filter` & `test_secret_masking_in_args_and_exc_info`: Che khóa bí mật trong `msg`, `args` và `exc_info`.
4. `tests/test_security_hardening.py::test_prompt_injection_defense_patterns` & `tests/test_wave3_acceptance_qa.py::test_auth_bootstrap_production_secret_and_full_rbac_matrix`: Chặn Prompt Injection trên cả `auto`, `matrix`, `bank` và kiểm chứng RBAC + CSRF + IDOR.
5. `tests/test_wave3_acceptance_qa.py::test_bootstrap_seed_demo_vs_admin_env`: Kiểm chứng `validate_production_security`, `SEED_DEMO_USERS=false` vs `true`.
6. `tests/test_security_hardening.py::test_backup_tampering_detection` & `tests/test_wave3_acceptance_qa.py::test_backup_restore_fk_safe_when_bm02_reviewer_user_missing`: Kiểm chứng `BACKUP_TAMPERED` và restore an toàn FK.
7. `tests/test_wave3_acceptance_qa.py::test_langgraph_interrupt_resume_tools_n19_and_lifo_undo`: Kiểm chứng `EditProposal` LangGraph `interrupt()`/resume, N19 batch confirm và LIFO Undo theo `applied_at`.
