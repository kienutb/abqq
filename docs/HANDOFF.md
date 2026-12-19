# Bàn giao AQBB

**Phiên Codex trên Windows** · Mốc P0.0 · Nền mã 21a7de5. Xác định nhánh và commit đang dùng bằng `git status -sb` và `git log -1 --oneline` sau khi đồng bộ.

- Đã chạy setup.bat, pip check, npm ci và test.bat. Python đạt 159/159, Vite build thành công. sync.bat từ chối khi cây làm việc có thay đổi.
- Đã sửa kiểu TypeScript và proxy. FastAPI vẫn trả static/index.html. Không có thay đổi schema hay migration.
- Chưa kiểm chứng GitHub Actions, tương tác đầy đủ trên trình duyệt, Gemini thật và hai tệp Word.
- Máy tiếp theo đọc [nhiệm vụ đang làm](../CURRENT_TASK.md). Chạy setup.bat nếu mới clone hoặc lockfile thay đổi. Không sao chép .env hay data giữa máy.

Khi bàn giao, thay nội dung phiên bằng kết quả thực tế, lệnh kiểm tra, lỗi còn lại và bước có thể tiếp tục ngay. Ghi nhánh và commit đã push trong thông báo bàn giao cho người dùng.
