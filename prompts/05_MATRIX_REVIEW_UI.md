# Prompt 05 — Giao diện duyệt module, ma trận và thông tin hội đồng

Đọc và tuân thủ `SPEC.md`, `AGENTS.md` cùng skill `aqbb-matrix-and-exam-policy`.
Xây UI tiếng Việt:
- Bảng module với thao tác đổi tên/thêm/bớt/tách/gộp.
- Hai ma trận bank_matrix và exam_matrix, thể hiện CLO, sáu mức Bloom, tổng, tỷ lệ.
- Sửa ô có validation và preview; không cho duyệt khi còn lỗi chặn.
- Form giảng viên biên soạn, hội đồng, số/ngày quyết định.
- Trạng thái draft → pending_review → approved (theo trạng thái đã thống nhất trong codebase).
- Lưu/nạp lại được; sửa module làm ma trận quay về chưa duyệt.
Tập trung accessibility, responsive desktop, thông báo lỗi rõ ràng. Kết nối API thật, không dùng mock trong luồng hoàn thiện. Báo cáo kết quả theo cấu trúc mục 12 trong `AGENTS.md`.
