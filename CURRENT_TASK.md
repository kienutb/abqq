# Wave 3 — Backend QA Hoàn tất & Điểm dừng chờ Codex UI (`feat/codex/ui-v2`)

Nền tích hợp trên nhánh `chore/multi-machine` (kế thừa Wave 0 `ffa9537` → Wave 1 `62e3e38` → Wave 2 `cfe34d0`).

## Đã hoàn tất trong Wave 3 (`AG-QA` — Backend QA)
- [x] Bổ sung bộ kiểm thử nghiệm thu toàn diện `tests/test_wave3_acceptance_qa.py` phủ N6 (ma trận 2D + `tn_ket_hop_tl` + `bm01_importer`), N17 (đủ 5 thao tác module + `needs_regen` + mã `C#` đơn điệu), N10/N14/N15/N16, Bootstrap `SEED_DEMO_USERS`/`validate_production_security`, Auth/RBAC/CSRF/IDOR, Backup/Restore an toàn FK, FAISS/BM25 RAG & Critic alias `pass`, LangGraph `interrupt()`/resume + N19 large-batch confirm + LIFO Undo theo `applied_at`, và luồng nghiệm thu `BM-02 -> BM-03 -> BM-04` + golden DOCX (`BM-01..04`, MCQ `"Loại câu"=""`, Essay, `acceptance-bundle` ZIP, metadata `"Phan Trung Kiên"`).
- [x] Sửa lỗi idempotent/ưu tiên cụm dài trong `normalize_bloom_level` tại `app/services/authoring/bank_importer.py` (tránh `"van_dung"` không khớp chuẩn hoặc `"vận dụng cao"` bị khớp nhầm `"vận dụng"`).
- [x] Cập nhật `docs/SECURITY_CHECKLIST.md` khớp đầy đủ cơ chế Auth/RBAC/CSRF, SecretMaskingFilter, Prompt Injection đa agent và Backup/Restore FK-safe.
- [x] Kiểm chứng Exit Gate Backend:
  - `D:\.venvs\aqbb\Scripts\python.exe -c "import app.main"` (Python `3.13.18`): PASS.
  - `alembic upgrade head` trên SQLite sạch: PASS (`19` bảng), `PRAGMA foreign_keys=1`, `journal_mode=wal`, `busy_timeout=5000`.
  - `docs/openapi.json` khớp 100% live app và **105/105** endpoint của `docs/API_CONTRACT.md` (`99` paths, `110` operations, `104` schemas).
  - Rà soát tĩnh: `0` stub `501`, `0` model Gemini bị cấm, `0` fake OS mock, `0` khóa API thật lộ trong mã nguồn; bảo toàn nguyên vẹn `SPEC.md`, `frontend/**`, `.github/workflows/checks.yml`, và các file mẫu gốc trong `templates/`.
  - `scripts/test_offline.py` và `pytest` trực tiếp (kể cả `test_bank_replenish_endpoint`): **173 passed, 0 failed** (không treo).

## Đang chờ trước khi mở Wave 4 (Điểm dừng theo kế hoạch)
- [ ] **Codex UI (`D:\coding\aqbb\.worktrees\codex-ui`, nhánh `feat/codex/ui-v2`):** Kiểm tra read-only ngày `26/12/2026` cho thấy nhánh hiện vẫn đang ở commit nền Wave 0 (`ffa9537`, 0 commit UI mới, chưa cài Tailwind/Router/TanStack Query/Vitest).
- [ ] Sau khi Codex hoàn tất UI-1..3 trên `feat/codex/ui-v2`: thực hiện **review chéo read-only** (`0 BLOCKER`, `0 HIGH`), sau đó mới mở **Wave 4** (merge `feat/codex/ui-v2`, cập nhật `app/main.py` phục vụ `frontend/dist`, xóa `static/index.html`, chạy E2E Gemini thật trên `samples/` + Docker build/health smoke test, cập nhật `docs/ACCEPTANCE_REPORT.md` & `docs/IMPLEMENTATION_STATUS.md`).
