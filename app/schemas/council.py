"""Council and Approval schemas matching BM-NHCHT-01 (SPEC N8 & API_CONTRACT.md §2)."""

from typing import Any, List, Optional
from pydantic import Field, field_validator
from app.schemas.common import BaseSchema


class CouncilPerson(BaseSchema):
    """Thông tin cá nhân trong hội đồng hoặc tổ biên soạn (docs/API_CONTRACT.md)."""
    ho_ten: str = Field(..., min_length=1, description="Họ và tên")
    hoc_ham_hoc_vi: Optional[str] = Field(default=None, description="Học hàm, học vị (e.g., TS., ThS., PGS.TS.)")
    don_vi: Optional[str] = Field(default=None, description="Bộ môn / Khoa công tác")


class LecturerInfo(CouncilPerson):
    """Alias tương thích ngược cho thông tin giảng viên biên soạn."""
    hoc_ham_hoc_vi: Optional[str] = Field(default="", description="Học hàm, học vị (e.g., TS., ThS., PGS.TS.)")
    don_vi: Optional[str] = Field(default="", description="Bộ môn / Khoa công tác")


class CouncilMember(BaseSchema):
    """Thành viên hội đồng nghiệm thu ngân hàng câu hỏi."""
    vai_tro: str = Field(..., description="Chủ tịch, Thư ký, Ủy viên phản biện, Ủy viên")
    ho_ten: str = Field(..., description="Họ và tên thành viên")
    hoc_ham_hoc_vi: str = Field(default="", description="Học hàm, học vị")
    don_vi: str = Field(default="", description="Đơn vị công tác")


def _coerce_single_person(val: Any) -> Optional[CouncilPerson]:
    """Chuyển đổi dữ liệu chuỗi cũ hoặc dict sang CouncilPerson."""
    if val is None:
        return None
    if isinstance(val, CouncilPerson):
        return val
    if isinstance(val, dict):
        ho_ten = str(val.get("ho_ten") or "").strip()
        if not ho_ten:
            return None
        return CouncilPerson(
            ho_ten=ho_ten,
            hoc_ham_hoc_vi=val.get("hoc_ham_hoc_vi") or None,
            don_vi=val.get("don_vi") or None,
        )
    if isinstance(val, str):
        cleaned = val.strip()
        if not cleaned:
            return None
        return CouncilPerson(ho_ten=cleaned)
    return val


def _coerce_person_list(val: Any) -> List[CouncilPerson]:
    """Chuyển đổi danh sách chuỗi cũ hoặc dict sang List[CouncilPerson]."""
    if not val:
        return []
    if not isinstance(val, list):
        single = _coerce_single_person(val)
        return [single] if single is not None else []
    result: List[CouncilPerson] = []
    for item in val:
        person = _coerce_single_person(item)
        if person is not None:
            result.append(person)
    return result


class CouncilInfo(BaseSchema):
    """Thông tin hội đồng nghiệm thu và quyết định phê duyệt (SPEC N8 & BM-01)."""
    giang_vien_bien_soan: List[CouncilPerson] = Field(default_factory=list, description="Danh sách giảng viên biên soạn")
    chu_tich: Optional[CouncilPerson] = Field(default=None, description="Chủ tịch hội đồng")
    thu_ky: Optional[CouncilPerson] = Field(default=None, description="Thư ký hội đồng")
    uy_vien_phan_bien: List[CouncilPerson] = Field(default_factory=list, description="Danh sách Ủy viên phản biện")
    uy_vien: List[CouncilPerson] = Field(default_factory=list, description="Danh sách các Ủy viên khác")

    so_quyet_dinh: Optional[str] = Field(default=None, description="Số quyết định thành lập hội đồng (e.g., 123/QĐ-ĐHTB)")
    ngay_quyet_dinh: Optional[str] = Field(default=None, description="Ngày ký quyết định (YYYY-MM-DD hoặc DD/MM/YYYY)")
    ngay_nghiem_thu: Optional[str] = Field(default=None, description="Ngày tổ chức họp nghiệm thu")
    dia_diem: Optional[str] = Field(default=None, description="Địa điểm tổ chức nghiệm thu")

    @field_validator("chu_tich", "thu_ky", mode="before")
    @classmethod
    def _validate_single_person(cls, v: Any) -> Optional[CouncilPerson]:
        return _coerce_single_person(v)

    @field_validator("giang_vien_bien_soan", "uy_vien_phan_bien", "uy_vien", mode="before")
    @classmethod
    def _validate_person_list(cls, v: Any) -> List[CouncilPerson]:
        return _coerce_person_list(v)
