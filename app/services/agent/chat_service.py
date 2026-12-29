"""Chat Service coordinating LangGraph Edit Agent workflow & SQLite history persistence (SPEC N18-N25)."""

import asyncio
from datetime import datetime, timedelta
from typing import Any, List, Optional
import uuid
from sqlalchemy.orm import Session

from app.core.errors import AQBBException, EntityNotFoundException
from app.services.agent.advisors import ADVISORS, advise
from app.core.logging import get_logger
from app.models.acceptance import AgentChatMessageModel
from app.models.course import CourseModel
from app.models.proposal import EditProposalModel
from app.schemas.agent import ChatHistoryItem, ChatMessageRequest, ChatMessageResponse
from app.schemas.proposal import EditProposal, ToolAction
from app.services.agent.graph import run_agent_graph_turn
from app.services.agent.proposal_engine import _db_model_to_schema

logger = get_logger(__name__)


def _save_chat_message(
    db: Session,
    course_id: int,
    conversation_id: str,
    user_id: str,
    sender: str,
    text: str,
    msg_type: str,
    proposal_id: Optional[str] = None,
    created_at: Optional[datetime] = None,
) -> AgentChatMessageModel:
    ts = created_at or datetime.utcnow()
    rec = AgentChatMessageModel(
        course_id=course_id,
        conversation_id=conversation_id,
        user_id=user_id,
        sender=sender,
        text=text,
        msg_type=msg_type,
        proposal_id=proposal_id,
        created_at=ts,
    )
    db.add(rec)
    return rec


async def process_chat_message_async(
    course_id: int,
    request: ChatMessageRequest,
    db: Session,
    user_id: str = "giang_vien",
    llm_client: Any = None,
) -> ChatMessageResponse:
    """
    Xử lý tin nhắn qua LangGraph StateGraph (AsyncSqliteSaver + interrupt)
    và lưu trữ lịch sử vào bảng `agent_chat_messages` cô lập theo `course_id`.
    """
    course = db.query(CourseModel).filter_by(id=course_id).first()
    if not course:
        raise EntityNotFoundException("Học phần", str(course_id))

    stage = request.agent_type or "auto"
    if stage not in ADVISORS and stage not in {"matrix", "bank", "auto"}:
        raise AQBBException("INVALID_AGENT", "Trợ lý không hợp lệ.", 422)
    prefix = f"advisor_{stage}_" if stage in ADVISORS else f"conv_{stage}_"
    conv_id = (request.conversation_id or "").strip() or prefix + uuid.uuid4().hex
    if request.conversation_id:
        # Legacy edit sessions used conv_<uuid> without a stage.
        legacy = stage not in ADVISORS and conv_id.startswith("conv_") and conv_id.count("_") == 1
        if not legacy and not conv_id.startswith(prefix):
            raise AQBBException("INVALID_CONVERSATION", "Hội thoại thuộc công đoạn khác.", 409)
        if stage not in ADVISORS:
            owner = db.query(AgentChatMessageModel.id).filter_by(
                course_id=course_id, conversation_id=conv_id, user_id=user_id
            ).first()
            if not owner:
                raise AQBBException("CONVERSATION_NOT_FOUND", "Không tìm thấy hội thoại. Hãy bắt đầu phiên mới.", 404)
    user_ts = datetime.utcnow()
    if stage in ADVISORS:
        graph_state = await advise(db, course, request, conv_id, user_id, llm_client)
    else:
        graph_state = await run_agent_graph_turn(
            course_id=course_id,
            conversation_id=conv_id,
            message=request.message,
            agent_type=request.agent_type or "auto",
            selected_question_mas=request.selected_question_mas or [],
            user_id=user_id,
            db=db,
            llm_client=llm_client,
        )

    resp_type = graph_state.get("response_type") or "answer"
    reply_text = graph_state.get("reply") or ""
    eff_agent_type = graph_state.get("agent_type") or (request.agent_type or "auto")
    agent_title = graph_state.get("agent_title") or "Trợ lý AQBB"
    proposal_dict = graph_state.get("proposal")
    proposal_obj = EditProposal.model_validate(proposal_dict) if proposal_dict else None
    proposal_id = proposal_obj.id if proposal_obj else None

    tool_calls = [
        ToolAction(tool=tc["tool"], args=tc.get("args") or {})
        for tc in (graph_state.get("tool_calls") or [])
        if isinstance(tc, dict) and tc.get("tool")
    ]
    suggestions = list(graph_state.get("suggestions") or [])

    # 2. Lưu lượt hội thoại user & assistant vào SQLite cô lập theo course_id
    assistant_ts = datetime.utcnow()
    if assistant_ts <= user_ts:
        assistant_ts = user_ts + timedelta(microseconds=1)

    _save_chat_message(
        db=db,
        course_id=course_id,
        conversation_id=conv_id,
        user_id=user_id,
        sender="user",
        text=request.message,
        msg_type="user",
        proposal_id=None,
        created_at=user_ts,
    )
    _save_chat_message(
        db=db,
        course_id=course_id,
        conversation_id=conv_id,
        user_id=user_id,
        sender="assistant",
        text=reply_text,
        msg_type=resp_type,
        proposal_id=proposal_id,
        created_at=assistant_ts,
    )
    db.commit()

    resp = ChatMessageResponse(
        reply=reply_text,
        type=resp_type,
        intent=resp_type,
        agent_type=eff_agent_type,
        agent_title=agent_title,
        proposal=proposal_obj,
        tool_calls=tool_calls,
        suggestions=suggestions,
        conversation_id=conv_id,
    )

    logger.info(
        "Hoàn tất chat LangGraph (%s) cho học phần %d (conv: %s, type: %s)",
        resp.agent_title or resp.agent_type,
        course_id,
        conv_id,
        resp.type,
    )
    return resp


def process_chat_message(
    course_id: int,
    request: ChatMessageRequest,
    db: Session,
    user_id: str = "giang_vien",
    llm_client: Any = None,
) -> ChatMessageResponse:
    """Wrapper đồng bộ cho process_chat_message_async."""
    try:
        asyncio.get_running_loop()
        raise RuntimeError("Gọi process_chat_message_async trong ngữ cảnh async.")
    except RuntimeError as exc:
        if "ngữ cảnh async" in str(exc):
            raise
        return asyncio.run(
            process_chat_message_async(
                course_id=course_id,
                request=request,
                db=db,
                user_id=user_id,
                llm_client=llm_client,
            )
        )


def get_conversation_history(
    conversation_id: str,
    course_id: Optional[int] = None,
    db: Optional[Session] = None,
    user_id: Optional[str] = None,
) -> List[ChatHistoryItem]:
    """Lấy lịch sử hội thoại từ SQLite, bắt buộc cô lập theo course_id và conversation_id."""
    if db is None or course_id is None:
        return []

    query = db.query(AgentChatMessageModel).filter_by(course_id=course_id, conversation_id=conversation_id)
    query = query.filter_by(user_id=user_id)
    rows = (
        query
        .order_by(AgentChatMessageModel.created_at.asc(), AgentChatMessageModel.id.asc())
        .all()
    )

    proposal_ids = [r.proposal_id for r in rows if r.proposal_id]
    prop_map = {}
    if proposal_ids:
        props = (
            db.query(EditProposalModel)
            .filter(
                EditProposalModel.course_id == course_id,
                EditProposalModel.id.in_(proposal_ids),
            )
            .all()
        )
        prop_map = {p.id: _db_model_to_schema(p) for p in props}

    return [
        ChatHistoryItem(
            id=f"msg_{r.id}",
            sender=r.sender,
            text=r.text,
            type=r.msg_type,
            intent=r.msg_type,
            proposal=prop_map.get(r.proposal_id) if r.proposal_id else None,
            timestamp=r.created_at,
        )
        for r in rows
    ]
