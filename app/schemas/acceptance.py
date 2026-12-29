"""Acceptance workflow schemas (BM-NHCHT-02, BM-NHCHT-03, BM-NHCHT-04) matching docs/API_CONTRACT.md."""

from datetime import datetime
from enum import Enum
from typing import Any, Dict, List, Literal, Optional
from pydantic import Field
from app.schemas.common import BaseSchema


class ReviewVerdictBM02(str, Enum):
    DAT = "dat"
    DAT_CAN_CHINH_SUA = "dat_can_chinh_sua"
    KHONG_DAT = "khong_dat"


class MinutesConclusionBM03(str, Enum):
    NGHIEM_THU = "nghiem_thu"
    NGHIEM_THU_SAU_CHINH_SUA = "nghiem_thu_sau_chinh_sua"
    HUY_BO = "huy_bo"


class ReviewStatusBM02(str, Enum):
    DRAFT = "draft"
    SUBMITTED = "submitted"


class MinutesStatusBM03(str, Enum):
    DRAFT = "draft"
    FINALIZED = "finalized"


class RevisionApprovalStatusBM04(str, Enum):
    DRAFT = "draft"
    SUBMITTED = "submitted"
    APPROVED = "approved"


class CouncilReviewBM02(BaseSchema):
    """Phiếu nhận xét thành viên hội đồng (BM-NHCHT-02)."""
    id: int
    course_id: int
    reviewer_user_id: Optional[int] = None
    reviewer_name: str
    reviewer_unit: Optional[str] = None
    reviewer_role_label: str
    nhan_xet_2_1: str = ""
    nhan_xet_2_2: str = ""
    nhan_xet_2_3: str = ""
    nhan_xet_2_4: str = ""
    nhan_xet_2_5: str = ""
    diem_tc1: float = Field(..., ge=0.0, le=30.0)
    diem_tc2: float = Field(..., ge=0.0, le=30.0)
    diem_tc3: float = Field(..., ge=0.0, le=20.0)
    diem_tc4: float = Field(..., ge=0.0, le=10.0)
    diem_tc5: float = Field(..., ge=0.0, le=10.0)
    tong_diem: float = Field(..., ge=0.0, le=100.0)
    noi_dung_chinh_sua: str = ""
    danh_gia_chung: ReviewVerdictBM02
    ngay_ky: Optional[str] = None
    trang_thai: ReviewStatusBM02 = ReviewStatusBM02.DRAFT
    updated_at: datetime


class CouncilReviewCreateRequest(BaseSchema):
    """Payload tạo hoặc cập nhật phiếu nhận xét BM-NHCHT-02."""
    reviewer_name: Optional[str] = None
    reviewer_unit: Optional[str] = None
    reviewer_role_label: str = Field(default="Phản biện")
    nhan_xet_2_1: str = ""
    nhan_xet_2_2: str = ""
    nhan_xet_2_3: str = ""
    nhan_xet_2_4: str = ""
    nhan_xet_2_5: str = ""
    diem_tc1: float = Field(default=0.0, ge=0.0, le=30.0)
    diem_tc2: float = Field(default=0.0, ge=0.0, le=30.0)
    diem_tc3: float = Field(default=0.0, ge=0.0, le=20.0)
    diem_tc4: float = Field(default=0.0, ge=0.0, le=10.0)
    diem_tc5: float = Field(default=0.0, ge=0.0, le=10.0)
    noi_dung_chinh_sua: str = ""
    danh_gia_chung: ReviewVerdictBM02 = ReviewVerdictBM02.DAT
    ngay_ky: Optional[str] = None


class CouncilMinutesBM03(BaseSchema):
    """Biên bản họp Hội đồng nghiệm thu (BM-NHCHT-03)."""
    id: int
    course_id: int
    thoi_gian_hop: Optional[str] = None
    dia_diem: Optional[str] = None
    nhan_xet_6_1: str = ""
    nhan_xet_6_2: str = ""
    nhan_xet_6_3: str = ""
    nhan_xet_6_4: str = ""
    nhan_xet_6_5: str = ""
    diem_tb_tc1: float = Field(default=0.0, ge=0.0, le=30.0)
    diem_tb_tc2: float = Field(default=0.0, ge=0.0, le=30.0)
    diem_tb_tc3: float = Field(default=0.0, ge=0.0, le=20.0)
    diem_tb_tc4: float = Field(default=0.0, ge=0.0, le=10.0)
    diem_tb_tc5: float = Field(default=0.0, ge=0.0, le=10.0)
    tong_diem_tb: float = Field(default=0.0, ge=0.0, le=100.0)
    source_review_count: int = 0
    is_manual_override: bool = False
    override_reason: Optional[str] = None
    noi_dung_chinh_sua: str = ""
    ket_luan: MinutesConclusionBM03 = MinutesConclusionBM03.NGHIEM_THU
    ngay_ky: Optional[str] = None
    trang_thai: MinutesStatusBM03 = MinutesStatusBM03.DRAFT
    updated_at: datetime


class CouncilMinutesUpdateRequest(BaseSchema):
    """Payload cập nhật biên bản BM-NHCHT-03."""
    thoi_gian_hop: Optional[str] = None
    dia_diem: Optional[str] = None
    nhan_xet_6_1: Optional[str] = None
    nhan_xet_6_2: Optional[str] = None
    nhan_xet_6_3: Optional[str] = None
    nhan_xet_6_4: Optional[str] = None
    nhan_xet_6_5: Optional[str] = None
    diem_tb_tc1: Optional[float] = Field(default=None, ge=0.0, le=30.0)
    diem_tb_tc2: Optional[float] = Field(default=None, ge=0.0, le=30.0)
    diem_tb_tc3: Optional[float] = Field(default=None, ge=0.0, le=20.0)
    diem_tb_tc4: Optional[float] = Field(default=None, ge=0.0, le=10.0)
    diem_tb_tc5: Optional[float] = Field(default=None, ge=0.0, le=10.0)
    is_manual_override: Optional[bool] = None
    override_reason: Optional[str] = None
    noi_dung_chinh_sua: Optional[str] = None
    ket_luan: Optional[MinutesConclusionBM03] = None
    ngay_ky: Optional[str] = None


class RevisionItemBM04(BaseSchema):
    """Một mục góp ý và giải trình trong BM-NHCHT-04 (hỗ trợ liên kết câu hỏi & EditProposal)."""
    tt: int = Field(..., ge=1)
    y_kien_hoi_dong: str
    y_kien_giai_trinh: str = ""
    ghi_chu: str = ""
    related_question_mas: List[str] = Field(default_factory=list)
    linked_proposal_ids: List[str] = Field(default_factory=list)
    status: Literal["open", "in_progress", "resolved"] = "open"


class RevisionReportBM04(BaseSchema):
    """Báo cáo chỉnh sửa sau nghiệm thu (BM-NHCHT-04)."""
    id: int
    course_id: int
    items: List[RevisionItemBM04] = Field(default_factory=list)
    trang_thai_duyet: RevisionApprovalStatusBM04 = RevisionApprovalStatusBM04.DRAFT
    ngay_ky: Optional[str] = None
    updated_at: datetime


class RevisionReportUpdateRequest(BaseSchema):
    """Payload cập nhật BM-NHCHT-04."""
    items: List[RevisionItemBM04] = Field(default_factory=list)
    ngay_ky: Optional[str] = None


class LinkProposalToRevisionRequest(BaseSchema):
    """Gắn kết 1 EditProposal vào 1 dòng góp ý BM-NHCHT-04 và tự động điền giải trình."""
    item_tt: int = Field(..., ge=1)
    proposal_id: str = Field(..., min_length=1)
    auto_fill_explanation: bool = Field(default=True)


class N13CheckItem(BaseSchema):
    """Một tiêu chí kiểm tra theo Điều 24.2 QĐ-1059 (N13)."""
    code: str
    label: str
    passed: bool
    detail: str = ""


class ExportVerifyResponse(BaseSchema):
    """Phản hồi hậu kiểm xuất bản (SPEC N13)."""
    is_ready_for_release: bool
    n13_checks: List[N13CheckItem] = Field(default_factory=list)
    bm01_verification: Dict[str, Any] = Field(default_factory=dict)
    questions_verification: Dict[str, Any] = Field(default_factory=dict)
    missing_items: List[str] = Field(default_factory=list)


class FormParsePreviewResponse(BaseSchema):
    """Kết quả trích xuất tạm từ tệp biểu mẫu BM-02/03/04 tải lên (chưa lưu vào CSDL)."""
    form_type: str
    filename: str
    extraction_mode: str
    ai_used: bool = False
    data: Dict[str, Any] = Field(default_factory=dict)
    warnings: List[str] = Field(default_factory=list)


class FormAiAssistRequest(BaseSchema):
    """Yêu cầu AI hỗ trợ chỉnh sửa/hoàn thiện dữ liệu biểu mẫu BM-02/03/04 trước khi lưu."""
    form_type: Literal["bm02", "bm03", "bm04"]
    current_data: Dict[str, Any] = Field(default_factory=dict)
    instruction: str = Field(..., min_length=2, max_length=2000)


class FormAiAssistResponse(BaseSchema):
    """Phản hồi gợi ý chỉnh sửa biểu mẫu BM-02/03/04 từ AI (chưa lưu vào CSDL)."""
    form_type: str
    data: Dict[str, Any] = Field(default_factory=dict)
    ai_used: bool = True
    notes: List[str] = Field(default_factory=list)


class RevisionSnapshotSummary(BaseSchema):
    """Tóm tắt bản lưu dữ liệu trước chỉnh sửa hoặc đợt chỉnh sửa sau nghiệm thu."""
    id: int
    course_id: int
    snapshot_type: Literal["pre_revision", "revision_checkpoint"]
    revision_number: int = 0
    label: str
    summary: str = ""
    counts: Dict[str, int] = Field(default_factory=dict)
    diff_summary: Optional[Dict[str, Any]] = None
    diff_from_baseline: Optional[Dict[str, Any]] = None
    created_by: str = "system"
    created_at: datetime


class RevisionSnapshotDetail(RevisionSnapshotSummary):
    """Chi tiết bản lưu bao gồm toàn bộ dữ liệu gốc snapshot_data để xem/tải xuống."""
    snapshot_data: Dict[str, Any] = Field(default_factory=dict)


class RevisionOverviewResponse(BaseSchema):
    """Tổng quan dữ liệu trước chỉnh sửa, các đợt đã lưu và diff trực tiếp hiện tại."""
    pre_revision: Optional[RevisionSnapshotSummary] = None
    checkpoints: List[RevisionSnapshotSummary] = Field(default_factory=list)
    live_diff: Optional[Dict[str, Any]] = None
    current_counts: Dict[str, int] = Field(default_factory=dict)


class RevisionCheckpointCreateRequest(BaseSchema):
    """Payload lưu đợt chỉnh sửa hoặc chốt bản gốc trước chỉnh sửa."""
    label: Optional[str] = Field(default=None, max_length=255)
    summary: str = Field(default="", max_length=4000)


class RevisionRestoreResponse(BaseSchema):
    """Kết quả khôi phục dữ liệu từ 1 bản lưu chỉnh sửa."""
    restored_snapshot_id: int
    restored_label: str
    safety_snapshot_id: Optional[int] = None
    message: str


class RevisionQuestionItem(BaseSchema):
    """Một câu hỏi nằm trong bảng cần chỉnh sửa sau nghiệm thu."""
    ma: str
    module_id: str
    clo_ids: List[str] = Field(default_factory=list)
    bloom: str
    loai: str
    noi_dung: str
    phuong_an: Optional[List[Any]] = None
    dap_an_dung: Optional[str] = None
    co_dinh: Optional[List[str]] = None
    loai_cau: Optional[str] = None
    giai_thich: Optional[str] = None
    diem: Optional[float] = None
    huong_dan_cham: Optional[List[Dict[str, Any]]] = None
    status: str = "draft"
    is_locked: bool = False
    sources: List[str] = Field(default_factory=list)
    council_comments: List[str] = Field(default_factory=list)
    revision_item_tts: List[int] = Field(default_factory=list)
    is_manual: bool = False
    manual_reason: str = ""
    has_changed_vs_baseline: bool = False
    baseline_changes: List[Dict[str, Any]] = Field(default_factory=list)
    baseline_question: Optional[Dict[str, Any]] = None


class RevisionQuestionsListResponse(BaseSchema):
    """Danh sách câu hỏi cần chỉnh sửa (theo ý kiến hội đồng + câu tự chọn thêm)."""
    course_id: int
    total: int = 0
    modified_count: int = 0
    items: List[RevisionQuestionItem] = Field(default_factory=list)


class AddRevisionQuestionsRequest(BaseSchema):
    """Thêm 1 hoặc nhiều câu hỏi vào danh sách cần chỉnh sửa."""
    question_mas: List[str] = Field(..., min_length=1)
    reason: str = Field(default="", max_length=2000)


class QuestionAiSuggestRequest(BaseSchema):
    """Yêu cầu AI gợi ý chỉnh sửa một câu hỏi (không tự ghi CSDL)."""
    instruction: str = Field(..., min_length=2, max_length=2000)
    council_comments: List[str] = Field(default_factory=list)
    current_draft: Optional[Dict[str, Any]] = None


class QuestionAiSuggestResponse(BaseSchema):
    """Gợi ý chỉnh sửa câu hỏi từ AI (chưa lưu CSDL)."""
    question_ma: str
    suggested: Dict[str, Any] = Field(default_factory=dict)
    notes: List[str] = Field(default_factory=list)
    ai_used: bool = True


class RevisionUnlockRequest(BaseSchema):
    """Yêu cầu mở khóa câu hỏi thuộc diện chỉnh sửa sau nghiệm thu."""
    reason: str = Field(..., min_length=1, max_length=1000)


class RevisionUnlockResponse(BaseSchema):
    """Kết quả mở khóa câu hỏi phục vụ chỉnh sửa sau nghiệm thu."""
    ma: str
    is_locked: bool = False
    message: str


class RevisionFileDiffItem(BaseSchema):
    """Chi tiết 1 câu hỏi trong tệp tải lên khác với câu hỏi cũ trong ngân hàng."""
    ma: str
    match_by: Literal["ma", "exact_stem", "similar_stem"]
    is_locked: bool = False
    added_to_targets: bool = False
    already_in_revision_list: bool = False
    changes: List[Dict[str, Any]] = Field(default_factory=list)
    old_question: Dict[str, Any] = Field(default_factory=dict)
    file_question: Dict[str, Any] = Field(default_factory=dict)


class RevisionFileCompareResponse(BaseSchema):
    """Kết quả đối chiếu tệp câu hỏi & đáp án tải lên với ngân hàng câu hỏi hiện có."""
    filename: str
    total_in_file: int = 0
    matched_count: int = 0
    changed_count: int = 0
    unchanged_count: int = 0
    unmatched_count: int = 0
    added_target_mas: List[str] = Field(default_factory=list)
    already_in_list_mas: List[str] = Field(default_factory=list)
    changed_items: List[RevisionFileDiffItem] = Field(default_factory=list)
    unmatched_items: List[Dict[str, Any]] = Field(default_factory=list)
    warnings: List[str] = Field(default_factory=list)
