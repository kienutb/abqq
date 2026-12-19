# CÁC GIỚI HẠN ĐÃ BIẾT VÀ HƯỚNG DẪN VẬN HÀNH (KNOWN LIMITATIONS)

Tài liệu này tổng hợp các giới hạn kỹ thuật hiện tại của hệ thống AQBB phiên bản 1.0.0, các giả định nghiệp vụ theo `SPEC.md` và khuyến nghị vận hành cho quản trị viên/người dùng.

---

## 1. Giới hạn về Trích xuất Tài liệu (Document Ingestion)

1. **Định dạng bảng phức tạp trong PDF:**
   - Khi tệp đề cương PDF có bảng biểu chia cột phức tạp, lồng nhau (nested tables) hoặc không có đường viền chuẩn, parser trích xuất văn bản (pypdf) có thể gom các ô thành một chuỗi văn bản liên tục.
   - *Khuyến nghị:* Sử dụng tệp định dạng `.docx` chuẩn hoặc kiểm tra, hiệu chỉnh thông tin phân bổ tiết/CLO tại màn hình xác nhận đề cương trước khi tiếp tục.
2. **Tài liệu dạng ảnh quét (Scanned PDF / OCR):**
   - Phiên bản hiện tại không tích hợp sẵn công cụ nhận dạng ký tự quang học (OCR) nặng (Tesseract/PaddleOCR) trong container backend để tối ưu kích thước triển khai. Các PDF scan không có text layer sẽ không thể trích xuất văn bản.
   - *Khuyến nghị:* Chuyển đổi PDF scan qua OCR trước khi tải lên hoặc cung cấp file Word.

---

## 2. Giới hạn về Ngân hàng Câu hỏi và Đa hình thức thi

1. **Câu hỏi trắc nghiệm khách quan 4 lựa chọn (MCQ Single Choice):**
   - Hệ thống hiện tập trung chuyên sâu cho hình thức thi trắc nghiệm khách quan 4 phương án (A, B, C, D) có 1 đáp án đúng duy nhất theo QĐ-1059.
   - Các định dạng câu hỏi nhiều đáp án đúng (Multiple Select), nối cột (Matching) hoặc điền từ (Fill-in-the-blank) hiện chưa có trong luồng sinh tự động và biểu mẫu xuất Word BM-01.
2. **Công thức toán học phức tạp và hình ảnh minh họa trong câu hỏi:**
   - Các công thức toán học hiện được lưu trữ dưới dạng ký hiệu Unicode / LaTeX thuần văn bản. Việc nhúng hình vẽ đồ thị trực tiếp vào từng ô câu hỏi trong bảng Word được hỗ trợ theo quy chuẩn bảng, nhưng cần đảm bảo đường dẫn ảnh hợp lệ nếu tải lên từ tài liệu tham khảo.

---

## 3. Giới hạn về Trí tuệ Nhân tạo & LLM

1. **Chế độ Ngoại tuyến (Offline / Fallback Mode):**
   - Khi không có kết nối Internet hoặc không cấu hình `GEMINI_API_KEY`, hệ thống tự động chuyển sang chế độ Rule-based Fallback.
   - Trong chế độ này, việc sinh nội dung câu hỏi mới sẽ sử dụng ngân hàng template mẫu cục bộ thay vì sinh suy luận ngữ cảnh sâu sắc như mô hình LLM.
2. **Giới hạn số bước của AI Agent:**
   - Nhằm đảm bảo an toàn và tránh tiêu hao tài nguyên không kiểm soát, AI Edit Agent được giới hạn tối đa 5 tool calls cho mỗi câu hỏi người dùng (SPEC N24). Đối với các yêu cầu chỉnh sửa quy mô lớn (ví dụ: tạo lại hàng trăm câu hỏi cùng lúc), người dùng nên thực hiện theo từng nhóm câu hoặc chương cụ thể.

---

## 4. Giới hạn về Cơ sở Dữ liệu & Môi trường Triển khai

1. **Cơ sở dữ liệu mặc định SQLite:**
   - Mặc định hệ thống sử dụng SQLite (`data/aqbb.db`) để thuận tiện chạy độc lập không cần cài đặt dịch vụ database riêng.
   - Trong môi trường nhiều người dùng đồng thời cao (hàng trăm giảng viên truy cập cùng lúc), nên cấu hình chuỗi kết nối sang PostgreSQL (`DATABASE_URL=postgresql+psycopg2://...`) trong `.env` mà không cần thay đổi mã nguồn (SQLAlchemy đã tương thích hoàn toàn).
2. **Cơ chế Khóa Lạc quan / Concurrency Lock:**
   - Khi có nhiều giảng viên cùng chỉnh sửa một học phần cùng thời điểm, phiên bản mới nhất sẽ được bảo toàn thông qua `bank_version`. Các thao tác xung đột sẽ yêu cầu tải lại dữ liệu mới nhất.

