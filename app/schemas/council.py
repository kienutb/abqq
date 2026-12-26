"""Council and Approval schemas matching BM-NHCHT-01 (SPEC N8)."""

from typing import List, Optional
from pydantic import Field
from app.schemas.common import BaseSchema


class CouncilPerson(BaseSchema):
    """Thông tin cá nhân trong hội đồng hoặc tổ biên soạn (docs/API_CONTRACT.md)."""
    ho_ten: str = Field(..., description="Họ và tên")
    hoc_ham_hoc_vi: Optional[str] = Field(default=None, description="Học hàm, học vị (e.g., TS., ThS., PGS.TS.)")
    don_vi: Optional[str] = Field(default=None, description="Bộ môn / Khoa công tác")


class LecturerInfo(BaseSchema):
    """Thông tin giảng viên biên soạn ngân hàng câu hỏi."""
    ho_ten: str = Field(..., description="Họ và tên giảng viên")
    hoc_ham_hoc_vi: str = Field(default="", description="Học hàm, học vị (e.g., TS., ThS., PGS.TS.)")
    don_vi: str = Field(default="", description="Bộ môn / Khoa công tác")


class CouncilMember(BaseSchema):
    """Thành viên hội đồng nghiệm thu ngân hàng câu hỏi."""
    vai_tro: str = Field(..., description="Chủ tịch, Thư ký, Ủy viên phản biện, Ủy viên")
    ho_ten: str = Field(..., description="Họ và tên thành viên")
    hoc_ham_hoc_vi: str = Field(default="", description="Học hàm, học vị")
    don_vi: str = Field(default="", description="Đơn vị công tác")


class CouncilInfo(BaseSchema):
    """Thông tin hội đồng nghiệm thu và quyết định phê duyệt (SPEC N8 & BM-01)."""
    giang_vien_bien_soan: List[LecturerInfo] = Field(default_factory=list, description="Danh sách giảng viên biên soạn")
    chu_tich: Optional[str] = Field(default=None, description="Họ tên Chủ tịch hội đồng")
    thu_ky: Optional[str] = Field(default=None, description="Họ tên Thư ký hội đồng")
    uy_vien_phan_bien: List[str] = Field(default_factory=list, description="Danh sách Ủy viên phản biện")
    uy_vien: List[str] = Field(default_factory=list, description="Danh sách các Ủy viên khác")
    
    so_quyet_dinh: Optional[str] = Field(default=None, description="Số quyết định thành lập hội đồng (e.g., 123/QĐ-ĐHT)")
    ngay_quyet_dinh: Optional[str] = Field(default=None, description="Ngày ký quyết định (e.g., 20/10/2026)")
    ngay_nghiem_thu: Optional[str] = Field(default=None, description="Ngày tổ chức họp nghiệm thu")
    dia_diem: Optional[str] = Field(default="Trường Đại học", description="Địa điểm tổ chức nghiệm thu")

