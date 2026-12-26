"""Pydantic schemas for optional Material RAG (Prompt 06, SPEC N9, N19)."""

from datetime import datetime
from enum import Enum
from typing import Any, Dict, List, Optional
from pydantic import Field
from app.schemas.common import BaseSchema


class MaterialFileType(str, Enum):
    PDF = "pdf"
    DOCX = "docx"
    PPTX = "pptx"


class MaterialChunk(BaseSchema):
    """Một đoạn trích xuất từ tài liệu học phần."""
    id: Optional[int] = Field(default=None, description="ID trong CSDL")
    material_id: Optional[int] = Field(default=None, description="ID tài liệu gốc")
    chunk_id: str = Field(..., description="Mã định danh chunk duy nhất (e.g. SLIDE_05_CHUNK_1)")
    file_name: str = Field(..., description="Tên tệp gốc")
    page_or_slide: str = Field(..., description="Vị trí trang hoặc số slide (e.g. Trang 12 hoặc Slide 8)")
    text: str = Field(..., description="Nội dung trích xuất của đoạn")
    module_id: Optional[str] = Field(default=None, description="Mã module liên kết (nếu xác định được)")
    clo_ids: List[str] = Field(default_factory=list, description="Danh sách CLO liên quan")
    needs_review: bool = Field(default=False, description="Đánh dấu cần người dùng rà soát thủ công do độ tin cậy thấp")
    chunk_hash: str = Field(..., description="Mã băm SHA-256 của đoạn văn bản")


class MaterialInfo(BaseSchema):
    """Thông tin tổng quan về tài liệu đã tải lên."""
    id: int = Field(..., description="ID tài liệu")
    course_id: int = Field(..., description="ID học phần liên kết")
    file_name: str = Field(..., description="Tên tệp")
    file_type: MaterialFileType = Field(..., description="Định dạng tệp (pdf, docx, pptx)")
    file_size_bytes: int = Field(..., description="Kích thước tệp (bytes)")
    file_hash: str = Field(..., description="Mã băm SHA-256 toàn bộ file")
    total_chunks: int = Field(default=0, description="Tổng số đoạn đã trích xuất")
    embedding_status: str = Field(default="bm25_fallback", description="Trạng thái embedding/FAISS: faiss | bm25_fallback")
    created_at: Optional[datetime] = Field(default=None, description="Thời điểm tải lên")


class RetrievalQuery(BaseSchema):
    """Truy vấn tìm kiếm ngữ liệu cho việc sinh câu hỏi."""
    module_id: Optional[str] = Field(default=None, description="Lọc theo mã module")
    clo_ids: Optional[List[str]] = Field(default=None, description="Lọc theo danh sách CLO")
    query: str = Field(default="", description="Từ khóa hoặc nội dung yêu cầu sinh câu hỏi")
    top_k: int = Field(default=3, ge=1, le=10, description="Số lượng đoạn trích xuất tối đa")


class RetrievalResult(BaseSchema):
    """Kết quả tra cứu ngữ liệu phục vụ sinh câu hỏi (SPEC N9)."""
    context: str = Field(..., description="Văn bản ngữ liệu tổng hợp đưa vào prompt sinh câu hỏi")
    source_refs: List[str] = Field(default_factory=list, description="Danh sách nguồn tham chiếu (e.g. ['giao_trinh.pdf: Trang 12', 'de_cuong'])")
    has_material: bool = Field(..., description="True nếu tìm thấy tài liệu thực tế, False nếu fallback về đề cương chi tiết")
    retrieval_mode: str = Field(default="bm25", description="Chế độ truy xuất: faiss | bm25 | syllabus_fallback")
    chunks: List[MaterialChunk] = Field(default_factory=list, description="Danh sách các chunk chi tiết đã được chọn lọc")


class UpdateChunkMappingRequest(BaseSchema):
    """Payload gán lại module/CLO và gỡ cờ needs_review cho chunk tài liệu."""
    module_id: Optional[str] = None
    clo_ids: List[str] = Field(default_factory=list)

