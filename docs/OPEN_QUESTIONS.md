# Open Questions & Needs Confirmation — AQBB

Tài liệu ghi nhận các điểm chưa rõ, thông tin giả định và câu hỏi mở cần người dùng/Nhà trường xác nhận theo nguyên tắc của `AGENTS.md` và `SPEC.md`.

Các mục chưa được chuẩn thuận chính thức đều mang nhãn `[NEEDS_CONFIRMATION]` và hệ thống sẽ áp dụng giá trị mặc định hợp lý kèm cảnh báo.

---

## 1. Danh sách câu hỏi nghiệp vụ và quy chế

### Q-001: Quy ước giá trị cột "Loại câu" trong mẫu trắc nghiệm `Mau_TracNghiem.docx`
* **Mô tả:** Trong biểu mẫu trắc nghiệm mẫu của Trường, cột "Loại câu" đang để trống.
* **Trạng thái:** `[NEEDS_CONFIRMATION]`
* **Phương án mặc định tạm thời:** Điền giá trị `"MCQ"` (hoặc `"Trắc nghiệm 4 lựa chọn"`), hoặc để trống nếu cấu hình `export.leave_question_type_blank: true`.
* **Ảnh hưởng:** Module xuất DOCX (`prompts/10_DOCX_EXPORT.md`).

### Q-002: Quy ước "Mã mức độ" trong mã định danh câu hỏi (`C1-1-001`)
* **Mô tả:** Mẫu ghi chú của trường viết "độ khó 1...". Cần xác nhận mã mức độ ở giữa là số thứ tự 6 mức Bloom (1: Nhớ, 2: Hiểu, 3: Vận dụng, 4: Phân tích, 5: Đánh giá, 6: Sáng tạo) hay là thang độ khó 3 mức (1: Dễ, 2: Trung bình, 3: Khó).
* **Trạng thái:** `[NEEDS_CONFIRMATION]`
* **Phương án mặc định tạm thời:** Sử dụng số thứ tự 6 mức Bloom (1 đến 6) theo đặc tả `SPEC.md` để đảm bảo ánh xạ trực tiếp 1-1 với ma trận Bloom.
* **Ảnh hưởng:** Schema câu hỏi và thuật toán cấp mã câu hỏi (`prompts/01_FOUNDATION_SCHEMA_CONFIG.md`, `prompts/07_QUESTION_GENERATOR.md`).

### Q-003: Cơ chế cố định vị trí phương án trong cột "Cố định" của mẫu trắc nghiệm
* **Mô tả:** Quy tắc N15 quy định cột "Cố định" liệt kê chữ cái phương án phải giữ nguyên vị trí khi xáo trộn đề (ví dụ phương án D là "Cả 3 đáp án trên đều đúng" hoặc "Tất cả các phương án trên đều sai").
* **Trạng thái:** `[NEEDS_CONFIRMATION]`
* **Phương án mặc định tạm thời:** Khi sinh câu hỏi có phương án chứa cụm từ quy ước cố định ở vị trí D, trường `co_dinh` sẽ nhận giá trị `["D"]` và xuất ra cột "Cố định" là `D`. Hệ thống cũng hạn chế sinh loại câu này (không quá 10% tổng số câu).
* **Ảnh hưởng:** Question Generator, Critic Engine và DOCX Exporter.

### Q-004: Thang điểm và số lượng câu hỏi mặc định mỗi đề thi theo từng Khoa/Bộ môn
* **Mô tả:** QĐ-1059 không quy định cứng số câu mỗi đề mà chỉ quy định thời gian thi và số lượng câu/đề tối thiểu cho cả ngân hàng. SPEC đang đề xuất mặc định: Trắc nghiệm 60 phút = 40 câu; Tự luận 60 phút = 4 câu × 2,5 điểm; 90 phút = 5 câu × 2,0 điểm.
* **Trạng thái:** `[NEEDS_CONFIRMATION]`
* **Phương án mặc định tạm thời:** Hiển thị số lượng đề xuất kèm nhãn provenance `"mau_truong"` hoặc `"gia_dinh"`, cho phép giảng viên chọn từ danh sách hoặc nhập số tùy chỉnh trong Exam Policy trước khi xác nhận.
* **Ảnh hưởng:** Module Exam Policy (`prompts/03_EXAM_POLICY_MODULES.md`).

### Q-005: Mô hình vòng đời trạng thái câu hỏi (Question Lifecycle Status)
* **Mô tả:** Trong `SPEC.md`, `Question.status` được khai báo là `draft|repaired|approved|flagged`. Tuy nhiên trong quy tắc N21 và `AGENTS.md` có trạng thái câu hỏi bị khóa (`locked`) và câu hỏi đã lưu trữ (`archived`).
* **Trạng thái:** `[NEEDS_CONFIRMATION]`
* **Phương án kỹ thuật đề xuất:**
  - `status: Literal["draft", "repaired", "approved", "flagged", "archived"]`
  - `is_locked: bool = False` (chỉ cho phép khóa khi câu hỏi đã `approved` để tránh sửa đổi ngoài ý muốn).
* **Ảnh hưởng:** Pydantic schema, database migration, API và Edit Agent.

### Q-006: Xử lý các hình thức thi chưa hỗ trợ trong giai đoạn MVP
* **Mô tả:** QĐ-1059 có nhắc tới Thực hành, Tiểu luận, Bài tập lớn, Đồ án tốt nghiệp nhưng Nhà trường chưa ban hành mẫu Word tương ứng.
* **Trạng thái:** `[NEEDS_CONFIRMATION]`
* **Phương án mặc định tạm thời:** Khi parser phát hiện đề cương có hình thức thi này, hệ thống hiển thị thông báo rõ ràng "Hình thức thi [Tên hình thức] chưa được hỗ trợ biểu mẫu xuất tự động trong phiên bản hiện tại" và hướng dẫn giảng viên chọn hình thức thi khác hoặc xuất ma trận dạng dự thảo.
* **Ảnh hưởng:** Syllabus Parser, Exam Policy.
