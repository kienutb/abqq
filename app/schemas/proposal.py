"""EditProposal schemas matching SPEC N18, N19, N23."""

from datetime import datetime
from enum import Enum
from typing import Any, Dict, List, Optional
from pydantic import AliasChoices, Field
from app.schemas.common import BaseSchema


class ProposalScope(str, Enum):
    """Phạm vi tác động của đề xuất chỉnh sửa."""
    MA_TRAN = "ma_tran"
    NGAN_HANG = "ngan_hang"
    CA_HAI = "ca_hai"


class ProposalStatus(str, Enum):
    """Trạng thái phê duyệt của đề xuất chỉnh sửa."""
    PENDING = "pending"
    APPLIED = "applied"
    REJECTED = "rejected"
    UNDONE = "undone"


class ToolAction(BaseSchema):
    """Một hành động công cụ được Agent gọi trong đề xuất."""
    tool: str = Field(..., description="Tên công cụ (e.g., move_between_cells, update_question)")
    args: Dict[str, Any] = Field(default_factory=dict, description="Tham số đầu vào của công cụ")


class QuestionDiff(BaseSchema):
    """So sánh phiên bản trước và sau của một câu hỏi bị chỉnh sửa."""
    ma: str = Field(..., description="Mã định danh câu hỏi")
    truoc: Dict[str, Any] = Field(default_factory=dict, description="Thuộc tính cũ trước khi sửa")
    sau: Dict[str, Any] = Field(default_factory=dict, description="Thuộc tính mới sau khi sửa")


class ProposalDiff(BaseSchema):
    """Tổng hợp khác biệt trước/sau của toàn bộ đề xuất."""
    ma_tran: List[Dict[str, Any]] = Field(default_factory=list, description="Danh sách ô ma trận bị thay đổi")
    cau_hoi: List[QuestionDiff] = Field(default_factory=list, description="Danh sách câu hỏi bị sửa hoặc sinh mới")


class ProposalCriticSummary(BaseSchema):
    """Tóm tắt kết quả critic cho các câu bị tác động."""
    dat: int = Field(default=0, ge=0, description="Số câu đạt chuẩn critic")
    khong_dat: int = Field(default=0, ge=0, description="Số câu không đạt")


class EditProposal(BaseSchema):
    """Bản đề xuất chỉnh sửa do AI Agent tạo ra sau lượt chạy Dry-run (SPEC lines 191-202)."""
    id: str = Field(..., description="Mã định danh duy nhất của proposal")
    course_id: Optional[int] = Field(default=None, description="ID học phần liên kết")
    lenh_goc: str = Field(..., description="Yêu cầu tự nhiên ban đầu của người dùng")
    pham_vi: ProposalScope = Field(..., description="Phạm vi thay đổi: ma_tran, ngan_hang, ca_hai")
    thao_tac: List[ToolAction] = Field(default_factory=list, description="Danh sách các lệnh công cụ dự kiến thực thi")
    diff: ProposalDiff = Field(default_factory=ProposalDiff, description="Bản so sánh dữ liệu trước và sau")
    canh_bao: List[str] = Field(default_factory=list, description="Các cảnh báo tác động (ví dụ thay đổi >10 câu, ma trận mất duyệt)")
    critic: ProposalCriticSummary = Field(default_factory=ProposalCriticSummary, description="Tóm tắt chất lượng critic các câu liên quan")
    requires_large_batch_confirm: bool = Field(default=False, description="True nếu tác động >= 10 câu hoặc có archive (SPEC N19)")
    affected_question_count: int = Field(default=0, ge=0, description="Số câu hỏi bị tác động")
    trang_thai: ProposalStatus = Field(default=ProposalStatus.PENDING, description="Trạng thái đề xuất")
    nguoi_dung: str = Field(default="system", description="Tên giảng viên hoặc tài khoản thực hiện")
    thoi_gian: datetime = Field(default_factory=datetime.utcnow, description="Thời điểm tạo đề xuất")
    applied_at: Optional[datetime] = Field(default=None, description="Thời điểm áp dụng phục vụ kiểm tra LIFO Undo")


class ApplyProposalRequest(BaseSchema):
    """Payload xác nhận áp dụng đề xuất (hỗ trợ xác nhận lớp 2 N19 và tự gắn giải trình BM-04)."""
    confirm_large_batch: bool = Field(default=False)
    revision_item_tt: Optional[int] = Field(
        default=None,
        ge=1,
        description="Số thứ tự mục góp ý BM-NHCHT-04 cần tự động gắn kết và điền giải trình sau khi áp dụng",
    )


class CreateProposalRequest(BaseSchema):
    """Yêu cầu tạo đề xuất chỉnh sửa sau lượt chạy mô phỏng Dry-run (hỗ trợ cả thao_tac và tool_actions)."""
    lenh_goc: str = Field(..., description="Câu lệnh tự nhiên ban đầu của người dùng hoặc agent")
    tool_actions: List[Dict[str, Any]] = Field(
        ...,
        validation_alias=AliasChoices("thao_tac", "tool_actions"),
        description="Danh sách các công cụ dự kiến thực thi",
    )

