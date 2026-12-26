# Bàn giao AQBB

**Phiên Antigravity (Wave 0 — Sequential Foundation)** · Nền nhánh `chore/multi-machine` kế thừa mốc **P0.0 (`cff9f33`)** (Codex trên Windows: `setup.bat`, `pip check`, `npm ci`, `test.bat` 159/159, Vite build, proxy cổng 9000).

## Kết quả Wave 0
- **Môi trường Python ngoài (`D:\.venvs\aqbb`):** Tạo mới môi trường Python `3.13.18` bằng `uv` (`UV_CACHE_DIR=D:\.uv-cache`), cài đầy đủ `requirements.txt` gồm `faiss-cpu`, `pwdlib[argon2]`, `pyjwt`, `alembic`, `langgraph-checkpoint-sqlite`, `docxtpl`. Giữ nguyên `.venv` cũ trên đĩa theo quy tắc. Cập nhật `run.bat`, `setup.bat`, `test.bat`, `scripts/test_offline.py` ưu tiên `D:\.venvs\aqbb\Scripts\python.exe` và tương thích CI Python 3.14.
- **Sửa blocker & Cấu hình LLM (Q-009):** Sửa thiếu `Any` trong `app/services/matrix/calculator.py` và `app/services/critic/duplicate.py`. Cập nhật `config/models.yaml`, `app/core/config.py`, `app/core/llm_client.py` dùng `gemini-helium` / `gemini-3.5-flash-lite` / `gemini-embedding-2` (loại bỏ toàn bộ model cấm), thêm `_STICKY_LOCK`, log `elapsed_ms`, exponential backoff retry, `DEBUG=False`, và cấu hình Auth (`SECRET_KEY`, `COOKIE_SECURE`, `SEED_DEMO_USERS`, `ADMIN_USERNAME`/`ADMIN_PASSWORD`).
- **Alembic & SQLite PRAGMAs:** Bật `PRAGMA foreign_keys=ON`, `WAL`, `busy_timeout=5000` trong `app/core/database.py`; khởi tạo `alembic.ini`, `alembic/env.py` (`render_as_batch=True`) và `alembic/versions/0001_baseline.py` khớp 12 bảng hiện tại.
- **Docker:** Căn chỉnh `Dockerfile` (`python:3.13-slim`, `config/`, `alembic*`, port `9000`, bỏ `COPY data/`) và `docker-compose.yml` (`CORS_ORIGINS`, `9000:9000`).
- **Đóng băng Contract OpenAPI (`docs/openapi.json`):** Bổ sung schema v2 (`app/schemas/{user,acceptance,audit}.py` + mở rộng tương thích ở `council`, `matrix`, `question`, `proposal`, `agent`, `material`, `errors`) và stub `501 NOT_IMPLEMENTED` cho các route v2 mới; xuất `docs/openapi.json` (99 paths / 105 HTTP operations / 102 schemas, khớp 100% `docs/API_CONTRACT.md`).
- **Lưu ý bảo toàn P0.0:** Chưa sửa `frontend/**` và chưa chạy lại `npm run build` ở Wave 0 (dành cho `feat/codex/ui-v2`). `static/index.html` vẫn phục vụ tại `/` đến Wave 4.

## Bước tiếp theo
- Sau khi Gate 1 xác nhận `import app.main`, `alembic upgrade head`, `scripts/test_offline.py` PASS:
  - Mở **Wave 1** song song: `AG-W1` (`feat/ag/core-rbac-matrix`), `AG-W2` (`feat/ag/rag-authoring-critic`), và `Codex UI-1` (`feat/codex/ui-v2` trong `D:\coding\aqbb\.worktrees\codex-ui`).
