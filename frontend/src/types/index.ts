/**
 * TypeScript interfaces mirroring AQBB backend Pydantic models.
 */

export type BloomLevel = 'nho' | 'hieu' | 'van_dung' | 'phan_tich' | 'danh_gia' | 'sang_tao';

export type ExamFormat = 'trac_nghiem' | 'tu_luan' | 'tn_ket_hop_tl' | 'van_dap';

export type QuestionType = 'trac_nghiem' | 'tu_luan' | 'van_dap';

export type QuestionStatus = 'draft' | 'repaired' | 'approved' | 'flagged' | 'archived';

export interface CLO {
  id: string;
  noi_dung: string;
}

export interface ModuleSource {
  id: string;
  ten: string;
  so_tiet: number;
  clo_ids: string[];
  noi_dung: string;
  ma_kien_thuc: string;
  nguon_chuong: string[];
}

export type ModuleItem = ModuleSource;
export type MatrixType = Matrix['matrix_type'];

export interface ExamConfig {
  hinh_thuc: ExamFormat;
  thoi_gian_lam_bai_phut: number | null;
  quy_mo_ngan_hang: Record<'trac_nghiem' | 'tu_luan' | 'van_dap', number>;
  nguon: Record<string, string>;
  is_confirmed: boolean;
}

export interface Syllabus {
  ten_hoc_phan: string;
  ma_hoc_phan: string;
  so_tin_chi: number;
  doi_tuong?: string;
  hinh_thuc_thi?: string;
  thoi_gian_thi_phut?: number;
  clos: CLO[];
  modules: ModuleSource[];
  warnings: string[];
}

export interface MatrixRow {
  module_id: string;
  clo_ids: string[];
  bloom: Record<BloomLevel, number>;
  tong: number;
  ti_le: number;
}

export interface Matrix {
  matrix_type: 'bank_matrix' | 'exam_matrix';
  tong_cau: number;
  rows: MatrixRow[];
  tong_cot: Record<string, number>;
  ti_le_tong: number;
  status: 'draft' | 'pending_review' | 'approved';
}

export interface Option {
  key: string;
  text: string;
}

export interface RubricItem {
  y: number;
  noi_dung: string;
  diem: number;
}

export interface Question {
  id: string;
  module_id: string;
  clo_ids: string[];
  bloom: BloomLevel;
  loai: QuestionType;
  noi_dung: string;
  phuong_an?: Option[];
  dap_an_dung?: string;
  co_dinh?: string[];
  loai_cau?: string;
  giai_thich?: string;
  diem?: number;
  huong_dan_cham?: RubricItem[];
  source_refs: string[];
  status: QuestionStatus;
  is_locked: boolean;
}

export interface LecturerInfo {
  ho_ten: string;
  hoc_ham_hoc_vi: string;
  don_vi: string;
}

export interface CouncilInfo {
  giang_vien_bien_soan: LecturerInfo[];
  chu_tich?: string;
  thu_ky?: string;
  uy_vien_phan_bien: string[];
  uy_vien: string[];
  so_quyet_dinh?: string;
  ngay_quyet_dinh?: string;
  ngay_nghiem_thu?: string;
  dia_diem?: string;
}

export interface ToolAction {
  tool: string;
  args: Record<string, any>;
}

export interface QuestionDiff {
  ma: string;
  truoc: Record<string, any>;
  sau: Record<string, any>;
}

export interface ProposalDiff {
  ma_tran: Array<{
    module_id: string;
    bloom: string;
    truoc: number;
    sau: number;
    thay_doi: string;
  }>;
  cau_hoi: QuestionDiff[];
}

export interface EditProposal {
  id: string;
  lenh_goc: string;
  pham_vi: 'ma_tran' | 'ngan_hang' | 'ca_hai';
  thao_tac: ToolAction[];
  diff: ProposalDiff;
  canh_bao: string[];
  critic: {
    dat: number;
    khong_dat: number;
  };
  trang_thai: 'pending' | 'applied' | 'rejected' | 'undone';
  nguoi_dung: string;
  thoi_gian: string;
}

export interface ChatMessageRequest {
  message: string;
  selected_question_mas?: string[];
  conversation_id?: string;
}

export interface ChatMessageResponse {
  reply: string;
  type: 'answer' | 'proposal' | 'clarification' | 'rejected' | 'undo';
  proposal?: EditProposal;
  tool_calls: ToolAction[];
  suggestions: string[];
  conversation_id: string;
}

export interface ChatHistoryItem {
  id: string;
  sender: 'user' | 'assistant';
  text: string;
  type: string;
  proposal?: EditProposal;
  timestamp: string;
}

export interface HealthCheckResponse {
  status: string;
  app: string;
  version: string;
  environment: string;
  components: {
    database: string;
    gemini_api_configured: boolean;
  };
}

