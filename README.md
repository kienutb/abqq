# AQBB — Antigravity implementation kit

Bộ khởi tạo dành cho dự án AQBB mới hoàn toàn, lấy `SPEC.md` ở thư mục gốc repository làm đặc tả chuẩn.

## Hướng dẫn chạy ứng dụng (Port 9000)

### Cách 1: Chạy nhanh bằng `run.bat` (Khuyên dùng trên Windows)
- Bấm đúp chuột vào file `run.bat` trong thư mục dự án, hoặc mở CMD và gõ:
```cmd
run.bat
```
- Hệ thống sẽ tự động nhận diện môi trường Python, khởi chạy máy chủ tại **http://127.0.0.1:9000** và tự động mở trình duyệt web.
- Để chạy trên cổng khác (ví dụ 8080):
```cmd
run.bat 8080
```

### Cách 2: Chạy trực tiếp từ dòng lệnh
```bash
# Kích hoạt virtualenv và khởi chạy:
python -m uvicorn app.main:app --host 127.0.0.1 --port 9000 --reload
# Hoặc:
python app/main.py
```
Truy cập giao diện Web Dashboard tại: **http://127.0.0.1:9000/**

## Cấu trúc

- `AGENTS.md`: chỉ dẫn cấp dự án cho coding agent.
- `.agent/skills/<skill-name>/SKILL.md`: skill chuyên biệt, nạp theo ngữ cảnh task.
- `prompts/`: prompt triển khai tuần tự, mỗi prompt là một task riêng.
- `docs/`: nơi agent tạo kế hoạch, quyết định kiến trúc, câu hỏi mở và báo cáo nghiệm thu.

## Cách cài

1. Giải nén ZIP vào thư mục dự án AQBB.
2. Chép file `SPEC.md` đã tạo trước đó vào thư mục gốc, cùng cấp `AGENTS.md`.
3. Chép các mẫu DOCX thật của Trường vào `templates/` (tạo thư mục nếu chưa có), ví dụ BM-NHCHT-01, mẫu trắc nghiệm, mẫu tự luận/vấn đáp.
4. Đưa 2–3 đề cương mẫu đã ẩn dữ liệu nhạy cảm vào `samples/`.
5. Mở thư mục dự án bằng Antigravity.
6. Giao `prompts/00_PROJECT_BOOTSTRAP.md` trước. Chỉ sau khi duyệt kế hoạch mới chạy lần lượt prompt 01–14.
7. Mỗi prompt là một task riêng; yêu cầu agent báo cáo file thay đổi, lệnh test, kết quả và phần còn thiếu.

## Lưu ý về vị trí Skill

Bộ kit đặt skill ở `.agent/skills/<skill-name>/SKILL.md` theo bố cục project-local thường dùng cho agent Antigravity. Nếu phiên bản Antigravity đang sử dụng hiển thị mục Skills và có hướng dẫn import riêng, hãy dùng chức năng đó để kiểm tra/đăng ký các skill trong thư mục này; không đổi tên file `SKILL.md` hoặc xóa frontmatter.

## Quy tắc vận hành

- Không chạy toàn bộ prompt một lượt.
- Không cho phép agent tự sửa SPEC mà không có yêu cầu.
- Không dùng dữ liệu minh họa trong BM-NHCHT-01 làm dữ liệu thật.
- QĐ-1059 và các quy tắc có tính quy phạm phải được đối chiếu bản gốc trước phát hành.
- Gemini model names và API key phải lấy từ config/secret environment.
