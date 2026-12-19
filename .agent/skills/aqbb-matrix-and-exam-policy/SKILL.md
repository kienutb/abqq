---
name: aqbb-matrix-and-exam-policy
description: Cài đặt chính sách thi, quản lý module và tính ma trận bằng thuật toán xác định.
---
# Matrix & Exam Policy
- Mọi hệ số và quy tắc lấy từ config, có nguồn/nhãn và phiên bản.
- Exam Policy đề xuất; giảng viên xác nhận mới có hiệu lực.
- Module khởi tạo từ chương; các thao tác rename/add/remove/split/merge phải theo SPEC.
- Ma trận ngân hàng và ma trận cấu trúc đề là hai đối tượng khác nhau.
- Phân bổ theo largest remainder để tổng số nguyên khớp tuyệt đối.
- Code tính tổng hàng/cột, tỷ lệ và tổng cộng; không dùng LLM.
- Validate CLO coverage, số tiết, ô âm, tổng số câu và ràng buộc exam_matrix không vượt bank_matrix.
- Thay đổi module sau duyệt phải làm ma trận mất trạng thái duyệt và đánh giá tác động đến câu đã có.
