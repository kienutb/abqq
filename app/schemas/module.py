"""Module management schemas and operation payloads (SPEC N17)."""

from typing import Dict, List, Optional
from pydantic import AliasChoices, Field, model_validator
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
    reallocate_hours_mode: str = Field(
        default="proportional",
        description="Chế độ chia lại số tiết: 'proportional' (mặc định theo tỷ lệ số tiết) hoặc 'manual'",
    )
    manual_hours: Optional[Dict[str, int]] = Field(
        default=None,
        description="Số tiết cộng thêm thủ công theo từng module_id khi reallocate_hours_mode='manual'",
    )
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


class ModuleSplitPart(BaseSchema):
    """Một phần đích khi tách module (>= 2 phần theo SPEC N17 & API_CONTRACT.md §3.4)."""
    ten: str = Field(..., min_length=1)
    so_tiet: int = Field(..., ge=1)
    clo_ids: List[str] = Field(..., min_length=1)
    noi_dung: str = Field(default="")


class ModuleSplitOp(BaseSchema):
    """Thao tác tách một module thành 2 hoặc nhiều module (tương thích cả parts[] và part1/part2 cũ)."""
    source_module_id: str = Field(
        ...,
        validation_alias=AliasChoices("source_module_id", "module_id"),
        description="Mã module nguồn cần tách",
    )
    parts: Optional[List[ModuleSplitPart]] = Field(
        default=None,
        description="Danh sách >= 2 phần module sau khi tách",
    )
    question_reassignments: Optional[Dict[str, str]] = Field(
        default=None,
        description="Ánh xạ câu hỏi (ma -> 'part_0'/'part_1'/... hoặc mã module đích)",
    )
    # Tương thích ngược payload 2 phần cũ
    part1_name: Optional[str] = None
    part1_hours: Optional[int] = Field(default=None, ge=1)
    part1_clos: Optional[List[str]] = None
    part1_content: str = ""
    part2_name: Optional[str] = None
    part2_hours: Optional[int] = Field(default=None, ge=1)
    part2_clos: Optional[List[str]] = None
    part2_content: str = ""

    @model_validator(mode="after")
    def _normalize_parts(self) -> "ModuleSplitOp":
        if self.parts is not None:
            if len(self.parts) < 2:
                raise ValueError("Tách module phải tạo ra ít nhất 2 phần (parts >= 2).")
            return self

        if self.part1_name and self.part1_hours and self.part1_clos and self.part2_name and self.part2_hours and self.part2_clos:
            self.parts = [
                ModuleSplitPart(
                    ten=self.part1_name,
                    so_tiet=self.part1_hours,
                    clo_ids=self.part1_clos,
                    noi_dung=self.part1_content or "",
                ),
                ModuleSplitPart(
                    ten=self.part2_name,
                    so_tiet=self.part2_hours,
                    clo_ids=self.part2_clos,
                    noi_dung=self.part2_content or "",
                ),
            ]
            return self

        raise ValueError("Cần cung cấp danh sách parts (>= 2 phần) hoặc đầy đủ thông tin part1 và part2.")


class ModuleMergeOp(BaseSchema):
    """Thao tác gộp 2 hoặc nhiều module thành một."""
    module_ids: List[str] = Field(..., min_length=2)
    merged_name: Optional[str] = Field(default=None, min_length=1)
    merged_noi_dung: Optional[str] = Field(default=None)
