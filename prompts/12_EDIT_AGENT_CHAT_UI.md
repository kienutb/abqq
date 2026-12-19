# Prompt 12 — AI Edit Agent và giao diện chat

Đọc và tuân thủ `SPEC.md`, `AGENTS.md` cùng skill `aqbb-agent-edit-proposals`.
Tích hợp LangGraph và Gemini function calling:
- Router phân loại read / matrix edit / bank edit / combined.
- Planner chỉ được gọi tool đã đăng ký; không có quyền ghi trực tiếp.
- Context ngắn: trạng thái ma trận, module, thống kê, câu được chọn; tra cứu thêm qua read tools.
- Mỗi lệnh thay đổi tạo proposal; hiển thị diff, cảnh báo, kết quả critic.
- Chỉ apply khi người dùng bấm xác nhận; hỗ trợ sửa lại/hủy/undo.
- Thiếu thông tin thì hỏi một câu làm rõ.
- Chống prompt injection từ file/câu hỏi; giới hạn số tool calls, số câu và chi phí.
UI chat bên phải ma trận/ngân hàng, có tiến trình và lịch sử. Test các lệnh mẫu và các trường hợp bị từ chối. Báo cáo kết quả theo cấu trúc mục 12 trong `AGENTS.md`.
