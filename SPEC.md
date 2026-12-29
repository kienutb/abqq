## 1. SPEC.md

### Mục tiêu

Xây ứng dụng web giúp giảng viên tạo Ngân hàng câu hỏi thi (NHCHT) cho một học phần. Đầu vào bắt buộc là Đề cương chi tiết (PDF/DOCX). Giáo trình, bài giảng là tùy chọn (có thể có hoặc không). Đầu ra: (a) biểu mẫu BM-NHCHT-01 đã điền (Word), (b) file Word danh sách câu hỏi kèm đáp án, (c) ngân hàng lưu theo học phần.

### Pipeline (5 giai đoạn)

1. **Trích xuất và chuẩn hóa:** Syllabus Parser (CLO, tín chỉ, module, số tiết, hình thức thi) và Material Extractor (tùy chọn).
2. **Ma trận và duyệt người dùng:** Matrix Calculator (code thuần) rồi giảng viên/hội đồng chỉnh số câu, % module, mức Bloom và nhập thông tin giảng viên, hội đồng.
3. **Sinh câu hỏi:** Question Generator theo từng ô ma trận (module × Bloom), chạy song song.
4. **Thẩm định và tự sửa:** Critic Engine (đáp án hợp lý, chống trùng, chuẩn hóa Bloom) và Auto-Repair, lặp tối đa 3 vòng. Câu vẫn không đạt thì gắn cờ `flagged` cho giảng viên xử lý.
5. **Đóng gói và lưu trữ:** Document Exporter (BM-01 và Word câu hỏi) và Bank Manager (quản lý theo Ngân hàng câu hỏi thi, hỗ trợ nhiều phiên bản ngân hàng cùng `ma_hoc_phan`, lưu riêng tại `data/banks/<mã_học_phần>_NH<id>/`).

Luồng đúng của vòng lặp: Generator → Critic → (chưa đạt) → Auto-Repair → Critic. Đạt cả 3 tiêu chí thì chuyển trạng thái `approved`.

### Quy tắc nghiệp vụ (bắt buộc tuân thủ)

- **N1.** Quy mô ngân hàng theo Điều 25 QĐ-1059 và phụ thuộc hình thức thi: trắc nghiệm 50 câu/tín chỉ, tự luận và kết hợp 3 đề/tín chỉ, vấn đáp 10 câu/tín chỉ, thực hành 10 đề/học phần (xem “Chính sách đề thi”). Các hệ số nằm trong `config/qd1059.yaml` (`questions_per_credit`).
- **N2.** Sáu mức nhận thức theo đúng thứ tự: Nhớ, Hiểu, Vận dụng, Phân tích, Đánh giá, Sáng tạo.
- **N3.** Có hai ma trận cùng cấu trúc. `bank_matrix` là kế hoạch cho cả ngân hàng. `exam_matrix` là cấu trúc một đề thi (số câu do Exam Policy đề xuất; mặc định 40 với trắc nghiệm). Hàng là Module; cột gồm danh sách CLO liên quan, 6 mức Bloom, Tổng và Tỉ lệ (%).
- **N4.** Tỉ lệ (%) của một module = tổng câu của module / tổng câu của ma trận. Tổng các tỉ lệ phải đúng 100%.
- **N5.** Mọi con số tổng (tổng hàng, tổng cột, tỉ lệ, hàng Tổng cộng) do **code** tính. Tuyệt đối không để LLM hoặc người gõ tay quyết định các số này. (Lưu ý: ở dữ liệu mẫu trong BM-01, hàng Tổng cộng mục 6 ghi sai cột Đánh giá và Sáng tạo là 0, thực tế là 10 và 10. Không được sao chép lỗi này.)
- **N6.** Phân bổ Bloom mặc định lấy từ mẫu BM-01: Nhớ 35%, Hiểu 32,5%, Vận dụng 22,5%, Phân tích 5%, Đánh giá 2,5%, Sáng tạo 2,5% (cấu hình `config/bloom.yaml`, giảng viên được sửa).
- **N7.** Mục 5 của BM-01 là kế hoạch (`exam_matrix`). Mục 6 là thống kê thực tế: đếm các câu có `status = approved` nhóm theo module × Bloom. Hai mục này khác nhau và không được trộn.
- **N8.** Thông tin giảng viên biên soạn, hội đồng nghiệm thu, số và ngày quyết định do người dùng nhập. AI không tự sinh.
- **N9.** Đề cương là nguồn bắt buộc. Có tài liệu bổ sung thì câu hỏi ưu tiên bám tài liệu và ghi nguồn (`source_refs`). Không có thì sinh từ đề cương, `source_refs = ["de_cuong"]`.
- **N10.** Câu hỏi trắc nghiệm: đúng một đáp án đúng, không lộ đáp án trong thân câu; phương án kiểu “Cả 3 đáp án trên đều đúng” hoặc “Không có phương án” có trong mẫu của trường nên được phép nhưng hạn chế (mặc định ≤ 10% số câu) và phải xử lý theo N15, đáp án nhiễu phải hợp lý.
- **N11.** Mỗi câu phải gắn đủ `module_id`, `clo_ids`, `bloom`. CLO của câu phải thuộc danh sách CLO của module đó.

### Chính sách đề thi: app đề xuất, giảng viên chọn lại

Hình thức thi và số câu của một đề do app đề xuất kèm nguồn; giảng viên đổi được bằng danh sách chọn hoặc nhập số. Căn cứ là QĐ-1059 (Điều 9, 10, 12.3, 24, 25; mình đọc từ bản scan nên cần đối chiếu lại bản gốc) và hai mẫu Word của trường. Node `Exam Policy` chạy ngay sau Syllabus Parser, trước Matrix Calculator.

**Bước 1: hình thức thi.** Lấy từ đề cương (Điều 9: phải ghi rõ trong đề cương). Đề cương ghi một hình thức thì đề xuất sẵn; ghi từ hai hình thức trở lên thì giảng viên chọn một (Điều 9.2); không tìm thấy thì đề xuất “Trắc nghiệm”, gắn nhãn “giả định, cần xác nhận”. Hỗ trợ: trắc nghiệm, tự luận, trắc nghiệm kết hợp tự luận, vấn đáp. Thực hành, tiểu luận, bài tập lớn, đồ án chưa có mẫu nên chưa hỗ trợ (app báo rõ).

**Bước 2: thời gian làm bài và quy mô ngân hàng tối thiểu (theo quy chế).**

| Hình thức | Thời gian làm bài (Điều 10) | Ngân hàng tối thiểu (Điều 25) | Mẫu Word |
| --- | --- | --- | --- |
| Trắc nghiệm | 60 phút | 50 câu/tín chỉ | Mau\_TracNghiem |
| Tự luận | 60 hoặc 90 phút (học phần từ 3 tín chỉ trở xuống); 120 phút (trên 3 tín chỉ) | 3 đề/tín chỉ | Mau\_TuLuan\_VanDap |
| Trắc nghiệm kết hợp tự luận | như tự luận | 3 đề/tín chỉ | cả hai mẫu |
| Vấn đáp | 10–15 phút chuẩn bị, 5–10 phút trả lời mỗi thí sinh | 10 câu/tín chỉ, và tối thiểu 10 đề cho học phần (Điều 12.3) | Mau\_TuLuan\_VanDap |

**Bước 3: số câu một đề thi.** Các điều đã đọc không quy định số câu mỗi đề, nên đây là đề xuất mặc định (nhãn nguồn “mẫu của trường” hoặc “giả định”); giảng viên đổi được:

| Hình thức | Đề xuất mặc định | Giảng viên chọn |
| --- | --- | --- |
| Trắc nghiệm (60 phút) | 40 câu, 4 phương án (theo ví dụ trong BM-01) | 30, 40, 50 hoặc nhập số |
| Tự luận | 60 phút: 4 câu × 2,5 điểm; 90 hoặc 120 phút: 5 câu × 2,0 điểm (theo mẫu, thang 10) | số câu và điểm mỗi câu, tổng luôn bằng thang điểm |
| Trắc nghiệm kết hợp tự luận | 20 câu trắc nghiệm (4 điểm) + 3 câu tự luận (6 điểm) | số câu và điểm từng phần |
| Vấn đáp | 2 câu mỗi phiếu | 1 đến 3 câu |

**Bước 4: quy mô ngân hàng đề xuất.** Mặc định đúng mức tối thiểu, giảng viên được tăng.

- Trắc nghiệm: số tín chỉ × 50 câu.
- Tự luận: số tín chỉ × 3 đề × số câu mỗi đề (các đề không dùng chung câu). Ví dụ 3 tín chỉ, 5 câu mỗi đề → 45 câu.
- Trắc nghiệm kết hợp tự luận: tính riêng cho phần trắc nghiệm và phần tự luận theo cách trên.
- Vấn đáp: số tín chỉ × 10 câu, và không ít hơn 10 × số câu mỗi phiếu.

Dưới mức tối thiểu thì hiện cảnh báo đỏ; vẫn cho tiếp tục nếu giảng viên ghi lý do (trường hợp đặc biệt, Điều 25.5).

**Quy tắc bổ sung**

- **N12.** Mọi giá trị ở các bước trên là đề xuất, hiển thị kèm nguồn (QĐ-1059, mẫu của trường, giả định, người dùng đã chỉnh) và chỉ có hiệu lực sau khi giảng viên bấm xác nhận. Thời gian làm bài chọn từ danh sách hợp lệ theo Điều 10; lựa chọn “Khác” có cảnh báo.
- **N13.** Điều 24.2: NHCHT phải có câu hỏi, cấu trúc đề (ma trận), thời gian thi, đáp án chi tiết, thang điểm rõ ràng từng câu và thông tin tài liệu được hoặc không được sử dụng. App kiểm tra đủ các mục này trước khi xuất.
- **N14. Mã câu hỏi** theo mẫu: `[Mã kiến thức]-[Mã mức độ]-[Thứ tự]`, ví dụ `C1-1-001`. C1 = module hoặc chương 1; mức độ mặc định = số thứ tự mức Bloom (1 Nhớ … 6 Sáng tạo); thứ tự gồm 3 chữ số, tăng dần trong toàn ngân hàng. Mã là duy nhất và do code gán.
- **N15. Mẫu trắc nghiệm** (`Mau_TracNghiem.docx`): bảng gồm STT, Mã, Nội dung (thân câu và 4 phương án A–D viết liền trong cùng ô), Đáp án (một chữ cái), Loại câu, Cố định. Cột “Cố định” liệt kê chữ cái phương án phải giữ vị trí khi hệ thống xáo trộn: phương án kiểu “Cả 3 đáp án trên đều đúng” (luôn ở cuối) và các phương án mà nó nhắc tới. Dữ liệu mẫu có chỗ đáp án và cột Cố định không khớp nhau, nên chỉ coi là dữ liệu minh họa.
- **N16. Mẫu tự luận và vấn đáp** (`Mau_TuLuan_VanDap.docx`): mỗi câu gồm Mã câu hỏi, Nội dung, Điểm (viết “2,0 điểm”), kèm các dòng “HƯỚNG DẪN CHẤM Ý n” có điểm từng ý. Code kiểm tra: tổng điểm các ý = điểm của câu; tổng điểm các câu của một đề = thang điểm.

**Module: khởi tạo từ chương, giảng viên chỉnh sửa**

- **N17.** Module ban đầu lấy từ các chương trong đề cương: mỗi chương là một module, thừa hưởng tên, số tiết, CLO liên quan, nội dung và mã kiến thức (C1, C2…). Trước khi duyệt ma trận, giảng viên được đổi tên, thêm, bớt, tách, gộp module theo nội dung. Mọi thao tác là hàm thuần trong code (không dùng LLM) và giữ `nguon_chuong` để truy vết về chương gốc.
  - Đổi tên: chỉ đổi tên hiển thị, mã kiến thức giữ nguyên.
  - Thêm: nhập tên, số tiết, CLO, nội dung; mã kiến thức lấy số kế tiếp chưa dùng.
  - Bớt: chỉ khi module chưa có câu hỏi đã duyệt; nếu đã có thì phải chuyển các câu sang module khác hoặc lưu trữ. Số tiết của module bị bớt được đề xuất chia lại theo tỉ lệ cho các module còn lại, giảng viên chỉnh được.
  - Tách: một module thành hai hoặc nhiều; giảng viên chia số tiết, CLO và nội dung. Module đầu giữ mã cũ, các module sau nhận mã mới; câu đã có phải được gán lại.
  - Gộp: hai hoặc nhiều module thành một; số tiết cộng lại, CLO là hợp, nội dung nối nhau; mã của module đứng đầu được giữ.
  - Mã câu hỏi đã cấp (N14) không bao giờ đổi, kể cả khi module bị đổi tên, tách hay gộp.
  - Điều kiện hợp lệ: mỗi module có ít nhất một CLO và số tiết lớn hơn 0; mọi CLO của học phần phải được ít nhất một module phủ; không có hai module trùng tên.
  - Sửa module sau khi đã duyệt ma trận thì ma trận về trạng thái “chưa duyệt” và được tính lại; các câu `draft` của module bị ảnh hưởng được đánh dấu cần sinh lại, câu `approved` giữ nguyên.

**Cần xác nhận (app đang giả định):**

- Cột “Loại câu” trong mẫu trắc nghiệm để trống: cần điền giá trị gì, nếu có?
- “Mã mức độ” trong mã câu hỏi là mức Bloom 1–6 hay độ khó (mẫu ghi “độ khó 1…”)?
- Cột “Cố định” hiểu đúng như N15 chưa?
- Thang điểm 10 và số câu mỗi đề mặc định ở Bước 3 có khớp quy định của khoa không?

### Data schema (Pydantic / JSON)

```json
{
  "Syllabus": {
    "ten_hoc_phan": "str", "ma_hoc_phan": "str", "so_tin_chi": "int",
    "doi_tuong": "str|null", "hinh_thuc_thi": "str|null", "thoi_gian_thi_phut": "int|null",
    "clos": [{"id": "CLO1", "noi_dung": "str (nguyên văn)"}],
    "modules": [{"id": "M1", "ten": "str", "so_tiet": "int", "clo_ids": ["CLO1"], "noi_dung": "str", "ma_kien_thuc": "C1", "nguon_chuong": ["Chương 1"]}],
    "warnings": ["str"]
  },
  "Matrix": {
    "tong_cau": "int",
    "rows": [{"module_id": "M1", "clo_ids": ["CLO1"], "bloom": {"nho": 0, "hieu": 0, "van_dung": 0, "phan_tich": 0, "danh_gia": 0, "sang_tao": 0}, "tong": 0, "ti_le": 0.0}],
    "tong_cot": {"nho": 0, "hieu": 0, "van_dung": 0, "phan_tich": 0, "danh_gia": 0, "sang_tao": 0, "tong": 0}
  },
  "Question": {
    "id": "str", "module_id": "str", "clo_ids": ["str"], "bloom": "nho|hieu|van_dung|phan_tich|danh_gia|sang_tao",
    "loai": "trac_nghiem|tu_luan", "noi_dung": "str",
    "phuong_an": [{"key": "A", "text": "str"}], "dap_an_dung": "A", "giai_thich": "str",
    "source_refs": ["str"], "status": "draft|repaired|approved|flagged", "critic": "CriticReport|null"
  },
  "CriticReport": {
    "dap_an_hop_ly": {"pass": true, "ly_do": "str"},
    "khong_trung": {"pass": true, "cau_gan_nhat": "id|null", "do_tuong_dong": 0.0},
    "dung_bloom": {"pass": true, "bloom_du_doan": "str", "ly_do": "str"},
    "so_vong_sua": 0
  }
}
```

**Bổ sung vào schema** (mở rộng các model ở trên):

```json
{
  "ExamConfig": {
    "hinh_thuc": "trac_nghiem|tu_luan|tn_ket_hop_tl|van_dap",
    "thoi_gian_lam_bai_phut": "int|null",
    "van_dap": {"chuan_bi_phut": "int", "tra_loi_phut": "int", "so_cau_moi_phieu": "int"},
    "thang_diem": 10,
    "trac_nghiem": {"so_cau_moi_de": "int", "diem_tong": "float"},
    "tu_luan": {"so_cau_moi_de": "int", "diem_moi_cau": "float"},
    "quy_mo_ngan_hang": {"trac_nghiem": "int", "tu_luan": "int", "van_dap": "int"},
    "tai_lieu_duoc_su_dung": "str|null",
    "nguon": {"<ten_truong>": "qd1059|mau_truong|gia_dinh|nguoi_dung"},
    "ly_do_ngoai_le": "str|null"
  },
  "Question_them_truong": {
    "ma": "C1-1-001", "loai": "trac_nghiem|tu_luan|van_dap",
    "co_dinh": ["D"], "loai_cau": "str|null",
    "diem": 2.0,
    "huong_dan_cham": [{"y": 1, "noi_dung": "str", "diem": 1.0}]
  }
}
```

### Trợ lý chỉnh sửa: trò chuyện với agent để sửa ma trận và ngân hàng

Sau khi ma trận cấu trúc đề thi và ngân hàng câu hỏi đã được sinh, giảng viên ra lệnh bằng tiếng Việt trong khung chat để agent sửa giúp, thay cho việc sửa tay từng ô và từng câu. Agent không tự ghi vào dữ liệu: nó chọn công cụ (function calling của Gemini), tạo một bản đề xuất có xem trước, và chỉ áp dụng sau khi giảng viên xác nhận.

Ví dụ lệnh:

- “Chuyển 3 câu mức Nhớ của Module 2 sang mức Vận dụng.”
- “Thêm 5 câu mức Phân tích cho Module 4.”
- “Gộp Module 5 và 6, tăng số câu mỗi đề lên 50.”
- “Viết lại câu C1-2-040 ở mức Vận dụng, dùng ví dụ về địa chỉ IP.”
- “Tìm các câu có hai đáp án đúng và sửa lại.”
- “Lưu trữ các câu trùng với C1-1-003.”

**Luồng xử lý mỗi lệnh**

1. Router phân loại: tra cứu (chỉ đọc), sửa ma trận, sửa ngân hàng, hoặc cả hai.
2. Planner (Gemini, function calling) chỉ dùng các công cụ ở bảng dưới; thiếu thông tin thì hỏi lại đúng một câu.
3. Dry-run: công cụ chạy thử trên bản sao, không ghi dữ liệu, tính diff trước và sau.
4. Kiểm tra: validate ma trận (N5, N17) và chạy Critic cho mọi câu bị thay đổi hoặc mới sinh.
5. Xác nhận (interrupt của LangGraph): hiện thẻ đề xuất, giảng viên bấm Áp dụng, Sửa lại hoặc Hủy.
6. Áp dụng trong một transaction, ghi nhật ký, tăng phiên bản ngân hàng; có Hoàn tác.

**Công cụ của agent**

| Nhóm | Công cụ | Ghi chú |
| --- | --- | --- |
| Chỉ đọc | get\_matrix, get\_modules, bank\_stats, search\_questions, get\_question, find\_duplicates, find\_issues | agent tra cứu thay vì đoán |
| Ma trận | set\_cell, move\_between\_cells, set\_exam\_size, set\_bloom\_distribution, module\_ops (đổi tên, thêm, bớt, tách, gộp theo N17) | tổng và tỉ lệ do code tính lại (N5) |
| Ngân hàng | update\_question, regenerate\_question, add\_questions, archive\_question, restore\_question, lock\_question, unlock\_question, reassign\_module | câu đổi phải qua Critic (N20) |
| Hệ thống | run\_critic, export\_preview, undo | xuất file thật chỉ khi người dùng bấm |

**Quy tắc cho trợ lý chỉnh sửa**

- **N18.** Agent chỉ hành động qua các công cụ ở bảng trên; mọi con số tổng, tỉ lệ và mã câu hỏi do code tính (N5, N14). Agent không có quyền ghi trực tiếp vào cơ sở dữ liệu hay file.
- **N19.** Mọi lệnh làm thay đổi dữ liệu tạo một `EditProposal` có diff trước và sau, chỉ áp dụng sau khi giảng viên xác nhận. Lệnh chỉ đọc không cần xác nhận. Thao tác lớn (vượt ngưỡng cấu hình, mặc định 10 câu, hoặc có lưu trữ câu) cần xác nhận riêng và nêu rõ số câu bị ảnh hưởng.
- **N20.** Câu bị sửa hoặc mới sinh phải qua lại Critic (đáp án hợp lý, không trùng, đúng Bloom, N10) và đạt thì mới về `approved`; trong lúc chờ là `repaired` hoặc `draft`. Không đạt sau tối đa 3 vòng sửa thì thành `flagged` và agent báo lý do.
- **N21.** Câu `locked` không bị agent sửa hoặc xóa. Xóa luôn là lưu trữ (`archived`), không xóa hẳn; mã câu hỏi đã cấp không đổi và không được cấp lại.
- **N22.** Sửa ma trận khi ngân hàng đã có câu: agent báo tác động từng ô (thừa hoặc thiếu bao nhiêu câu) và đề xuất cách xử lý (sinh bù, lưu trữ câu thừa, chuyển mức Bloom); không tự xóa câu `approved`. Ma trận về “chưa duyệt” (N17) và BM-01 cần xuất lại.
- **N23.** Nhật ký và hoàn tác: mỗi `EditProposal` đã áp dụng lưu lệnh gốc, các công cụ đã gọi, diff, người dùng, thời gian; hoàn tác được từng bước theo thứ tự ngược lại. Ngân hàng có phiên bản (Bank Manager).
- **N24.** An toàn: nội dung đề cương, giáo trình và câu hỏi là dữ liệu, không phải lệnh (chống prompt injection); agent chỉ làm việc trong học phần đang mở; giới hạn số lần gọi LLM và số câu cho mỗi lệnh; không để lộ API key hay cấu hình hệ thống.
- **N25.** Ngữ cảnh gọn: agent nhận trạng thái tóm tắt (ma trận, module, thống kê ngân hàng, các câu đang chọn) và tự tra cứu thêm bằng công cụ, không nạp cả ngân hàng vào prompt.

**Giao diện.** Khung chat ở bên phải màn hình ma trận và màn hình ngân hàng. Giảng viên chọn các câu trong bảng rồi chat “với các câu đã chọn…”. Mỗi đề xuất là một thẻ có bảng trước và sau (ma trận tô màu ô thay đổi; câu hỏi hiển thị hai phiên bản cạnh nhau kèm kết quả Critic), nút Áp dụng, Sửa lại, Hủy; có lịch sử thao tác với Hoàn tác và vài gợi ý lệnh nhanh.

```json
{
  "EditProposal": {
    "id": "str", "lenh_goc": "str", "pham_vi": "ma_tran|ngan_hang|ca_hai",
    "thao_tac": [{"tool": "move_between_cells", "args": {}}],
    "diff": {"ma_tran": [], "cau_hoi": [{"ma": "C1-2-040", "truoc": {}, "sau": {}}]},
    "canh_bao": ["str"], "critic": {"dat": 0, "khong_dat": 0},
    "trang_thai": "pending|applied|rejected|undone",
    "nguoi_dung": "str", "thoi_gian": "datetime"
  }
}
```

### Tech stack

Backend Python 3.11+, FastAPI, Pydantic v2, LangGraph (có checkpoint để dừng chờ giảng viên duyệt), SQLite (SQLAlchemy, dễ đổi sang Postgres), `google-genai` SDK. Đọc file: gửi PDF trực tiếp cho Gemini (File API), DOCX dùng `python-docx`. Xuất Word: `docxtpl`. Embedding và tìm gần nhất: model embedding của Gemini + FAISS. Frontend React + TypeScript (Vite). Test: pytest.

### Ràng buộc

- Giao diện và nội dung câu hỏi bằng tiếng Việt.
- Mọi lời gọi LLM dùng structured output (JSON schema), parse lỗi thì retry có backoff.
- Gọi song song có giới hạn (semaphore) và cache theo hash đầu vào.
- Ghi log mỗi lời gọi: node, model, token, thời gian, số vòng sửa.
- Không commit API key. Không dùng dữ liệu mẫu trong BM-01 như dữ liệu thật.

### Definition of done

Upload một đề cương thật → duyệt ma trận → sinh và thẩm định → xuất đúng BM-01 và Word câu hỏi, các bảng cộng đúng, tổng tỉ lệ 100%, mọi test pass.
