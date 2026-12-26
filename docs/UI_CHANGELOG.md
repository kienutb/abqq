# AQBB Web v2

## UI-1
React Router, Query, Tailwind, OpenAPI, phiên và CSRF, phân quyền, quản trị, tổng quan, đề cương. Thay các màn hình cũ theo từng mốc. tsc, build, diff check đạt. Vitest 3/3 (đăng nhập và CSRF, chặn quản trị, chuyển bước có tệp kèm).

## API Delta Requests
OpenAPI thiếu multipart cho /syllabus/sample. Route đọc form thủ công nên UI gửi sample_name qua query và tệp, cờ qua form. Đề nghị công bố schema multipart. Gửi false tường minh để tránh thay ngân hàng ngoài ý muốn.
