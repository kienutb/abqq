# Prompt 06 — Material Extractor tùy chọn

Đọc và tuân thủ `SPEC.md`, `AGENTS.md` cùng skill `aqbb-document-ingestion`, `aqbb-question-authoring`.
Triển khai xử lý giáo trình/bài giảng PDF/DOCX/PPTX khi người dùng tải lên:
- Tách nội dung theo tiêu đề/trang/slide, chunk có metadata nguồn.
- Gắn module/CLO bằng structured output; không tự gán nếu không chắc, lưu trạng thái cần rà soát.
- Embedding và vector retrieval theo học phần; lưu tên file, trang/slide, đoạn trích và hash.
- retrieve(module_id, clo_ids, query, top_k) trả context và source_refs.
- Nếu không có tài liệu bổ sung, hệ thống vẫn sinh câu từ đề cương; không phụ thuộc RAG.
Viết test có/không tài liệu, truy vết nguồn và quyền truy cập. Báo cáo kết quả theo cấu trúc mục 12 trong `AGENTS.md`.
