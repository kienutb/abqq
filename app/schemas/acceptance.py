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
