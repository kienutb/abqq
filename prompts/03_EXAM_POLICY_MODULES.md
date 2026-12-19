# Prompt 03 — Exam Policy và quản lý Module

Đọc và tuân thủ `SPEC.md`, `AGENTS.md` cùng skill `aqbb-matrix-and-exam-policy` và `aqbb-product-guardrails`.
Triển khai Exam Policy:
- Chuẩn hóa hình thức thi từ đề cương; nếu nhiều hình thức thì yêu cầu giảng viên chọn.
- Đề xuất thời gian, số câu mỗi đề, quy mô ngân hàng từ config có nguồn provenance.
- Mọi giá trị chỉ có hiệu lực sau xác nhận; dưới ngưỡng phải có lý do ngoại lệ.
- Các hình thức chưa hỗ trợ phải được nhận diện và cảnh báo, không tự chuyển đổi.
Triển khai module_ops thuần: init_from_chapters, rename, add, remove, split, merge, validate.
Giữ traceability về chương gốc; mã kiến thức ổn định; thay đổi sau duyệt phải invalidate ma trận và cảnh báo tác động câu hỏi.
Viết tests cho từng phép toán và các tình huống lỗi. Báo cáo kết quả theo cấu trúc mục 12 trong `AGENTS.md`.
