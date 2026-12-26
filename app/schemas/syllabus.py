"""Syllabus schemas matching SPEC.md."""

from typing import List, Optional
from pydantic import Field
from app.schemas.common import BaseSchema


class CLO(BaseSchema):
    """Chuẩn đầu ra học phần (Course Learning Outcome)."""
    id: str = Field(..., description="Mã định danh CLO (e.g., CLO1, CLO2)")
    noi_dung: str = Field(..., description="Nội dung nguyên văn của CLO trích từ đề cương")


class ModuleSource(BaseSchema):
    """Module học phần được khởi tạo từ chương đề cương (SPEC N17)."""
    id: str = Field(..., description="Mã định danh module (e.g., M1, M2)")
    ten: str = Field(..., description="Tên module hoặc tên chương")
    so_tiet: int = Field(..., ge=1, description="Số tiết giảng dạy của module")
    clo_ids: List[str] = Field(default_factory=list, description="Danh sách mã CLO liên quan")
    noi_dung: str = Field(default="", description="Tóm tắt nội dung kiến thức của module")
    ma_kien_thuc: str = Field(..., description="Mã kiến thức dùng tạo mã câu hỏi (e.g., C1, C2)")
    nguon_chuong: List[str] = Field(default_factory=list, description="Truy vết tên chương gốc trong đề cương")


class Syllabus(BaseSchema):
    """Thông tin đề cương chi tiết được trích xuất và chuẩn hóa."""
    ten_hoc_phan: str = Field(..., description="Tên học phần")
    ma_hoc_phan: str = Field(..., description="Mã học phần")
    so_tin_chi: int = Field(..., ge=1, le=10, description="Số tín chỉ của học phần")
    doi_tuong: Optional[str] = Field(default=None, description="Đối tượng đào tạo (e.g., Đại học chính quy)")
    hinh_thuc_thi: Optional[str] = Field(default=None, description="Hình thức thi ghi trong đề cương")
    thoi_gian_thi_phut: Optional[int] = Field(default=None, ge=15, le=300, description="Thời gian thi nếu đề cương ghi rõ")
    clos: List[CLO] = Field(default_factory=list, description="Danh sách các CLO của học phần")
    modules: List[ModuleSource] = Field(default_factory=list, description="Danh sách các module khởi tạo từ chương")
    warnings: List[str] = Field(default_factory=list, description="Cảnh báo khi parse (trường bị thiếu hoặc cần xác nhận)")
    is_confirmed: Optional[bool] = Field(default=None, description="Trạng thái xác nhận đề cương")

