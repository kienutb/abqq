"""Chat Service coordinating conversation flow with specialized Matrix and Bank Agents (Prompt 12, SPEC lines 160-205)."""

import uuid
from datetime import datetime
from typing import Dict, List, Optional
from sqlalchemy.orm import Session

from app.core.logging import get_logger
from app.schemas.agent import ChatHistoryItem, ChatMessageRequest, ChatMessageResponse
from app.services.agent.bank_agent import QuestionBankAgent
from app.services.agent.matrix_agent import MatrixEditAgent
from app.services.agent.planner import AgentPlanner
from app.services.agent.router import AgentRouter, IntentType

logger = get_logger(__name__)

# Lưu trữ lịch sử hội thoại gần đây trong bộ nhớ theo conversation_id
_CONVERSATION_HISTORY: Dict[str, List[ChatHistoryItem]] = {}


def process_chat_message(
    course_id: int,
    request: ChatMessageRequest,
    db: Session,
    user_id: str = "giang_vien",
) -> ChatMessageResponse:
    """
    Xử lý tin nhắn từ người dùng, điều phối đến đúng Agent chuyên trách:
    - MatrixEditAgent: Chuyên trách Ma trận cấu trúc đề thi & phân bổ ngân hàng.
    - QuestionBankAgent: Chuyên trách Biên tập, thẩm định Critic và ngân hàng câu hỏi.
    - Hoặc tự động phân loại theo Intent.
    """
    conv_id = request.conversation_id or f"conv_{uuid.uuid4().hex[:12]}"
    if conv_id not in _CONVERSATION_HISTORY:
        _CONVERSATION_HISTORY[conv_id] = []

    # 1. Ghi nhận tin nhắn người dùng vào lịch sử
    user_item = ChatHistoryItem(
        id=f"msg_{uuid.uuid4().hex[:8]}",
        sender="user",
        text=request.message,
        type="user",
        timestamp=datetime.utcnow(),
    )
    _CONVERSATION_HISTORY[conv_id].append(user_item)

    # 2. Xác định Agent chuyên trách xử lý
    agent_type = (request.agent_type or "auto").lower()

    if agent_type == "matrix":
        matrix_agent = MatrixEditAgent(course_id=course_id, db=db)
        resp = matrix_agent.plan_and_execute(message=request.message, user_id=user_id)
        resp.conversation_id = conv_id
    elif agent_type == "bank":
        bank_agent = QuestionBankAgent(course_id=course_id, db=db)
        resp = bank_agent.plan_and_execute(
            message=request.message,
            selected_question_mas=request.selected_question_mas,
            user_id=user_id,
        )
        resp.conversation_id = conv_id
    else:
        # Chế độ tự động: dùng AgentRouter để phân loại
        intent, _ = AgentRouter.route(request.message, request.selected_question_mas)
        if intent == IntentType.MATRIX_EDIT:
            matrix_agent = MatrixEditAgent(course_id=course_id, db=db)
            resp = matrix_agent.plan_and_execute(message=request.message, user_id=user_id)
        elif intent == IntentType.BANK_EDIT:
            bank_agent = QuestionBankAgent(course_id=course_id, db=db)
            resp = bank_agent.plan_and_execute(
                message=request.message,
                selected_question_mas=request.selected_question_mas,
                user_id=user_id,
            )
        else:
            # Fallback dùng AgentPlanner tổng hợp
            planner = AgentPlanner(course_id=course_id, db=db)
            res_dict = planner.plan_and_execute(
                message=request.message,
                selected_question_mas=request.selected_question_mas,
                user_id=user_id,
            )
            resp = ChatMessageResponse(
                reply=res_dict["reply"],
                type=res_dict["type"],
                agent_type="auto",
                agent_title="Trợ lý AQBB",
                proposal=res_dict.get("proposal"),
                tool_calls=res_dict.get("tool_calls", []),
                suggestions=res_dict.get("suggestions", []),
                conversation_id=conv_id,
            )
        resp.conversation_id = conv_id

    # 3. Ghi nhận phản hồi của Trợ lý vào lịch sử
    assistant_item = ChatHistoryItem(
        id=f"msg_{uuid.uuid4().hex[:8]}",
        sender="assistant",
        text=resp.reply,
        type=resp.type,
        proposal=resp.proposal,
        timestamp=datetime.utcnow(),
    )
    _CONVERSATION_HISTORY[conv_id].append(assistant_item)

    if len(_CONVERSATION_HISTORY[conv_id]) > 50:
        _CONVERSATION_HISTORY[conv_id] = _CONVERSATION_HISTORY[conv_id][-50:]

    logger.info("Hoàn tất chat với %s cho học phần %d (conv: %s)", resp.agent_title or resp.agent_type, course_id, conv_id)
    return resp


def get_conversation_history(conversation_id: str) -> List[ChatHistoryItem]:
    """Lấy danh sách các tin nhắn trong phiên hội thoại."""
    return _CONVERSATION_HISTORY.get(conversation_id, [])
