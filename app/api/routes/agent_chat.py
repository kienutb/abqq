"""API routes for AI Edit Agent chat interaction (Prompt 12, SPEC lines 160-205)."""

from typing import Any, Dict, List, Optional
from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.schemas.agent import ChatHistoryItem, ChatMessageRequest, ChatMessageResponse
from app.services.agent.chat_service import get_conversation_history, process_chat_message
from app.services.agent.planner import build_compact_context

router = APIRouter(prefix="/api/v1/courses/{course_id}/agent", tags=["AI Edit Agent Chat"])


@router.post("/chat", response_model=ChatMessageResponse)
def agent_chat_endpoint(
    course_id: int,
    request: ChatMessageRequest,
    db: Session = Depends(get_db),
) -> ChatMessageResponse:
    """
    Gửi tin nhắn / câu lệnh đến Trợ lý AI Chỉnh sửa.
    Hỗ trợ truyền agent_type ('matrix', 'bank', hoặc 'auto').
    """
    return process_chat_message(
        course_id=course_id,
        request=request,
        db=db,
        user_id="giang_vien",
    )


@router.post("/matrix/chat", response_model=ChatMessageResponse)
def matrix_agent_chat_endpoint(
    course_id: int,
    request: ChatMessageRequest,
    db: Session = Depends(get_db),
) -> ChatMessageResponse:
    """
    Kênh tương tác trực tiếp với Trợ lý AI Chuyên gia Ma trận Đề thi & Ngân hàng (MatrixEditAgent).
    Chuyên trách tối ưu tỷ lệ Bloom, tăng giảm số câu, kiểm tra ràng buộc exam <= bank và module.
    """
    request.agent_type = "matrix"
    return process_chat_message(
        course_id=course_id,
        request=request,
        db=db,
        user_id="giang_vien",
    )


@router.post("/bank/chat", response_model=ChatMessageResponse)
def bank_agent_chat_endpoint(
    course_id: int,
    request: ChatMessageRequest,
    db: Session = Depends(get_db),
) -> ChatMessageResponse:
    """
    Kênh tương tác trực tiếp với Trợ lý AI Chuyên gia Ngân hàng câu hỏi & Thẩm định Critic (QuestionBankAgent).
    Chuyên trách sửa nội dung câu hỏi, đổi đáp án A-D, kiểm định Critic, phát hiện trùng lặp.
    """
    request.agent_type = "bank"
    return process_chat_message(
        course_id=course_id,
        request=request,
        db=db,
        user_id="giang_vien",
    )


@router.get("/agents", status_code=status.HTTP_200_OK)
def list_available_agents_endpoint(course_id: int) -> Dict[str, Any]:
    """Danh mục các Agent AI chuyên trách hỗ trợ giảng viên trong học phần."""
    matrix_prompts = [
        "Cân đối lại tỷ lệ Bloom 40-30-20-10",
        "Tăng 2 câu Vận dụng cho Module 1",
        "Kiểm tra ràng buộc giữa đề thi và ngân hàng",
        "Chuyển 1 câu từ M1-Nhớ sang M1-Hiểu",
        "Đặt tổng số câu đề thi thành 30 câu",
    ]
    bank_prompts = [
        "Sửa đáp án câu đang chọn thành B",
        "Kiểm tra các câu hỏi bị Critic gắn cờ hoặc lỗi",
        "Tìm các câu hỏi có nguy cơ trùng lặp > 75%",
        "Khóa bảo vệ các câu hỏi đã duyệt",
        "Lưu trữ câu hỏi bị lỗi",
    ]
    return {
        "course_id": course_id,
        "agents": [
            {
                "id": "matrix",
                "type": "matrix",
                "name": "Trợ lý AI Ma trận Đề thi",
                "role": "Chuyên gia Tối ưu & Cân đối Ma trận Đề thi & Ngân hàng",
                "description": "Cân đối tỷ lệ Bloom 6 mức, kiểm tra ràng buộc số câu đề thi <= ngân hàng, điều chỉnh số câu theo từng module.",
                "quick_commands": matrix_prompts,
                "sample_prompts": matrix_prompts,
            },
            {
                "id": "bank",
                "type": "bank",
                "name": "Trợ lý AI Ngân hàng câu hỏi",
                "role": "Chuyên gia Biên tập & Thẩm định Ngân hàng câu hỏi",
                "description": "Sửa nội dung và đáp án trắc nghiệm (A-D), kiểm định Critic 4 lớp, tìm câu trùng lặp, giải thích chi tiết, khóa bảo vệ.",
                "quick_commands": bank_prompts,
                "sample_prompts": bank_prompts,
            },
        ],
    }


@router.get("/history", response_model=List[ChatHistoryItem])
def get_chat_history_endpoint(
    course_id: int,
    conversation_id: str = Query(..., description="ID phiên hội thoại"),
) -> List[ChatHistoryItem]:
    """Lấy danh sách các tin nhắn trong phiên hội thoại chỉ định."""
    return get_conversation_history(conversation_id)


@router.get("/context", response_model=Dict[str, Any])
def get_agent_context_endpoint(
    course_id: int,
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    """Xem ngữ cảnh rút gọn (Compact Context) hiện tại của học phần mà Agent nhận được."""
    return build_compact_context(course_id=course_id, db=db)
