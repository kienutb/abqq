# Lộ trình AQBB

[Đặc tả](SPEC.md) quy định nghiệp vụ. [Kế hoạch Multi-Agent v2](docs/MULTI_AGENT_PLAN.md) và [Hợp đồng API v2](docs/API_CONTRACT.md) mô tả kiến trúc hoàn thiện hệ thống. [Hồ sơ triển khai](docs/IMPLEMENTATION_STATUS.md) lưu bằng chứng và tiêu chí chi tiết. Chỉ cập nhật thứ tự ưu tiên tại đây.

| Mốc | Kết quả cần đạt | Trạng thái |
|---|---|---|
| P0.0 (`cff9f33`) | Cài đặt Windows tái lập, bàn giao giữa Codex và AG, pytest (159/159) và build React | Hoàn tất (`cff9f33`) |
| Wave 0 (`ffa9537`) | Venv ngoài `D:\.venvs\aqbb` (Python 3.13.18), sửa blocker `Any`, Q-009 Gemini model chain, Alembic + SQLite PRAGMAs, Docker port 9000, đóng băng `docs/openapi.json` | Hoàn tất (`ffa9537`, 159/159) |
| Wave 1 (`62e3e38`) | `AG-W1` (Auth/RBAC, Policy, Modules N17, Matrix N6) ∥ `AG-W2` (File API, FAISS RAG, Authoring, Critic, Bank, Backup) | Hoàn tất (`62e3e38`, 164/164) |
| Wave 2 (`cfe34d0`) | `AG-W3` (LangGraph Edit Agent + Native Function Calling + LIFO Undo) ∥ `AG-W4` (Acceptance BM-02..04 + `docxtpl` BM-01..04 + metadata `"Phan Trung Kiên"`) | Hoàn tất (`cfe34d0`, 164/164) |
| Wave 3 (`a31ade7`, `2335035`) | `AG-QA` (Full N1–N25 pytest, RBAC, bảo mật, golden DOCX BM-01..04, review chéo read-only `feat/codex/ui-v2`: `0 BLOCKER`, `0 HIGH`) ∥ `Codex UI-1..3` | Hoàn tất (`173/173` pytest, `13/13` Vitest) |
| Wave 4 (Tích hợp cuối) | Merge `feat/codex/ui-v2` (`8d1e488`), phục vụ SPA `frontend/dist`, xóa `static/index.html`, `Dockerfile` multi-stage, Multi-API-Key Pool + Admin UI (`/admin/llm-keys`), Hard Gate 1 (Live Gemini API E2E) & Hard Gate 2 (Docker `aqbb:v2` smoke test) | **Hoàn tất 100% PASS** (`181/181` pytest, `14/14` Vitest, Hard Gates 1 & 2 PASS, phát hành vào `main`) |

Các quyết định nghiệp vụ và kỹ thuật nằm trong [câu hỏi mở](docs/OPEN_QUESTIONS.md) và [ADR](docs/ARCHITECTURE_DECISIONS.md).
