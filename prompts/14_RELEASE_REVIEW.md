# Prompt 14 — Đánh giá nghiệm thu theo SPEC

Đóng vai trò QA lead độc lập. Đọc và tuân thủ `SPEC.md`, `AGENTS.md` cùng toàn bộ source, test report và docs.
Lập bảng truy vết từng yêu cầu SPEC → module/code → API/UI → test → trạng thái.
Chạy lại test phù hợp. Phân loại: Pass / Partial / Fail / Not implemented.
Kiểm tra đặc biệt:
- Tổng hàng/cột/tỷ lệ và hai ma trận.
- CLO/module mapping và mã câu bất biến.
- Critic không nhìn đáp án gốc.
- approved vs flagged và thống kê mục 6 BM-01.
- DOCX giữ mẫu và không mang số liệu mẫu.
- Mọi sửa đổi agent đều qua proposal/confirm; dry-run không ghi.
- Audit log/undo, bảo mật và dữ liệu nguồn.
Không sửa code trong lượt đánh giá này. Xuất `docs/ACCEPTANCE_REPORT.md` với lỗi, mức độ, cách tái hiện và đề xuất task khắc phục, báo cáo theo cấu trúc mục 12 trong `AGENTS.md`.
