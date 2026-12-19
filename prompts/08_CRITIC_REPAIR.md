# Prompt 08 — Critic Engine và Auto-Repair

Đọc và tuân thủ `SPEC.md`, `AGENTS.md` cùng skill `aqbb-quality-critic`.
Triển khai pipeline Generator → Critic → Repair → Critic với giới hạn vòng lặp theo config.
Kiểm tra:
1. Đáp án độc lập: solver không được nhận đáp án gốc.
2. Trùng lặp: embedding/cosine với ngân hàng hiện có và batch hiện tại.
3. Bloom: phân loại lại theo yêu cầu nhận thức thực sự.
4. Structural validator bằng code: CLO/module, phương án, điểm, hướng dẫn chấm, nguồn.
Câu chỉ được chuyển approved khi đạt tất cả tiêu chí và qua bước duyệt giảng viên nếu SPEC yêu cầu.
Không đạt sau giới hạn → flagged kèm lỗi cụ thể.
Có UI xem báo cáo, sửa tay, chạy critic lại. Test mock cho từng loại lỗi. Báo cáo kết quả theo cấu trúc mục 12 trong `AGENTS.md`.
