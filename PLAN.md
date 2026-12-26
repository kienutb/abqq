# Lộ trình AQBB

[Đặc tả](SPEC.md) quy định nghiệp vụ. [Kế hoạch Multi-Agent v2](docs/MULTI_AGENT_PLAN.md) và [Hợp đồng API v2](docs/API_CONTRACT.md) mô tả kiến trúc hoàn thiện hệ thống. [Hồ sơ triển khai](docs/IMPLEMENTATION_STATUS.md) lưu bằng chứng và tiêu chí chi tiết. Chỉ cập nhật thứ tự ưu tiên tại đây.

| Mốc | Kết quả cần đạt | Trạng thái |
|---|---|---|
| P0.0 (`cff9f33`) | Cài đặt Windows tái lập, bàn giao giữa Codex và AG, pytest (159/159) và build React | Đạt cục bộ (`cff9f33`), chờ CI trên GitHub |
| Wave 0 | Venv ngoài `D:\.venvs\aqbb` (Python 3.13.18), sửa blocker `Any`, Q-009 Gemini model chain, Alembic + SQLite PRAGMAs, Docker port 9000, đóng băng `docs/openapi.json` | Đang hoàn tất, xem [nhiệm vụ](CURRENT_TASK.md) |
| Wave 1 | `AG-W1` (Auth/RBAC, Policy, Modules N17, Matrix N6) ∥ `AG-W2` (File API, FAISS RAG, Authoring, Critic, Bank, Backup) ∥ `Codex UI-1` | Chờ Wave 0 |
| Wave 2 | `AG-W3` (LangGraph Edit Agent + Native Function Calling + LIFO Undo) ∥ `AG-W4` (Acceptance BM-02..04 + `docxtpl` BM-01..04 + metadata) ∥ `Codex UI-2` | Chờ Wave 1 |
| Wave 3 | `AG-QA` (Full N1–N25 pytest + Security + Cross-review `feat/codex/ui-v2`) ∥ `Codex UI-3` | Chờ Wave 2 |
| Wave 4 | Tích hợp SPA `frontend/dist`, bỏ `static/index.html`, nghiệm thu Gemini thật, Word BM-01..04 & Docker | Chờ Wave 3 |

Chỉ thay dashboard mặc định khi React đã qua toàn bộ luồng nghiệm thu và xuất Word (Wave 4). Các quyết định nghiệp vụ và kỹ thuật nằm trong [câu hỏi mở](docs/OPEN_QUESTIONS.md) và [ADR](docs/ARCHITECTURE_DECISIONS.md).
