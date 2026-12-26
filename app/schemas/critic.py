"""Critic and quality evaluation report schemas matching SPEC.md."""

from typing import List, Optional
from pydantic import BaseModel, ConfigDict, Field
from app.schemas.common import BaseSchema

_ALIAS_SERIALIZE_CONFIG = ConfigDict(
    populate_by_name=True,
    serialize_by_alias=True,
    validate_assignment=True,
    str_strip_whitespace=True,
)


class SubCriterionResult(BaseSchema):
    """Kết quả kiểm tra của một tiêu chí thẩm định."""
    model_config = _ALIAS_SERIALIZE_CONFIG

    pass_: bool = Field(..., alias="pass", description="Đạt tiêu chí hay không")
    ly_do: str = Field(default="", description="Lý do chi tiết nếu không đạt hoặc ghi chú đánh giá")


class DuplicateEvaluation(BaseSchema):
    """Kết quả thẩm định chống trùng lặp câu hỏi."""
    model_config = _ALIAS_SERIALIZE_CONFIG

    pass_: bool = Field(..., alias="pass", description="Đạt tiêu chí không trùng lặp")
    cau_gan_nhat: Optional[str] = Field(default=None, description="Mã câu hỏi gần nhất bị nghi trùng lặp")
    do_tuong_dong: float = Field(default=0.0, ge=0.0, le=1.0, description="Điểm tương đồng cosine (0.0 đến 1.0)")
    ly_do: str = Field(default="", description="Giải thích chi tiết")


class BloomEvaluation(BaseSchema):
    """Kết quả thẩm định mức độ nhận thức Bloom thực tế."""
    model_config = _ALIAS_SERIALIZE_CONFIG

    pass_: bool = Field(..., alias="pass", description="Khớp mức Bloom thiết kế")
    bloom_du_doan: str = Field(..., description="Mức Bloom thực tế do Critic phân loại")
    ly_do: str = Field(default="", description="Lý do phân loại nhận thức")


class CriticReport(BaseSchema):
    """Báo cáo thẩm định chất lượng toàn diện của một câu hỏi (SPEC lines 113-119)."""
    model_config = _ALIAS_SERIALIZE_CONFIG
    dap_an_hop_ly: SubCriterionResult = Field(..., description="Thẩm định độc lập: solver có giải ra đúng đáp án không")
    khong_trung: DuplicateEvaluation = Field(..., description="Kiểm tra tương đồng cosine với ngân hàng và mẻ sinh")
    dung_bloom: BloomEvaluation = Field(..., description="Kiểm tra mức độ nhận thức thực tế so với nhãn thiết kế")
    cau_truc: SubCriterionResult = Field(
        default_factory=lambda: SubCriterionResult(pass_=True, ly_do="Cấu trúc hợp lệ"),
        description="Kiểm tra cấu trúc kỹ thuật bằng code (phương án, điểm, hướng dẫn chấm)"
    )
    so_vong_sua: int = Field(default=0, ge=0, le=5, description="Số vòng auto-repair đã thực hiện")
    
    @property
    def is_all_passed(self) -> bool:
        """Đạt tất cả 4 tiêu chuẩn chất lượng."""
        return (
            self.dap_an_hop_ly.pass_ and
            self.khong_trung.pass_ and
            self.dung_bloom.pass_ and
            self.cau_truc.pass_
        )


# =========================================================================
# Gemini Structured Output Schemas (OpenAPI-compatible, không dùng gt/lt)
# =========================================================================

class SolverLLMOutput(BaseModel):
    """Schema JSON cho IndependentSolver khi gọi Gemini Structured Output."""
    dap_an_giai_duoc: str = Field(..., description="Chữ cái đáp án A, B, C hoặc D mà solver tự giải được")
    ly_giai: str = Field(..., description="Giải thích ngắn gọn lý do chọn đáp án")


class EssaySolverLLMOutput(BaseModel):
    """Schema JSON cho IndependentSolver khi thẩm định câu Tự luận / Vấn đáp."""
    dat_yeu_cau: bool = Field(..., description="True nếu đề bài rõ ràng, đủ dữ kiện và hướng dẫn chấm khớp thang điểm")
    ly_giai: str = Field(..., description="Nhận xét chi tiết về đề bài và tính hợp lý của hướng dẫn chấm")


class BloomLLMOutput(BaseModel):
    """Schema JSON cho BloomEvaluator khi đánh giá 1 câu hỏi."""
    bloom_du_doan: str = Field(..., description="Một trong 6 mức: nho, hieu, van_dung, phan_tich, danh_gia, sang_tao")
    ly_do: str = Field(..., description="Lý do phân loại mức độ nhận thức")


class BloomBatchItemLLMOutput(BaseModel):
    """Một mục đánh giá Bloom trong batch."""
    id: str = Field(..., description="Mã câu hỏi cần đánh giá")
    bloom_du_doan: str = Field(..., description="Một trong 6 mức: nho, hieu, van_dung, phan_tich, danh_gia, sang_tao")
    ly_do: str = Field(..., description="Lý do phân loại nhận thức")


class BloomBatchLLMOutput(BaseModel):
    """Schema JSON cho BloomEvaluator khi đánh giá nhiều câu hỏi trong 1 batch."""
    items: List[BloomBatchItemLLMOutput] = Field(default_factory=list)


class RepairOptionLLMOutput(BaseModel):
    """Phương án trắc nghiệm dùng cho AutoRepairer LLM response_schema."""
    key: str
    text: str


class RepairRubricItemLLMOutput(BaseModel):
    """Ý hướng dẫn chấm tự luận/vấn đáp dùng cho AutoRepairer LLM response_schema."""
    y: int
    noi_dung: str
    diem: float


class RepairLLMOutput(BaseModel):
    """Schema JSON cho AutoRepairer khi sửa câu hỏi qua Gemini Structured Output."""
    noi_dung: Optional[str] = None
    phuong_an: Optional[List[RepairOptionLLMOutput]] = None
    dap_an_dung: Optional[str] = None
    giai_thich: Optional[str] = None
    co_dinh: Optional[List[str]] = None
    diem: Optional[float] = None
    huong_dan_cham: Optional[List[RepairRubricItemLLMOutput]] = None

