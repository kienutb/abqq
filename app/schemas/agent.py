"""Pydantic schemas for AI Edit Agent chat and interaction (Prompt 12, SPEC lines 160-202)."""

from datetime import datetime
from typing import Any, Dict, List, Optional
from pydantic import BaseModel, Field, model_validator

from app.schemas.proposal import EditProposal, ToolAction


class ChatMessageRequest(BaseModel):
    """Yêu cầu gửi tin nhắn đến Trợ lý AI Chỉnh sửa."""
    message: str = Field(..., description="Nội dung lệnh hoặc câu hỏi của giảng viên")
    agent_type: Optional[str] = Field(
        default="auto",
        description="Chỉ định Agent chuyên trách: 'matrix' (Trợ lý Ma trận), 'bank' (Trợ lý Ngân hàng câu hỏi), hoặc 'auto' (Tự động nhận diện)",
    )
    selected_question_mas: List[str] = Field(
        default_factory=list,
        description="Danh sách mã các câu hỏi đang được chọn trên bảng (ví dụ: ['C1-1-001', 'C1-1-002'])",
    )
    conversation_id: Optional[str] = Field(
        default=None,
        description="ID phiên hội thoại để duy trì ngữ cảnh",
    )


class ChatMessageResponse(BaseModel):
    """Phản hồi từ Trợ lý AI Chỉnh sửa."""
    reply: str = Field(..., description="Nội dung phản hồi thân thiện bằng tiếng Việt của trợ lý")
    type: str = Field(
        ...,
        description="Phân loại phản hồi: 'answer' | 'proposal' | 'clarification' | 'rejected' | 'undo'",
    )
    intent: Optional[str] = Field(
        default=None,
        description="Đồng bộ chuẩn API Contract v2 với type",
    )
    agent_type: str = Field(
        default="auto",
        description="Loại Agent chuyên trách đã xử lý ('matrix' hoặc 'bank')",
    )
    agent_title: Optional[str] = Field(
        default=None,
        description="Tên danh xưng hiển thị của Agent (e.g. 'Trợ lý AI Ma trận Đề thi')",
    )
    proposal: Optional[EditProposal] = Field(
        default=None,
        description="Bản đề xuất chỉnh sửa (EditProposal) nếu lệnh tạo ra thay đổi dữ liệu",
    )
    tool_calls: List[ToolAction] = Field(
        default_factory=list,
        description="Danh sách các công cụ mà agent đã sử dụng",
    )
    suggestions: List[str] = Field(
        default_factory=list,
        description="Các câu lệnh hoặc câu hỏi gợi ý tiếp theo cho người dùng",
    )
    conversation_id: str = Field(..., description="ID phiên hội thoại hiện tại")

    @model_validator(mode="after")
    def _sync_intent(self) -> "ChatMessageResponse":
        if not self.intent:
            object.__setattr__(self, "intent", self.type)
        return self


class ChatHistoryItem(BaseModel):
    """Bản ghi một lượt tin nhắn trong lịch sử trò chuyện."""
    id: str
    sender: str = Field(..., description="'user' hoặc 'assistant'")
    text: str
    type: str = Field(default="answer")
    intent: Optional[str] = Field(default=None, description="Đồng bộ chuẩn API Contract v2 với type")
    proposal: Optional[EditProposal] = None
    timestamp: datetime = Field(default_factory=datetime.utcnow)

    @model_validator(mode="after")
    def _sync_history_intent(self) -> "ChatHistoryItem":
        if not self.intent:
            object.__setattr__(self, "intent", self.type)
        return self

