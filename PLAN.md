# Lộ trình AQBB

[Đặc tả](SPEC.md) quy định nghiệp vụ. [Hồ sơ triển khai](docs/IMPLEMENTATION_STATUS.md) lưu bằng chứng và tiêu chí chi tiết. Chỉ cập nhật thứ tự ưu tiên tại đây.

| Mốc | Kết quả cần đạt | Trạng thái |
|---|---|---|
| P0.0 | Cài đặt Windows tái lập, bàn giao giữa Codex và AG, pytest và build React | Đạt cục bộ, chờ CI trên GitHub |
| P0.1 | Hai giao diện dùng cùng API, thử luồng từ upload đến duyệt ma trận trên trình duyệt | Đang làm, xem [nhiệm vụ](CURRENT_TASK.md) |
| P1.1 | Đo thời gian, token, cache và độ chính xác truy xuất trước khi tối ưu | Chờ P0.1 |
| P1.2 | Kiểm tra dừng, khôi phục, duyệt, hủy và hoàn tác | Chờ P1.1 |
| P2 | Nghiệm thu Gemini, hai mẫu Word và phục hồi dữ liệu | Chờ P1.2 |

Chỉ thay dashboard mặc định khi React đã qua toàn bộ luồng xuất Word. Các giả định nghiệp vụ nằm trong [câu hỏi mở](docs/OPEN_QUESTIONS.md).
