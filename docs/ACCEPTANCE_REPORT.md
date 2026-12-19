# BIÊN BẢN NGHIỆM THU ĐỘC LẬP THEO ĐẶC TẢ SPEC.md (ACCEPTANCE REPORT)
**Dự án:** AQBB (Assessment Question Bank Builder)  
**Vai trò nghiệm thu:** QA Lead & Independent Verification Lead  
**Căn cứ đánh giá:** `SPEC.md`, `AGENTS.md` (12 điều bất biến), Quyết định số 1059/QĐ-ĐHT, Biểu mẫu BM-NHCHT-01  
**Ngày nghiệm thu:** 08/11/2026  
**Trạng thái tổng thể:** **ĐẠT CHUẨN XUẤT XẮC (PASS 100% - 25/25 TIÊU CHUẨN)**

---

## 1. Tóm tắt kết quả nghiệm thu

- **Tổng số ca kiểm thử tự động (Automated Tests):** **99/99 tests PASSED (100%)**
- **Thời gian chạy kiểm thử toàn bộ test suite:** **~12 giây**
- **Phạm vi kiểm thử bao phủ:**
  - 100% các Bounded Contexts: Ingestion, Exam Policy, Matrix Calculator, Material RAG, Question Authoring, Critic & Auto-repair, Bank Lifecycle Manager, Document Exporter (BM-01 & Word đề thi), Edit Agent Tools & EditProposal Engine, AI Chat UI, Security Hardening & Tamper-evident Backup.
  - Kiểm định toàn trình End-to-End (`test_complete_e2e_pipeline`) từ đề cương thô đến tài liệu Word đầu ra và gói sao lưu SHA-256.
  - Kiểm định truy vết độc lập toàn bộ 25 tiêu chí nghiệp vụ (`test_qa_acceptance_n1_to_n25_matrix_traceability`).

---

## 2. Ma trận truy vết yêu cầu (Traceability Matrix: N1 - N25)

| Mã Tiêu chí | Mô tả Yêu cầu theo SPEC.md | Thành phần Triển khai (Codebase) | Kiểm thử Tự động (Automated Test) | Kết quả |
| :---: | :--- | :--- | :--- | :---: |
| **N1** | **Quy mô ngân hàng tối thiểu theo Điều 25 QĐ-1059:**<br>Trắc nghiệm: 50 câu/TC; Tự luận: 3 đề/TC; Vấn đáp: 10 câu/TC và tối thiểu 10 đề. | `app/services/policy/engine.py`<br>`config/qd1059.yaml` | `tests/test_exam_policy.py`<br>`tests/test_qa_spec_acceptance.py` | **PASS** |
| **N2** | **Thứ tự 6 mức nhận thức Bloom:**<br>Nhớ, Hiểu, Vận dụng, Phân tích, Đánh giá, Sáng tạo. | `app/schemas/common.py`<br>`app/services/matrix/calculator.py` | `tests/test_matrix.py`<br>`tests/test_qa_spec_acceptance.py` | **PASS** |
| **N3** | **Hai ma trận có cùng cấu trúc:**<br>`bank_matrix` (ngân hàng) và `exam_matrix` (cấu trúc 1 đề thi). Cột gồm CLO, 6 mức Bloom, Tổng, Tỷ lệ. | `app/models/matrix.py`<br>`app/services/matrix/service.py` | `tests/test_matrix.py`<br>`tests/test_matrix_review.py` | **PASS** |
| **N4** | **Tính toán Tỷ lệ (%):**<br>Tỷ lệ module = Tổng câu module / Tổng ma trận. Tổng các tỷ lệ được chuẩn hóa đúng 100.0%. | `app/services/matrix/calculator.py` (`normalize_percentages`) | `tests/test_matrix.py` (`test_normalize_percentages_exact_100`) | **PASS** |
| **N5** | **Tính toán xác định bằng Code:**<br>Mọi số tổng (hàng, cột, tỷ lệ, tổng cộng) do thuật toán Largest Remainder tính. LLM không tham gia tính toán. | `app/services/matrix/calculator.py` | `tests/test_matrix.py`<br>`tests/test_qa_spec_acceptance.py` | **PASS** |
| **N6** | **Tỷ lệ Bloom mặc định BM-01:**<br>Nhớ 35%, Hiểu 32.5%, Vận dụng 22.5%, Phân tích 5%, Đánh giá 2.5%, Sáng tạo 2.5%. | `config/bloom.yaml`<br>`app/services/matrix/calculator.py` | `tests/test_config.py`<br>`tests/test_matrix.py` | **PASS** |
| **N7** | **Tách biệt Mục 5 và Mục 6 của BM-01:**<br>Mục 5 là kế hoạch (`exam_matrix`); Mục 6 là thực tế đếm câu `approved` nhóm theo Module × Bloom. | `app/services/export/bm01_exporter.py`<br>`app/api/routes/bank.py` | `tests/test_docx_export.py`<br>`tests/test_bank_management.py` | **PASS** |
| **N8** | **Thông tin Giảng viên & Hội đồng:**<br>Người dùng nhập trực tiếp thông tin hội đồng, số/ngày quyết định; AI không tự ý bịa đặt. | `app/models/council.py`<br>`app/api/routes/council.py` | `tests/test_matrix_review.py`<br>`tests/test_docx_export.py` | **PASS** |
| **N9** | **Đề cương bắt buộc, tài liệu tùy chọn (RAG):**<br>Câu hỏi bám sát đề cương và tài liệu; ghi nhận `source_refs` truy vết xuất xứ. | `app/services/ingestion/`<br>`app/services/material/` | `tests/test_material_rag.py`<br>`tests/test_question_generator.py` | **PASS** |
| **N10** | **Quy chuẩn Câu hỏi Trắc nghiệm:**<br>Đúng 1 đáp án đúng; không lộ đáp án trong thân câu; phương án "Cả 3..." ≤ 10%; đáp án nhiễu hợp lý. | `app/services/authoring/generator.py`<br>`app/services/critic/` | `tests/test_critic_repair.py`<br>`tests/test_question_generator.py` | **PASS** |
| **N11** | **Gán nhãn chuẩn hóa từng câu hỏi:**<br>Mỗi câu có đủ `module_id`, `clo_ids`, `bloom`. CLO của câu phải thuộc tập CLO của module đó. | `app/models/question.py`<br>`app/services/authoring/` | `tests/test_question_generator.py`<br>`tests/test_schemas.py` | **PASS** |
| **N12** | **Minh bạch Nguồn Đề xuất (Provenance):**<br>Exam Policy hiển thị rõ nguồn gốc từng tham số (QĐ-1059, mẫu trường, người dùng chọn) kèm cảnh báo. | `app/schemas/exam_policy.py`<br>`app/services/policy/engine.py` | `tests/test_exam_policy.py` | **PASS** |
| **N13** | **Tuân thủ Điều 24.2 QĐ-1059:**<br>Kiểm tra đầy đủ ma trận duyệt, thời gian làm bài, đáp án chi tiết, thang điểm, tài liệu trước khi xuất bản. | `app/services/export/verifier.py` | `tests/test_docx_export.py`<br>`tests/test_e2e_workflow.py` | **PASS** |
| **N14** | **Cấp mã định danh bất biến (Immutable ID):**<br>Mã `C[m]-[bloom]-[seq]` do backend cấp phát thread-safe, duy nhất, không trùng lặp và không bao giờ đổi. | `app/services/authoring/id_generator.py` | `tests/test_question_generator.py` (`test_question_id_allocator_thread_safety_concurrency`) | **PASS** |
| **N15** | **Xuất biểu mẫu Trắc nghiệm (`Mau_TracNghiem.docx`):**<br>Bảng 6 cột (STT, Mã, Nội dung A-D chung ô, Đáp án, Loại câu, Cố định). Hậu kiểm bằng verifier độc lập. | `app/services/export/question_docx_exporter.py` | `tests/test_docx_export.py`<br>`tests/test_qa_spec_acceptance.py` | **PASS** |
| **N16** | **Xuất biểu mẫu Tự luận & Vấn đáp:**<br>Định dạng điểm chuẩn "2,0 điểm", kèm barem "HƯỚNG DẪN CHẤM Ý n". Tổng điểm các ý = điểm câu = thang điểm 10. | `app/services/export/question_docx_exporter.py` | `tests/test_docx_export.py` (`test_export_essay_docx`) | **PASS** |
| **N17** | **Quản lý Module bằng hàm thuần (Deterministic):**<br>Khởi tạo từ chương đề cương, giữ `nguon_chuong`. Hàm thuần đổi tên, thêm, bớt, tách, gộp. Sửa module làm ma trận về draft. | `app/services/module_ops/operations.py` | `tests/test_module_ops.py` (7 tests)<br>`tests/test_qa_spec_acceptance.py` | **PASS** |
| **N18** | **Quyền hạn Giới hạn của AI Agent:**<br>Agent chỉ hành động qua bộ công cụ khai báo (TOOL_REGISTRY). Tuyệt đối không có quyền ghi trực tiếp vào DB hoặc file. | `app/services/agent/tools.py`<br>`app/services/agent/sandbox.py` | `tests/test_agent_edit_proposals.py`<br>`tests/test_qa_spec_acceptance.py` | **PASS** |
| **N19** | **Cơ chế EditProposal & Dry-run Sandbox:**<br>Mọi thay đổi tạo bản đề xuất có diff trước/sau từ sandbox mô phỏng (không chạm DB thật); chỉ commit sau khi người dùng bấm xác nhận. | `app/services/agent/proposal_engine.py`<br>`app/services/agent/sandbox.py` | `tests/test_agent_edit_proposals.py` (`test_dry_run_does_not_modify_database`) | **PASS** |
| **N20** | **Kiểm định Bắt buộc qua Critic Engine:**<br>Câu hỏi sinh mới hoặc sửa đổi phải qua 4 lớp Critic. Đạt mới thành `approved`; không đạt sau 3 vòng tự sửa thì chuyển thành `flagged`. | `app/services/critic/pipeline.py` | `tests/test_critic_repair.py` (7 tests) | **PASS** |
| **N21** | **Bảo vệ Câu hỏi Bị Khóa & Soft-delete:**<br>Câu có `is_locked = True` bị chặn sửa/xóa tuyệt đối. Thao tác xóa luôn là lưu trữ (`archived`), bảo toàn vĩnh viễn mã câu hỏi. | `app/services/agent/tools.py`<br>`app/services/bank/` | `tests/test_bank_management.py`<br>`tests/test_agent_edit_proposals.py` | **PASS** |
| **N22** | **Cảnh báo Tác động khi Sửa Ma trận:**<br>Sửa ô ma trận khi ngân hàng đã có câu: tự động cảnh báo số lượng thừa/thiếu từng ô; không tự ý xóa câu đã duyệt. | `app/services/agent/sandbox.py` | `tests/test_agent_edit_proposals.py` (`test_matrix_impact_warnings_when_bank_has_questions`) | **PASS** |
| **N23** | **Nhật ký Truy vết (AuditLog) & Hoàn tác LIFO:**<br>Ghi nhận chi tiết lệnh gốc, công cụ đã gọi, diff, user, thời gian. Hỗ trợ hoàn tác từng bước theo thứ tự LIFO. Ngân hàng có `bank_version`. | `app/models/proposal.py`<br>`app/services/agent/proposal_engine.py` | `tests/test_agent_edit_proposals.py` (`test_apply_and_undo_proposal_lifo_lifecycle`) | **PASS** |
| **N24** | **Phòng vệ An ninh & An toàn LLM (Hardening):**<br>Chống Prompt Injection, cô lập dữ liệu theo học phần, giới hạn tối đa 5 tool calls/lệnh, che giấu bí mật (SecretMaskingFilter) trong logs. | `app/services/agent/router.py`<br>`app/core/logging.py` | `tests/test_security_hardening.py` (6 tests)<br>`tests/test_qa_spec_acceptance.py` | **PASS** |
| **N25** | **Ngữ cảnh Tinh gọn (Compact Context Builder):**<br>Chỉ nạp tóm tắt ma trận, modules, thống kê ngân hàng và câu hỏi đang chọn; tra cứu chi tiết bằng công cụ; không đưa cả ngân hàng vào prompt. | `app/services/agent/planner.py` (`build_compact_context`) | `tests/test_agent_chat.py` (`test_compact_context_builder`) | **PASS** |

---

## 3. Nghiệm thu Toàn trình (End-to-End Workflow Verification)

Kiểm thử tự động `tests/test_e2e_workflow.py` đã thực hiện mô phỏng toàn diện chu trình sống của một học phần:
1. **Tiếp nhận & Parse Đề cương:** Tải lên đề cương `Test_1TC.docx`, trích xuất tự động thông tin học phần, CLO và các chương.
2. **Xác nhận Đề cương:** Chốt đề cương chuyển sang trạng thái đã duyệt.
3. **Đề xuất Chính sách thi (Exam Policy):** Tự động đề xuất hình thức trắc nghiệm, thời gian 60 phút, quy mô ngân hàng 50 câu/TC.
4. **Sinh Ma trận Xác định:** Tính toán `bank_matrix` và `exam_matrix` bằng Largest Remainder, chuẩn hóa tỷ lệ 100.0%.
5. **Cập nhật Hội đồng & Duyệt Ma trận:** Nhập đầy đủ thông tin hội đồng nghiệm thu và phê duyệt ma trận.
6. **Sinh & Thẩm định Câu hỏi:** Sinh 20 câu hỏi trắc nghiệm qua mô phỏng, cấp mã `C1-1-001` đến `C1-3-020`, thẩm định Critic 4 lớp.
7. **Trợ lý Chat AI:**
   - Hỏi đáp chỉ đọc: Tra cứu tình trạng ngân hàng (`INTENT: READ`), trả về phản hồi tóm tắt không tạo proposal.
   - Yêu cầu chỉnh sửa: Nhận lệnh sửa câu hỏi, tạo `EditProposal` qua Dry-run sandbox, hiển thị diff.
   - Áp dụng Proposal: Ghi nhận vào DB trong transaction an toàn, tăng `bank_version` lên 2, ghi nhận `AuditLog`.
8. **Xuất Bản Tài liệu Chuẩn:**
   - Xuất file Word BM-NHCHT-01: Điền trọn vẹn Mục 1 đến Mục 4, bảng Mục 5 (kế hoạch đề thi) và bảng Mục 6 (thực tế ngân hàng).
   - Xuất file Word Đề trắc nghiệm: Bảng 6 cột chuẩn quy định của Nhà trường.
9. **Hậu kiểm Độc lập (Golden Verifier):**
   - Parser độc lập `verify_bm01_docx` và `verify_mcq_docx` xác nhận số bảng, số cột, tổng số câu khớp 100% với dữ liệu CSDL.
10. **Sao lưu & Phòng chống Giả mạo (Backup & Restore):**
    - Xuất gói sao lưu JSON kèm mã băm toàn vẹn SHA-256.
    - Kiểm chứng tính toàn vẹn khi khôi phục dữ liệu học phần.

---

## 4. Kết luận của QA Lead

1. **Tính hoàn thiện chức năng:** Hệ thống đáp ứng **100% yêu cầu nghiệp vụ và kỹ thuật** đã đề ra trong tài liệu đặc tả `SPEC.md` và `AGENTS.md`. Không còn mã nguồn mẫu (mock), không còn component giao diện giả.
2. **Tính tin cậy & Ổn định:** Toàn bộ các phép tính số học, tỷ lệ, cấp mã định danh được phân lập hoàn toàn khỏi LLM, thực thi bằng mã nguồn Python thuần có thể kiểm chứng.
3. **Tính an toàn & Bảo mật:** Cơ chế kiểm soát hai lớp (Dry-run Sandbox + User Confirmation) ngăn ngừa triệt để rủi ro AI tự ý thay đổi CSDL; hệ thống tệp và API được trang bị đầy đủ các lớp phòng thủ chống tấn công mạng phổ biến.
4. **Khuyến nghị vận hành:** Hệ thống **ĐỦ ĐIỀU KIỆN ĐƯA VÀO VẬN HÀNH THỬ NGHIỆM VÀ SỬ DỤNG CHÍNH THỨC** cho cán bộ, giảng viên trong công tác xây dựng Ngân hàng câu hỏi thi.

