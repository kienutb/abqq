"""Planner generating tool actions via Gemini function calling with deterministic fallback (Prompt 12, SPEC N18-N25)."""

import json
import os
import re
from typing import Any, Dict, List, Optional, Tuple
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.errors import AQBBException
from app.core.logging import get_logger
from app.models.course import CourseModel
from app.models.matrix import MatrixModel, ModuleModel
from app.models.question import QuestionModel
from app.schemas.proposal import EditProposal, ToolAction
from app.services.agent.llm_helper import plan_with_gemini_agent
from app.services.agent.prompt import SYSTEM_PROMPT
from app.services.agent.proposal_engine import create_proposal, discard_empty_proposal_if_noop, undo_proposal
from app.services.agent.router import AgentRouter, IntentType
from app.services.agent.tools import TOOL_REGISTRY

logger = get_logger(__name__)
settings = get_settings()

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

    # 1. Tóm tắt ma trận (bao gồm các hàng module x bloom)
    exam_mat = db.query(MatrixModel).filter_by(course_id=course_id, matrix_type="exam_matrix").first()
    bank_mat = db.query(MatrixModel).filter_by(course_id=course_id, matrix_type="bank_matrix").first()

    # 2. Tóm tắt module
    modules = db.query(ModuleModel).filter_by(course_id=course_id).all()
    mod_summaries = [
        {"code": m.module_code, "name": m.ten, "hours": m.so_tiet, "clos": m.clo_ids}
        for m in modules
    ]

    # 3. Tóm tắt ngân hàng + chi tiết các câu hỏi được trích dẫn trong thông điệp hoặc đang chọn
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
    """Bộ lập kế hoạch (Planner) chọn tool actions và phối hợp xử lý."""

    def __init__(self, course_id: int, db: Session):
        self.course_id = course_id
        self.db = db

    def plan_and_execute(
        self,
        message: str,
        selected_question_mas: Optional[List[str]] = None,
        user_id: str = "giang_vien",
    ) -> Dict[str, Any]:
        """
        Thực thi luồng phân tích, gọi công cụ và tạo đề xuất theo đúng SPEC N18 - N25.
        """
        selected_mas = selected_question_mas or []

        # 1. Router phân loại Intent
        intent, route_meta = AgentRouter.route(message, selected_mas)
        logger.info("AgentRouter phân loại: %s cho thông điệp '%s'", intent.value, message[:50])

        # 2. Xử lý trường hợp bị từ chối (REJECTED)
        if intent == IntentType.REJECTED:
            return {
                "reply": route_meta.get("reason", "Yêu cầu của bạn bị từ chối do vi phạm quy tắc an toàn."),
                "type": "rejected",
                "proposal": None,
                "tool_calls": [],
                "suggestions": ["Xem thống kê ngân hàng", "Kiểm tra các câu hỏi có vấn đề"],
            }

        # 3. Xử lý yêu cầu hoàn tác (UNDO)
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

        # 4. Xử lý yêu cầu làm rõ (CLARIFICATION)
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

        # 5. Xử lý nhóm lệnh chỉ đọc (READ)
        if intent == IntentType.READ:
            return self._handle_read_query(message, selected_mas)

        # 6. Xử lý nhóm lệnh thay đổi (MATRIX_EDIT, BANK_EDIT, COMBINED)
        return self._handle_edit_query(message, intent, selected_mas, user_id)

    def _handle_read_query(self, message: str, selected_mas: List[str]) -> Dict[str, Any]:
        """Thực thi các tool chỉ đọc và tổng hợp câu trả lời tự nhiên."""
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
                    reply_parts.append(f"- Cặp ({d['question_1']} và {d['question_2']}): Tương đồng {d['similarity'] * 100:.1f}%\n  + Câu 1: {d['text_preview_1']}...\n  + Câu 2: {d['text_preview_2']}...")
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

        elif "tìm kiếm" in msg_l or "tra cứu" in msg_l or "tìm câu" in msg_l or "xem câu" in msg_l:
            clean_q = re.sub(r"(tìm kiếm|tra cứu|tìm câu|xem câu|cho xem|xem|câu hỏi về)", "", msg_l).strip()
            search_res = TOOL_REGISTRY["search_questions"]["func"](self.course_id, self.db, query=clean_q, limit=5)
            tool_calls.append(ToolAction(tool="search_questions", args={"query": clean_q, "limit": 5}))
            total = search_res["total"]
            reply_parts.append(f"Tìm thấy {total} câu hỏi liên quan đến '{clean_q}':")
            for q in search_res["items"][:3]:
                reply_parts.append(f"- [{q['ma']}] ({q['bloom']}): {q['noi_dung'][:80]}...")

        else:
            llm_plan = plan_with_gemini_agent(
                system_prompt=SYSTEM_PROMPT,
                user_message=message,
                compact_context=build_compact_context(self.course_id, self.db, selected_mas, message=message),
                allowed_tools=["get_matrix", "get_modules", "bank_stats", "search_questions", "find_duplicates", "find_issues", "export_preview"],
            )
            if llm_plan and llm_plan.get("reply"):
                reply_parts.append(llm_plan["reply"])
            else:
                clean_q = re.sub(r"(tìm kiếm|tra cứu|cho xem|xem|câu hỏi về)", "", message).strip()
                search_res = TOOL_REGISTRY["search_questions"]["func"](self.course_id, self.db, query=clean_q, limit=5)
                tool_calls.append(ToolAction(tool="search_questions", args={"query": clean_q, "limit": 5}))
                total = search_res["total"]
                reply_parts.append(f"Tìm thấy {total} câu hỏi liên quan đến '{clean_q}':")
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

    def _handle_edit_query(
        self,
        message: str,
        intent: IntentType,
        selected_mas: List[str],
        user_id: str,
    ) -> Dict[str, Any]:
        """Lập kế hoạch các tool actions thay đổi và sinh EditProposal qua Dry-run."""
        self._last_llm_plan: Optional[Dict[str, Any]] = None
        # Lấy danh sách actions từ Rule-based fast-path hoặc Gemini LLM planner
        tool_actions = self._generate_tool_actions(message, intent, selected_mas)

        if not tool_actions:
            llm_plan = self._last_llm_plan
            if llm_plan and llm_plan.get("reply"):
                resp_type = "answer" if llm_plan.get("mode") == "answer" else "clarification"
                return {
                    "reply": llm_plan["reply"],
                    "type": resp_type,
                    "proposal": None,
                    "tool_calls": [],
                    "suggestions": ["Tăng 1 câu vận dụng cho module 1", "Khóa các câu hỏi đã chọn"],
                }
            return {
                "reply": "Tôi chưa hiểu rõ thao tác bạn muốn thực hiện. Bạn có thể nói rõ hơn thao tác thay đổi cần làm?",
                "type": "clarification",
                "proposal": None,
                "tool_calls": [],
                "suggestions": ["Tăng 1 câu vận dụng cho module 1", "Khóa các câu hỏi đã chọn"],
            }

        # Giới hạn số tool calls (SPEC N24)
        if len(tool_actions) > MAX_TOOL_CALLS:
            tool_actions = tool_actions[:MAX_TOOL_CALLS]

        # Kiểm tra bảo vệ câu hỏi bị khóa (SPEC N21)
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
            # Thực thi mô phỏng qua Dry-run sandbox và tạo EditProposal (SPEC N18, N19)
            proposal = create_proposal(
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
                llm_reply=self._last_llm_plan.get("reply") if self._last_llm_plan else None,
            )
            if noop_reply is not None:
                return {
                    "reply": noop_reply,
                    "type": "answer",
                    "proposal": None,
                    "tool_calls": [ToolAction(tool=a.get("tool"), args=a.get("args", {})) for a in tool_actions],
                    "suggestions": ["Kiểm tra các câu có vấn đề", "Xem thống kê ngân hàng"],
                }

            # Soạn thảo phản hồi tóm tắt đề xuất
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
                "tool_calls": [ToolAction(tool=a.get("tool"), args=a.get("args", {})) for a in tool_actions],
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

    def _generate_tool_actions(
        self,
        message: str,
        intent: IntentType,
        selected_mas: List[str],
    ) -> List[Dict[str, Any]]:
        """Sinh danh sách Tool Actions phù hợp với lệnh của người dùng."""
        msg_l = message.lower()
        actions: List[Dict[str, Any]] = []

        # 1. Thao tác trên câu hỏi đã chọn
        if selected_mas and ("câu đã chọn" in msg_l or "các câu đang chọn" in msg_l or "đã chọn" in msg_l):
            if "khóa" in msg_l and "mở" not in msg_l:
                for ma in selected_mas:
                    actions.append({"tool": "lock_question", "args": {"question_ma": ma}})
                return actions
            elif "mở khóa" in msg_l:
                for ma in selected_mas:
                    actions.append({"tool": "unlock_question", "args": {"question_ma": ma}})
                return actions
            elif "lưu trữ" in msg_l or "archive" in msg_l:
                for ma in selected_mas:
                    actions.append({"tool": "archive_question", "args": {"question_ma": ma}})
                return actions

        # 2. Khóa / Mở khóa câu hỏi theo mã cụ thể
        lock_match = re.search(r"khóa (câu )?([C\d-]+)", message, re.IGNORECASE)
        if lock_match and "mở" not in msg_l:
            q_ma = lock_match.group(2).upper()
            return [{"tool": "lock_question", "args": {"question_ma": q_ma}}]

        unlock_match = re.search(r"mở khóa (câu )?([C\d-]+)", message, re.IGNORECASE)
        if unlock_match:
            q_ma = unlock_match.group(2).upper()
            return [{"tool": "unlock_question", "args": {"question_ma": q_ma}}]

        # 3. Lưu trữ (Archive) câu hỏi theo mã
        archive_match = re.search(r"(lưu trữ|archive|xóa) (câu )?([C\d-]+)", message, re.IGNORECASE)
        if archive_match and "mở" not in msg_l:
            q_ma = archive_match.group(3).upper()
            return [{"tool": "archive_question", "args": {"question_ma": q_ma}}]

        # 4. Khôi phục (Restore) câu hỏi
        restore_match = re.search(r"khôi phục (câu )?([C\d-]+)", message, re.IGNORECASE)
        if restore_match:
            q_ma = restore_match.group(2).upper()
            return [{"tool": "restore_question", "args": {"question_ma": q_ma}}]

        # 5. Sửa câu hỏi (Update Question)
        update_match = re.search(r"sửa (câu )?([C\d-]+)", message, re.IGNORECASE)
        if update_match and ("?" not in message and "hợp lý" not in msg_l and "đúng chưa" not in msg_l):
            q_ma = update_match.group(2).upper()
            args: Dict[str, Any] = {"question_ma": q_ma}
            # Tìm đáp án mới nếu có
            ans_match = re.search(r"đáp án( thành)? ([A-D])\b", message, re.IGNORECASE)
            if ans_match:
                args["dap_an_dung"] = ans_match.group(2).upper()
            # Tìm nội dung mới nếu có
            content_match = re.search(r"nội dung( thành)?:?\s*['\"](.*?)['\"]", message, re.IGNORECASE)
            if content_match:
                args["noi_dung"] = content_match.group(2)
            elif "đáp án" not in msg_l and len(message.strip()) <= 45:
                args["noi_dung"] = f"Nội dung câu hỏi {q_ma} đã được cập nhật bởi trợ lý"
            if len(args) > 1:
                return [{"tool": "update_question", "args": args}]

        # 6. Sửa ô ma trận (Set Cell)
        set_cell_match = re.search(r"(sửa|đổi|tăng|giảm|set) ô (M\d+)[-_](\w+)( thành| lên| xuống| là)? (\d+)", message, re.IGNORECASE)
        if set_cell_match:
            mod_id = set_cell_match.group(2).upper()
            bloom_lvl = set_cell_match.group(3).lower()
            val = int(set_cell_match.group(5))
            return [{
                "tool": "set_cell",
                "args": {
                    "matrix_type": "exam_matrix",
                    "module_id": mod_id,
                    "bloom_level": bloom_lvl,
                    "count": val,
                },
            }]

        # 7. Đổi quy mô đề thi (Set Exam Size)
        exam_size_match = re.search(r"(tổng số câu|quy mô đề|số câu đề thi)( thành| là)? (\d+)", message, re.IGNORECASE)
        if exam_size_match:
            val = int(exam_size_match.group(3))
            return [{"tool": "set_exam_size", "args": {"new_size": val}}]

        # 8. Di chuyển câu giữa 2 ô ma trận (Move Between Cells)
        move_match = re.search(r"chuyển (\d+) câu từ (M\d+)[-_](\w+) sang (M\d+)[-_](\w+)", message, re.IGNORECASE)
        if move_match:
            count_val = int(move_match.group(1))
            from_m = move_match.group(2).upper()
            from_b = move_match.group(3).lower()
            to_m = move_match.group(4).upper()
            to_b = move_match.group(5).lower()
            return [{
                "tool": "move_between_cells",
                "args": {
                    "matrix_type": "exam_matrix",
                    "from_module": from_m,
                    "from_bloom": from_b,
                    "to_module": to_m,
                    "to_bloom": to_b,
                    "count": count_val,
                },
            }]

        # 9. Thêm câu hỏi vào ô (Add Questions)
        add_q_match = re.search(r"(thêm|sinh thêm) (\d+) câu vào ô (M\d+)[-_](\w+)", message, re.IGNORECASE)
        if add_q_match:
            cnt = int(add_q_match.group(2))
            mod_id = add_q_match.group(3).upper()
            bl = add_q_match.group(4).lower()
            return [{
                "tool": "add_questions",
                "args": {"module_id": mod_id, "bloom": bl, "count": cnt},
            }]

        # 10. Chạy Critic (Run Critic)
        if "chạy critic" in msg_l or "thẩm định lại" in msg_l:
            return [{"tool": "run_critic", "args": {}}]

        # 11. Nếu không khớp regex fast-path, gọi Gemini AI suy luận tool calls
        llm_plan = plan_with_gemini_agent(
            system_prompt=SYSTEM_PROMPT,
            user_message=message,
            compact_context=build_compact_context(self.course_id, self.db, selected_mas, message=message),
            allowed_tools=list(TOOL_REGISTRY.keys()),
        )
        if llm_plan:
            self._last_llm_plan = llm_plan
            if llm_plan.get("tool_actions"):
                return llm_plan["tool_actions"]

        return actions

