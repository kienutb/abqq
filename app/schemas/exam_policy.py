"""Exam Policy schemas matching SPEC.md."""

from enum import Enum
from typing import Dict, List, Optional
from pydantic import Field
from app.schemas.common import BaseSchema, ProvenanceSource


class ExamFormat(str, Enum):
    """Hình thức thi được hỗ trợ trong AQBB (SPEC Điều 9 QĐ-1059)."""
    TRAC_NGHIEM = "trac_nghiem"
    TU_LUAN = "tu_luan"
    TN_KET_HOP_TL = "tn_ket_hop_tl"
    VAN_DAP = "van_dap"


class MCQExamConfig(BaseSchema):
    """Cấu hình chi tiết cho phần thi trắc nghiệm."""
    so_cau_moi_de: int = Field(default=40, ge=1, le=200, description="Số câu trắc nghiệm cho 1 đề thi")
    diem_tong: float = Field(default=10.0, ge=0.5, le=10.0, description="Tổng điểm phần trắc nghiệm")


class EssayExamConfig(BaseSchema):
    """Cấu hình chi tiết cho phần thi tự luận."""
    so_cau_moi_de: int = Field(default=5, ge=1, le=20, description="Số câu tự luận cho 1 đề thi")
    diem_moi_cau: float = Field(default=2.0, gt=0, le=10.0, description="Điểm mặc định cho mỗi câu tự luận")


class OralExamConfig(BaseSchema):
    """Cấu hình chi tiết cho hình thức thi vấn đáp."""
    chuan_bi_phut: int = Field(default=15, ge=5, le=60, description="Thời gian chuẩn bị cho mỗi thí sinh (phút)")
    tra_loi_phut: int = Field(default=10, ge=5, le=30, description="Thời gian trả lời cho mỗi thí sinh (phút)")
    so_cau_moi_phieu: int = Field(default=2, ge=1, le=10, description="Số câu hỏi trên một phiếu thi vấn đáp")


class BankScaleConfig(BaseSchema):
    """Quy mô ngân hàng tối thiểu hoặc đề xuất."""
    trac_nghiem: int = Field(default=0, ge=0, description="Tổng số câu trắc nghiệm trong ngân hàng")
    tu_luan: int = Field(default=0, ge=0, description="Tổng số câu tự luận trong ngân hàng")
    van_dap: int = Field(default=0, ge=0, description="Tổng số câu vấn đáp trong ngân hàng")


class ExamConfig(BaseSchema):
    """Chính sách đề thi và quy mô ngân hàng do hệ thống đề xuất và giảng viên xác nhận."""
    hinh_thuc: ExamFormat = Field(..., description="Hình thức thi chính thức được lựa chọn")
    thoi_gian_lam_bai_phut: Optional[int] = Field(default=60, ge=10, le=300, description="Thời gian làm bài thi (phút)")
    thang_diem: float = Field(default=10.0, description="Thang điểm chuẩn của bài thi")
    
    # Cấu hình cụ thể theo hình thức
    trac_nghiem: Optional[MCQExamConfig] = Field(default=None, description="Cấu hình phần trắc nghiệm")
    tu_luan: Optional[EssayExamConfig] = Field(default=None, description="Cấu hình phần tự luận")
    van_dap: Optional[OralExamConfig] = Field(default=None, description="Cấu hình hình thức vấn đáp")
    
    # Quy mô ngân hàng
    quy_mo_ngan_hang: BankScaleConfig = Field(default_factory=BankScaleConfig, description="Quy mô số câu cho toàn bộ ngân hàng")
    
    tai_lieu_duoc_su_dung: Optional[str] = Field(default="Không được sử dụng tài liệu", description="Quy định sử dụng tài liệu trong phòng thi (SPEC N13)")
    nguon: Dict[str, ProvenanceSource] = Field(default_factory=dict, description="Truy vết nguồn gốc từng giá trị đề xuất (qd1059, mau_truong, gia_dinh, nguoi_dung)")
    ly_do_ngoai_le: Optional[str] = Field(default=None, description="Lý do ngoại lệ nếu quy mô ngân hàng dưới mức tối thiểu theo QĐ-1059 (Điều 25.5)")
    is_confirmed: bool = Field(default=False, description="Giảng viên đã xác nhận chính sách thi hay chưa")
    warnings: List[str] = Field(default_factory=list, description="Các cảnh báo quy chế (Điều 10 Khác, Điều 9.2 nhiều hình thức)")

