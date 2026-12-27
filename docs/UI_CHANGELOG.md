# AQBB Web v2

## UI-1
React Router, Query, Tailwind, OpenAPI, phiên và CSRF, phân quyền, quản trị, tổng quan, đề cương. Thay các màn hình cũ theo từng mốc. tsc, build, diff check đạt. Vitest 3/3 (đăng nhập và CSRF, chặn quản trị, chuyển bước có tệp kèm).

## API Delta Requests
OpenAPI thiếu multipart cho /syllabus/sample. Route đọc form thủ công nên UI gửi sample_name qua query và tệp, cờ qua form. Đề nghị công bố schema multipart. Gửi false tường minh để tránh thay ngân hàng ngoài ý muốn.

## UI-2
Chính sách thi, năm thao tác N17, ma trận kép, duyệt và từ chối, tài liệu và truy xuất, sinh câu hỏi. tsc, build, diff check đạt. Vitest 5/5, bổ sung mở N17 và gửi lý do từ chối ma trận. PUT chunk dùng id bản ghi theo route.

## UI-3
- Thẩm định, ngân hàng và nhật ký dùng chung bộ lọc, phân trang theo URL. Ngân hàng hiển thị tổng và tỷ lệ từ API. Thao tác theo trạng thái khóa, quyền và vai trò học phần.
- Hội đồng, phiếu BM-02, biên bản BM-03, giải trình BM-04 và xuất hồ sơ, sao lưu. Điểm tổng và trung bình lấy từ server.
- Trợ lý theo học phần, lịch sử, so sánh đề xuất, xác nhận N19, hoàn tác LIFO. Lưu mã hội thoại và mã câu đã chọn theo người dùng và học phần trong sessionStorage.
- Chuẩn hóa định dạng, nhãn tiếng Việt, kiểm tra tệp đính kèm và cảnh báo chính sách. Chạy npm run schema trong frontend để sinh lại kiểu và dữ liệu biểu mẫu từ OpenAPI.
- npx tsc --noEmit, npm run build, git diff --check đạt. npm test đạt 13/13 với Vitest, RTL, MSW. Bổ sung diff, N19 qua cờ và 409, quyền hoàn tác theo applied_at, các biểu mẫu BM, N13 và ZIP, 401, 500, phân trang, khóa, mảng mã câu Critic. Node cảnh báo thử nghiệm localStorage trong jsdom.
- test.bat đạt 173/173 và build khi chạy ngoài sandbox trên bản sao tạm. Lượt sandbox dừng tiến triển sau hai bài, đã kết thúc riêng lượt đó.
- Chưa kiểm tra trực quan trên trình duyệt và chưa chạy E2E với server thật. Cần review chéo quyền theo từng vai trò, luồng tải Word/ZIP và chỉnh sửa dữ liệu nhiều bước. Không xác nhận mức độ lỗi trước review.

### API Delta Requests
POST /courses/{course_id}/critic/run nhận string[] hoặc null trực tiếp theo OpenAPI và FastAPI. Hợp đồng mô tả object chứa question_ids. Đề nghị đồng bộ hợp đồng. GET /courses/{course_id}/backup/export có thêm biến thể POST trong OpenAPI, UI dùng GET.

## Thiết kế lại giao diện từ 933f9e5
- Đăng nhập, thanh điều hướng, tìm kiếm không dấu, lọc hình thức thi, tiến độ theo học phần, phân nhóm quy trình, biểu mẫu và bảng responsive. Be Vietnam Pro được đóng gói cục bộ.
- Tách nguồn sinh câu khỏi các trường bị ẩn. Khóa thao tác ma trận khi còn ô chưa lưu. BM-04 hiển thị tiến độ theo trạng thái đã giải quyết và bố cục dọc trên điện thoại.
- Kiểm thử trên Chrome headless với API mô phỏng ở 390 và 1440 px. test.bat đạt 183 pytest và 18 Vitest. Không thay đổi backend, không xử lý giao dịch và merge dữ liệu BM-04 ở server.
