"""Matrix schemas matching SPEC N3, N4, N5, N6."""

from enum import Enum
from typing import Any, Dict, List, Optional
from pydantic import Field
from app.schemas.common import BaseSchema


class MatrixType(str, Enum):
    """Phân biệt hai loại ma trận (SPEC N3)."""
    BANK_MATRIX = "bank_matrix"  # Kế hoạch cho cả ngân hàng
    EXAM_MATRIX = "exam_matrix"  # Cấu trúc của một đề thi chuẩn


class MatrixStatus(str, Enum):
    """Trạng thái phê duyệt của ma trận."""
    DRAFT = "draft"
    PENDING_REVIEW = "pending_review"
    APPROVED = "approved"


class MatrixRow(BaseSchema):
    """Một hàng trong ma trận (tương ứng 1 Module)."""
    module_id: str = Field(..., description="Mã module (M1, M2...)")
    ten_module: str = Field(default="", description="Tên module hiển thị trong Mục 5 BM-01")
    ma_kien_thuc: str = Field(default="", description="Mã kiến thức (C1, C2...)")
    clo_ids: List[str] = Field(default_factory=list, description="Danh sách CLO liên quan")
    # Số câu tại 6 mức Bloom
    bloom: Dict[str, int] = Field(
        default_factory=lambda: {
            "nho": 0,
            "hieu": 0,
            "van_dung": 0,
            "phan_tich": 0,
            "danh_gia": 0,
            "sang_tao": 0,
        },
        description="Số lượng câu phân bổ theo 6 mức Bloom"
    )
    tong: int = Field(default=0, ge=0, description="Tổng số câu của hàng module (do code tính)")
    ti_le: float = Field(default=0.0, ge=0.0, le=100.0, description="Tỉ lệ % số câu của module so với tổng câu ma trận (do code tính)")


class Matrix(BaseSchema):
    """Đối tượng Ma trận hoàn chỉnh (SPEC N3, N4, N5)."""
    matrix_type: MatrixType = Field(..., description="Loại ma trận: bank_matrix hoặc exam_matrix")
    tong_cau: int = Field(default=0, ge=0, description="Tổng số câu của ma trận")
    rows: List[MatrixRow] = Field(default_factory=list, description="Danh sách các hàng module")
    # Tổng theo cột Bloom
    tong_cot: Dict[str, int] = Field(
        default_factory=lambda: {
            "nho": 0,
            "hieu": 0,
            "van_dung": 0,
            "phan_tich": 0,
            "danh_gia": 0,
            "sang_tao": 0,
            "tong": 0,
        },
        description="Tổng số câu theo từng cột mức Bloom và tổng cộng"
    )
    ti_le_tong: float = Field(default=100.0, description="Tổng các tỉ lệ % (phải bằng 100.0% theo SPEC N4)")
    status: MatrixStatus = Field(default=MatrixStatus.DRAFT, description="Trạng thái duyệt ma trận")


class BloomDistributionRequest(BaseSchema):
    """Payload cập nhật phân bổ tỉ lệ 6 mức Bloom."""
    bloom_distribution: Dict[str, float] = Field(..., description="Tỷ lệ phân bổ 6 mức Bloom, tổng = 1.0")


class RejectMatrixRequest(BaseSchema):
    """Payload từ chối ma trận kèm lý do."""
    reason: str = Field(default="Cần chỉnh sửa lại", description="Lý do từ chối ma trận")


class GenerateMatrixRequest(BaseSchema):
    """Payload tùy chọn khi sinh lại ma trận với phân bổ Bloom tùy chỉnh."""
    bloom_distribution: Optional[Dict[str, float]] = Field(
        default=None,
        description="Tỷ lệ phân bổ 6 mức Bloom tùy chọn (tổng = 1.0)",
    )


class SaveMatricesRequest(BaseSchema):
    """Payload lưu toàn bộ 2 ma trận (hỗ trợ cả chuẩn v2 {exam_matrix, bank_matrix} và legacy {exam_rows, bank_rows, approve})."""
    exam_matrix: Optional[Dict[str, Any]] = Field(default=None, description="Đối tượng exam_matrix đầy đủ theo API_CONTRACT")
    bank_matrix: Optional[Dict[str, Any]] = Field(default=None, description="Đối tượng bank_matrix đầy đủ theo API_CONTRACT")
    exam_rows: List[Dict[str, Any]] = Field(default_factory=list, description="Danh sách hàng exam_matrix (legacy)")
    bank_rows: List[Dict[str, Any]] = Field(default_factory=list, description="Danh sách hàng bank_matrix (legacy)")
    approve: bool = Field(default=False, description="Tự động kiểm tra ràng buộc và phê duyệt ma trận")

