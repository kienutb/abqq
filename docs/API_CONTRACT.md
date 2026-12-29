# AQBB v2 API Contract (Backend ↔ Codex Frontend)

> **Phiên bản hợp đồng:** `2.0.0` (26/12/2026)  
> **Base URL:** `http://127.0.0.1:9000/api/v1` (Vite dev proxy `/api` → `AQBB_API_TARGET || VITE_API_TARGET` mặc định `http://127.0.0.1:9000`, giữ tương thích `cff9f33`)  
> **Nguồn sự thật máy đọc được:** `docs/openapi.json` (sẽ được xuất tự động ở cuối Wave 0).  
> **Nguyên tắc Contract-First:** Antigravity không tự đổi endpoint/payload ngầm; mọi thay đổi sau Wave 0 phải cập nhật đồng thời `docs/openapi.json`, file này và gửi Delta Handoff Note cho Codex (`feat/codex/ui-v2`).

---

## 1. Quy ước Chung, Xác thực & Envelope Lỗi

### 1.1. Xác thực & Phân quyền Đa vai trò (RBAC)
- Vai trò hệ thống (`UserRole`):
  - `giang_vien`: Giảng viên biên soạn/cập nhật ngân hàng câu hỏi thi.
  - `hoi_dong`: Thành viên hội đồng nghiệm thu (phản biện, thư ký, chủ tịch, ủy viên).
  - `admin`: Quản trị viên hệ thống (quản lý tài khoản, phân công học phần, backup/restore, mở khóa đặc biệt).
- Vai trò cấp học phần (`CourseRole` trong `course_members`):
  - `chu_tri` | `bien_soan` | `chu_tich` | `phan_bien` | `thu_ky` | `uy_vien`.
- Cơ chế token:
  - Hỗ trợ đồng thời **`HttpOnly` cookie** (`aqbb_session`) **và** header `Authorization: Bearer <jwt>`.
  - Khi trình duyệt gửi request ghi (`POST`/`PUT`/`PATCH`/`DELETE`) bằng cookie, backend kiểm tra header **`X-CSRF-Token`** khớp cookie `aqbb_csrf` (khi gửi qua Bearer token thì miễn CSRF).
  - Codex frontend sử dụng `credentials: 'include'` + tự động đính `X-CSRF-Token` đọc từ cookie `aqbb_csrf` cho mọi request ghi.

### 1.2. Error Envelope Thống nhất
Mọi lỗi (`AQBBException`, `RequestValidationError` 422, `HTTPException` 401/403/404/409, lỗi 500) **bắt buộc** trả về cùng một cấu trúc:

```json
{
  "error": {
    "code": "QUESTION_LOCKED",
    "message": "Câu hỏi đã bị khóa, không thể chỉnh sửa hoặc lưu trữ.",
    "details": { "question_ma": "C1-1-001" }
  },
  "correlation_id": "7f3c9b72-1234-4a56-89ab-0c1d2e3f4a5b"
}
```

Các mã lỗi chuẩn Frontend phải xử lý rõ: `UNAUTHORIZED` (401 → chuyển `/login`), `FORBIDDEN` (403), `CSRF_INVALID` (403), `NOT_FOUND` (404), `COURSE_CONFLICT` (409), `QUESTION_LOCKED` (409), `MATRIX_INVALID` (400/422), `LARGE_BATCH_CONFIRM_REQUIRED` (409 → hiện hộp thoại xác nhận lớp 2 theo N19), `BACKUP_TAMPERED` (400), `EMPTY_DOCUMENT_TEXT` (400), `LLM_UNAVAILABLE` (503).

### 1.3. Quy ước Kiểu dữ liệu & Ngôn ngữ
- Mọi timestamp ở định dạng ISO-8601 UTC (`2026-12-26T05:30:00Z`), hiển thị UI theo múi giờ địa phương (`vi-VN`).
- `BloomLevel`: `"nho" | "hieu" | "van_dung" | "phan_tich" | "danh_gia" | "sang_tao"`.
- `ExamFormat`: `"trac_nghiem" | "tu_luan" | "tn_ket_hop_tl" | "van_dap"`.
- `QuestionType`: `"trac_nghiem" | "tu_luan" | "van_dap"`.
- `QuestionStatus`: `"draft" | "repaired" | "approved" | "flagged" | "archived"`.
- `MatrixStatus`: `"draft" | "pending_review" | "approved"`.
- `ProvenanceSource`: `"qd1059" | "mau_truong" | "gia_dinh" | "nguoi_dung"`.
- `ProposalStatus`: `"pending" | "applied" | "rejected" | "undone"`.
- `ReviewVerdictBM02`: `"dat" | "dat_can_chinh_sua" | "khong_dat"`.
- `MinutesConclusionBM03`: `"nghiem_thu" | "nghiem_thu_sau_chinh_sua" | "huy_bo"`.
- Cột `"Loại câu"` (`loai_cau`) trong `Mau_TracNghiem.docx` mặc định `""` (để trống theo Q-001).

---

## 2. Schemas Cốt lõi (TypeScript Mirror)

```ts
export interface ApiErrorEnvelope {
  error: { code: string; message: string; details?: Record<string, unknown> };
  correlation_id: string;
}

export interface User {
  id: number;
  username: string;
  full_name: string;
  email: string | null;
  don_vi: string | null;
  hoc_ham_hoc_vi: string | null;
  role: 'giang_vien' | 'hoi_dong' | 'admin';
  is_active: boolean;
  is_demo: boolean;
}

export interface CourseMember {
  id: number;
  course_id: number;
  user_id: number;
  username: string;
  full_name: string;
  don_vi: string | null;
  hoc_ham_hoc_vi: string | null;
  course_role: 'chu_tri' | 'bien_soan' | 'chu_tich' | 'phan_bien' | 'thu_ky' | 'uy_vien';
}

export interface CLO {
  id: string;
  noi_dung: string; // nguyên văn từ đề cương
}

export interface ModuleItem {
  id: string; // "M1", "M2"...
  ten: string;
  so_tiet: number;
  clo_ids: string[];
  noi_dung: string;
  ma_kien_thuc: string; // "C1", "C2"... không tái sử dụng mã đã xóa
  nguon_chuong: string[]; // truy vết chương gốc (N17)
}

export interface Syllabus {
  ten_hoc_phan: string;
  ma_hoc_phan: string;
  so_tin_chi: number;
  doi_tuong: string | null;
  hinh_thuc_thi: string | null;      // ĐÃ SỬA: lưu DB đầy đủ
  thoi_gian_thi_phut: number | null; // ĐÃ SỬA: lưu DB đầy đủ
  clos: CLO[];
  modules: ModuleItem[];
  warnings: string[];
  is_confirmed?: boolean;
}

export interface ExamConfig {
  hinh_thuc: 'trac_nghiem' | 'tu_luan' | 'tn_ket_hop_tl' | 'van_dap';
  thoi_gian_lam_bai_phut: number | null;
  van_dap: { chuan_bi_phut: number; tra_loi_phut: number; so_cau_moi_phieu: number } | null;
  thang_diem: number;
  trac_nghiem: { so_cau_moi_de: number; diem_tong: number } | null;
  tu_luan: { so_cau_moi_de: number; diem_moi_cau: number } | null;
  quy_mo_ngan_hang: { trac_nghiem: number; tu_luan: number; van_dap: number };
  tai_lieu_duoc_su_dung: string | null; // N13 / Điều 24.2
  nguon: Record<string, 'qd1059' | 'mau_truong' | 'gia_dinh' | 'nguoi_dung'>;
  ly_do_ngoai_le: string | null; // Điều 25.5
  is_confirmed?: boolean;
}

export interface MatrixRow {
  module_id: string;
  ten_module: string; // BẮT BUỘC trả về để Mục 5 hiển thị tên module thật
  ma_kien_thuc: string;
  clo_ids: string[];
  bloom: Record<'nho' | 'hieu' | 'van_dung' | 'phan_tich' | 'danh_gia' | 'sang_tao', number>;
  tong: number;
  ti_le: number;
}

export interface Matrix {
  matrix_type: 'exam_matrix' | 'bank_matrix';
  tong_cau: number;
  status: 'draft' | 'pending_review' | 'approved';
  rows: MatrixRow[];
  tong_cot: Record<'nho' | 'hieu' | 'van_dung' | 'phan_tich' | 'danh_gia' | 'sang_tao' | 'tong', number>;
}

export interface CriticReport {
  dap_an_hop_ly: { pass: boolean; ly_do: string }; // ĐÃ CHUẨN HÓA serialize_by_alias=True
  khong_trung: { pass: boolean; cau_gan_nhat: string | null; do_tuong_dong: number };
  dung_bloom: { pass: boolean; bloom_du_doan: string; ly_do: string };
  cau_truc: { pass: boolean; ly_do: string };
  so_vong_sua: number;
}

export interface Question {
  id: string; // alias của ma ("C1-1-001")
  ma: string;
  module_id: string;
  clo_ids: string[];
  bloom: 'nho' | 'hieu' | 'van_dung' | 'phan_tich' | 'danh_gia' | 'sang_tao';
  loai: 'trac_nghiem' | 'tu_luan' | 'van_dap';
  noi_dung: string;
  phuong_an: Array<{ key: 'A' | 'B' | 'C' | 'D'; text: string }> | null;
  dap_an_dung: 'A' | 'B' | 'C' | 'D' | null;
  giai_thich: string | null;
  co_dinh: string[];
  loai_cau: string | null; // mặc định "" khi xuất Word (Q-001)
  diem: number | null;
  huong_dan_cham: Array<{ y: number; noi_dung: string; diem: number }> | null;
  source_refs: string[];
  needs_regen: boolean; // cờ đánh dấu khi sửa module (N17)
  status: 'draft' | 'repaired' | 'approved' | 'flagged' | 'archived';
  is_locked: boolean;
  critic: CriticReport | null; // luôn populate ở cả /bank/questions và /questions
}

export interface CouncilPerson {
  ho_ten: string;
  hoc_ham_hoc_vi: string | null;
  don_vi: string | null;
}

export interface CouncilInfo {
  giang_vien_bien_soan: CouncilPerson[]; // rỗng [] nếu chưa nhập (N8 — cấm bịa dữ liệu)
  chu_tich: CouncilPerson | null;
  thu_ky: CouncilPerson | null;
  uy_vien_phan_bien: CouncilPerson[];
  uy_vien: CouncilPerson[];
  so_quyet_dinh: string | null;
  ngay_quyet_dinh: string | null; // YYYY-MM-DD
  ngay_nghiem_thu: string | null; // YYYY-MM-DD
  dia_diem: string | null;
}

export interface CouncilReviewBM02 {
  id: number;
  course_id: number;
  reviewer_user_id: number | null;
  reviewer_name: string;
  reviewer_unit: string | null;
  reviewer_role_label: string; // "Chủ tịch" | "Phản biện" | "Ủy viên" | "Thư ký"
  nhan_xet_2_1: string;
  nhan_xet_2_2: string;
  nhan_xet_2_3: string;
  nhan_xet_2_4: string;
  nhan_xet_2_5: string;
  diem_tc1: number; // 0..30
  diem_tc2: number; // 0..30
  diem_tc3: number; // 0..20
  diem_tc4: number; // 0..10
  diem_tc5: number; // 0..10
  tong_diem: number; // Backend tính (N5)
  noi_dung_chinh_sua: string;
  danh_gia_chung: 'dat' | 'dat_can_chinh_sua' | 'khong_dat';
  ngay_ky: string | null;
  trang_thai: 'draft' | 'submitted';
  updated_at: string;
}

export interface CouncilMinutesBM03 {
  id: number;
  course_id: number;
  thoi_gian_hop: string | null;
  dia_diem: string | null;
  nhan_xet_6_1: string;
  nhan_xet_6_2: string;
  nhan_xet_6_3: string;
  nhan_xet_6_4: string;
  nhan_xet_6_5: string;
  diem_tb_tc1: number; // Backend TB cộng từ BM-02 đã nộp (0..30)
  diem_tb_tc2: number; // 0..30
  diem_tb_tc3: number; // 0..20
  diem_tb_tc4: number; // 0..10
  diem_tb_tc5: number; // 0..10
  tong_diem_tb: number; // Backend tính (N5)
  source_review_count: number;
  is_manual_override: boolean;
  override_reason: string | null;
  noi_dung_chinh_sua: string;
  ket_luan: 'nghiem_thu' | 'nghiem_thu_sau_chinh_sua' | 'huy_bo';
  ngay_ky: string | null;
  trang_thai: 'draft' | 'finalized';
  updated_at: string;
}

export interface RevisionItemBM04 {
  tt: number;
  y_kien_hoi_dong: string;
  y_kien_giai_trinh: string;
  ghi_chu: string;
}

export interface RevisionReportBM04 {
  id: number;
  course_id: number;
  items: RevisionItemBM04[];
  trang_thai_duyet: 'draft' | 'submitted' | 'approved';
  ngay_ky: string | null;
  updated_at: string;
}

export interface EditProposal {
  id: string;
  course_id: number;
  lenh_goc: string;
  pham_vi: 'ma_tran' | 'ngan_hang' | 'ca_hai';
  thao_tac: Array<{ tool: string; args: Record<string, unknown> }>;
  diff: {
    ma_tran: Array<{
      matrix_type: 'exam_matrix' | 'bank_matrix';
      module_id: string;
      bloom: string;
      truoc: number;
      sau: number;
      thay_doi: number;
    }>;
    cau_hoi: Array<{
      ma: string;
      truoc: Partial<Question> | null;
      sau: Partial<Question> | null;
    }>;
  };
  canh_bao: string[];
  critic: { dat: number; khong_dat: number };
  requires_large_batch_confirm: boolean; // true nếu >=10 câu hoặc có archive (N19)
  affected_question_count: number;
  trang_thai: 'pending' | 'applied' | 'rejected' | 'undone';
  nguoi_dung: string;
  thoi_gian: string;
  applied_at: string | null; // dùng cho kiểm tra LIFO Undo
}
```

---

## 3. Bảng Endpoints Đầy đủ theo Phân hệ

Ký hiệu quyền: `ALL` = mọi user đã đăng nhập; `GV` = `giang_vien` được gán học phần; `HĐ` = `hoi_dong` được gán học phần; `ADMIN` = `admin`.

### 3.1. Xác thực & Người dùng (`auth.py`, `users.py`)
| Method | Path | Quyền | Request / Query | Response |
| :--- | :--- | :--- | :--- | :--- |
| `POST` | `/auth/login` | Public | `{ username, password }` | `{ user, access_token, csrf_token }` + set cookie |
| `POST` | `/auth/logout` | ALL | — | `{ status: "logged_out" }` + xóa cookie |
| `GET` | `/auth/me` | ALL | — | `{ user, csrf_token }` |
| `GET` | `/users` | ADMIN | `?role=&q=` | `User[]` |
| `POST` | `/users` | ADMIN | `{ username, password, full_name, email?, don_vi?, hoc_ham_hoc_vi?, role }` | `User` |
| `PUT` | `/users/{user_id}` | ADMIN | partial update + `is_active` / `reset_password?` | `User` |
| `GET` | `/courses/{course_id}/members` | GV/HĐ/ADMIN | — | `CourseMember[]` |
| `PUT` | `/courses/{course_id}/members` | GV(`chu_tri`)/ADMIN | `{ members: [{ user_id, course_role }] }` | `CourseMember[]` |

### 3.2. Health & Dashboard (`health.py`, `dashboard.py`)
| Method | Path | Quyền | Request / Query | Response |
| :--- | :--- | :--- | :--- | :--- |
| `GET` | `/api/v1/health` | Public | — | `{ status, app, version, environment, components: { database, gemini_api_configured, faiss_available } }` |
| `GET` | `/dashboard/stats` | ALL | — | `{ status, summary, courses[] }` (chỉ trả HP user được quyền truy cập; ADMIN thấy tất cả) |
| `GET` | `/dashboard/courses/{course_id}/state` | GV/HĐ/ADMIN | — | `{ course, syllabus, exam_policy, matrices, questions_stats, my_course_roles[] }` |
| `DELETE` | `/dashboard/courses/{course_id}` | ADMIN | `?confirm_code=MA_HP` | Soft-archive hoặc xóa hẳn có xác nhận mã HP |

### 3.3. Đề cương (`syllabus.py`)
| Method | Path | Quyền | Request / Query | Response |
| :--- | :--- | :--- | :--- | :--- |
| `POST` | `/syllabus/upload` | GV/ADMIN | Multipart `file` (PDF/DOCX), opt `bm01_file`, `bank_file`, `sync_bank_if_empty`, `replace_existing_bank`, `allow_overwrite` | `{ course_id, ma_hoc_phan, ten_hoc_phan, syllabus, file_info, bm01_import, bank_import }` |
| `POST` | `/syllabus/sample` | GV/ADMIN | Query `sample_name` (whitelist an toàn), opt multipart `bm01_file`, `bank_file` | Như `/upload` (gắn cờ `is_sample: true`) |
| `GET` | `/syllabus/{course_id}` | GV/HĐ/ADMIN | — | `Syllabus` |
| `PUT` | `/syllabus/{course_id}` | GV/ADMIN | `Syllabus` | `Syllabus` (validate module + invalidate ma trận nếu sửa) |
| `POST` | `/syllabus/{course_id}/confirm` | GV/ADMIN | — | `{ status: "confirmed", course_id, message }` |

### 3.4. Chính sách thi & Module N17 (`exam_policy.py`, `modules.py`)
| Method | Path | Quyền | Request / Query | Response |
| :--- | :--- | :--- | :--- | :--- |
| `GET` | `/courses/{course_id}/exam-policy/propose` | GV/HĐ/ADMIN | Query `?hinh_thuc=&thoi_gian_lam_bai_phut=` | `{ course_id, so_tin_chi, config: ExamConfig, warnings: string[] }` |
| `GET` | `/courses/{course_id}/exam-policy` | GV/HĐ/ADMIN | — | `ExamConfig` |
| `PUT` | `/courses/{course_id}/exam-policy` | GV/ADMIN | `ExamConfig` (validate Điều 10, N12, N13, Điều 25.5) | `ExamConfig` |
| `POST` | `/courses/{course_id}/exam-policy/confirm` | GV/ADMIN | — | `{ status: "confirmed", course_id, config: ExamConfig }` (luôn persist DB) |
| `GET` | `/courses/{course_id}/modules` | GV/HĐ/ADMIN | — | `ModuleItem[]` |
| `POST` | `/courses/{course_id}/modules/rename` | GV/ADMIN | `ModuleRenameOp` | `ModuleItem[]` |
| `POST` | `/courses/{course_id}/modules/add` | GV/ADMIN | `ModuleAddOp` | `ModuleItem[]` |
| `POST` | `/courses/{course_id}/modules/remove` | GV/ADMIN | `ModuleRemoveOp` (`question_action: block\|move\|archive`, `reallocate_hours_mode: proportional\|manual`) | `ModuleItem[]` |
| `POST` | `/courses/{course_id}/modules/split` | GV/ADMIN | `{ module_id, parts: [{ ten, so_tiet, clo_ids, noi_dung }...] }` (≥2 phần), `question_reassignments?` | `ModuleItem[]` |
| `POST` | `/courses/{course_id}/modules/merge` | GV/ADMIN | `{ module_ids: string[], merged_name?, merged_noi_dung? }` (tự chuyển câu hỏi & chunks) | `ModuleItem[]` |
| `POST` | `/courses/{course_id}/modules/validate` | GV/HĐ/ADMIN | — | `{ is_valid, errors[], warnings[], modules_count, clo_coverage_count }` |

### 3.5. Ma trận (`matrix.py`)
| Method | Path | Quyền | Request / Query | Response |
| :--- | :--- | :--- | :--- | :--- |
| `GET` | `/courses/{course_id}/matrix` | GV/HĐ/ADMIN | — | `{ course_id, bank_matrix, exam_matrix, bloom_distribution }` |
| `POST` | `/courses/{course_id}/matrix/generate` | GV/ADMIN | Body opt `{ bloom_distribution?: Record<BloomLevel, number> }` | `{ status, course_id, bank_matrix, exam_matrix, bloom_distribution }` |
| `PUT` | `/courses/{course_id}/matrix/bloom-distribution` | GV/ADMIN | `{ bloom_distribution }` (tổng = 1.0 ± 0.001) | `{ status, bloom_distribution, bank_matrix, exam_matrix }` |
| `PUT` | `/courses/{course_id}/matrix/cell` | GV/ADMIN | `{ matrix_type, module_id, bloom_level, value, auto_sync }` | `{ matrix, bank_matrix, exam_matrix, warnings[] }` |
| `POST` | `/courses/{course_id}/matrix/sync` | GV/ADMIN | `{ direction: "exam_to_bank" \| "bank_to_exam" }` | `{ bank_matrix, exam_matrix, message }` |
| `PUT` | `/courses/{course_id}/matrix/save` | GV/ADMIN | `{ exam_matrix, bank_matrix }` | `{ status, is_approved, exam_matrix, bank_matrix, warnings[] }` |
| `POST` | `/courses/{course_id}/matrix/submit-review` | GV/ADMIN | — | `{ status: "pending_review", message }` |
| `POST` | `/courses/{course_id}/matrix/approve` | HĐ/ADMIN | Body opt `{ exam_matrix, bank_matrix }` | `{ status: "approved", message }` |
| `POST` | `/courses/{course_id}/matrix/reject` | HĐ/ADMIN | Body `{ reason: string }` | `{ status: "draft", reason, message }` |
| `POST` | `/courses/{course_id}/matrix/upload-bm01` | GV/ADMIN | Multipart `file`, Form `sync_bank_if_empty` | `{ imported_exam_total, imported_bank_total, is_valid_constraints, warnings[], exam_matrix, bank_matrix, modules }` |

### 3.6. Tài liệu Tham khảo & Vector RAG (`material.py`)
| Method | Path | Quyền | Request / Query | Response |
| :--- | :--- | :--- | :--- | :--- |
| `POST` | `/courses/{course_id}/materials/upload` | GV/ADMIN | Multipart `file` (≤30MB) | `MaterialInfo` (kèm `embedding_status`: `faiss\|bm25_fallback`) |
| `GET` | `/courses/{course_id}/materials` | GV/HĐ/ADMIN | — | `MaterialInfo[]` |
| `DELETE` | `/courses/{course_id}/materials/{material_id}` | GV/ADMIN | — | `{ message, material_id }` |
| `GET` | `/courses/{course_id}/materials/{material_id}/chunks` | GV/HĐ/ADMIN | — | `MaterialChunk[]` |
| `PUT` | `/courses/{course_id}/materials/{material_id}/chunks/{chunk_id}` | GV/ADMIN | `{ module_id, clo_ids }` (gỡ `needs_review`) | `MaterialChunk` |
| `POST` | `/courses/{course_id}/materials/retrieve` | GV/HĐ/ADMIN | `{ module_id, clo_ids, query, top_k }` | `{ source_refs, has_material, retrieval_mode: "faiss"\|"bm25", chunks[] }` |

### 3.7. Sinh câu hỏi, Critic & Ngân hàng (`questions.py`, `critic.py`, `bank.py`)
| Method | Path | Quyền | Request / Query | Response |
| :--- | :--- | :--- | :--- | :--- |
| `GET` | `/courses/{course_id}/questions` | GV/HĐ/ADMIN | Query `module_id`, `bloom`, `status`, `loai` | `Question[]` (luôn kèm `critic`) |
| `GET` | `/courses/{course_id}/questions/progress` | GV/HĐ/ADMIN | — | `{ course_id, total_planned, total_actual_approved, completion_rate, rows[] }` |
| `GET` | `/courses/{course_id}/questions/duplicates` | GV/HĐ/ADMIN | Query `?threshold=0.85` | `{ pairs: [{ ma_a, ma_b, similarity }] }` |
| `POST` | `/courses/{course_id}/questions/generate-cell` | GV/ADMIN | `{ module_id, bloom_level, count, question_type?, score_per_question?, source_mode }` | `Question[]` (`status="draft"`) |
| `POST` | `/courses/{course_id}/questions/generate-bank` | GV/ADMIN | `{ source_mode: "auto"\|"materials_only", archive_existing_drafts?: bool, run_critic?: bool }` | `{ generated_count, status_summary, warnings[] }` (KHÔNG xóa vật lý, KHÔNG tự `approved` bỏ qua Critic) |
| `POST` | `/courses/{course_id}/questions/upload` | GV/ADMIN | Multipart `file` (≤30MB), Form `replace_existing` | `{ imported_count, skipped_count, warnings[] }` |
| `POST` | `/courses/{course_id}/questions/recalibrate-matrices` | GV/ADMIN | — | `{ exam_matrix, bank_matrix, message }` |
| `GET` | `/courses/{course_id}/critic/summary` | GV/HĐ/ADMIN | — | `{ total_questions, approved_count, flagged_count, draft_count, repaired_count, archived_count, criteria_failures: { dap_an_hop_ly, khong_trung, dung_bloom, cau_truc } }` |
| `POST` | `/courses/{course_id}/critic/run` | GV/ADMIN | Body opt `{ question_ids?: string[] }` (tự bỏ qua câu `is_locked=True` & `archived`) | `{ total_processed, approved_count, flagged_count, skipped_locked, details[] }` |
| `POST` | `/courses/{course_id}/critic/questions/{code}/manual-edit` | GV/ADMIN | Full MCQ / Essay / Oral fields | `Question` (re-run Critic) |
| `GET` | `/courses/{course_id}/bank/questions` | GV/HĐ/ADMIN | Query `query`, `module_id`, `bloom`, `status`, `loai`, `is_locked`, `page`, `page_size` | `{ course_id, total, page, page_size, items: Question[] }` |
| `GET` | `/courses/{course_id}/bank/questions/{code}` | GV/HĐ/ADMIN | — | `Question` |
| `PUT` | `/courses/{course_id}/bank/questions/{code}` | GV/ADMIN | Full update (kiểm tra `is_locked`, reset `approved -> repaired`, kiểm tra N10/N11/N15/N16) | `Question` |
| `POST` | `/courses/{course_id}/bank/questions/{code}/lock` | HĐ/ADMIN (hoặc GV `chu_tri`) | — | `Question` |
| `POST` | `/courses/{course_id}/bank/questions/{code}/unlock` | ADMIN (hoặc HĐ `chu_tich`) | Body `{ reason: string }` | `Question` |
| `POST` | `/courses/{course_id}/bank/questions/{code}/approve` | GV/HĐ/ADMIN | — (cảnh báo nếu chưa qua Critic pass) | `Question` |
| `POST` | `/courses/{course_id}/bank/questions/{code}/reject` | HĐ/ADMIN | Body `{ reason: string }` | `Question` |
| `POST` | `/courses/{course_id}/bank/questions/{code}/archive` | GV/ADMIN | — (chặn nếu `is_locked`) | `Question` |
| `POST` | `/courses/{course_id}/bank/questions/{code}/restore` | GV/ADMIN | — | `Question` |
| `POST` | `/courses/{course_id}/bank/questions/{code}/reassign-module` | GV/ADMIN | `{ new_module_id, new_clo_ids }` | `Question` (mã bất biến N14) |
| `GET` | `/courses/{course_id}/bank/actual-matrix` | GV/HĐ/ADMIN | — | `{ planned_total, actual_approved_total, completion_rate, rows[], col_totals, total_percent: 100.0 }` |
| `POST` | `/courses/{course_id}/bank/replenish` | GV/ADMIN | — | `{ cells_processed, total_approved_replenished, flagged_count }` |

*(Ghi chú: `PUT /questions/{id}` cũ sẽ được đồng bộ gọi chung service `bank.update_question` để chặn tuyệt đối vượt khóa `is_locked` và cấm set `status="approved"` trực tiếp.)*

### 3.8. Hội đồng & Hồ sơ Nghiệm thu BM-NHCHT-02 / 03 / 04 (`council.py`, `acceptance.py`)
| Method | Path | Quyền | Request / Query | Response |
| :--- | :--- | :--- | :--- | :--- |
| `GET` | `/courses/{course_id}/council` | GV/HĐ/ADMIN | — | `CouncilInfo` (trống nếu chưa nhập, KHÔNG bịa dữ liệu) |
| `PUT` | `/courses/{course_id}/council` | GV/ADMIN | `CouncilInfo` | `CouncilInfo` |
| `GET` | `/courses/{course_id}/acceptance/reviews` | GV/HĐ/ADMIN | — | `CouncilReviewBM02[]` |
| `POST` | `/courses/{course_id}/acceptance/reviews` | HĐ/ADMIN | Payload BM-02 (backend cộng `tong_diem`) | `CouncilReviewBM02` |
| `PUT` | `/courses/{course_id}/acceptance/reviews/{review_id}` | Tác giả HĐ/ADMIN | Payload BM-02 | `CouncilReviewBM02` |
| `POST` | `/courses/{course_id}/acceptance/reviews/{review_id}/submit` | Tác giả HĐ/ADMIN | — | `CouncilReviewBM02` (`trang_thai="submitted"`) |
| `GET` | `/courses/{course_id}/acceptance/minutes` | GV/HĐ/ADMIN | — | `CouncilMinutesBM03 \| null` |
| `POST` | `/courses/{course_id}/acceptance/minutes/compute-averages` | HĐ(`thu_ky`/`chu_tich`)/ADMIN | — | `CouncilMinutesBM03` (TB cộng từ BM-02 đã nộp) |
| `PUT` | `/courses/{course_id}/acceptance/minutes` | HĐ(`thu_ky`/`chu_tich`)/ADMIN | Payload BM-03 (+ `override_reason` nếu override) | `CouncilMinutesBM03` |
| `POST` | `/courses/{course_id}/acceptance/minutes/finalize` | HĐ(`chu_tich`)/ADMIN | — | `CouncilMinutesBM03` (`trang_thai="finalized"`) |
| `GET` | `/courses/{course_id}/acceptance/revision-report` | GV/HĐ/ADMIN | — | `RevisionReportBM04 \| null` |
| `POST` | `/courses/{course_id}/acceptance/revision-report/init-from-reviews` | GV/ADMIN | — | `RevisionReportBM04` (tổng hợp từ BM-02 Mục 4 + BM-03 Mục 8) |
| `PUT` | `/courses/{course_id}/acceptance/revision-report` | GV/ADMIN | `{ items: RevisionItemBM04[], ngay_ky? }` | `RevisionReportBM04` |
| `POST` | `/courses/{course_id}/acceptance/revision-report/approve` | HĐ(`chu_tich`)/ADMIN | — | `RevisionReportBM04` (`trang_thai_duyet="approved"`) |

### 3.9. Xuất bản Word (`docxtpl`), Hậu kiểm & Backup (`export.py`, `backup.py`)
| Method | Path | Quyền | Request / Query | Response |
| :--- | :--- | :--- | :--- | :--- |
| `POST` | `/courses/{course_id}/export/verify` | GV/HĐ/ADMIN | — | `{ is_ready_for_release, n13_checks[], bm01_verification, questions_verification, missing_items[] }` |
| `GET` | `/courses/{course_id}/export/bm01` | GV/HĐ/ADMIN | — | `.docx` (metadata `"Phan Trung Kiên"`) |
| `GET` | `/courses/{course_id}/export/bm02/{review_id}` | GV/HĐ/ADMIN | — | `.docx` Phiếu nhận xét BM-NHCHT-02 |
| `GET` | `/courses/{course_id}/export/bm03` | GV/HĐ/ADMIN | — | `.docx` Biên bản họp HĐ BM-NHCHT-03 |
| `GET` | `/courses/{course_id}/export/bm04` | GV/HĐ/ADMIN | — | `.docx` Báo cáo chỉnh sửa BM-NHCHT-04 |
| `GET` | `/courses/{course_id}/export/questions` | GV/HĐ/ADMIN | `?only_approved=true` | `.docx` / `.zip` (cột `"Loại câu"` trống theo Q-001) |
| `GET` | `/courses/{course_id}/export/module-bloom` | GV/HĐ/ADMIN | `?module_id=&bloom_level=&only_approved=true` | `.docx` (hoặc `.zip` nếu cả TN & TL) |
| `GET` | `/courses/{course_id}/export/modules-bloom-summary` | GV/HĐ/ADMIN | `?only_approved=true` | `{ cells[], zip_download_url }` |
| `GET` | `/courses/{course_id}/export/modules-bloom-zip` | GV/HĐ/ADMIN | `?only_approved=true` | `.zip` |
| `GET` | `/courses/{course_id}/export/acceptance-bundle` | GV/HĐ/ADMIN | `?only_approved=true` | `.zip` trọn bộ BM-01 + BM-02 + BM-03 + BM-04 + Câu hỏi |
| `GET` | `/courses/{course_id}/backup/export` | GV(`chu_tri`)/ADMIN | — | JSON Backup có `checksum_sha256` (gồm cả `proposals`, `audit_logs`, `materials`, `acceptance`) |
| `POST` | `/courses/backup/restore` | ADMIN | JSON Backup payload | `{ course_id, ma_hoc_phan, bank_version, message }` |

### 3.10. Trợ lý công đoạn, AI Edit Agent (LangGraph), Proposals & Nhật ký (`agent_chat.py`, `agent_proposals.py`, `audit.py`)

Các chế độ auto, matrix, bank giữ luồng EditProposal. POST /agent/chat nhận thêm agent_type theo công đoạn gồm syllabus, policy, materials, questions, critic, council, reviews, minutes, revision-report, export và audit. GET /agent/agents trả các hồ sơ tư vấn trong advisors. Các chế độ này chỉ tư vấn từ dữ liệu đã lưu, không gọi công cụ ghi. Mỗi hội thoại mới gắn với một người dùng, học phần và chế độ trợ lý. Phiên chỉnh sửa cũ dạng `conv_<uuid>` vẫn có thể tiếp tục trong học phần của người tạo. Lịch sử chat chỉ hiển thị tin nhắn của người dùng hiện tại. Lượt đầu bỏ conversation_id, lượt sau dùng ID máy chủ trả về. Lịch sử đề xuất vẫn chung theo học phần.

| Method | Path | Quyền | Request / Query | Response |
| :--- | :--- | :--- | :--- | :--- |
| `GET` | `/courses/{course_id}/agent/agents` | GV/HĐ/ADMIN | — | `{ agents: [{ id, name, description, quick_commands[] }], advisors: Record<string, {name, description, quick_commands}> }` |
| `POST` | `/courses/{course_id}/agent/chat` | GV/ADMIN | `{ message, conversation_id?, agent_type?: string, selected_question_mas?: string[] }` | `{ conversation_id, reply, intent, proposal: EditProposal \| null, suggestions: string[] }` |
| `POST` | `/courses/{course_id}/agent/matrix/chat` | GV/ADMIN | Như trên (ép lọc Prompt Injection) | Như trên |
| `POST` | `/courses/{course_id}/agent/bank/chat` | GV/ADMIN | Như trên (ép lọc Prompt Injection) | Như trên |
| `GET` | `/courses/{course_id}/agent/history` | GV/HĐ/ADMIN | `?conversation_id=` (cô lập theo `course_id`!) | `ChatHistoryItem[]` |
| `GET` | `/courses/{course_id}/proposals` | GV/HĐ/ADMIN | `?trang_thai=` | `EditProposal[]` (sắp xếp mới nhất trước) |
| `GET` | `/courses/{course_id}/proposals/{proposal_id}` | GV/HĐ/ADMIN | — | `EditProposal` |
| `POST` | `/courses/{course_id}/proposals/dry-run` | GV/ADMIN | `{ lenh_goc, thao_tac[] }` | `EditProposal` |
| `POST` | `/courses/{course_id}/proposals/{proposal_id}/apply` | GV/ADMIN | `{ confirm_large_batch?: bool, revision_item_tt?: number }` (N19) | `EditProposal` |
| `POST` | `/courses/{course_id}/proposals/{proposal_id}/reject` | GV/ADMIN | — | `EditProposal` |
| `POST` | `/courses/{course_id}/proposals/{proposal_id}/undo` | GV/ADMIN | — (chỉ hoàn tác LIFO theo `applied_at`) | `{ proposal_id, status: "undone", message }` |
| `GET` | `/courses/{course_id}/proposals/tools/metadata` | GV/HĐ/ADMIN | — | `ToolMetadata[]` |
| `GET` | `/courses/{course_id}/audit-logs` | GV/HĐ/ADMIN | `?entity_type=&page=&page_size=` | `{ total, page, page_size, items: AuditLogItem[] }` |

Khi gửi `revision_item_tt`, thao tác áp dụng và liên kết mục BM-04 dùng chung giao dịch cơ sở dữ liệu. Nếu mục không tồn tại, API trả 404 và đề xuất vẫn chờ xác nhận. Hoàn tác LIFO và cập nhật mục BM-04 liên quan cũng dùng chung giao dịch.

Nếu giá trị hiện tại không còn khớp với các trường câu hỏi trong `diff.cau_hoi[].truoc`, hoặc mã câu định tạo đã tồn tại, API áp dụng trả 409 `STALE_PROPOSAL`. Đề xuất vẫn ở trạng thái chờ để người dùng có thể hủy hoặc tạo bản xem trước mới. Với `set_cell` và `move_between_cells`, API cũng so sánh các ô đích và ô nguồn với dữ liệu lúc xem trước theo loại ma trận, mã module và mức Bloom. Thay đổi ô độc lập không làm mất hiệu lực đề xuất.

Khi bắt đầu áp dụng, hủy hoặc hoàn tác, nếu SQLite đang bận ghi thì API trả 409 `BANK_BUSY`. Nếu phiên bản hoặc trạng thái cần thiết thay đổi giữa bước đọc và ghi, API trả 409 `PROPOSAL_CONFLICT`. Tải lại trạng thái mới trước khi quyết định gửi lại. Lượt bị từ chối không tăng phiên bản và không ghi nhật ký thành công.
