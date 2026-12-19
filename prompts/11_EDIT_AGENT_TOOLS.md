# Prompt 11 — Edit tools, EditProposal, dry-run, apply, undo

Đọc và tuân thủ `SPEC.md`, `AGENTS.md` cùng skill `aqbb-agent-edit-proposals`.
Chưa tích hợp LLM ở task này. Cài đặt:
- Read tools, matrix tools, bank tools, system tools đúng danh sách trong SPEC.
- Pydantic schema cho từng tool; mô tả tool rõ, tham số giới hạn.
- dry_run chạy trên bản sao và tuyệt đối không ghi DB/file.
- EditProposal có lệnh gốc, tool calls, diff trước/sau, cảnh báo, critic status.
- apply transaction all-or-nothing; reject; undo theo thứ tự ngược.
- Locked question không được sửa; archive thay cho delete; mã không tái sử dụng.
- Thay đổi câu phải được critic lại; thay đổi ma trận phải tính tác động từng ô.
Viết tests chứng minh dry-run không ghi dữ liệu, rollback, undo và concurrency. Báo cáo kết quả theo cấu trúc mục 12 trong `AGENTS.md`.
