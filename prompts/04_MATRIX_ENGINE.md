# Prompt 04 — Matrix Calculator

Đọc và tuân thủ `SPEC.md`, `AGENTS.md` cùng skill `aqbb-matrix-and-exam-policy`.
Cài đặt Matrix Calculator thuần Python, không gọi LLM:
- Tạo bank_matrix và exam_matrix riêng.
- Phân bổ theo số tiết/module và Bloom bằng largest remainder.
- Tính mọi tổng hàng/cột/tỷ lệ bằng code; tổng tỷ lệ chuẩn hóa đúng 100% theo quy tắc làm tròn được xác định.
- Kiểm tra exam_matrix không vượt bank_matrix theo từng ô.
- Hỗ trợ từng loại câu và hình thức kết hợp theo schema.
- Cho phép chỉnh ô; backend tính lại các tổng và phát cảnh báo.
- Ghi rõ thuật toán, xử lý tie-break ổn định và trường hợp module không đủ câu để phân bổ Bloom.
Không để frontend tự tính số liệu chuẩn. Viết tests biên và property-based tests nếu phù hợp. Báo cáo kết quả theo cấu trúc mục 12 trong `AGENTS.md`.
