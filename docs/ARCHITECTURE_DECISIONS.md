# Architecture Decision Records (ADRs) — AQBB

Tài liệu ghi nhận các quyết định kiến trúc quan trọng cho dự án AQBB (Assessment Question Bank Builder), tuân thủ `SPEC.md` và `AGENTS.md`.

---

## ADR-001: Tách biệt tính toán tất định (Deterministic Code) và Trí tuệ nhân tạo (LLM)
* **Bối cảnh:** Việc xây dựng ma trận thi, phân bổ số câu, tính tổng hàng/cột, tỉ lệ phần trăm, sinh mã định danh câu hỏi đòi hỏi tính chính xác toán học tuyệt đối (100.0%) và tính nhất quán. LLM thường mắc lỗi tính toán số học, làm tròn và ảo giác (hallucination).
* **Quyết định:** Mọi phép tính số học, tỷ lệ, cấp mã câu hỏi và kiểm tra ràng buộc được thực hiện bằng Python thuần (thuật toán Largest Remainder - Hamilton/Hare method). LLM (Google Gemini) chỉ được sử dụng cho việc đọc hiểu ngữ liệu, trích xuất cấu trúc văn bản, sinh câu hỏi thô và thẩm định ngữ nghĩa.
* **Hệ quả:** Loại bỏ hoàn toàn lỗi lệch tổng ma trận, đảm bảo tính tái lập (reproducibility) và dễ dàng kiểm thử đơn vị tự động.

---

## ADR-002: Mô hình hai ma trận độc lập (`bank_matrix` và `exam_matrix`)
* **Bối cảnh:** Quy chế đào tạo và mẫu BM-NHCHT-01 phân biệt rõ giữa cơ cấu của một đề thi cụ thể (mục 5) và quy mô của toàn bộ ngân hàng câu hỏi (mục 6).
* **Quyết định:** Hệ thống mô hình hóa hai ma trận riêng biệt nhưng cùng schema:
  - `exam_matrix`: Ma trận cấu trúc của 1 đề thi (ví dụ 40 câu trắc nghiệm).
  - `bank_matrix`: Ma trận kế hoạch cho toàn bộ ngân hàng (ví dụ 150 câu cho học phần 3 tín chỉ).
  - Ràng buộc: Với mọi ô `(module, bloom)`, số lượng câu trong `exam_matrix` không được vượt quá `bank_matrix`.
* **Hệ quả:** Dữ liệu chuẩn hóa đúng nghiệp vụ khảo thí của Trường, tránh việc gộp nhầm kế hoạch đề thi với tổng số câu trong kho.

---

## ADR-003: Mẫu thiết kế `EditProposal` cho AI Edit Agent
* **Bối cảnh:** Giảng viên cần trợ lý hội thoại để điều chỉnh ma trận và ngân hàng câu hỏi bằng ngôn ngữ tự nhiên. Tuy nhiên, việc cho phép LLM ghi trực tiếp vào cơ sở dữ liệu vi phạm nguyên tắc toàn vẹn và an toàn dữ liệu.
* **Quyết định:** 
  - AI Agent (Gemini Function Calling + LangGraph) chỉ có quyền gọi các công cụ đọc và chuẩn bị thay đổi.
  - Mọi thao tác ghi phải tạo một đối tượng `EditProposal` thực thi trên bản sao dữ liệu (Dry-run), tính toán bản diff trước/sau, cảnh báo tác động và chạy critic sơ bộ.
  - Sử dụng cơ chế Interrupt của LangGraph: Chỉ áp dụng (apply) thay đổi vào cơ sở dữ liệu thật sau khi người dùng bấm xác nhận rõ ràng trên giao diện.
  - Áp dụng giao dịch nguyên khối (all-or-nothing transaction) kèm khả năng Hoàn tác (Undo) theo thứ tự ngược.
* **Hệ quả:** Giữ quyền kiểm soát tối cao cho con người (Human-in-the-loop), chống prompt injection và ngăn chặn sửa đổi ngoài ý muốn.

---

## ADR-004: Mã câu hỏi bất biến và cơ chế Soft Deletion (Lưu trữ)
* **Bối cảnh:** Các câu hỏi sau khi phát hành hoặc thẩm định nếu bị xóa vật lý hoặc thay đổi mã định danh sẽ làm đứt gãy tính truy vết trong biểu mẫu và đề thi.
* **Quyết định:**
  - Mã câu hỏi có định dạng bất biến: `[Mã kiến thức]-[Mã mức độ]-[Thứ tự]` (ví dụ `C1-1-001`). Mã này do backend sinh tự động và không bao giờ thay đổi, kể cả khi module bị tách, gộp hoặc đổi tên.
  - Không xóa vật lý câu hỏi trong các quy trình nghiệp vụ thông thường. Thao tác "xóa" tương đương với chuyển trạng thái sang `archived`. Mã của câu đã lưu trữ không được tái cấp cho câu mới.
  - Câu hỏi đã khóa (`is_locked = True`) tuyệt đối không thể bị chỉnh sửa hay xóa bởi AI Agent hoặc thao tác vô tình.
* **Hệ quả:** Bảo toàn toàn vẹn lịch sử dữ liệu và đáp ứng tiêu chuẩn kiểm định chất lượng giáo dục.

---

## ADR-005: Quy trình Thẩm định 4 lớp (Critic Pipeline) với Independent Solver
* **Bối cảnh:** Câu hỏi do AI sinh có thể có đáp án sai, phân loại sai mức Bloom, trùng lặp ý tưởng hoặc vi phạm quy cách sư phạm.
* **Quyết định:** Thiết lập quy trình thẩm định 4 lớp độc lập:
  1. *Giải độc lập (Independent Solver):* Một lượt gọi mô hình giải câu hỏi mà không được truyền đáp án gốc để đối chiếu tính duy nhất và đúng đắn.
  2. *Chống trùng lặp (Anti-duplication):* Sử dụng embedding và cosine similarity so với toàn bộ câu hỏi trong ngân hàng và mẻ sinh hiện tại.
  3. *Chuẩn hóa mức Bloom (Bloom Verifier):* Đánh giá lại mức nhận thức dựa trên bản chất yêu cầu câu hỏi, không chỉ bám vào động từ hành vi.
  4. *Kiểm tra cấu trúc bằng code (Structural Validator):* Kiểm tra số lượng phương án (4 lựa chọn A-D), đáp án duy nhất, hướng dẫn chấm và thang điểm từng ý.
  - Vòng lặp: Tự động sửa chữa (Auto-repair) tối đa 3 vòng. Nếu sau 3 vòng vẫn không đạt, đánh dấu `flagged` để giảng viên xử lý thủ công.
* **Hệ quả:** Đảm bảo chất lượng học thuật cao cho ngân hàng câu hỏi mà không phụ thuộc vào sự phán đoán một chiều của mô hình sinh.

---

## ADR-006: Xuất biểu mẫu Word bằng kỹ thuật điền mẫu (Template Injection) và Hậu kiểm
* **Bối cảnh:** Biểu mẫu BM-NHCHT-01 và các mẫu đề thi của Trường có quy cách phức tạp (font chữ, lề, tiêu đề, bảng biểu, merge cell). Tự dựng file DOCX từ đầu dễ gây vỡ bố cục.
* **Quyết định:**
  - Sử dụng các file mẫu DOCX thật của Trường (`templates/BM-NHCHT-01_NHCHT.docx`, `Mau_TracNghiem.docx`, `Mau_TuLuan_VanDap.docx`) kết hợp thư viện `docxtpl` và `python-docx`.
  - Giữ nguyên toàn bộ cấu trúc bảng và định dạng của mẫu gốc.
  - Sau khi render file, chạy một bước hậu kiểm (Post-export verification) bằng code để đọc lại file DOCX, kiểm tra lại số dòng, các phép cộng tổng và mã câu hỏi trước khi trả về cho người dùng.
* **Hệ quả:** Đảm bảo 100% tuân thủ thể thức văn bản hành chính của Nhà trường.
