# Lộ trình AQBB

[Đặc tả](SPEC.md) quy định nghiệp vụ. [Kế hoạch Multi-Agent v2](docs/MULTI_AGENT_PLAN.md) và [Hợp đồng API v2](docs/API_CONTRACT.md) mô tả kiến trúc hoàn thiện hệ thống. [Hồ sơ triển khai](docs/IMPLEMENTATION_STATUS.md) lưu bằng chứng và tiêu chí chi tiết. Chỉ cập nhật thứ tự ưu tiên tại đây.

| Mốc | Kết quả cần đạt | Trạng thái |
|---|---|---|
| P0.0 (`cff9f33`) | Cài đặt Windows tái lập, bàn giao giữa Codex và AG, pytest (159/159) và build React | Đạt cục bộ (`cff9f33`) |
| Wave 0 (`ffa9537`) | Venv ngoài `D:\.venvs\aqbb` (Python 3.13.18), sửa blocker `Any`, Q-009 Gemini model chain, Alembic + SQLite PRAGMAs, Docker port 9000, đóng băng `docs/openapi.json` | Hoàn tất (`ffa9537`, 159/159) |
| Wave 1 (`62e3e38`) | `AG-W1` (Auth/RBAC, Policy, Modules N17, Matrix N6) ∥ `AG-W2` (File API, FAISS RAG, Authoring, Critic, Bank, Backup) | Hoàn tất Backend (`62e3e38`, 164/164) |
| Wave 2 (`cfe34d0`) | `AG-W3` (LangGraph Edit Agent + Native Function Calling + LIFO Undo) ∥ `AG-W4` (Acceptance BM-02..04 + `docxtpl` BM-01..04 + metadata `"Phan Trung Kiên"`) | Hoàn tất Backend (`cfe34d0`, 164/164) |
| Wave 3 (`AG-QA`) | Full N1–N25 pytest, RBAC, bảo mật, golden DOCX BM-01..04, sửa `normalize_bloom_level`, kiểm tra `test.bat` & review chéo read-only `feat/codex/ui-v2` | **Backend QA đạt (173/173 PASS)**; tạm dừng trước Wave 4 chờ Codex hoàn tất `feat/codex/ui-v2`, xem [nhiệm vụ](CURRENT_TASK.md) |
| Wave 4 | Review chéo & merge `feat/codex/ui-v2`, tích hợp SPA `frontend/dist`, xóa `static/index.html`, nghiệm thu Gemini thật trên `samples/` & Docker smoke test | Chờ nhánh `feat/codex/ui-v2` sẵn sàng |

Chỉ thay dashboard mặc định khi React đã qua toàn bộ luồng nghiệm thu và xuất Word (Wave 4). Các quyết định nghiệp vụ và kỹ thuật nằm trong [câu hỏi mở](docs/OPEN_QUESTIONS.md) và [ADR](docs/ARCHITECTURE_DECISIONS.md).
