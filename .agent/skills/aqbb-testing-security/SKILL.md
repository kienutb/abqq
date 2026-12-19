---
name: aqbb-testing-security
description: Kiểm thử nghiệp vụ, bảo mật, độ tin cậy và nghiệm thu AQBB.
---
# Testing & Security
- Viết unit test cho mọi thuật toán thuần và validator.
- Integration test dùng mock Gemini; test thật được đánh dấu riêng và không chạy mặc định.
- E2E theo hành trình upload → parse → confirm → policy → modules/matrix → generate → critic → approve → export.
- Test số học biên: số tiết lẻ, phân bổ phần dư, module ít câu, tổng tỷ lệ.
- Test prompt injection, file độc hại, MIME/size, path traversal, secrets và phân quyền học phần.
- Không log API key, nội dung nhạy cảm hoặc toàn văn đề thi nếu không cần.
- Kiểm thử rollback transaction, concurrency, retry/backoff, cache và rate limit.
- Definition of Done phải có bằng chứng test, không chỉ tuyên bố.
