# Prompt 02 — Upload và Syllabus Parser

Đọc và tuân thủ `SPEC.md`, `AGENTS.md` cùng skill `aqbb-document-ingestion` và `aqbb-product-guardrails`.
Triển khai upload PDF/DOCX cho đề cương bắt buộc; tài liệu bổ sung chưa xử lý trong task này.
- Validate MIME, phần mở rộng, dung lượng, tên file; lưu file an toàn và hash.
- DOCX trích paragraph + table; PDF xử lý text layer, nếu scan thì OCR/vision theo thiết kế có cảnh báo.
- Gemini parser dùng structured output theo Syllabus schema và prompt runtime được version hóa.
- Không bịa dữ liệu; trường thiếu để null/rỗng kèm warning.
- Lưu bản gốc, parse result, parser version và trạng thái.
- UI cho xem/sửa thông tin học phần, CLO, chương/module; xác nhận mới chuyển bước.
Tạo mock tests và fixtures. Không tuyên bố độ chính xác 90% nếu chưa có bộ dữ liệu đo lường. Báo cáo kết quả theo cấu trúc mục 12 trong `AGENTS.md`.
