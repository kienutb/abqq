# Wave 0 — Nền tảng, Alembic, Model Chain & Đóng băng Contract (AQBB v2)

Nền gốc kế thừa từ P0.0 (`cff9f33`, nhánh `chore/multi-machine`). Phạm vi Wave 0 thực hiện tuần tự trước khi mở Wave 1 song song (`AG-W1` ∥ `AG-W2` ∥ `Codex UI-1`):

- [x] Khởi tạo venv ngoài `D:\.venvs\aqbb` (Python `3.13.18`) qua `uv` với cache `D:\.uv-cache`; bổ sung dependencies (`faiss-cpu`, `pwdlib[argon2]`, `pyjwt`, `alembic`, `langgraph-checkpoint-sqlite`, `docxtpl`) vào `requirements.txt` và cập nhật `run.bat`, `setup.bat`, `test.bat`, `scripts/test_offline.py`.
- [x] Sửa blocker thiếu `Any` trong `app/services/matrix/calculator.py` và `app/services/critic/duplicate.py`.
- [x] Cập nhật `config/models.yaml`, `app/core/config.py`, `app/core/llm_client.py` theo chuẩn Q-009 (`gemini-helium`, `gemini-3.5-flash-lite`, `gemini-embedding-2`), tắt `DEBUG=False`, thêm khóa thread-safe `_STICKY_LOCK`, log `elapsed_ms`, và retry exponential backoff.
- [x] Cấu hình SQLite PRAGMAs (`foreign_keys=ON`, `WAL`, `busy_timeout=5000`) trong `app/core/database.py` và thiết lập Alembic (`alembic.ini`, `alembic/env.py` với `render_as_batch=True`, `0001_baseline`).
- [x] Căn chỉnh `Dockerfile` (`python:3.13-slim`, `config/`, `alembic*`, port `9000`) và `docker-compose.yml` (`CORS_ORIGINS`, `APP_PORT=9000`).
- [x] Đăng ký schema & stub route v2 khớp `docs/API_CONTRACT.md` (105/105 endpoints) và xuất `docs/openapi.json`.
- [ ] Chạy Gate kiểm chứng Wave 0 (`import app.main`, `alembic upgrade head`, `scripts/test_offline.py`) và bàn giao mở Wave 1 (`AG-W1`, `AG-W2`, `Codex UI-1`).
