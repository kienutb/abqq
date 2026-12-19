---
name: aqbb-docx-export
description: Điền biểu mẫu BM-NHCHT-01 và xuất danh sách câu hỏi theo mẫu Word.
---
# DOCX Export
- Dùng mẫu DOCX gốc được cung cấp; giữ bố cục, bảng, merge cells, font và header/footer.
- BM-NHCHT-01: mục kế hoạch lấy exam_matrix; mục thống kê thực tế chỉ đếm câu approved.
- Không sao chép số liệu minh họa trong mẫu.
- Mọi tổng và tỷ lệ được tính lại bằng code ngay trước khi xuất.
- Trắc nghiệm xuất đúng cột theo mẫu; nội dung và A-D nằm trong cùng ô nếu mẫu yêu cầu.
- Tự luận/vấn đáp có điểm câu và từng ý hướng dẫn chấm.
- Hậu kiểm dữ liệu trước khi trả file; mở thử DOCX bằng parser/test.
- Thiếu dữ liệu bắt buộc thì chặn xuất chính thức hoặc xuất bản nháp có watermark/cảnh báo.
