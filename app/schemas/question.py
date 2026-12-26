"""Question schemas matching SPEC N10, N11, N14, N15, N16."""

from enum import Enum
from typing import List, Optional
from pydantic import Field, field_validator, model_validator
from app.schemas.common import BaseSchema, BloomLevel
from app.schemas.critic import CriticReport


class QuestionType(str, Enum):
    """Loại câu hỏi thi."""
    TRAC_NGHIEM = "trac_nghiem"
    TU_LUAN = "tu_luan"
    VAN_DAP = "van_dap"


class QuestionStatus(str, Enum):
    """Vòng đời trạng thái câu hỏi (SPEC line 111 & ADR-004)."""
    DRAFT = "draft"
    REPAIRED = "repaired"
    APPROVED = "approved"
    FLAGGED = "flagged"
    ARCHIVED = "archived"


class Option(BaseSchema):
    """Phương án trả lời câu trắc nghiệm (A, B, C, D)."""
    key: str = Field(..., description="Chữ cái định danh phương án (A, B, C, D)")
    text: str = Field(..., description="Nội dung phương án")


class RubricItem(BaseSchema):
    """Ý hướng dẫn chấm và thang điểm cho câu tự luận/vấn đáp (SPEC N16)."""
    y: int = Field(..., ge=1, description="Số thứ tự ý chấm (Ý 1, Ý 2...)")
    noi_dung: str = Field(..., description="Nội dung yêu cầu cần đạt")
    diem: float = Field(..., gt=0, description="Điểm thành phần của ý")


class QuestionUpdate(BaseSchema):
    """Schema cho phép người dùng sửa trực tiếp câu hỏi (thân câu, phương án, đáp án, giải thích, bloom, điểm, hướng dẫn chấm)."""
    noi_dung: Optional[str] = Field(default=None, description="Thân nội dung câu hỏi")
    phuong_an: Optional[List[Option]] = Field(default=None, description="Danh sách các phương án A-D")
    dap_an_dung: Optional[str] = Field(default=None, description="Ký tự đáp án đúng (A, B, C, D)")
    giai_thich: Optional[str] = Field(default=None, description="Lời giải thích chi tiết")
    co_dinh: Optional[List[str]] = Field(default=None, description="Danh sách phương án cố định vị trí")
    loai_cau: Optional[str] = Field(default=None, description="Loại câu ghi trong mẫu Word nếu có")
    bloom: Optional[BloomLevel] = Field(default=None, description="Mức Bloom")
    clo_ids: Optional[List[str]] = Field(default=None, description="Danh sách CLO")
    diem: Optional[float] = Field(default=None, description="Điểm tối đa của câu hỏi")
    huong_dan_cham: Optional[List[RubricItem]] = Field(default=None, description="Hướng dẫn chấm rubric")
    status: Optional[QuestionStatus] = Field(default=None, description="Trạng thái câu hỏi")
    is_locked: Optional[bool] = Field(default=None, description="Khóa/mở khóa câu hỏi")


class Question(BaseSchema):
    """Mô hình câu hỏi thi chuẩn hóa trong AQBB."""
    id: str = Field(..., description="Mã câu hỏi bất biến theo mẫu C[m]-[bloom]-[seq] (e.g., C1-1-001) (SPEC N14)")
    ma: Optional[str] = Field(default=None, description="Alias mã câu hỏi đồng bộ với id")
    module_id: str = Field(..., description="Mã module liên kết (M1, M2...)")
    clo_ids: List[str] = Field(default_factory=list, description="Danh sách CLO câu hỏi đáp ứng (thuộc module)")
    bloom: BloomLevel = Field(..., description="Mức Bloom thiết kế của câu hỏi")
    loai: QuestionType = Field(..., description="Loại câu hỏi (trac_nghiem, tu_luan, van_dap)")
    noi_dung: str = Field(..., description="Thân nội dung câu hỏi")
    
    # Trường dành cho trắc nghiệm
    phuong_an: Optional[List[Option]] = Field(default=None, description="Danh sách 4 phương án A-D đối với trắc nghiệm")
    dap_an_dung: Optional[str] = Field(default=None, description="Ký tự đáp án đúng (e.g., A, B, C, D)")
    co_dinh: Optional[List[str]] = Field(default=None, description="Danh sách phương án cần cố định vị trí khi xáo trộn đề (SPEC N15)")
    loai_cau: Optional[str] = Field(default=None, description="Loại câu ghi trong mẫu Word nếu có")
    giai_thich: Optional[str] = Field(default=None, description="Lời giải thích chi tiết đáp án")
    
    # Trường dành cho tự luận / vấn đáp
    diem: Optional[float] = Field(default=None, description="Điểm tối đa của câu hỏi")
    huong_dan_cham: Optional[List[RubricItem]] = Field(default=None, description="Danh sách các ý hướng dẫn chấm kèm điểm từng ý")
    
    # Quản lý nguồn & trạng thái
    source_refs: List[str] = Field(default_factory=lambda: ["de_cuong"], description="Nguồn trích xuất (tài liệu hoặc de_cuong) (SPEC N9)")
    needs_regen: bool = Field(default=False, description="Đánh dấu cần sinh lại sau khi sửa module (SPEC N17)")
    status: QuestionStatus = Field(default=QuestionStatus.DRAFT, description="Trạng thái phê duyệt")
    is_locked: bool = Field(default=False, description="Câu hỏi đã khóa, không được tự ý sửa hoặc xóa bởi AI (SPEC N21)")
    critic: Optional[CriticReport] = Field(default=None, description="Báo cáo thẩm định chất lượng gần nhất")

    @field_validator("id")
    @classmethod
    def validate_question_id_format(cls, v: str) -> str:
        """Đảm bảo mã câu hỏi theo đúng mẫu C[m]-[bloom]-[seq]."""
        parts = v.split("-")
        if len(parts) != 3 or not parts[0].startswith("C") or not parts[1].isdigit() or not parts[2].isdigit():
            raise ValueError(f"Mã câu hỏi không đúng định dạng chuẩn C[m]-[bloom]-[seq]: {v}")
        return v

    @model_validator(mode="after")
    def _sync_ma_with_id(self) -> "Question":
        if not self.ma:
            object.__setattr__(self, "ma", self.id)
        return self


class ReassignModuleRequest(BaseSchema):
    """Payload chuyển câu hỏi sang module khác (giữ mã bất biến N14)."""
    new_module_id: str
    new_clo_ids: List[str] = Field(default_factory=list)


class DuplicatePair(BaseSchema):
    """Cặp câu hỏi nghi ngờ trùng lặp."""
    ma_a: str
    ma_b: str
    similarity: float


class DuplicatesResponse(BaseSchema):
    """Danh sách cặp câu hỏi trùng lặp."""
    pairs: List[DuplicatePair] = Field(default_factory=list)

