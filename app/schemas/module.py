"""Module management schemas and operation payloads (SPEC N17)."""

from typing import List, Optional
from pydantic import Field
from app.schemas.common import BaseSchema


class ModuleItem(BaseSchema):
    """Chi tiết một Module trong quy trình quản lý."""
    id: str = Field(..., description="Mã định danh module (e.g., M1, M2)")
    ten: str = Field(..., min_length=1, description="Tên module")
    so_tiet: int = Field(..., ge=1, description="Số tiết giảng dạy")
    clo_ids: List[str] = Field(default_factory=list, description="Danh sách CLO phụ trách")
    noi_dung: str = Field(default="", description="Tóm tắt nội dung")
    ma_kien_thuc: str = Field(..., description="Mã kiến thức (e.g., C1, C2) - không đổi khi sửa tên")
    nguon_chuong: List[str] = Field(default_factory=list, description="Truy vết tên chương gốc")


class ModuleRenameOp(BaseSchema):
    """Thao tác đổi tên module (chỉ đổi tên hiển thị, mã kiến thức giữ nguyên)."""
    module_id: str
    new_name: str = Field(..., min_length=1)


class ModuleAddOp(BaseSchema):
    """Thao tác thêm module mới."""
    ten: str = Field(..., min_length=1)
    so_tiet: int = Field(..., ge=1)
    clo_ids: List[str] = Field(..., min_length=1)
    noi_dung: str = Field(default="")
    preserve_existing_matrix: bool = Field(
        default=False,
        description="Giữ nguyên số liệu ô Bloom của các module hiện có trong ma trận thay vì phân bổ lại toàn bộ",
    )


class ModuleRemoveOp(BaseSchema):
    """Thao tác bớt module (chỉ khi module chưa có câu approved/locked trừ khi giảng viên xác nhận chuyển/lưu trữ)."""
    module_id: str
    reallocate_hours_to: Optional[List[str]] = Field(default=None, description="Danh sách module nhận số tiết chia lại")
    transfer_clos_to: Optional[str] = Field(
        default=None,
        description="Mã module nhận lại các CLO của module bị xóa để đảm bảo độ phủ CLO (SPEC N17)",
    )
    preserve_existing_matrix: bool = Field(
        default=False,
        description="Giữ nguyên số liệu ô Bloom của các module còn lại trong ma trận và chỉ tính lại tổng/tỷ lệ",
    )
    question_action: str = Field(
        default="block",
        description="Cách xử lý câu hỏi đang gắn với module: 'block' (mặc định chặn), 'move' (chuyển module), hoặc 'archive' (lưu trữ mềm)",
    )
    move_questions_to: Optional[str] = Field(
        default=None,
        description="Mã module đích nhận các câu hỏi khi question_action='move'",
    )
    confirm_unlock_questions: bool = Field(
        default=False,
        description="Xác nhận tường minh của giảng viên cho phép mở khóa các câu hỏi đang bị khóa thuộc module sắp xóa (SPEC N21)",
    )


class ModuleSplitOp(BaseSchema):
    """Thao tác tách một module thành 2 module."""
    source_module_id: str
    part1_name: str
    part1_hours: int = Field(..., ge=1)
    part1_clos: List[str] = Field(..., min_length=1)
    part1_content: str
    part2_name: str
    part2_hours: int = Field(..., ge=1)
    part2_clos: List[str] = Field(..., min_length=1)
    part2_content: str


class ModuleMergeOp(BaseSchema):
    """Thao tác gộp 2 hoặc nhiều module thành một."""
    module_ids: List[str] = Field(..., min_length=2)
    merged_name: str = Field(..., min_length=1)

