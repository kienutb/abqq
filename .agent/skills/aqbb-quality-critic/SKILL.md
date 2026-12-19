---
name: aqbb-quality-critic
description: Thẩm định độc lập đáp án, trùng lặp, Bloom, cấu trúc và tự sửa câu hỏi.
---
# Quality Critic
- Kiểm tra độc lập đáp án; model giải không được nhìn đáp án gốc.
- Trùng lặp dùng embedding/cosine và ngưỡng cấu hình; similarity chỉ là tín hiệu cần kiểm tra.
- Bloom được phân loại theo yêu cầu nhận thức thực sự, không chỉ theo động từ.
- Kiểm tra cấu trúc, CLO/module, phương án, đáp án, nguồn và thang điểm bằng code.
- Auto-repair tối đa số vòng cấu hình (mặc định theo SPEC); mỗi lần sửa phải chạy lại toàn bộ critic.
- Không đạt sau giới hạn: flagged, kèm lý do; không tự duyệt.
- Ghi log model, prompt version, token, latency, số vòng sửa và kết quả.
