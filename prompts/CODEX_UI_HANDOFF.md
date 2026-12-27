# Codex UI Handoff Prompt — AQBB Frontend v2 (`feat/codex/ui-v2`)

Tài liệu này dùng để giao **toàn bộ mảng UI React/TS/Tailwind** cho **Codex** chạy song song độc lập với Antigravity `/teamwork`.

---

## Bước 1: Tạo Git Worktree con trong `D:\coding\aqbb` & Khởi chạy Codex (PowerShell 5.1)

```powershell
# Chạy sau khi Antigravity đã xong Wave 0 và commit docs/API_CONTRACT.md + docs/openapi.json
Set-Location "D:\coding\aqbb"
git worktree list
New-Item -ItemType Directory -Force -Path ".worktrees" | Out-Null
$codexDir = "D:\coding\aqbb\.worktrees\codex-ui"
if (-not (Test-Path $codexDir)) {
    git worktree add $codexDir -b feat/codex/ui-v2
}
Set-Location $codexDir
codex
```

---

## Bước 2: Master Prompt gửi cho Codex

```text
Bạn là Kỹ sư Frontend chính phụ trách hoàn thiện toàn bộ giao diện Web v2 cho dự án AQBB tại worktree `D:\coding\aqbb\.worktrees\codex-ui` (nhánh `feat/codex/ui-v2`, tách từ nền `chore/multi-machine` commit `cff9f33`).

### 1. Ràng buộc phạm vi sở hữu (BẮT BUỘC)
- CHỈ được tạo/sửa file trong `frontend/**` và ghi chú thay đổi vào `docs/UI_CHANGELOG.md`.
- TUYỆT ĐỐI KHÔNG chỉnh sửa `app/**`, `config/**`, `tests/**`, `static/**`, `SPEC.md`, `templates/**`.
- Nếu phát hiện thiếu/lệch API so với `docs/API_CONTRACT.md` hoặc `docs/openapi.json`, ghi rõ vào `docs/UI_CHANGELOG.md` mục "API Delta Requests" — không tự sửa backend.

### 2. Tài liệu chuẩn cần đọc trước khi code
1. `docs/API_CONTRACT.md` (hợp đồng chính thức v2: schemas, RBAC, error envelope, endpoints)
2. `docs/openapi.json` (nếu đã sinh ở Wave 0)
3. `SPEC.md` (hiểu đúng quy tắc nghiệp vụ N1–N25 và UX tiếng Việt)
4. `docs/OPEN_QUESTIONS.md` (các quyết định đã chốt ngày 26/12/2026)
5. Tham khảo thẩm mỹ Indigo/Slate/Emerald và tính năng nghiệp vụ của `static/index.html` (NHƯNG KHÔNG chép lại các bug của nó!).

### 3. Tech Stack & Kiến trúc bắt buộc trong `frontend/`
- React 18 + TypeScript 5.6 (`strict: true`, `noUnusedLocals: true`, `noUnusedParameters: true`) + Vite 5.
- Styling: **Tailwind CSS** (loại bỏ 100% inline `style={{ ... }}` objects rải rác) + **Lucide React** (dùng icon thật thay emoji).
- Routing: **React Router v6** (URL deep-link rõ ràng cho từng học phần & màn hình; F5 không mất state).
- Server State: **TanStack Query (`@tanstack/react-query`)** thay `key={dataVersion}` remount hack.
- API Client: 1 tầng `src/api/client.ts` duy nhất (`credentials: 'include'`, tự đính `X-CSRF-Token` từ cookie `aqbb_csrf` cho method ghi, parse thống nhất `ApiErrorEnvelope` `{ error: { code, message, details }, correlation_id }`, bắt 401 chuyển `/login`, không nuốt lỗi 4xx/5xx).
- Test: **Vitest + React Testing Library + MSW** (mock theo đúng `docs/API_CONTRACT.md` để test độc lập khi backend đang code song song).
- Giữ nguyên cấu hình proxy đã sửa ở `cff9f33` trong `frontend/vite.config.ts` (`process.env.AQBB_API_TARGET || 'http://127.0.0.1:9000'`); có thể hỗ trợ thêm fallback `process.env.VITE_API_TARGET`. Lưu ý `frontend/package-lock.json` đã có sẵn (chạy `npm ci` trong `frontend/` nếu worktree mới chưa có `node_modules`).

### 4. Các lỗi còn lại trong `frontend/` & `static/index.html` PHẢI TRIỆT TIÊU
- Đồng bộ đầy đủ `frontend/src/types/index.ts` theo `docs/API_CONTRACT.md` / `docs/openapi.json` (bản `cff9f33` mới chỉ thêm `ExamConfig` tối thiểu và sửa compile lỗi `so_tiet: int` ban đầu).
- Bẫy kẹt Tab 1 trong `SyllabusView.tsx:79` (upload kèm BM-01/Bank làm disabled nút Xác nhận mà không chuyển tab).
- `CriticView.tsx:80` gọi `/questions` thiếu `critic` (dùng `/bank/questions` hoặc payload mới có `critic` đầy đủ).
- Hardcode badge `"Draft"` ở `QuestionAuthoringView.tsx`, raw LaTeX `$\le 3$` ở `CriticView.tsx`, thiếu phân trang ở `BankManagementView.tsx`, dùng `window.alert`/`window.confirm`.
- KHÔNG chép bug từ `static/index.html`: hardcode `PASS` giả, hardcode hội đồng giả, đọc sai key proposal diff (`old_value`/`new_value` thay vì `truoc`/`sau`/`thay_doi`/`matrix_type`), check sai scope `"tong_hop"` thay vì `"ca_hai"`, tự tính ma trận bằng JS (vi phạm N5 — mọi tổng/tỷ lệ do backend tính).

### 5. Danh mục 13 Màn hình / Thành phần cần hoàn thiện (Giao theo 3 mốc)

**Mốc UI-1 (Foundation + Auth + Dashboard + Syllabus):**
1. **Design System & Shell:** Topbar có Course Switcher (`ma_hoc_phan`, `ten_hoc_phan`, `so_tin_chi`, `bank_version`), badge trạng thái backend + Gemini + FAISS, Menu User + Vai trò + Đăng xuất, Step/Sidebar nav tiếng Việt, Toast system, Accessible Modal (`role="dialog"`, Escape, focus trap).
2. **Đăng nhập (`/login`) & Quản lý Người dùng/Phân công (`/admin/users`, chỉ `admin`):** Đăng nhập JWT cookie, phân công `course_members` cho từng học phần (`chu_tri`, `bien_soan`, `chu_tich`, `phan_bien`, `thu_ky`, `uy_vien`), ẩn/disable nút theo RBAC (`giang_vien`, `hoi_dong`, `admin`).
3. **Dashboard (`/`)**: KPI, danh sách học phần theo quyền, tạo mới/mở làm việc/xóa an toàn (nhập mã HP xác nhận), **Khôi phục Backup JSON (`POST /courses/backup/restore`)**.
4. **Đề cương (`/courses/new`, `/courses/:courseId/syllabus`)**: Upload PDF/DOCX, chọn đề cương mẫu (`/syllabus/sample`), đính kèm tùy chọn BM-01 & Ngân hàng có sẵn (không bị kẹt tab khi upload xong, có nút nhảy thẳng Matrix/Bank/Policy), sửa nội tuyến toàn phần `Syllabus` (tên, mã, tín chỉ, đối tượng, hình thức thi, thời gian thi, danh sách CLO và Modules), xác nhận.

**Mốc UI-2 (Policy + Modules N17 + Matrix + RAG + Authoring):**
5. **Chính sách thi & Module N17 (`/courses/:courseId/policy`)**: Form động đầy đủ 4 hình thức (`trac_nghiem`, `tu_luan`, `tn_ket_hop_tl`, `van_dap`), thời gian Điều 10 + cảnh báo `"Khác"`, Điều 25.5 cảnh báo đỏ + `ly_do_ngoai_le`, Điều 24.2 `tai_lieu_duoc_su_dung`, provenance chips (`qd1059`/`mau_truong`/`gia_dinh`/`nguoi_dung`), vẫn cho sửa lại sau xác nhận. Đủ **5 modal N17** (Đổi tên, Thêm có CLO chips, Bớt có xử lý câu hỏi `block/move/archive` + `confirm_unlock_questions` + chia giờ tỉ lệ, **Tách ≥2 phần**, **Gộp**), cột `nguon_chuong`, kiểm tra độ phủ CLO trực tiếp (`POST /modules/validate`).
6. **Ma trận Kép (`/courses/:courseId/matrix`)**: Hiển thị đồng thời `exam_matrix` (Mục 5, tên module thật) & `bank_matrix` (Mục 6), tô màu cảnh báo `exam > bank`, sửa ô debounce + `auto_sync`, sync thủ công, upload BM-01 modal, chỉnh phân bổ Bloom (`PUT /matrix/bloom-distribution`), quy trình 3 bước `draft -> pending_review -> approved` và nút **Từ chối kèm lý do (`POST /matrix/reject`)**.
7. **Tài liệu Tham khảo RAG (`/courses/:courseId/materials`)**: Upload đa tệp (≤30MB), hiển thị chế độ `faiss` vs `bm25_fallback`, xem chunk, **gán lại module/CLO cho chunk `needs_review` (`PUT /materials/{mid}/chunks/{cid}`)**, sandbox truy xuất RAG.
8. **Sinh câu hỏi (`/courses/:courseId/questions`)**: Chọn `source_mode` (`auto` | `materials_only`), tiến độ từng ô ma trận, hiển thị MCQ (kèm badge `co_dinh`, `loai_cau` để trống nếu null) & Tự luận/Vấn đáp (điểm + barem `huong_dan_cham`), modal tải ngân hàng có sẵn (`.docx/.xlsx/.csv/.json/.txt`) & recalibrate.

**Mốc UI-3 (Critic + Bank + Council & BM-02/03/04 + Export + AI Drawer + Audit):**
9. **Thẩm định Critic (`/courses/:courseId/critic`)**: Thống kê breakdown 4 tiêu chí (`dap_an_hop_ly`, `khong_trung`, `dung_bloom`, `cau_truc`), chọn câu chạy lại Critic, modal Sửa tay & Thẩm định lại hỗ trợ đầy đủ 4 phương án MCQ + giải thích + `co_dinh` và Tự luận/Vấn đáp.
10. **Ngân hàng câu hỏi (`/courses/:courseId/bank`)**: Bảng Mục 6 có dòng `Tổng cộng` (`col_totals` & `100%`), filter đầy đủ + **phân trang thực**, **checkbox đa chọn** đẩy `selectedQuestionMas` sang AI Drawer, modal sửa trực tiếp tôn trọng `is_locked`, nút Duyệt / Từ chối / Khóa / Mở khóa (nhập lý do) / Lưu trữ / Khôi phục / Chuyển module / Sinh bù.
11. **Hội đồng & Nghiệm thu (`/courses/:courseId/council`)**:
    - Tab Thông tin Hội đồng (đủ 9 trường, không bị khóa sau duyệt ma trận, trống khi chưa nhập — không dữ liệu giả).
    - Tab **BM-02 Phiếu nhận xét** (nhập 5 nhận xét + 5 điểm 30/30/20/10/10, tổng điểm từ backend, kết luận Đạt/Cần chỉnh sửa/Không đạt, lưu nháp & nộp).
    - Tab **BM-03 Biên bản họp HĐ** (nút Tính TB cộng từ BM-02 đã nộp, override kèm lý do, chốt kết luận, xuất Word).
    - Tab **BM-04 Báo cáo chỉnh sửa** (nút Khởi tạo từ góp ý BM-02/03, bảng giải trình động, Duyệt Chủ tịch HĐ).
12. **Xuất bản & Sao lưu (`/courses/:courseId/export`)**: Kiểm định trước xuất bản (N13 + Golden Verifier), tải BM-01, từng phiếu BM-02, BM-03, BM-04, Word câu hỏi (ghi chú rõ cột `"Loại câu"` để trống theo quy ước Trường), bảng & ZIP theo từng Module×Bloom, nút **Tải trọn bộ hồ sơ nghiệm thu (`acceptance-bundle` ZIP)**, tải Backup JSON SHA-256.
13. **Ngăn kéo Trợ lý AI (`AgentChatDrawer`)**: Chuyển đổi `Agent Ma trận` / `Agent Ngân hàng` (tự mặc định theo route), hiển thị banner các câu đang chọn, nạp lịch sử chat từ `/agent/history`, gợi ý lệnh nhanh từ `suggestions`, **thẻ `EditProposal` chuẩn SPEC** (diff ma trận theo `matrix_type`/`module_id`/`bloom`/`truoc`/`sau`/`thay_doi`, diff câu hỏi 2 cột Trước/Sau kèm badge Critic `dat`/`khong_dat`, hộp thoại xác nhận lớp 2 khi `requires_large_batch_confirm === true`, nút Áp dụng / Sửa lại / Hủy), và **tab Lịch sử thao tác + Hoàn tác LIFO (`POST /proposals/{id}/undo`)** + liên kết trang **Nhật ký Audit (`/courses/:courseId/audit`)**.

### 6. Kiểm thử & Bàn giao (Exit Gates cho mỗi mốc)
Sau mỗi mốc UI-1, UI-2, UI-3, bạn BẮT BUỘC chạy và báo kết quả:
1. `cd frontend && npm ci` (khi cài mới) hoặc `npm install` (khi thêm thư viện)
2. `npx tsc --noEmit` (0 lỗi)
3. `npm run build` (tạo `frontend/dist` sạch)
4. `npm test` (Vitest + RTL pass, ưu tiên test: Login/RBAC guard, Tab 1 attachment flow không kẹt, Proposal Diff & large-batch confirm, LIFO Undo, BM-02/03/04 forms)
5. Ghi nhận tiến độ & mọi API Delta Request vào `docs/UI_CHANGELOG.md`, commit rõ ràng trên nhánh `feat/codex/ui-v2`.

Bắt đầu từ **Mốc UI-1** ngay khi đọc xong các tài liệu chuẩn.
```
