# Prompt 10 — Xuất BM-NHCHT-01 và danh sách câu hỏi

Đọc và tuân thủ `SPEC.md`, `AGENTS.md` cùng skill `aqbb-docx-export`.
Dùng các DOCX mẫu thật trong `templates/`; không dựng lại mẫu nếu chưa cần.
- Điền thông tin chung, CLO, giảng viên, hội đồng.
- Mục ma trận kế hoạch lấy exam_matrix đã duyệt.
- Mục thống kê thực tế đếm đúng các câu approved theo module × Bloom.
- Xuất MCQ theo mẫu; tự luận/vấn đáp có điểm và hướng dẫn chấm từng ý.
- Hình thức kết hợp xuất đủ các phần/tệp tương ứng.
- Tổng, tỷ lệ, mã câu, tổng điểm được hậu kiểm bằng code.
- Không mang dữ liệu mẫu trong biểu mẫu vào file đầu ra.
Tạo golden tests và kiểm tra DOCX đầu ra: bảng, số dòng, nội dung, tổng số liệu, không vỡ cấu trúc. Báo cáo kết quả theo cấu trúc mục 12 trong `AGENTS.md`.
