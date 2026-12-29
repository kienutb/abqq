"""LangGraph Edit Agent Workflow with AsyncSqliteSaver & interrupt/resume (SPEC N18-N25)."""

from contextlib import asynccontextmanager
import os
from pathlib import Path
import re
from typing import Any, AsyncIterator, Dict, List, Optional, TypedDict

from langchain_core.runnables import RunnableConfig
from langgraph.checkpoint.sqlite.aio import AsyncSqliteSaver
from langgraph.graph import END, START, StateGraph
from langgraph.types import Command, interrupt
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.llm_client import resolve_api_key
from app.core.logging import get_logger
from app.models.question import QuestionModel
from app.schemas.proposal import EditProposal
from app.services.agent.bank_agent import BANK_AGENT_PROMPT, QuestionBankAgent
from app.services.agent.llm_helper import plan_with_gemini_agent_async
from app.services.agent.matrix_agent import MATRIX_AGENT_PROMPT, MatrixEditAgent
from app.services.agent.planner import AgentPlanner, MAX_TOOL_CALLS, build_compact_context
from app.services.agent.prompt import SYSTEM_PROMPT
from app.services.agent.proposal_engine import (
    apply_proposal_async,
    create_proposal_async,
    discard_empty_proposal_if_noop,
    reject_proposal,
    undo_proposal,
)
from app.services.agent.router import AgentRouter, IntentType
from app.services.agent.tools import TOOL_REGISTRY

logger = get_logger(__name__)


class AgentGraphState(TypedDict, total=False):
    """Trạng thái luồng LangGraph cho mỗi phiên làm việc của AI Edit Agent."""
    course_id: int
    conversation_id: str
    user_id: str
    message: str
    agent_type: str
    selected_question_mas: List[str]

    intent: str
    reply: str
    response_type: str
    agent_title: str
    tool_actions: List[Dict[str, Any]]
    tool_calls: List[Dict[str, Any]]
    suggestions: List[str]

    proposal: Optional[Dict[str, Any]]
    proposal_id: Optional[str]
    human_decision: Optional[Dict[str, Any]]
    applied_proposal: Optional[Dict[str, Any]]


def get_checkpoint_db_path() -> Path:
    """Đường dẫn SQLite checkpointer của LangGraph trong DATA_DIR."""
    data_dir = (os.environ.get("DATA_DIR") or get_settings().DATA_DIR or "./data").strip()
    base = Path(data_dir)
    base.mkdir(parents=True, exist_ok=True)
    return base / "langgraph_checkpoints.db"


def build_thread_id(course_id: int, conversation_id: str) -> str:
    """Tạo thread_id cô lập theo course_id và conversation_id."""
    return f"course_{course_id}_{conversation_id}"


@asynccontextmanager
async def get_checkpointer() -> AsyncIterator[AsyncSqliteSaver]:
    """Mở và đóng sạch kết nối AsyncSqliteSaver theo từng invocation để tránh khóa file trên Windows."""
    db_path = get_checkpoint_db_path()
    async with AsyncSqliteSaver.from_conn_string(str(db_path)) as saver:
        yield saver


def _agent_title_for(agent_type: str) -> str:
    if agent_type == "matrix":
        return MatrixEditAgent.AGENT_TITLE
    if agent_type == "bank":
        return QuestionBankAgent.AGENT_TITLE
    return "Trợ lý AQBB"


def _allowed_tools_for(agent_type: str) -> List[str]:
    if agent_type == "matrix":
        return [
            "get_matrix",
            "get_modules",
            "bank_stats",
            "export_preview",
            "set_cell",
            "move_between_cells",
            "set_exam_size",
            "set_bloom_distribution",
            "module_ops",
            "sync_matrices",
        ]
    if agent_type == "bank":
        return [
            "search_questions",
            "get_question",
            "find_duplicates",
            "find_issues",
            "bank_stats",
            "update_question",
            "regenerate_question",
            "add_questions",
            "archive_question",
            "restore_question",
            "lock_question",
            "unlock_question",
            "reassign_module",
            "run_critic",
        ]
    return list(TOOL_REGISTRY.keys())


def _system_prompt_for(agent_type: str) -> str:
    if agent_type == "matrix":
        return MATRIX_AGENT_PROMPT
    if agent_type == "bank":
        return BANK_AGENT_PROMPT
    return SYSTEM_PROMPT


async def router_node(state: AgentGraphState, config: RunnableConfig) -> Dict[str, Any]:
    """Node 1: Kiểm tra Prompt Injection đồng nhất (N24) + phân loại Intent / Undo / Clarification."""
    course_id = int(state["course_id"])
    message = state.get("message", "")
    agent_type = (state.get("agent_type") or "auto").lower()
    selected_mas = state.get("selected_question_mas") or []
    user_id = state.get("user_id") or "giang_vien"
    db: Session = config["configurable"]["db"]

    # 1. Kiểm tra an toàn đồng nhất cho TẤT CẢ các agent (auto, matrix, bank)
    safety_reason = AgentRouter.check_safety(message, course_id=course_id)
    if safety_reason:
        return {
            "intent": IntentType.REJECTED.value,
            "response_type": "rejected",
            "reply": safety_reason,
            "agent_type": agent_type,
            "agent_title": _agent_title_for(agent_type),
            "tool_actions": [],
            "tool_calls": [],
            "suggestions": ["Xem thống kê ngân hàng", "Kiểm tra các câu hỏi có vấn đề"],
            "proposal": None,
            "proposal_id": None,
        }

    msg_l = message.strip().lower()

    # 2. Xử lý Undo trực tiếp (SPEC N23)
    if any(re.search(p, msg_l) for p in [r"^hoàn tác", r"^undo", r"quay lại thao tác", r"hủy lệnh vừa rồi", r"hủy thao tác vừa áp dụng"]):
        try:
            res = undo_proposal(course_id, proposal_id=None, db=db, user_id=user_id)
            return {
                "intent": IntentType.UNDO.value,
                "response_type": "undo",
                "reply": f"Đã hoàn tác thành công đề xuất gần nhất ({res['proposal_id']}) và khôi phục trạng thái trước đó.",
                "agent_type": agent_type,
                "agent_title": _agent_title_for(agent_type),
                "tool_actions": [],
                "tool_calls": [{"tool": "undo", "args": {"proposal_id": res["proposal_id"]}}],
                "suggestions": ["Xem lại ma trận đề thi", "Xem thống kê ngân hàng"],
                "proposal": None,
                "proposal_id": None,
            }
        except Exception as exc:
            return {
                "intent": IntentType.REJECTED.value,
                "response_type": "rejected",
                "reply": f"Không thể hoàn tác: {str(exc)}",
                "agent_type": agent_type,
                "agent_title": _agent_title_for(agent_type),
                "tool_actions": [],
                "tool_calls": [],
                "suggestions": ["Xem thống kê ngân hàng"],
                "proposal": None,
                "proposal_id": None,
            }

    # 3. Phân loại Intent
    intent, route_meta = AgentRouter.route(message, selected_mas, course_id=course_id)
    if agent_type == "auto" and intent == IntentType.CLARIFICATION:
        return {
            "intent": intent.value,
            "response_type": "clarification",
            "reply": route_meta.get("question", "Vui lòng cung cấp thêm thông tin chi tiết."),
            "agent_type": agent_type,
            "agent_title": _agent_title_for(agent_type),
            "tool_actions": [],
            "tool_calls": [],
            "suggestions": [
                "Thống kê tình trạng ngân hàng",
                "Xem trước dữ liệu xuất BM-01",
                "Tìm các câu hỏi có nguy cơ trùng lặp",
            ],
            "proposal": None,
            "proposal_id": None,
        }

    # Khi agent_type == "auto", điều phối chuyên trách nếu intent rõ
    effective_agent = agent_type
    if agent_type == "auto":
        if intent == IntentType.MATRIX_EDIT:
            effective_agent = "matrix"
        elif intent == IntentType.BANK_EDIT:
            effective_agent = "bank"

    return {
        "intent": intent.value,
        "agent_type": effective_agent,
        "agent_title": _agent_title_for(effective_agent),
        "response_type": "",
        "tool_actions": [],
        "tool_calls": [],
        "proposal": None,
        "proposal_id": None,
    }


def _route_after_router(state: AgentGraphState) -> str:
    if state.get("response_type") in {"rejected", "undo", "clarification"}:
        return END
    return "planner"


async def planner_node(state: AgentGraphState, config: RunnableConfig) -> Dict[str, Any]:
    """Node 2: Lập kế hoạch đa bước qua Gemini Native Function Calling (hoặc công cụ chỉ đọc offline)."""
    course_id = int(state["course_id"])
    message = state.get("message", "")
    agent_type = (state.get("agent_type") or "auto").lower()
    selected_mas = state.get("selected_question_mas") or []
    intent_val = state.get("intent") or IntentType.READ.value
    db: Session = config["configurable"]["db"]
    llm_client = config["configurable"].get("llm_client")

    has_llm = llm_client is not None or bool(resolve_api_key())

    # Offline READ handling (dùng công cụ chỉ đọc CSDL thật, không bịa dữ liệu)
    if not has_llm:
        msg_l = message.strip().lower()
        if agent_type == "matrix":
            m_agent = MatrixEditAgent(course_id=course_id, db=db)
            if any(k in msg_l for k in ["kiểm tra ràng buộc", "ràng buộc", "vi phạm", "exam > bank", "tương thích"]):
                r = m_agent._check_matrix_constraints()
                return {
                    "reply": r.reply,
                    "response_type": r.type,
                    "tool_calls": [tc.model_dump() for tc in r.tool_calls],
                    "suggestions": r.suggestions,
                    "tool_actions": [],
                }
            if any(k in msg_l for k in ["xem ma trận", "cho xem", "hiển thị ma trận", "tỷ lệ bloom", "cấu trúc đề", "mục 5", "mục 6"]):
                r = m_agent._handle_read_matrix(msg_l)
                return {
                    "reply": r.reply,
                    "response_type": r.type,
                    "tool_calls": [tc.model_dump() for tc in r.tool_calls],
                    "suggestions": r.suggestions,
                    "tool_actions": [],
                }
        elif agent_type == "bank":
            b_agent = QuestionBankAgent(course_id=course_id, db=db)
            if any(k in msg_l for k in ["trùng lặp", "kiểm tra trùng", "câu tương tự", "duplicate"]):
                r = b_agent._handle_find_duplicates()
                return {
                    "reply": r.reply,
                    "response_type": r.type,
                    "tool_calls": [tc.model_dump() for tc in r.tool_calls],
                    "suggestions": r.suggestions,
                    "tool_actions": [],
                }
            if any(k in msg_l for k in ["lỗi", "vấn đề", "flagged", "chưa đạt", "critic", "thẩm định"]) and "chạy critic" not in msg_l:
                r = b_agent._handle_find_issues()
                return {
                    "reply": r.reply,
                    "response_type": r.type,
                    "tool_calls": [tc.model_dump() for tc in r.tool_calls],
                    "suggestions": r.suggestions,
                    "tool_actions": [],
                }
            if any(k in msg_l for k in ["thống kê", "tình hình", "bao nhiêu câu", "số lượng câu"]):
                r = b_agent._handle_bank_stats()
                return {
                    "reply": r.reply,
                    "response_type": r.type,
                    "tool_calls": [tc.model_dump() for tc in r.tool_calls],
                    "suggestions": r.suggestions,
                    "tool_actions": [],
                }
            q_match = re.search(r"xem\s+(?:chi tiết\s+)?(?:câu\s+)?([C\d-]+)", message, re.IGNORECASE)
            if q_match:
                r = b_agent._handle_get_question_detail(q_match.group(1).upper())
                return {
                    "reply": r.reply,
                    "response_type": r.type,
                    "tool_calls": [tc.model_dump() for tc in r.tool_calls],
                    "suggestions": r.suggestions,
                    "tool_actions": [],
                }
        if intent_val == IntentType.READ.value:
            ap = AgentPlanner(course_id=course_id, db=db)
            res = await ap._handle_read_query_async(message, selected_mas)
            return {
                "reply": res["reply"],
                "response_type": res["type"],
                "tool_calls": [tc.model_dump() for tc in res.get("tool_calls", [])],
                "suggestions": res.get("suggestions", []),
                "tool_actions": [],
            }

        return {
            "reply": (
                "Trợ lý AI chỉnh sửa cần cấu hình `GEMINI_API_KEY` để phân tích lệnh ngôn ngữ tự nhiên. "
                "Bạn vẫn có thể dùng các lệnh tra cứu hoặc thao tác trực tiếp qua `/proposals/dry-run`."
            ),
            "response_type": "clarification",
            "tool_calls": [],
            "suggestions": ["Xem thống kê ngân hàng", "Kiểm tra các câu có vấn đề"],
            "tool_actions": [],
        }

    # Gemini Native Function Calling multi-step loop
    allowed = _allowed_tools_for(agent_type)

    compact_ctx = build_compact_context(
        course_id=course_id,
        db=db,
        selected_question_mas=selected_mas,
        message=message,
    )
    llm_plan = await plan_with_gemini_agent_async(
        system_prompt=_system_prompt_for(agent_type),
        user_message=message,
        compact_context=compact_ctx,
        allowed_tools=allowed,
        course_id=course_id,
        db=db,
        client=llm_client,
    )

    if llm_plan is None or llm_plan.get("mode") == "error":
        return {
            "reply": (
                "Dịch vụ AI tạm thời không khả dụng khi lập kế hoạch chỉnh sửa. "
                "Vui lòng thử lại sau hoặc kiểm tra cấu hình `GEMINI_API_KEY`."
            ),
            "response_type": "clarification",
            "tool_calls": [],
            "suggestions": ["Xem thống kê ngân hàng", "Kiểm tra các câu có vấn đề"],
            "tool_actions": [],
        }

    read_calls = llm_plan.get("read_calls") or []
    tool_actions = (llm_plan.get("tool_actions") or [])[:MAX_TOOL_CALLS]

    if not tool_actions:
        resp_type = "clarification" if llm_plan.get("mode") == "clarification" else "answer"
        return {
            "reply": llm_plan.get("reply") or "Đã xử lý yêu cầu tra cứu của bạn.",
            "response_type": resp_type,
            "tool_calls": read_calls,
            "suggestions": ["Kiểm tra các câu có vấn đề", "Xem thống kê ngân hàng"],
            "tool_actions": [],
        }

    # Kiểm tra bảo vệ câu hỏi bị khóa (SPEC N21, cho phép unlock_question)
    for act in tool_actions:
        q_ma = act.get("args", {}).get("question_ma")
        if q_ma and act.get("tool") != "unlock_question":
            q = db.query(QuestionModel).filter_by(course_id=course_id, ma=q_ma).first()
            if q and q.is_locked:
                return {
                    "reply": (
                        f"❌ **Từ chối thao tác:** Câu hỏi **{q_ma}** đã được khóa bảo vệ (`is_locked=True`). "
                        "Theo quy định SPEC N21, không được phép chỉnh sửa hoặc lưu trữ câu hỏi đã khóa."
                    ),
                    "response_type": "rejected",
                    "tool_calls": read_calls,
                    "suggestions": [f"Mở khóa câu {q_ma}", f"Xem chi tiết câu {q_ma}"],
                    "tool_actions": [],
                }

    return {
        "reply": llm_plan.get("reply") or "",
        "tool_actions": tool_actions,
        "tool_calls": read_calls + tool_actions,
    }


def _route_after_planner(state: AgentGraphState) -> str:
    if state.get("tool_actions"):
        return "dry_run"
    return END


async def dry_run_node(state: AgentGraphState, config: RunnableConfig) -> Dict[str, Any]:
    """Node 3: Thực thi mô phỏng Dry-run trong Savepoint và lưu EditProposal 'pending'."""
    course_id = int(state["course_id"])
    user_id = state.get("user_id") or "giang_vien"
    message = state.get("message") or ""
    tool_actions = state.get("tool_actions") or []
    db: Session = config["configurable"]["db"]

    try:
        proposal = await create_proposal_async(
            course_id=course_id,
            lenh_goc=message,
            tool_actions=tool_actions,
            db=db,
            user_id=user_id,
        )
        noop_reply = discard_empty_proposal_if_noop(
            proposal,
            tool_actions,
            db,
            llm_reply=state.get("reply") or None,
        )
        if noop_reply is not None:
            return {
                "reply": noop_reply,
                "response_type": "answer",
                "proposal": None,
                "proposal_id": None,
                "suggestions": ["Kiểm tra các câu có vấn đề", "Xem thống kê ngân hàng"],
            }

        return {
            "proposal": proposal.model_dump(mode="json"),
            "proposal_id": proposal.id,
        }
    except Exception as exc:
        logger.error("Lỗi ở dry_run_node: %s", str(exc), exc_info=True)
        return {
            "reply": f"Không thể tạo đề xuất thay đổi: {str(exc)}",
            "response_type": "rejected",
            "proposal": None,
            "proposal_id": None,
            "suggestions": ["Xem thống kê ngân hàng"],
        }


def _route_after_dry_run(state: AgentGraphState) -> str:
    if state.get("proposal_id"):
        return "critic_validate"
    return END


async def critic_validate_node(state: AgentGraphState, config: RunnableConfig) -> Dict[str, Any]:
    """Node 4: Tổng hợp kết quả thẩm định, cảnh báo N19/N22 và tạo tóm tắt đề xuất."""
    prop_dict = state.get("proposal") or {}
    agent_type = state.get("agent_type") or "auto"
    diff_obj = prop_dict.get("diff") or {}
    diff_mat_cnt = len(diff_obj.get("ma_tran") or [])
    diff_q_cnt = len(diff_obj.get("cau_hoi") or [])
    warnings = prop_dict.get("canh_bao") or []
    scope = prop_dict.get("pham_vi") or "ngan_hang"
    prop_id = prop_dict.get("id")

    if agent_type == "matrix":
        header = f"🧮 **Trợ lý Ma trận đã tạo đề xuất {prop_id}:**"
        detail_lines = [
            f"- Số ô ma trận bị thay đổi: **{diff_mat_cnt} ô**",
            f"- Phạm vi: `{scope}`",
        ]
    elif agent_type == "bank":
        header = f"📚 **Trợ lý Ngân hàng câu hỏi đã tạo đề xuất {prop_id}:**"
        detail_lines = [
            f"- Số câu hỏi bị tác động: **{diff_q_cnt} câu**",
            f"- Phạm vi: `{scope}`",
        ]
    else:
        header = f"Đã lập bản đề xuất chỉnh sửa **{prop_id}** (Phạm vi: {scope}):"
        detail_lines = [
            f"- Số ô ma trận thay đổi: {diff_mat_cnt}",
            f"- Số câu hỏi bị tác động: {diff_q_cnt}",
        ]

    summary_lines = [header] + detail_lines
    if prop_dict.get("requires_large_batch_confirm"):
        summary_lines.append(
            f"\n🔒 **Yêu cầu xác nhận lớp 2 (SPEC N19):** Thao tác ảnh hưởng {prop_dict.get('affected_question_count', diff_q_cnt)} câu hỏi hoặc có lưu trữ câu hỏi."
        )
    if warnings:
        summary_lines.append(f"\n⚠️ **Cảnh báo nghiệp vụ ({len(warnings)}):**")
        for w in warnings[:5]:
            summary_lines.append(f"  • {w}")

    summary_lines.append("\n👉 Vui lòng xem bản Diff chi tiết và bấm **Áp dụng** để lưu thay đổi hoặc **Hủy** để bỏ qua.")

    return {
        "reply": "\n".join(summary_lines),
        "response_type": "proposal",
        "suggestions": ["Áp dụng đề xuất này", "Hủy bỏ đề xuất"],
    }


async def human_approval_node(state: AgentGraphState, config: RunnableConfig) -> Dict[str, Any]:
    """Node 5: Tạm dừng workflow bằng LangGraph interrupt() chờ giảng viên bấm Áp dụng / Từ chối."""
    decision = interrupt(state.get("proposal") or {})
    return {"human_decision": decision if isinstance(decision, dict) else {"decision": str(decision)}}


async def apply_or_reject_node(state: AgentGraphState, config: RunnableConfig) -> Dict[str, Any]:
    """Node 6: Tiếp tục thực thi sau khi giảng viên xác nhận Áp dụng hoặc Từ chối EditProposal."""
    decision_obj = state.get("human_decision") or {}
    action = str(decision_obj.get("decision", "")).strip().lower()
    user_id = str(decision_obj.get("user_id") or state.get("user_id") or "giang_vien")
    confirm_large_batch = bool(decision_obj.get("confirm_large_batch", False))
    proposal_id = state.get("proposal_id")
    course_id = int(state["course_id"])
    db: Session = config["configurable"]["db"]

    if not proposal_id:
        return {"applied_proposal": None}

    if action == "apply":
        res: EditProposal = await apply_proposal_async(
            proposal_id=proposal_id,
            db=db,
            user_id=user_id,
            course_id=course_id,
            confirm_large_batch=confirm_large_batch,
            revision_item_tt=config["configurable"].get("revision_item_tt"),
        )
        return {
            "applied_proposal": res.model_dump(mode="json"),
            "proposal": res.model_dump(mode="json"),
            "response_type": "proposal",
        }

    res = reject_proposal(
        proposal_id=proposal_id,
        db=db,
        user_id=user_id,
        course_id=course_id,
    )
    return {
        "applied_proposal": res.model_dump(mode="json"),
        "proposal": res.model_dump(mode="json"),
        "response_type": "rejected",
    }


def _build_state_graph() -> StateGraph:
    builder = StateGraph(AgentGraphState)
    builder.add_node("router", router_node)
    builder.add_node("planner", planner_node)
    builder.add_node("dry_run", dry_run_node)
    builder.add_node("critic_validate", critic_validate_node)
    builder.add_node("human_approval", human_approval_node)
    builder.add_node("apply_or_reject", apply_or_reject_node)

    builder.add_edge(START, "router")
    builder.add_conditional_edges("router", _route_after_router, {"planner": "planner", END: END})
    builder.add_conditional_edges("planner", _route_after_planner, {"dry_run": "dry_run", END: END})
    builder.add_conditional_edges("dry_run", _route_after_dry_run, {"critic_validate": "critic_validate", END: END})
    builder.add_edge("critic_validate", "human_approval")
    builder.add_edge("human_approval", "apply_or_reject")
    builder.add_edge("apply_or_reject", END)
    return builder


_GRAPH_BUILDER = _build_state_graph()


async def run_agent_graph_turn(
    course_id: int,
    conversation_id: str,
    message: str,
    agent_type: str,
    selected_question_mas: List[str],
    user_id: str,
    db: Session,
    llm_client: Any = None,
) -> AgentGraphState:
    """Thực thi một lượt chat qua LangGraph StateGraph với AsyncSqliteSaver checkpoint."""
    thread_id = build_thread_id(course_id, conversation_id)
    cfg: RunnableConfig = {
        "configurable": {
            "thread_id": thread_id,
            "db": db,
            "llm_client": llm_client,
        }
    }
    initial_state: AgentGraphState = {
        "course_id": course_id,
        "conversation_id": conversation_id,
        "user_id": user_id,
        "message": message,
        "agent_type": (agent_type or "auto").lower(),
        "selected_question_mas": list(selected_question_mas or []),
    }

    async with get_checkpointer() as checkpointer:
        compiled = _GRAPH_BUILDER.compile(checkpointer=checkpointer)
        result = await compiled.ainvoke(initial_state, config=cfg)
        return result


async def resume_proposal_in_graph(
    course_id: int,
    conversation_id: str,
    proposal_id: str,
    decision: str,
    user_id: str,
    db: Session,
    confirm_large_batch: bool = False,
    revision_item_tt: Optional[int] = None,
) -> Optional[EditProposal]:
    """Khôi phục luồng LangGraph đang interrupt tại `human_approval` để Áp dụng hoặc Từ chối EditProposal."""
    thread_id = build_thread_id(course_id, conversation_id)
    cfg: RunnableConfig = {
        "configurable": {
            "thread_id": thread_id,
            "db": db,
            "revision_item_tt": revision_item_tt,
        }
    }

    async with get_checkpointer() as checkpointer:
        compiled = _GRAPH_BUILDER.compile(checkpointer=checkpointer)
        snapshot = await compiled.aget_state(cfg)
        interrupts = getattr(snapshot, "interrupts", None) or ()
        if not interrupts:
            return None

        intr_val = getattr(interrupts[0], "value", None)
        if isinstance(intr_val, dict) and intr_val.get("id") != proposal_id:
            return None

        res = await compiled.ainvoke(
            Command(
                resume={
                    "decision": decision,
                    "user_id": user_id,
                    "confirm_large_batch": confirm_large_batch,
                }
            ),
            config=cfg,
        )
        applied = res.get("applied_proposal")
        if applied:
            return EditProposal.model_validate(applied)
        return None
