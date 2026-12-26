"""Pydantic schemas for Question Authoring and LLM generation."""

from typing import Dict, List, Optional
from pydantic import BaseModel, Field, field_validator
from app.schemas.common import BaseSchema, BloomLevel
from app.schemas.question import Option, RubricItem, QuestionType


class GeneratedMCQItem(BaseSchema):
    """Cấu trúc một câu hỏi trắc nghiệm do LLM sinh ra."""
    noi_dung: str = Field(..., description="Nội dung thân câu hỏi rõ ràng, không lộ đáp án")
    phuong_an: List[Option] = Field(..., description="Chính xác 4 phương án trả lời với key là A, B, C, D")
    dap_an_dung: str = Field(..., description="Chữ cái định danh đáp án đúng (A, B, C, hoặc D)")
    giai_thich: str = Field(..., description="Lời giải thích vì sao đáp án đúng và vì sao các phương án khác sai")
    co_dinh: Optional[List[str]] = Field(default=None, description="Danh sách các phương án cần cố định (ví dụ ['D'] nếu là 'Cả 3 phương án đều đúng') (SPEC N15)")
    clo_id: Optional[str] = Field(default=None, description="Mã chuẩn đầu ra (CLO) câu hỏi này đánh giá")

    @field_validator("dap_an_dung")
    @classmethod
    def validate_dap_an(cls, v: str) -> str:
        v_upper = v.strip().upper()
        if v_upper not in {"A", "B", "C", "D"}:
            raise ValueError(f"Đáp án đúng phải là một trong các chữ cái A, B, C, D (nhận được: {v})")
        return v_upper

    @field_validator("phuong_an")
    @classmethod
    def validate_options(cls, v: List[Option]) -> List[Option]:
        if len(v) != 4:
            raise ValueError(f"Câu trắc nghiệm phải có chính xác 4 phương án A, B, C, D (nhận được {len(v)} phương án)")
        keys = {opt.key.strip().upper() for opt in v}
        if keys != {"A", "B", "C", "D"}:
            raise ValueError(f"Các phương án phải có đầy đủ key A, B, C, D (nhận được {keys})")
        return v


class GeneratedMCQBatch(BaseSchema):
    """Danh sách các câu hỏi trắc nghiệm do LLM trả về trong một lượt gọi."""
    items: List[GeneratedMCQItem] = Field(default_factory=list, description="Danh sách câu trắc nghiệm sinh ra")


class GeneratedEssayItem(BaseSchema):
    """Cấu trúc một câu hỏi tự luận hoặc vấn đáp do LLM sinh ra."""
    noi_dung: str = Field(..., description="Nội dung đề bài rõ ràng, yêu cầu cụ thể")
    diem: float = Field(..., gt=0, description="Tổng điểm của câu hỏi")
    huong_dan_cham: List[RubricItem] = Field(..., description="Hướng dẫn chấm chi tiết kèm thang điểm cho từng ý (SPEC N16)")
    clo_id: Optional[str] = Field(default=None, description="Mã chuẩn đầu ra (CLO) câu hỏi này đánh giá")

    @field_validator("huong_dan_cham")
    @classmethod
    def validate_rubric(cls, v: List[RubricItem]) -> List[RubricItem]:
        if not v:
            raise ValueError("Câu tự luận/vấn đáp phải có ít nhất 1 ý hướng dẫn chấm.")
        return v


class GeneratedEssayBatch(BaseSchema):
    """Danh sách các câu hỏi tự luận/vấn đáp do LLM trả về trong một lượt gọi."""
    items: List[GeneratedEssayItem] = Field(default_factory=list, description="Danh sách câu tự luận/vấn đáp sinh ra")


class GeneratedEssayRubricLLMItem(BaseModel):
    """Mục hướng dẫn chấm tương thích OpenAPI schema của Gemini (không dùng gt=0)."""
    y: int
    noi_dung: str
    diem: float


class GeneratedEssayLLMItem(BaseModel):
    """Câu tự luận/vấn đáp dùng cho response_schema khi gọi Gemini Structured Output."""
    noi_dung: str
    diem: float
    huong_dan_cham: List[GeneratedEssayRubricLLMItem]
    clo_id: Optional[str] = None


class GeneratedEssayLLMBatch(BaseModel):
    """Danh sách câu tự luận/vấn đáp tương thích hoàn toàn với Gemini response_schema."""
    items: List[GeneratedEssayLLMItem] = Field(default_factory=list)


class GenerateCellRequest(BaseSchema):
    """Yêu cầu sinh câu hỏi cho một ô ma trận cụ thể."""
    module_id: str = Field(..., description="Mã module (M1, M2...)")
    bloom_level: str = Field(..., description="Mức Bloom (nho, hieu, van_dung, phan_tich, danh_gia, sang_tao hoặc 1..6)")
    count: Optional[int] = Field(default=None, description="Số câu cần sinh (mặc định lấy theo ô trong bank_matrix)")
    question_type: Optional[QuestionType] = Field(default=None, description="Loại câu (trac_nghiem, tu_luan, van_dap)")
    score_per_question: Optional[float] = Field(default=None, description="Điểm cho mỗi câu (đối với tự luận/vấn đáp)")
    source_mode: str = Field(default="auto", description="'auto' (kết hợp) hoặc 'materials_only' (chỉ từ tài liệu tải lên)")


class GenerateBankRequest(BaseSchema):
    """Yêu cầu sinh toàn bộ ngân hàng câu hỏi."""
    source_mode: str = Field(default="auto", description="'auto' (kết hợp) hoặc 'materials_only' (chỉ từ tài liệu tải lên)")
    archive_existing_drafts: bool = Field(default=False, description="Lưu trữ các câu draft/repaired/flagged chưa khóa trước khi sinh mới")
    run_critic: bool = Field(default=True, description="Tự động chạy thẩm định Critic Pipeline sau khi sinh")


class GenerateBankResponse(BaseSchema):
    """Kết quả phản hồi của tác vụ sinh câu hỏi."""
    course_id: int
    total_requested: int
    total_generated: int
    generated_count: int = 0
    cells_processed: int
    status_summary: Dict[str, int] = Field(default_factory=dict)
    warnings: List[str] = Field(default_factory=list)
    errors: List[str] = Field(default_factory=list)

