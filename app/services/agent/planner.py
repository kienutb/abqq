"""Planner generating tool actions via Gemini Native Function Calling (SPEC N18-N25)."""

import asyncio
import re
from typing import Any, Dict, List, Optional
from sqlalchemy.orm import Session

from app.core.errors import AQBBException
from app.core.llm_client import resolve_api_key
from app.core.logging import get_logger
from app.models.course import CourseModel
from app.models.matrix import MatrixModel, ModuleModel
from app.models.question import QuestionModel
from app.schemas.proposal import ToolAction
from app.services.agent.llm_helper import (
    plan_with_gemini_agent,
    plan_with_gemini_agent_async,
)

_DEFAULT_SYNC_PLANNER = plan_with_gemini_agent
from app.services.agent.prompt import SYSTEM_PROMPT
from app.services.agent.proposal_engine import (
    create_proposal_async,
    discard_empty_proposal_if_noop,
    undo_proposal,
)
from app.services.agent.router import AgentRouter, IntentType
from app.services.agent.tools import TOOL_REGISTRY

logger = get_logger(__name__)

MAX_TOOL_CALLS = 5


def build_compact_context(
    course_id: int,
    db: Session,
    selected_question_mas: Optional[List[str]] = None,
    message: Optional[str] = None,
) -> Dict[str, Any]:
    """Xây dựng ngữ cảnh rút gọn (kèm chi tiết các câu hỏi được nhắc tên/đang chọn) cho Agent (SPEC N25)."""
    course = db.query(CourseModel).filter_by(id=course_id).first()
    if not course:
        raise AQBBException(code="COURSE_NOT_FOUND", message=f"Không tìm thấy học phần {course_id}")

    exam_mat = db.query(MatrixModel).filter_by(course_id=course_id, matrix_type="exam_matrix").first()
    bank_mat = db.query(MatrixModel).filter_by(course_id=course_id, matrix_type="bank_matrix").first()

    modules = db.query(ModuleModel).filter_by(course_id=course_id).order_by(ModuleModel.id.asc()).all()
    mod_summaries = [
        {"code": m.module_code, "name": m.ten, "hours": m.so_tiet, "clos": m.clo_ids}
        for m in modules
    ]

    questions = db.query(QuestionModel).filter_by(course_id=course_id).all()
    approved_count = sum(1 for q in questions if q.status == "approved")
    draft_count = sum(1 for q in questions if q.status == "draft")
    flagged_count = sum(1 for q in questions if q.status == "flagged")
    archived_count = sum(1 for q in questions if q.status == "archived")
    locked_count = sum(1 for q in questions if q.is_locked)

    target_mas: List[str] = []
    for m_code in (selected_question_mas or []):
        u = str(m_code).strip().upper()
        if u and u not in target_mas:
            target_mas.append(u)
    if message:
        for found_ma in re.findall(r"\bC\d+-\d+-\d+\b", message, flags=re.IGNORECASE):
            u = found_ma.upper()
            if u not in target_mas:
                target_mas.append(u)

    q_by_ma = {q.ma.upper(): q for q in questions if q.ma}
    referenced_questions = []
    for ma in target_mas[:5]:
        q_obj = q_by_ma.get(ma)
        if q_obj:
            referenced_questions.append({
                "ma": q_obj.ma,
                "module_id": q_obj.module_id,
                "bloom": q_obj.bloom,
                "loai": q_obj.loai,
                "diem": q_obj.diem,
                "noi_dung": q_obj.noi_dung,
                "phuong_an": q_obj.phuong_an,
                "dap_an_dung": q_obj.dap_an_dung,
                "huong_dan_cham": q_obj.huong_dan_cham,
                "giai_thich": q_obj.giai_thich,
                "status": q_obj.status,
                "is_locked": q_obj.is_locked,
            })

    sample_questions = [
        {
            "ma": q.ma,
            "module_id": q.module_id,
            "bloom": q.bloom,
            "loai": q.loai,
            "diem": q.diem,
            "noi_dung": (q.noi_dung or "")[:140],
            "so_y_rubric": len(q.huong_dan_cham or []),
            "dap_an_dung": q.dap_an_dung,
            "status": q.status,
            "is_locked": q.is_locked,
        }
        for q in questions[:5]
    ]

    return {
        "course": {
            "id": course.id,
            "code": course.ma_hoc_phan,
            "name": course.ten_hoc_phan,
            "credits": course.so_tin_chi,
            "bank_version": getattr(course, "bank_version", 1),
        },
        "matrices": {
            "exam_matrix_total": exam_mat.tong_cau if exam_mat else 0,
            "exam_matrix_status": exam_mat.status if exam_mat else "none",
            "exam_matrix_rows": (exam_mat.rows or []) if exam_mat else [],
            "bank_matrix_total": bank_mat.tong_cau if bank_mat else 0,
            "bank_matrix_status": bank_mat.status if bank_mat else "none",
            "bank_matrix_rows": (bank_mat.rows or []) if bank_mat else [],
        },
        "modules": mod_summaries,
        "bank_stats": {
            "total_active": len([q for q in questions if q.status != "archived"]),
            "approved": approved_count,
            "draft": draft_count,
            "flagged": flagged_count,
            "archived": archived_count,
            "locked": locked_count,
        },
        "selected_question_mas": selected_question_mas or [],
        "referenced_questions": referenced_questions,
        "sample_questions": sample_questions,
    }


class AgentPlanner:
    """Bộ lập kế hoạch (Planner) sử dụng Gemini Native Function Calling và Dry-run Sandbox."""

    def __init__(self, course_id: int, db: Session, llm_client: Any = None):
        self.course_id = course_id
        self.db = db
        self.llm_client = llm_client

    def plan_and_execute(
        self,
        message: str,
        selected_question_mas: Optional[List[str]] = None,
        user_id: str = "giang_vien",
    ) -> Dict[str, Any]:
        """Wrapper đồng bộ cho plan_and_execute_async."""
        try:
            asyncio.get_running_loop()
            raise RuntimeError("Gọi plan_and_execute_async trong ngữ cảnh async.")
        except RuntimeError as exc:
            if "ngữ cảnh async" in str(exc):
                raise
            return asyncio.run(
                self.plan_and_execute_async(
                    message=message,
                    selected_question_mas=selected_question_mas,
                    user_id=user_id,
                )
            )

    async def plan_and_execute_async(
        self,
        message: str,
        selected_question_mas: Optional[List[str]] = None,
        user_id: str = "giang_vien",
    ) -> Dict[str, Any]:
        """Thực thi luồng phân tích, gọi Native Function Calling và tạo đề xuất theo SPEC N18-N25."""
        selected_mas = selected_question_mas or []

        # 1. Router kiểm tra an toàn (Prompt Injection, chính sách N21/N24) & phân loại Intent
        intent, route_meta = AgentRouter.route(message, selected_mas, course_id=self.course_id)
        logger.info("AgentRouter phân loại: %s cho thông điệp '%s'", intent.value, message[:50])

        # 2. Bị từ chối (REJECTED)
        if intent == IntentType.REJECTED:
            return {
                "reply": route_meta.get("reason", "Yêu cầu của bạn bị từ chối do vi phạm quy tắc an toàn."),
                "type": "rejected",
                "proposal": None,
                "tool_calls": [],
                "suggestions": ["Xem thống kê ngân hàng", "Kiểm tra các câu hỏi có vấn đề"],
            }

        # 3. Hoàn tác (UNDO)
        if intent == IntentType.UNDO:
            try:
                res = undo_proposal(self.course_id, proposal_id=None, db=self.db, user_id=user_id)
                return {
                    "reply": f"Đã hoàn tác thành công đề xuất gần nhất ({res['proposal_id']}) và khôi phục trạng thái trước đó.",
                    "type": "undo",
                    "proposal": None,
                    "tool_calls": [ToolAction(tool="undo", args={"proposal_id": res["proposal_id"]})],
                    "suggestions": ["Xem lại ma trận đề thi", "Xem thống kê ngân hàng"],
                }
            except Exception as e:
                return {
                    "reply": f"Không thể hoàn tác: {str(e)}",
                    "type": "rejected",
                    "proposal": None,
                    "tool_calls": [],
                    "suggestions": ["Xem thống kê ngân hàng"],
                }

        # 4. Yêu cầu làm rõ (CLARIFICATION)
        if intent == IntentType.CLARIFICATION:
            return {
                "reply": route_meta.get("question", "Vui lòng cung cấp thêm thông tin chi tiết để tôi có thể hỗ trợ bạn chính xác."),
                "type": "clarification",
                "proposal": None,
                "tool_calls": [],
                "suggestions": [
                    "Thống kê tình trạng ngân hàng",
                    "Xem trước dữ liệu xuất BM-01",
                    "Tìm các câu hỏi có nguy cơ trùng lặp",
                ],
            }

        # 5. Nhóm lệnh chỉ đọc (READ)
        if intent == IntentType.READ:
            return await self._handle_read_query_async(message, selected_mas)

        # 6. Nhóm lệnh chỉnh sửa / kết hợp -> Gemini Native Function Calling
        return await self._handle_edit_query_async(message, selected_mas, user_id)

    async def _handle_read_query_async(self, message: str, selected_mas: List[str]) -> Dict[str, Any]:
        """Thực thi công cụ chỉ đọc qua Gemini Native Function Calling (hoặc tool chỉ đọc trực tiếp khi offline)."""
        if plan_with_gemini_agent is not _DEFAULT_SYNC_PLANNER:
            llm_plan = plan_with_gemini_agent(
                system_prompt=SYSTEM_PROMPT,
                user_message=message,
                compact_context=build_compact_context(self.course_id, self.db, selected_mas, message=message),
                allowed_tools=[
                    "get_matrix",
                    "get_modules",
                    "bank_stats",
                    "search_questions",
                    "get_question",
                    "find_duplicates",
                    "find_issues",
                    "export_preview",
                ],
                client=self.llm_client,
            )
            if llm_plan and llm_plan.get("mode") != "error" and llm_plan.get("reply"):
                return {
                    "reply": llm_plan["reply"],
                    "type": "answer",
                    "proposal": None,
                    "tool_calls": [],
                    "suggestions": [
                        "Kiểm tra các câu có vấn đề",
                        "Tìm các câu hỏi có nguy cơ trùng lặp",
                        "Xem trước dữ liệu xuất BM-01",
                    ],
                }

        if self.llm_client is not None or resolve_api_key():
            llm_plan = await plan_with_gemini_agent_async(
                system_prompt=SYSTEM_PROMPT,
                user_message=message,
                compact_context=build_compact_context(self.course_id, self.db, selected_mas, message=message),
                allowed_tools=[
                    "get_matrix",
                    "get_modules",
                    "bank_stats",
                    "search_questions",
                    "get_question",
                    "find_duplicates",
                    "find_issues",
                    "export_preview",
                ],
                course_id=self.course_id,
                db=self.db,
                client=self.llm_client,
            )
            if llm_plan and llm_plan.get("mode") != "error" and llm_plan.get("reply"):
                read_calls = [
                    ToolAction(tool=rc["tool"], args=rc.get("args", {}))
                    for rc in (llm_plan.get("read_calls") or [])
                ]
                return {
                    "reply": llm_plan["reply"],
                    "type": "answer",
                    "proposal": None,
                    "tool_calls": read_calls,
                    "suggestions": [
                        "Kiểm tra các câu có vấn đề",
                        "Tìm các câu hỏi có nguy cơ trùng lặp",
                        "Xem trước dữ liệu xuất BM-01",
                    ],
                }

        # Fallback offline chỉ dùng các tool tra cứu CSDL thật (không bịa dữ liệu)
        msg_l = message.lower()
        tool_calls: List[ToolAction] = []
        reply_parts: List[str] = []

        if "thống kê" in msg_l or "đếm số câu" in msg_l:
            stats = TOOL_REGISTRY["bank_stats"]["func"](self.course_id, self.db)
            tool_calls.append(ToolAction(tool="bank_stats", args={}))
            reply_parts.append(
                f"Thống kê ngân hàng câu hỏi hiện tại:\n"
                f"- Tổng số câu trong hệ thống: {stats['total_all']} câu\n"
                f"- Đã duyệt (Approved): {stats['status_counts']['approved']} câu\n"
                f"- Bản nháp (Draft): {stats['status_counts']['draft']} câu\n"
                f"- Cần xem xét (Flagged): {stats['status_counts']['flagged']} câu\n"
                f"- Đã lưu trữ (Archived): {stats['status_counts']['archived']} câu\n"
                f"- Câu bị khóa (Locked): {stats['locked_count']} câu"
            )
        elif "trùng lặp" in msg_l or "kiểm tra trùng" in msg_l:
            dups = TOOL_REGISTRY["find_duplicates"]["func"](self.course_id, self.db, threshold=0.7)
            tool_calls.append(ToolAction(tool="find_duplicates", args={"threshold": 0.7}))
            if dups:
                reply_parts.append(f"Phát hiện {len(dups)} cặp câu hỏi có độ tương đồng cao (>= 70%):")
                for d in dups[:3]:
                    reply_parts.append(
                        f"- Cặp ({d['question_1']} và {d['question_2']}): Tương đồng {d['similarity'] * 100:.1f}%\n"
                        f"  + Câu 1: {d['text_preview_1']}...\n  + Câu 2: {d['text_preview_2']}..."
                    )
            else:
                reply_parts.append("Không phát hiện cặp câu hỏi nào có nguy cơ trùng lặp (ngưỡng 70%).")
        elif "vấn đề" in msg_l or "lỗi" in msg_l or "flagged" in msg_l:
            issues = TOOL_REGISTRY["find_issues"]["func"](self.course_id, self.db)
            tool_calls.append(ToolAction(tool="find_issues", args={}))
            if issues:
                reply_parts.append(f"Có {len(issues)} câu hỏi có vấn đề cần kiểm tra:")
                for iss in issues[:3]:
                    reply_parts.append(f"- Câu {iss['question_ma']} ({iss['status']}): {', '.join(iss['reasons'])}")
            else:
                reply_parts.append("Tất cả câu hỏi hiện tại đều đạt chuẩn, không có câu nào bị đánh cờ lỗi hoặc thiếu phương án.")
        elif "xuất" in msg_l or "bm-01" in msg_l or "preview" in msg_l:
            prev = TOOL_REGISTRY["export_preview"]["func"](self.course_id, self.db)
            tool_calls.append(ToolAction(tool="export_preview", args={}))
            status_txt = "Đã đủ số lượng câu approved để xuất" if prev["is_sufficient"] else "Chưa đủ số câu approved so với kế hoạch"
            reply_parts.append(
                f"Xem trước tiến độ xuất BM-01 và đề thi:\n"
                f"- Số câu kế hoạch đề thi (Mục 5): {prev['planned_total']} câu\n"
                f"- Số câu approved thực tế (Mục 6): {prev['actual_approved_total']} câu\n"
                f"- Đánh giá: {status_txt}"
            )
        elif "ma trận" in msg_l or "xem ma trận" in msg_l:
            mat = TOOL_REGISTRY["get_matrix"]["func"](self.course_id, self.db, matrix_type="exam_matrix")
            tool_calls.append(ToolAction(tool="get_matrix", args={"matrix_type": "exam_matrix"}))
            reply_parts.append(
                f"Ma trận đề thi hiện tại ({mat['matrix_type']}):\n"
                f"- Tổng số câu đề thi: {mat['tong_cau']} câu\n"
                f"- Trạng thái duyệt: {mat['status']}\n"
                f"- Số module kiến thức: {len(mat['rows'])} module"
            )
        else:
            clean_q = re.sub(r"(tìm kiếm|tra cứu|tìm câu|xem câu|cho xem|xem|câu hỏi về)", "", msg_l).strip()
            search_res = TOOL_REGISTRY["search_questions"]["func"](self.course_id, self.db, query=clean_q or None, limit=5)
            tool_calls.append(ToolAction(tool="search_questions", args={"query": clean_q or None, "limit": 5}))
            reply_parts.append(f"Tìm thấy {search_res['total']} câu hỏi phù hợp:")
            for q in search_res["items"][:3]:
                reply_parts.append(f"- [{q['ma']}] ({q['bloom']}): {q['noi_dung'][:80]}...")

        return {
            "reply": "\n".join(reply_parts) if reply_parts else "Đã thực hiện tra cứu thông tin theo yêu cầu của bạn.",
            "type": "answer",
            "proposal": None,
            "tool_calls": tool_calls,
            "suggestions": [
                "Kiểm tra các câu có vấn đề",
                "Tìm các câu hỏi có nguy cơ trùng lặp",
                "Xem trước dữ liệu xuất BM-01",
            ],
        }

    async def _handle_edit_query_async(
        self,
        message: str,
        selected_mas: List[str],
        user_id: str,
    ) -> Dict[str, Any]:
        """Lập kế hoạch bằng Gemini Native Function Calling và sinh EditProposal qua Dry-run."""
        compact_ctx = build_compact_context(self.course_id, self.db, selected_mas, message=message)
        allowed = list(TOOL_REGISTRY.keys())
        if plan_with_gemini_agent is not _DEFAULT_SYNC_PLANNER:
            llm_plan = plan_with_gemini_agent(
                system_prompt=SYSTEM_PROMPT,
                user_message=message,
                compact_context=compact_ctx,
                allowed_tools=allowed,
                client=self.llm_client,
            )
        else:
            llm_plan = await plan_with_gemini_agent_async(
                system_prompt=SYSTEM_PROMPT,
                user_message=message,
                compact_context=compact_ctx,
                allowed_tools=allowed,
                course_id=self.course_id,
                db=self.db,
                client=self.llm_client,
            )

        if llm_plan is None:
            return {
                "reply": (
                    "Chức năng phân tích lệnh chỉnh sửa tự nhiên cần cấu hình `GEMINI_API_KEY` (dịch vụ AI chưa sẵn sàng). "
                    "Bạn có thể cấu hình khóa API hoặc tạo đề xuất trực tiếp qua bảng công cụ / API `/proposals/dry-run`."
                ),
                "type": "clarification",
                "proposal": None,
                "tool_calls": [],
                "suggestions": ["Xem thống kê ngân hàng", "Kiểm tra các câu có vấn đề"],
            }

        if llm_plan.get("mode") == "error":
            return {
                "reply": (
                    "Dịch vụ AI hiện tạm thời gián đoạn nên chưa thể lập kế hoạch chỉnh sửa. "
                    "Vui lòng thử lại sau hoặc dùng thao tác trực tiếp trên ma trận/ngân hàng."
                ),
                "type": "clarification",
                "proposal": None,
                "tool_calls": [],
                "suggestions": ["Xem thống kê ngân hàng", "Xem lại ma trận đề thi"],
            }

        tool_actions = llm_plan.get("tool_actions") or []
        read_calls = [
            ToolAction(tool=rc["tool"], args=rc.get("args", {}))
            for rc in (llm_plan.get("read_calls") or [])
        ]

        if not tool_actions:
            resp_type = "clarification" if llm_plan.get("mode") == "clarification" else "answer"
            return {
                "reply": llm_plan.get("reply") or "Tôi chưa nhận diện được thao tác chỉnh sửa cụ thể. Vui lòng nói rõ hơn yêu cầu của bạn.",
                "type": resp_type,
                "proposal": None,
                "tool_calls": read_calls,
                "suggestions": ["Tăng 1 câu vận dụng cho M1", "Khóa các câu hỏi đã chọn"],
            }

        if len(tool_actions) > MAX_TOOL_CALLS:
            tool_actions = tool_actions[:MAX_TOOL_CALLS]

        # Bảo vệ câu hỏi bị khóa (SPEC N21)
        for act in tool_actions:
            q_ma = act.get("args", {}).get("question_ma")
            if q_ma:
                q = self.db.query(QuestionModel).filter_by(course_id=self.course_id, ma=q_ma).first()
                if q and q.is_locked and act.get("tool") not in ["unlock_question"]:
                    return {
                        "reply": f"Từ chối yêu cầu: Câu hỏi {q_ma} đã bị khóa (is_locked=True). Theo quy tắc SPEC N21, trợ lý không được phép sửa đổi hoặc xóa câu hỏi đã khóa.",
                        "type": "rejected",
                        "proposal": None,
                        "tool_calls": [],
                        "suggestions": [f"Mở khóa câu {q_ma} trước", "Xem chi tiết câu " + q_ma],
                    }

        try:
            proposal = await create_proposal_async(
                course_id=self.course_id,
                lenh_goc=message,
                tool_actions=tool_actions,
                db=self.db,
                user_id=user_id,
            )

            noop_reply = discard_empty_proposal_if_noop(
                proposal,
                tool_actions,
                self.db,
                llm_reply=llm_plan.get("reply"),
            )
            if noop_reply is not None:
                return {
                    "reply": noop_reply,
                    "type": "answer",
                    "proposal": None,
                    "tool_calls": read_calls + [ToolAction(tool=a["tool"], args=a.get("args", {})) for a in tool_actions],
                    "suggestions": ["Kiểm tra các câu có vấn đề", "Xem thống kê ngân hàng"],
                }

            diff_mat_cnt = len(proposal.diff.ma_tran)
            diff_q_cnt = len(proposal.diff.cau_hoi)
            summary_lines = [
                f"Đã lập bản đề xuất chỉnh sửa **{proposal.id}** (Phạm vi: {proposal.pham_vi.value}):",
                f"- Số ô ma trận thay đổi: {diff_mat_cnt}",
                f"- Số câu hỏi bị tác động: {diff_q_cnt}",
            ]
            if proposal.canh_bao:
                summary_lines.append(f"\n⚠️ **Cảnh báo nghiệp vụ ({len(proposal.canh_bao)}):**")
                for w in proposal.canh_bao[:3]:
                    summary_lines.append(f"  • {w}")

            summary_lines.append("\n👉 Vui lòng xem bản Diff chi tiết bên dưới và bấm **Áp dụng** để lưu thay đổi hoặc **Hủy** để bỏ qua.")

            return {
                "reply": "\n".join(summary_lines),
                "type": "proposal",
                "proposal": proposal,
                "tool_calls": read_calls + [ToolAction(tool=a["tool"], args=a.get("args", {})) for a in tool_actions],
                "suggestions": ["Áp dụng đề xuất này", "Hủy bỏ đề xuất"],
            }

        except Exception as e:
            logger.error("Lỗi khi tạo EditProposal: %s", str(e), exc_info=True)
            return {
                "reply": f"Không thể tạo đề xuất thay đổi: {str(e)}",
                "type": "rejected",
                "proposal": None,
                "tool_calls": [],
                "suggestions": ["Xem thống kê ngân hàng"],
            }
