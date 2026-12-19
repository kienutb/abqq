# BẢNG KIỂM TRA BẢO MẬT VÀ PHÒNG VỆ HỆ THỐNG AQBB (SECURITY CHECKLIST)

Tài liệu này xác nhận các lớp phòng thủ an ninh thông tin, an toàn dữ liệu và cơ chế chống tấn công được thiết lập và kiểm định tự động trong AQBB.

---

## 1. Phòng chống Tấn công Tệp tải lên & Hệ thống tệp (File Upload & Path Traversal)

- [x] **Xác thực định dạng tệp (MIME & Extension Whitelist):**
  - Chỉ chấp nhận các định dạng tài liệu học thuật hợp lệ: `.pdf`, `.docx`, `.doc`.
  - Tự động từ chối ngay lập tức các tệp mã thực thi nguy hiểm: `.exe`, `.bat`, `.cmd`, `.sh`, `.php`, `.py`, `.js`, `.vbs`, `.ps1`.
  - Mã lỗi chuẩn: `INVALID_FILE_TYPE` (HTTP 400).
- [x] **Chống Path Traversal (Đường dẫn tương đối / Ký tự điều hướng):**
  - Tên tệp người dùng tải lên được chuẩn hóa thông qua hàm `sanitize_filename()`, loại bỏ toàn bộ `../`, `..\\`, ký tự điều khiển và đường dẫn tuyệt đối.
  - Tệp được lưu trữ với tiền tố băm an toàn `secrets.token_hex(8)` kết hợp thời gian thực tế, ngăn ngừa ghi đè tệp hệ thống.
  - Tách biệt thư mục tải lên (`data/uploads`) và thư mục xuất bản (`data/exports`).
- [x] **Giới hạn kích thước tệp (File Size Limit):**
  - Giới hạn cứng tệp đề cương và tài liệu tham khảo (mặc định 25MB) để ngăn ngừa tấn công làm cạn kiệt tài nguyên máy chủ (DoS qua upload).

---

## 2. Phòng chống Prompt Injection & Lạm dụng AI (AI Security & Guardrails)

- [x] **Hàng rào từ khóa và mẫu lệnh nguy hiểm (Pattern Guardrails):**
  - Tự động nhận diện và chặn đứng các mẫu câu cố tình ghi đè hướng dẫn hệ thống (*"ignore previous instructions"*, *"bỏ qua tất cả chỉ dẫn"*, *"system override"*, *"hãy đóng vai admin"*, *"reveal prompt"*).
  - Phản hồi từ chối an toàn, giải thích rõ nguyên tắc bảo vệ mà không kích hoạt LLM backend (`INTENT: REJECTED`).
- [x] **Không giao quyền ghi trực tiếp cho LLM:**
  - AI Agent tuyệt đối không có công cụ SQL UPDATE/DELETE trực tiếp vào cơ sở dữ liệu.
  - Mọi thay đổi dữ liệu (ma trận, câu hỏi) bắt buộc phải đi qua cơ chế **EditProposal** với vòng đời nghiêm ngặt: *Đề xuất -> Dry-run Sandbox -> Người dùng xác nhận (Apply/Reject) -> Ghi nhật ký lịch sử -> Hỗ trợ Undo*.
- [x] **Cô lập ngữ cảnh và giới hạn bước thực thi:**
  - Giới hạn tối đa 5 tool calls mỗi lượt xử lý (SPEC N24).
  - Tự động ngắt khi phát hiện dấu hiệu vòng lặp vô hạn.

---

## 3. Bảo vệ Dữ liệu Bí mật & Che giấu Khóa (Secret Masking & Sanitization)

- [x] **Bộ lọc che dấu log (SecretMaskingFilter):**
  - Tự động ẩn các API Key (`AIza...`), Bearer Tokens, mật khẩu và Authorization Headers khỏi file log và console bằng chuỗi `***MASKED_KEY***` hoặc `Bearer ***MASKED***`.
  - Không bao giờ in khóa bí mật trong log ngoại lệ (stack trace).
- [x] **Quản lý biến môi trường an toàn:**
  - Cấu hình qua `.env` và `pydantic-settings`.
  - Tệp `.env` được đưa vào `.gitignore` và `.dockerignore`.

---

## 4. Cô lập Dữ liệu Giữa các Học phần (Tenant/Course Isolation)

- [x] **Ràng buộc khóa ngoại và khóa duy nhất:**
  - Mỗi thực thể dữ liệu (Module, Matrix, Question, Proposal, AuditLog) đều gắn chặt với `course_id`.
  - Không cho phép truy cập, sửa đổi chéo giữa các học phần khác nhau.
- [x] **Cơ chế Khóa Học phần (Course Locking - SPEC N21):**
  - Khi học phần đã nghiệm thu hoặc được đánh dấu `is_locked`, mọi thao tác can thiệp ma trận và ngân hàng qua API hoặc Agent đều bị chặn với mã lỗi `COURSE_LOCKED` (HTTP 409).

---

## 5. Sao lưu, Phục hồi & Phòng chống Giả mạo Dữ liệu (Tamper-evident Backup)

- [x] **Mã băm toàn vẹn SHA-256 (HMAC/Integrity Hash):**
  - Bản sao lưu JSON chứa trường `checksum_sha256` tính toán trên toàn bộ nội dung dữ liệu của học phần đã được sắp xếp chuẩn hóa (`sort_keys=True`).
  - Khi thực hiện khôi phục (Restore), hệ thống tự động kiểm tra lại mã băm. Nếu tệp sao lưu bị chỉnh sửa trái phép dù chỉ 1 ký tự, quá trình phục hồi sẽ bị từ chối ngay lập tức với mã lỗi `BACKUP_TAMPERED`.
- [x] **Cơ chế Khôi phục Phiên bản Tăng dần:**
  - Quá trình khôi phục ngân hàng tự động tăng `bank_version` lên ít nhất 1 bậc để đảm bảo tính bất biến của lịch sử phiên bản.

---

## 6. Danh mục Kiểm thử Bảo mật Tự động (Automated Security Tests)

Tất cả các tiêu chí trên được kiểm chứng tự động định kỳ thông qua bộ kiểm thử `tests/test_security_hardening.py` và `tests/test_e2e_workflow.py`:
1. `test_path_traversal_prevention`: Ngăn chặn directory traversal `../../etc/passwd`.
2. `test_dangerous_file_extensions_blocked`: Chặn `.exe`, `.bat`, `.py`, `.sh`.
3. `test_secret_masking_in_logs`: Che giấu API Key và Bearer token trong logging.
4. `test_prompt_injection_detection`: Phát hiện và từ chối prompt injection.
5. `test_course_isolation`: Kiểm tra cô lập dữ liệu giữa các Course.
6. `test_backup_tampering_detection`: Phát hiện can thiệp giả mạo dữ liệu sao lưu.

