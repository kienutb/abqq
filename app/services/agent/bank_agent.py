"""Question Bank Edit Agent specialized in Question Authoring, Critic, and Bank Maintenance (Prompt 12, SPEC N18-N25)."""

import re
from typing import Any, Dict, List, Optional
from sqlalchemy.orm import Session

from app.core.logging import get_logger
from app.models.question import QuestionModel
from app.schemas.agent import ChatMessageResponse
from app.schemas.proposal import EditProposal, ToolAction
from app.services.agent.llm_helper import plan_with_gemini_agent
from app.services.agent.planner import build_compact_context
from app.services.agent.proposal_engine import create_proposal, discard_empty_proposal_if_noop, undo_proposal
from app.services.agent.tools import TOOL_REGISTRY

logger = get_logger(__name__)

BANK_AGENT_PROMPT = """Bạn là Trợ lý AI Chuyên gia Biên tập & Thẩm định Ngân hàng câu hỏi của hệ thống AQBB (Question Bank Editorial & Critic Assistant).
Nhiệm vụ cốt lõi:
1. Hỗ trợ giảng viên chỉnh sửa nội dung câu hỏi, đổi đáp án (A, B, C, D), sửa phương án nhiễu, chuyển mức Bloom, bổ sung giải thích chi tiết và barem chấm điểm.
2. Thẩm định độc lập 4 lớp chất lượng câu hỏi (Critic Engine):
   - Ngôn ngữ sư phạm & thể thức trắc nghiệm chuẩn đại học.
   - Phù hợp mức tư duy Bloom.
   - Tính duy nhất và tường minh của đáp án đúng.
   - Phát hiện trùng lặp ngữ nghĩa (Cosine similarity >= 85%).
3. BẢO VỆ DỮ LIỆU & NGUYÊN TẮC BẤT BIẾN:
   - Các câu hỏi có `is_locked = True` TUYỆT ĐỐI KHÔNG ĐƯỢC PHÉP sửa đổi hoặc xóa nếu chưa mở khóa.
   - Xóa câu hỏi luôn là LƯU TRỮ (archived), không bao giờ xóa vật lý khỏi CSDL.
   - Mã câu hỏi bất biến dạng `C[m]-[bloom]-[seq]` không bao giờ tái sử dụng.
4. Mọi lệnh chỉnh sửa ĐỀU PHẢI TẠO BẢN ĐỀ XUẤT EditProposal qua cơ chế Dry-run xem trước kèm bản Diff trước/sau. Tuyệt đối không ghi đè DB trực tiếp.
"""


class QuestionBankAgent:
    """Agent chuyên trách biên tập nội dung, đáp án và thẩm định chất lượng ngân hàng câu hỏi."""

    AGENT_TYPE = "bank"
    AGENT_TITLE = "Trợ lý AI Ngân hàng câu hỏi"

    def __init__(self, course_id: int, db: Session):
        self.course_id = course_id
        self.db = db

    def plan_and_execute(
        self,
        message: str,
        selected_question_mas: Optional[List[str]] = None,
        user_id: str = "giang_vien",
    ) -> ChatMessageResponse:
        """Xử lý yêu cầu chuyên biệt cho Ngân hàng câu hỏi."""
        msg_l = message.strip().lower()
        selected_mas = selected_question_mas or []

        # 1. Kiểm tra yêu cầu Hoàn tác (Undo)
        if any(re.search(p, msg_l) for p in [r"^hoàn tác", r"^undo", r"hủy lệnh vừa rồi"]):
            try:
                res = undo_proposal(self.course_id, proposal_id=None, db=self.db, user_id=user_id)
                return ChatMessageResponse(
                    reply=f"Đã hoàn tác thành công đề xuất chỉnh sửa ngân hàng gần nhất ({res['proposal_id']}) và khôi phục dữ liệu câu hỏi trước đó.",
                    type="undo",
                    agent_type=self.AGENT_TYPE,
                    agent_title=self.AGENT_TITLE,
                    tool_calls=[ToolAction(tool="undo", args={"proposal_id": res["proposal_id"]})],
                    suggestions=["Xem lại danh sách câu hỏi", "Kiểm tra các câu hỏi có vấn đề"],
                    conversation_id=f"bank_{self.course_id}",
                )
            except Exception as e:
                return ChatMessageResponse(
                    reply=f"Không thể hoàn tác ngân hàng câu hỏi: {str(e)}",
                    type="rejected",
                    agent_type=self.AGENT_TYPE,
                    agent_title=self.AGENT_TITLE,
                    conversation_id=f"bank_{self.course_id}",
                )

        # 2. Kiểm tra trùng lặp (Duplicate Detection)
        if any(k in msg_l for k in ["trùng lặp", "kiểm tra trùng", "câu tương tự", "duplicate"]):
            return self._handle_find_duplicates()

        # 3. Kiểm tra câu hỏi bị gắn cờ / lỗi (Critic issues check)
        if any(k in msg_l for k in ["lỗi", "vấn đề", "flagged", "chưa đạt", "critic", "thẩm định"]):
            return self._handle_find_issues()

        # 4. Thống kê ngân hàng (Bank statistics)
        if any(k in msg_l for k in ["thống kê", "tình hình", "bao nhiêu câu", "số lượng câu"]):
            return self._handle_bank_stats()

        # 5. Tra cứu chi tiết một câu hỏi
        q_match = re.search(r"xem (chi tiết )?(câu )?([C\d-]+)", message, re.IGNORECASE)
        if q_match:
            q_ma = q_match.group(3).upper()
            return self._handle_get_question_detail(q_ma)

        # 6. Xử lý nhóm lệnh thay đổi câu hỏi -> Tạo EditProposal
        return self._handle_edit_questions(message, selected_mas, user_id)

    def _handle_find_duplicates(self) -> ChatMessageResponse:
        """Kiểm tra các cặp câu hỏi có độ tương đồng cao trong ngân hàng."""
        dups = TOOL_REGISTRY["find_duplicates"]["func"](self.course_id, self.db, threshold=0.75)
        if dups:
            lines = [f"⚠️ **Phát hiện {len(dups)} cặp câu hỏi có nguy cơ trùng lặp cao (>= 75%):**"]
            for d in dups[:5]:
                lines.append(
                    f"- Cặp **{d['question_1']}** và **{d['question_2']}** (Tương đồng: **{d['similarity'] * 100:.1f}%**):\n"
                    f"  + Câu 1: *{d['text_preview_1'][:70]}...*\n"
                    f"  + Câu 2: *{d['text_preview_2'][:70]}...*"
                )
            lines.append("\n💡 **Khuyến nghị:** Bạn có thể yêu cầu tôi lưu trữ (archive) một trong hai câu hoặc sinh lại nội dung khác biệt.")
            reply_txt = "\n".join(lines)
        else:
            reply_txt = "✅ **Không phát hiện câu hỏi nào bị trùng lặp!** Các câu hỏi trong ngân hàng đều có độ độc lập ngữ nghĩa cao."

        return ChatMessageResponse(
            reply=reply_txt,
            type="answer",
            agent_type=self.AGENT_TYPE,
            agent_title=self.AGENT_TITLE,
            tool_calls=[ToolAction(tool="find_duplicates", args={"threshold": 0.75})],
            suggestions=["Kiểm tra các câu có vấn đề", "Thống kê ngân hàng câu hỏi"],
            conversation_id=f"bank_{self.course_id}",
        )

    def _handle_find_issues(self) -> ChatMessageResponse:
        """Tìm các câu hỏi có vấn đề hoặc bị gắn cờ."""
        issues = TOOL_REGISTRY["find_issues"]["func"](self.course_id, self.db)
        if issues:
            lines = [f"⚠️ **Phát hiện {len(issues)} câu hỏi cần xem xét hoặc bị Critic gắn cờ:**"]
            for iss in issues[:5]:
                reasons_str = ", ".join(iss.get("reasons", []))
                lines.append(f"- **{iss['question_ma']}** (`{iss['status']}`): {reasons_str}")
            lines.append("\n💡 Bạn có thể chọn câu hỏi trên bảng và ra lệnh cho tôi sửa đáp án hoặc bổ sung phương án.")
            reply_txt = "\n".join(lines)
        else:
            reply_txt = "✅ **100% câu hỏi trong ngân hàng đều đạt chuẩn!** Không có câu nào bị gắn cờ lỗi hoặc thiếu phương án."

        return ChatMessageResponse(
            reply=reply_txt,
            type="answer",
            agent_type=self.AGENT_TYPE,
            agent_title=self.AGENT_TITLE,
            tool_calls=[ToolAction(tool="find_issues", args={})],
            suggestions=["Tìm các câu trùng lặp", "Thống kê ngân hàng câu hỏi"],
            conversation_id=f"bank_{self.course_id}",
        )

    def _handle_bank_stats(self) -> ChatMessageResponse:
        """Báo cáo thống kê chi tiết ngân hàng câu hỏi."""
        stats = TOOL_REGISTRY["bank_stats"]["func"](self.course_id, self.db)
        sc = stats["status_counts"]
        reply_txt = (
            f"📊 **Báo cáo tình trạng Ngân hàng câu hỏi:**\n"
            f"- Tổng số câu trong kho: **{stats['total_all']} câu**\n"
            f"- Đã duyệt chính thức (Approved): **{sc['approved']} câu**\n"
            f"- Bản nháp (Draft): **{sc['draft']} câu**\n"
            f"- Cần rà soát (Flagged): **{sc['flagged']} câu**\n"
            f"- Đã lưu trữ (Archived): **{sc['archived']} câu**\n"
            f"- Câu hỏi đã khóa bảo vệ: **{stats['locked_count']} câu**"
        )
        return ChatMessageResponse(
            reply=reply_txt,
            type="answer",
            agent_type=self.AGENT_TYPE,
            agent_title=self.AGENT_TITLE,
            tool_calls=[ToolAction(tool="bank_stats", args={})],
            suggestions=["Kiểm tra trùng lặp", "Kiểm tra câu lỗi"],
            conversation_id=f"bank_{self.course_id}",
        )

    def _handle_get_question_detail(self, q_ma: str) -> ChatMessageResponse:
        """Xem chi tiết một câu hỏi cụ thể."""
        q = self.db.query(QuestionModel).filter_by(course_id=self.course_id, ma=q_ma).first()
        if not q:
            return ChatMessageResponse(
                reply=f"Không tìm thấy câu hỏi có mã **{q_ma}** trong ngân hàng của học phần này.",
                type="answer",
                agent_type=self.AGENT_TYPE,
                agent_title=self.AGENT_TITLE,
                conversation_id=f"bank_{self.course_id}",
            )

        opts_lines = []
        if q.phuong_an:
            for k, v in q.phuong_an.items():
                mark = "✅ " if k.upper() == (q.dap_an_dung or "").upper() else "   "
                opts_lines.append(f"{mark}**{k}.** {v}")

        reply_txt = (
            f"📝 **Chi tiết câu hỏi {q.ma}** (Module: `{q.module_id}` | Mức: `{q.bloom}` | Trạng thái: `{q.status}`):\n"
            f"**Nội dung:**\n{q.noi_dung}\n\n"
            f"**Phương án:**\n" + "\n".join(opts_lines) + f"\n\n"
            f"**Đáp án đúng:** `{q.dap_an_dung}`\n"
            f"**Giải thích:** {q.giai_thich or 'Chưa có lời giải thích.'}\n"
            f"**Khóa bảo vệ:** {'Đang khóa 🔒' if q.is_locked else 'Mở khóa 🔓'}"
        )
        return ChatMessageResponse(
            reply=reply_txt,
            type="answer",
            agent_type=self.AGENT_TYPE,
            agent_title=self.AGENT_TITLE,
            suggestions=[f"Sửa câu {q_ma} đáp án thành B", f"Khóa câu {q_ma}"],
            conversation_id=f"bank_{self.course_id}",
        )

    def _handle_edit_questions(
        self,
        message: str,
        selected_mas: List[str],
        user_id: str,
    ) -> ChatMessageResponse:
        """Phân tích lệnh và tạo EditProposal chỉnh sửa ngân hàng câu hỏi."""
        msg_l = message.lower()
        tool_actions: List[Dict[str, Any]] = []

        # 1. Thao tác trên danh sách câu đã chọn
        if selected_mas and ("câu đã chọn" in msg_l or "đang chọn" in msg_l or "đã chọn" in msg_l):
            if "khóa" in msg_l and "mở" not in msg_l:
                for ma in selected_mas:
                    tool_actions.append({"tool": "lock_question", "args": {"question_ma": ma}})
            elif "mở khóa" in msg_l:
                for ma in selected_mas:
                    tool_actions.append({"tool": "unlock_question", "args": {"question_ma": ma}})
            elif "lưu trữ" in msg_l or "archive" in msg_l or "xóa" in msg_l:
                for ma in selected_mas:
                    tool_actions.append({"tool": "archive_question", "args": {"question_ma": ma, "reason": "Lưu trữ theo lệnh giảng viên"}})

        # 2. Khóa / Mở khóa theo mã câu cụ thể
        lock_match = re.search(r"khóa (câu )?([C\d-]+)", message, re.IGNORECASE)
        if lock_match and "mở" not in msg_l and not tool_actions:
            q_ma = lock_match.group(2).upper()
            tool_actions.append({"tool": "lock_question", "args": {"question_ma": q_ma}})

        unlock_match = re.search(r"mở khóa (câu )?([C\d-]+)", message, re.IGNORECASE)
        if unlock_match and not tool_actions:
            q_ma = unlock_match.group(2).upper()
            tool_actions.append({"tool": "unlock_question", "args": {"question_ma": q_ma}})

        # 3. Lưu trữ / Khôi phục câu hỏi
        archive_match = re.search(r"(lưu trữ|xóa|archive) (câu )?([C\d-]+)", message, re.IGNORECASE)
        if archive_match and not tool_actions:
            q_ma = archive_match.group(3).upper()
            tool_actions.append({"tool": "archive_question", "args": {"question_ma": q_ma, "reason": "Người dùng yêu cầu lưu trữ"}})

        restore_match = re.search(r"(khôi phục|restore) (câu )?([C\d-]+)", message, re.IGNORECASE)
        if restore_match and not tool_actions:
            q_ma = restore_match.group(3).upper()
            tool_actions.append({"tool": "restore_question", "args": {"question_ma": q_ma}})

        # 4. Sửa đáp án câu hỏi (ví dụ: "Sửa câu C1-1-001 đáp án thành B")
        ans_match = re.search(r"sửa (câu )?([C\d-]+).*đáp án (thành|=|sang)?\s*([A-D])", message, re.IGNORECASE)
        if ans_match:
            q_ma = ans_match.group(2).upper()
            new_ans = ans_match.group(4).upper()
            tool_actions.append({
                "tool": "update_question",
                "args": {"question_ma": q_ma, "dap_an_dung": new_ans},
            })

        # 5. Nếu không khớp rule nhanh, gọi Gemini để hiểu ngôn ngữ tự nhiên
        llm_plan: Optional[Dict[str, Any]] = None
        if not tool_actions:
            llm_plan = plan_with_gemini_agent(
                system_prompt=BANK_AGENT_PROMPT,
                user_message=message,
                compact_context=build_compact_context(
                    self.course_id,
                    self.db,
                    selected_question_mas=selected_mas,
                    message=message,
                ),
                allowed_tools=[
                    "update_question",
                    "archive_question",
                    "restore_question",
                    "lock_question",
                    "unlock_question",
                    "add_questions",
                    "run_critic",
                ],
            )
            if llm_plan and llm_plan.get("tool_actions"):
                tool_actions = llm_plan["tool_actions"]
            elif llm_plan and llm_plan.get("reply"):
                return ChatMessageResponse(
                    reply=llm_plan["reply"],
                    type="answer" if llm_plan.get("mode") == "answer" else "clarification",
                    agent_type=self.AGENT_TYPE,
                    agent_title=self.AGENT_TITLE,
                    suggestions=[
                        "Kiểm tra câu hỏi trùng lặp",
                        "Kiểm tra câu hỏi có vấn đề",
                        "Thống kê toàn bộ ngân hàng câu hỏi",
                    ],
                    conversation_id=f"bank_{self.course_id}",
                )

        # 6. Nếu vẫn không có thao tác cụ thể
        if not tool_actions:
            return ChatMessageResponse(
                reply=(
                    "Tôi là **Trợ lý AI Ngân hàng câu hỏi**. Bạn có thể yêu cầu tôi thực hiện các lệnh sau:\n"
                    "1. *'Sửa câu C1-1-001 đáp án thành B'*\n"
                    "2. *'Kiểm tra các câu hỏi có nguy cơ trùng lặp'*\n"
                    "3. *'Kiểm tra câu hỏi bị lỗi hoặc gắn cờ'*\n"
                    "4. *'Khóa câu C1-1-001'* hoặc *'Mở khóa câu C1-1-001'*\n"
                    "5. *'Lưu trữ câu C1-1-001'* (xóa mềm)\n"
                    "6. *'Xem chi tiết câu C1-1-001'*"
                ),
                type="clarification",
                agent_type=self.AGENT_TYPE,
                agent_title=self.AGENT_TITLE,
                suggestions=[
                    "Kiểm tra câu hỏi trùng lặp",
                    "Kiểm tra câu hỏi có vấn đề",
                    "Thống kê toàn bộ ngân hàng câu hỏi",
                ],
                conversation_id=f"bank_{self.course_id}",
            )

        # Kiểm tra bảo vệ câu hỏi bị khóa (SPEC N21)
        for act in tool_actions:
            q_ma = act.get("args", {}).get("question_ma")
            if q_ma:
                q = self.db.query(QuestionModel).filter_by(course_id=self.course_id, ma=q_ma).first()
                if q and q.is_locked and act.get("tool") not in ["unlock_question"]:
                    return ChatMessageResponse(
                        reply=f"❌ **Từ chối thao tác:** Câu hỏi **{q_ma}** đã được khóa bảo vệ (`is_locked=True`). Theo quy định SPEC N21, không được phép chỉnh sửa hoặc lưu trữ câu hỏi đã khóa. Vui lòng mở khóa câu này trước nếu cần thay đổi.",
                        type="rejected",
                        agent_type=self.AGENT_TYPE,
                        agent_title=self.AGENT_TITLE,
                        suggestions=[f"Mở khóa câu {q_ma}", f"Xem chi tiết câu {q_ma}"],
                        conversation_id=f"bank_{self.course_id}",
                    )

        try:
            # Tạo EditProposal qua Dry-run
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
                llm_reply=llm_plan.get("reply") if llm_plan else None,
            )
            if noop_reply is not None:
                return ChatMessageResponse(
                    reply=noop_reply,
                    type="answer",
                    agent_type=self.AGENT_TYPE,
                    agent_title=self.AGENT_TITLE,
                    tool_calls=[ToolAction(tool=a["tool"], args=a["args"]) for a in tool_actions],
                    suggestions=["Kiểm tra các câu trùng lặp", "Thống kê ngân hàng câu hỏi"],
                    conversation_id=f"bank_{self.course_id}",
                )

            diff_cnt = len(proposal.diff.cau_hoi)
            summary_lines = [
                f"📚 **Trợ lý Ngân hàng câu hỏi đã tạo đề xuất {proposal.id}:**",
                f"- Số câu hỏi bị tác động: **{diff_cnt} câu**",
                f"- Phạm vi: `{proposal.pham_vi.value}`",
            ]
            if proposal.canh_bao:
                summary_lines.append(f"\n⚠️ **Cảnh báo sư phạm & Critic ({len(proposal.canh_bao)}):**")
                for w in proposal.canh_bao:
                    summary_lines.append(f"  • {w}")

            summary_lines.append("\n👉 Bấm **Áp dụng** bên dưới để ghi nhận thay đổi vào ngân hàng (kích hoạt kiểm định Critic lại) hoặc bấm **Hủy** để giữ nguyên.")

            return ChatMessageResponse(
                reply="\n".join(summary_lines),
                type="proposal",
                agent_type=self.AGENT_TYPE,
                agent_title=self.AGENT_TITLE,
                proposal=proposal,
                tool_calls=[ToolAction(tool=a["tool"], args=a["args"]) for a in tool_actions],
                suggestions=["Áp dụng đề xuất này", "Hủy bỏ đề xuất"],
                conversation_id=f"bank_{self.course_id}",
            )

        except Exception as e:
            logger.error("Lỗi tạo đề xuất ngân hàng câu hỏi: %s", str(e), exc_info=True)
            return ChatMessageResponse(
                reply=f"Không thể lập đề xuất ngân hàng câu hỏi: {str(e)}",
                type="rejected",
                agent_type=self.AGENT_TYPE,
                agent_title=self.AGENT_TITLE,
                conversation_id=f"bank_{self.course_id}",
            )
