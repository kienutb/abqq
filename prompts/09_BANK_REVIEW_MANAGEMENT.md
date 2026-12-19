# Prompt 09 — Quản lý ngân hàng và duyệt câu hỏi

Đọc và tuân thủ `SPEC.md`, `AGENTS.md` cùng skill `aqbb-question-authoring`, `aqbb-agent-edit-proposals`.
Xây màn hình ngân hàng:
- Lọc/tìm theo module, CLO, Bloom, loại, trạng thái, nguồn.
- Xem chi tiết câu, đáp án/hướng dẫn chấm, critic report, nguồn.
- Sửa tay, duyệt, từ chối, khóa/mở khóa, lưu trữ/khôi phục.
- Bổ sung câu theo ô còn thiếu so với bank_matrix.
- Mã câu duy nhất, bất biến sau khi cấp; archived không tái sử dụng mã.
- Dashboard tiến độ theo module × Bloom và loại câu.
Phân quyền theo học phần. Không cho thao tác làm sai ma trận hoặc vượt quyền. Báo cáo kết quả theo cấu trúc mục 12 trong `AGENTS.md`.
