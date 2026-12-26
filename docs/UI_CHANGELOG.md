# AQBB Web v2

## UI-1
React Router, Query, Tailwind, OpenAPI, phiên và CSRF, phân quyền, quản trị, tổng quan, đề cương. Thay các màn hình cũ theo từng mốc. tsc, build, diff check đạt. Vitest 3/3 (đăng nhập và CSRF, chặn quản trị, chuyển bước có tệp kèm).

## API Delta Requests
OpenAPI thiếu multipart cho /syllabus/sample. Route đọc form thủ công nên UI gửi sample_name qua query và tệp, cờ qua form. Đề nghị công bố schema multipart. Gửi false tường minh để tránh thay ngân hàng ngoài ý muốn.

## UI-2
Chính sách thi, năm thao tác N17, ma trận kép, duyệt và từ chối, tài liệu và truy xuất, sinh câu hỏi. tsc, build, diff check đạt. Vitest 5/5, bổ sung mở N17 và gửi lý do từ chối ma trận. PUT chunk dùng id bản ghi theo route.
