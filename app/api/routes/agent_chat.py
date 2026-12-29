"""API routes for AI Edit Agent chat interaction (LangGraph + SQLite history, SPEC N18-N25)."""

from typing import Any, Dict, List
from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.errors import EntityNotFoundException
from app.services.agent.advisors import ADVISORS
from app.core.security import require_course_role
from app.models.course import CourseModel
from app.models.user import UserModel
from app.schemas.agent import ChatHistoryItem, ChatMessageRequest, ChatMessageResponse
from app.services.agent.chat_service import get_conversation_history, process_chat_message_async
from app.services.agent.planner import build_compact_context

router = APIRouter(prefix="/api/v1/courses/{course_id}/agent", tags=["AI Edit Agent Chat"])


@router.post("/chat", response_model=ChatMessageResponse)
async def agent_chat_endpoint(
    course_id: int,
    request: ChatMessageRequest,
    current_user: UserModel = Depends(require_course_role("giang_vien", "admin")),
    db: Session = Depends(get_db),
) -> ChatMessageResponse:
    """Gửi tin nhắn / câu lệnh đến Trợ lý AI Chỉnh sửa (LangGraph StateGraph)."""
    return await process_chat_message_async(
        course_id=course_id,
        request=request,
        db=db,
        user_id=current_user.username,
    )


@router.post("/matrix/chat", response_model=ChatMessageResponse)
async def matrix_agent_chat_endpoint(
    course_id: int,
    request: ChatMessageRequest,
    current_user: UserModel = Depends(require_course_role("giang_vien", "admin")),
    db: Session = Depends(get_db),
) -> ChatMessageResponse:
    """Kênh tương tác trực tiếp với Trợ lý AI Ma trận Đề thi & Ngân hàng (MatrixEditAgent)."""
    request.agent_type = "matrix"
    return await process_chat_message_async(
        course_id=course_id,
        request=request,
        db=db,
        user_id=current_user.username,
    )


@router.post("/bank/chat", response_model=ChatMessageResponse)
async def bank_agent_chat_endpoint(
    course_id: int,
    request: ChatMessageRequest,
    current_user: UserModel = Depends(require_course_role("giang_vien", "admin")),
    db: Session = Depends(get_db),
) -> ChatMessageResponse:
    """Kênh tương tác trực tiếp với Trợ lý AI Ngân hàng câu hỏi & Critic (QuestionBankAgent)."""
    request.agent_type = "bank"
    return await process_chat_message_async(
        course_id=course_id,
        request=request,
        db=db,
        user_id=current_user.username,
    )


@router.get("/agents", status_code=status.HTTP_200_OK)
async def list_available_agents_endpoint(
    course_id: int,
    current_user: UserModel = Depends(require_course_role("giang_vien", "hoi_dong", "admin")),
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    """Danh mục các Agent AI chuyên trách hỗ trợ giảng viên trong học phần (API_CONTRACT.md §3.10)."""
    course = db.query(CourseModel).filter_by(id=course_id).first()
    if not course:
        raise EntityNotFoundException("Học phần", str(course_id))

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
        "advisors": {stage: {"name": name, "description": scope, "quick_commands": commands}
                     for stage, (name, scope, *commands) in ADVISORS.items()},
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
async def get_chat_history_endpoint(
    course_id: int,
    conversation_id: str = Query(..., description="ID phiên hội thoại"),
    current_user: UserModel = Depends(require_course_role("giang_vien", "hoi_dong", "admin")),
    db: Session = Depends(get_db),
) -> List[ChatHistoryItem]:
    """Lấy danh sách các tin nhắn trong phiên hội thoại chỉ định (cô lập tuyệt đối theo course_id)."""
    course = db.query(CourseModel).filter_by(id=course_id).first()
    if not course:
        raise EntityNotFoundException("Học phần", str(course_id))
    return get_conversation_history(conversation_id=conversation_id, course_id=course_id, db=db, user_id=current_user.username)


@router.get("/context", response_model=Dict[str, Any])
async def get_agent_context_endpoint(
    course_id: int,
    current_user: UserModel = Depends(require_course_role("giang_vien", "hoi_dong", "admin")),
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    """Xem ngữ cảnh rút gọn (Compact Context) hiện tại của học phần mà Agent nhận được."""
    return build_compact_context(course_id=course_id, db=db)
