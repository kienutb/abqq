# AQBB — Assessment Question Bank Builder

AQBB giúp giảng viên xây dựng ngân hàng câu hỏi theo học phần. Từ đề cương PDF hoặc DOCX, giảng viên xác nhận CLO, số tiết và hình thức thi, duyệt ma trận, thẩm định câu hỏi rồi xuất BM-NHCHT-01 và danh sách câu hỏi kèm đáp án dạng Word.

## Bắt đầu trên Windows

Cài Git, Python 3.14 kèm Python Launcher và Node.js 26. Mở PowerShell ở thư mục chứa repo. Nếu chưa có repo, chạy `git clone https://github.com/kienutb/abqq.git aqbb` rồi `Set-Location aqbb`. Chuyển sang đúng nhánh bàn giao bằng `git switch ten-nhanh`.

```powershell
.\setup.bat
.\test.bat
.\run.bat
```

Setup tạo .venv, cài requirements-win.lock cùng requirements.txt, chạy npm ci và chỉ tạo .env khi chưa có. Khóa Gemini mặc định để trống. Chạy lại setup khi lockfile thay đổi. npm ci tạo lại frontend/node_modules. Nếu chỉ cần backend, dùng `py -3.14 -m venv .venv` rồi `.\.venv\Scripts\python.exe -m pip install -r requirements-win.lock -r requirements.txt`.

**Kết quả trên Windows** — 159 kiểm thử Python đạt và React build thành công. Chưa nghiệm thu Gemini thật, giao diện toàn trình hoặc bố cục Word.

## Chuyển máy giữa Codex và Antigravity

1. Máy đang làm chạy `.\test.bat`, cập nhật [nhiệm vụ](CURRENT_TASK.md) và [bàn giao](docs/HANDOFF.md). Kiểm tra `git status -sb` và `git diff`, thêm đúng tệp, xem `git diff --cached`, commit rồi `git push -u origin HEAD`. Ghi lại tên nhánh và mã từ `git log -1 --oneline`. Commit chỉ có ở máy hiện tại cho đến khi push thành công.
2. Máy tiếp nhận chạy `git fetch origin`, chuyển đúng nhánh, chạy `.\sync.bat` và đối chiếu mã commit. Script chỉ cập nhật tiến về trước trên nhánh có upstream. Nếu có thay đổi chưa lưu hoặc hai nhánh phân kỳ, dừng để kiểm tra. Không reset hay force push.
3. Gửi Agent câu lệnh “Đọc AGENTS.md, SPEC.md, PLAN.md, CURRENT_TASK.md và docs/HANDOFF.md rồi tiếp tục công việc đang mở”. Nếu AG chưa tự nạp GEMINI.md, yêu cầu đọc tệp đó trước.

Giữ tài liệu riêng trong private/ và kiểm tra trạng thái Git trước khi chia sẻ. Git không chuyển dữ liệu SQLite và khóa của máy. Xem [lộ trình](PLAN.md) và [nhật ký](CHANGELOG.md).

## Chạy backend thủ công

```powershell
.\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 9000
```

Mở [Dashboard](http://127.0.0.1:9000/), [kiểm tra kết nối cơ sở dữ liệu](http://127.0.0.1:9000/api/v1/health) hoặc [Swagger UI](http://127.0.0.1:9000/docs). Dùng Ctrl+C để dừng. Sau khi cài thư viện, có thể chạy `.\run.bat` hoặc `.\run.bat 8080`.

FastAPI phục vụ trực tiếp `static/index.html`. Khi khởi động, ứng dụng tạo các thư mục dữ liệu và bảng SQLite. Mặc định cơ sở dữ liệu nằm ở `data/aqbb.db`. Sao lưu cả thư mục `data/` trước khi thay đổi dữ liệu quan trọng.

## Cấu hình và thử một học phần

1. Có thể mở dashboard khi chưa tạo `.env`. Để dùng Gemini, sao chép `.env.example` thành `.env` nếu chưa có, thay giá trị mẫu của `GEMINI_API_KEY` rồi khởi động lại. Để trống khóa khi chạy ngoại tuyến. Không đưa khóa vào Git.
2. Chọn đề cương DOCX trong `samples/` hoặc PDF có lớp văn bản. Kiểm tra lại CLO, số tiết và chương trước khi xác nhận. Chỉ gửi tài liệu được phép chia sẻ tới dịch vụ AI.
3. Xác nhận quy mô ngân hàng và cấu hình đề, chỉnh module, kiểm tra tổng tỷ lệ 100% và duyệt ma trận. Có thể bổ sung bài giảng để làm nguồn cho câu hỏi.
4. Sinh câu hỏi, xem kết quả thẩm định và xử lý các câu bị đánh dấu. Đối chiếu số câu đã duyệt với ma trận trước khi xuất hai tài liệu Word. Kiểm tra bảng và đáp án theo mẫu trong `templates/`.

## Kiểm thử và phát triển React

Chạy `.\test.bat` để chạy pytest trong bản sao tạm không chứa .env và data của máy, sau đó build React. Để chỉ chạy Python, dùng `.\.venv\Scripts\python.exe scripts/test_offline.py`. GitHub Actions dùng cùng script khi push hoặc tạo pull request.

Giữ backend đang chạy và mở cửa sổ PowerShell thứ hai tại gốc repo.

```powershell
npm.cmd --prefix frontend run dev
```

Mở [React](http://localhost:5173). Vite chuyển /api và /health tới http://127.0.0.1:9000. Nếu backend chạy cổng 8080, đặt `$env:AQBB_API_TARGET = 'http://127.0.0.1:8080'` trước khi chạy Vite. Dashboard tĩnh và React dùng chung API nhưng có mã giao diện riêng.

## Tài liệu

- [Đặc tả và tiêu chí nghiệm thu](SPEC.md) · [Giới hạn](docs/KNOWN_LIMITATIONS.md) · [Điểm cần xác nhận](docs/OPEN_QUESTIONS.md)
- [Nguyên tắc phát triển](AGENTS.md) · [Kỹ năng dự án](.agent/skills/) · [Các bước triển khai](prompts/)
- [Kiến trúc](docs/ARCHITECTURE_DECISIONS.md) · [Checklist bảo mật](docs/SECURITY_CHECKLIST.md) · [Báo cáo nghiệm thu trước đây](docs/ACCEPTANCE_REPORT.md)
