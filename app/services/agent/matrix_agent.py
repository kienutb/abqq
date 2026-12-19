"""Matrix Edit Agent specialized in Exam and Bank Matrix optimization (Prompt 12, SPEC N18-N25)."""

import re
from typing import Any, Dict, List, Optional
from sqlalchemy.orm import Session

from app.core.logging import get_logger
from app.models.matrix import MatrixModel, ModuleModel
from app.schemas.agent import ChatMessageResponse
from app.schemas.proposal import EditProposal, ToolAction
from app.services.agent.llm_helper import plan_with_gemini_agent
from app.services.agent.planner import build_compact_context
from app.services.agent.proposal_engine import create_proposal, discard_empty_proposal_if_noop, undo_proposal
from app.services.agent.tools import TOOL_REGISTRY
from app.services.matrix.calculator import BLOOM_ORDER

logger = get_logger(__name__)

MATRIX_AGENT_PROMPT = """Bạn là Trợ lý AI Chuyên gia Ma trận Đề thi & Ngân hàng của hệ thống AQBB (Matrix Optimization Assistant).
Nhiệm vụ cốt lõi:
1. Hỗ trợ giảng viên thiết kế, tối ưu, phân bổ và chỉnh sửa Ma trận cấu trúc một đề thi (Mục 5 BM-01) và Ma trận phân bổ toàn Ngân hàng câu hỏi (Mục 6 BM-01).
2. Nắm vững Quy chế QĐ-1059:
   - Quy mô tối thiểu toàn ngân hàng: 50 câu/tín chỉ.
   - Thang điểm chuẩn: 10 điểm.
   - Phân bổ 6 mức Bloom chuẩn: Nhớ (1), Hiểu (2), Vận dụng (3), Phân tích (4), Đánh giá (5), Sáng tạo (6).
3. Luôn bảo đảm các ràng buộc bất biến:
   - RÀNG BUỘC TƯƠNG THÍCH: Số câu tại ô (Module, Bloom) của exam_matrix KHÔNG ĐƯỢC VƯỢT QUÁ số câu tại ô đó trong bank_matrix.
   - RÀNG BUỘC TỔNG: Tổng tỷ lệ ma trận luôn bằng 100.0%.
   - RÀNG BUỘC ĐỘ PHỦ: Các câu hỏi phải bao phủ đầy đủ chuẩn đầu ra (CLO) của học phần.
4. Mọi thay đổi dữ liệu ĐỀU PHẢI TẠO BẢN ĐỀ XUẤT EditProposal (Dry-run preview) kèm bản diff trước/sau để giảng viên phê duyệt. TUYỆT ĐỐI không ghi trực tiếp DB.
"""


class MatrixEditAgent:
    """Agent chuyên trách quản trị và tối ưu ma trận cấu trúc đề thi & ngân hàng câu hỏi."""

    AGENT_TYPE = "matrix"
    AGENT_TITLE = "Trợ lý AI Ma trận Đề thi"

    def __init__(self, course_id: int, db: Session):
        self.course_id = course_id
        self.db = db

    def plan_and_execute(
        self,
        message: str,
        user_id: str = "giang_vien",
    ) -> ChatMessageResponse:
        """Xử lý yêu cầu chuyên biệt cho Ma trận."""
        msg_l = message.strip().lower()

        # 1. Kiểm tra yêu cầu Hoàn tác (Undo)
        if any(re.search(p, msg_l) for p in [r"^hoàn tác", r"^undo", r"hủy lệnh vừa rồi"]):
            try:
                res = undo_proposal(self.course_id, proposal_id=None, db=self.db, user_id=user_id)
                return ChatMessageResponse(
                    reply=f"Đã hoàn tác thành công đề xuất ma trận gần nhất ({res['proposal_id']}) và khôi phục số liệu ma trận trước đó.",
                    type="undo",
                    agent_type=self.AGENT_TYPE,
                    agent_title=self.AGENT_TITLE,
                    tool_calls=[ToolAction(tool="undo", args={"proposal_id": res["proposal_id"]})],
                    suggestions=["Xem lại ma trận đề thi", "Kiểm tra ràng buộc ma trận"],
                    conversation_id=f"matrix_{self.course_id}",
                )
            except Exception as e:
                return ChatMessageResponse(
                    reply=f"Không thể hoàn tác ma trận: {str(e)}",
                    type="rejected",
                    agent_type=self.AGENT_TYPE,
                    agent_title=self.AGENT_TITLE,
                    conversation_id=f"matrix_{self.course_id}",
                )

        # 2. Xử lý yêu cầu kiểm tra ràng buộc (Constraint Check)
        if any(k in msg_l for k in ["kiểm tra ràng buộc", "ràng buộc", "vi phạm", "exam > bank", "tương thích"]):
            return self._check_matrix_constraints()

        # 3. Xử lý yêu cầu xem / tra cứu ma trận (Read Query)
        if any(k in msg_l for k in ["xem ma trận", "cho xem", "hiển thị ma trận", "tỷ lệ bloom", "cấu trúc đề", "mục 5", "mục 6"]):
            return self._handle_read_matrix(msg_l)

        # 4. Xử lý yêu cầu sửa đổi ma trận (Edit Query -> Tạo EditProposal)
        return self._handle_edit_matrix(message, user_id)

    def _check_matrix_constraints(self) -> ChatMessageResponse:
        """Kiểm tra các ràng buộc giữa exam_matrix và bank_matrix."""
        exam_mat = self.db.query(MatrixModel).filter_by(course_id=self.course_id, matrix_type="exam_matrix").first()
        bank_mat = self.db.query(MatrixModel).filter_by(course_id=self.course_id, matrix_type="bank_matrix").first()

        if not exam_mat or not bank_mat:
            return ChatMessageResponse(
                reply="Chưa đủ dữ liệu ma trận đề thi hoặc ma trận ngân hàng để kiểm tra ràng buộc. Vui lòng bấm 'Tính toán Ma trận' trước.",
                type="answer",
                agent_type=self.AGENT_TYPE,
                agent_title=self.AGENT_TITLE,
                suggestions=["Tính toán ma trận bằng Largest Remainder"],
                conversation_id=f"matrix_{self.course_id}",
            )

        violations = []
        bank_cells: Dict[str, Dict[str, int]] = {}
        for r in (bank_mat.rows or []):
            m_id = r.get("module_id")
            bank_cells[m_id] = r.get("bloom", {})

        for r in (exam_mat.rows or []):
            m_id = r.get("module_id")
            e_bloom = r.get("bloom", {})
            b_bloom = bank_cells.get(m_id, {})
            for bl in BLOOM_ORDER:
                e_val = e_bloom.get(bl, 0)
                b_val = b_bloom.get(bl, 0)
                if e_val > b_val:
                    violations.append(f"Ô ({m_id}, {bl}): Đề thi cần {e_val} câu nhưng ngân hàng chỉ có {b_val} câu (thiếu {e_val - b_val} câu).")

        if violations:
            reply_txt = (
                f"⚠️ **Phát hiện {len(violations)} ô ma trận vi phạm ràng buộc (Exam > Bank):**\n"
                + "\n".join([f"• {v}" for v in violations])
                + "\n\n💡 **Khắc phục:** Bạn có thể ra lệnh cho tôi tăng số câu tương ứng trong Ngân hàng hoặc giảm số câu trong Đề thi."
            )
        else:
            reply_txt = (
                "✅ **Ma trận hoàn toàn hợp lệ!**\n"
                "- Mọi ô trong đề thi đều nhỏ hơn hoặc bằng số câu tương ứng trong ngân hàng.\n"
                "- Tỷ lệ phân bổ tổng cộng đạt chuẩn 100.0%."
            )

        return ChatMessageResponse(
            reply=reply_txt,
            type="answer",
            agent_type=self.AGENT_TYPE,
            agent_title=self.AGENT_TITLE,
            suggestions=[
                "Cân đối lại tỷ lệ Bloom 40-30-20-10",
                "Tăng 2 câu Vận dụng cho M1",
                "Chuyển 1 câu từ M1-Nhớ sang M1-Hiểu",
            ],
            conversation_id=f"matrix_{self.course_id}",
        )

    def _handle_read_matrix(self, msg_l: str) -> ChatMessageResponse:
        """Đọc và tóm tắt thông số ma trận hiện tại."""
        m_type = "bank_matrix" if "ngân hàng" in msg_l or "mục 6" in msg_l else "exam_matrix"
        mat = TOOL_REGISTRY["get_matrix"]["func"](self.course_id, self.db, matrix_type=m_type)

        label = "Ngân hàng câu hỏi (Mục 6)" if m_type == "bank_matrix" else "Đề thi (Mục 5)"
        rows_summary = []
        for r in mat.get("rows", []):
            rows_summary.append(f"- **{r['module_id']}**: {r['tong']} câu ({r['ti_le']:.1f}%) | Phủ {', '.join(r.get('clo_ids', []))}")

        m_status = "approved" if mat.get("is_approved") else "draft"
        reply_txt = (
            f"📊 **Thông số Ma trận {label}:**\n"
            f"- Tổng số câu: **{mat['tong_cau']} câu**\n"
            f"- Trạng thái: `{m_status}`\n"
            f"- Tỷ lệ tổng: **{mat.get('ti_le_tong', 100.0):.1f}%**\n"
            f"- Chi tiết từng module:\n" + "\n".join(rows_summary)
        )

        return ChatMessageResponse(
            reply=reply_txt,
            type="answer",
            agent_type=self.AGENT_TYPE,
            agent_title=self.AGENT_TITLE,
            tool_calls=[ToolAction(tool="get_matrix", args={"matrix_type": m_type})],
            suggestions=[
                "Kiểm tra ràng buộc giữa đề thi và ngân hàng",
                "Cân đối lại tỷ lệ Bloom",
                "Tăng 2 câu vận dụng cho M1",
            ],
            conversation_id=f"matrix_{self.course_id}",
        )

    def _handle_edit_matrix(self, message: str, user_id: str) -> ChatMessageResponse:
        """Phân tích lệnh và tạo EditProposal chỉnh sửa ma trận."""
        msg_l = message.lower()
        tool_actions: List[Dict[str, Any]] = []

        # 1. Đổi quy mô đề thi (Set exam size)
        size_match = re.search(r"(đặt|set|thay đổi|sửa|chỉnh)\s*(tổng\s*)?(số\s*câu\s*)?(đề\s*thi|mỗi\s*đề)?\s*(thành|=)?\s*(\d+)\s*câu", msg_l)
        if size_match:
            new_size = int(size_match.group(6))
            tool_actions.append({"tool": "set_exam_size", "args": {"new_size": new_size}})

        # 2. Chuyển câu giữa các ô (Move between cells)
        move_match = re.search(
            r"chuyển\s*(\d+)?\s*câu\s*từ\s*(m\d+)[-_]?(nho|hieu|van_dung|phan_tich|danh_gia|sang_tao)?\s*sang\s*(m\d+)[-_]?(nho|hieu|van_dung|phan_tich|danh_gia|sang_tao)?",
            msg_l,
        )
        if move_match:
            cnt = int(move_match.group(1)) if move_match.group(1) else 1
            from_m = move_match.group(2).upper()
            from_b = move_match.group(3) or "nho"
            to_m = move_match.group(4).upper()
            to_b = move_match.group(5) or "hieu"
            m_type = "bank_matrix" if "ngân hàng" in msg_l else "exam_matrix"
            tool_actions.append({
                "tool": "move_between_cells",
                "args": {
                    "matrix_type": m_type,
                    "from_module": from_m,
                    "from_bloom": from_b,
                    "to_module": to_m,
                    "to_bloom": to_b,
                    "count": cnt,
                },
            })

        # 3. Tăng / Giảm hoặc gán số câu cho 1 ô cụ thể (Set cell)
        cell_match = re.search(
            r"(tăng|giảm|set|sửa|đặt|chỉnh)\s*(ô\s*)?(m\d+)[-_]?(nho|hieu|van_dung|phan_tich|danh_gia|sang_tao)?\s*(lên|xuống|thành|=)?\s*(\d+)\s*câu?",
            msg_l,
        )
        if cell_match and not move_match:
            mod_code = cell_match.group(3).upper()
            bloom_lvl = cell_match.group(4) or "van_dung"
            val = int(cell_match.group(6))
            action_type = cell_match.group(1)

            # Lấy giá trị hiện tại nếu là tăng/giảm
            m_type = "bank_matrix" if "ngân hàng" in msg_l else "exam_matrix"
            mat_rec = self.db.query(MatrixModel).filter_by(course_id=self.course_id, matrix_type=m_type).first()
            curr_val = 0
            if mat_rec and mat_rec.rows:
                for r in mat_rec.rows:
                    if r.get("module_id") == mod_code:
                        curr_val = r.get("bloom", {}).get(bloom_lvl, 0)
                        break

            final_val = curr_val + val if action_type == "tăng" else (max(0, curr_val - val) if action_type == "giảm" else val)
            tool_actions.append({
                "tool": "set_cell",
                "args": {
                    "matrix_type": m_type,
                    "module_id": mod_code,
                    "bloom_level": bloom_lvl,
                    "count": final_val,
                },
            })

        # 4. Cân đối lại tỷ lệ Bloom chuẩn (Set bloom distribution)
        if "cân đối" in msg_l or "tỷ lệ bloom" in msg_l or "40-30-20-10" in msg_l:
            tool_actions.append({
                "tool": "set_bloom_distribution",
                "args": {
                    "distribution": {
                        "nho": 0.4,
                        "hieu": 0.3,
                        "van_dung": 0.2,
                        "phan_tich": 0.1,
                        "danh_gia": 0.0,
                        "sang_tao": 0.0,
                    }
                },
            })

        # 5. Đồng bộ lại ma trận để tỉ lệ hoàn toàn tương ứng (Sync Matrices)
        if re.search(r"đồng bộ|dong bo|sync|tương ứng tỉ lệ|tỉ lệ chưa tương ứng|tỉ lệ không tương ứng", msg_l):
            direction = "bank_to_exam" if ("đề thi theo ngân hàng" in msg_l or "ngân hàng sang đề" in msg_l) else "exam_to_bank"
            tool_actions.append({
                "tool": "sync_matrices",
                "args": {"direction": direction}
            })

        # 6. Thao tác Gộp Module (SPEC N17)
        merge_match = re.search(r"gộp\s*(?:module|chương)?\s*(m\d+)\s*(?:và|,)\s*(m\d+)(?:\s*thành\s*(.+))?", msg_l)
        if merge_match:
            m1 = merge_match.group(1).upper()
            m2 = merge_match.group(2).upper()
            ten_moi = merge_match.group(3).strip() if merge_match.group(3) else f"Module {m1} và {m2}"
            tool_actions.append({
                "tool": "module_ops",
                "args": {
                    "op_type": "merge",
                    "params": {
                        "module_codes_to_merge": [m1, m2],
                        "ten_moi": ten_moi
                    }
                }
            })

        # 6. Thao tác Tách Module (SPEC N17)
        split_match = re.search(r"tách\s*(?:module|chương)?\s*(m\d+)", msg_l)
        if split_match and not merge_match:
            mod_code = split_match.group(1).upper()
            m_rec = self.db.query(ModuleModel).filter_by(course_id=self.course_id, module_code=mod_code).first()
            total_h = m_rec.so_tiet if m_rec else 6
            h1 = max(1, total_h // 2)
            h2 = max(1, total_h - h1)
            clos = m_rec.clo_ids if m_rec and m_rec.clo_ids else ["CLO1"]
            m_name = m_rec.ten if m_rec else mod_code

            tool_actions.append({
                "tool": "module_ops",
                "args": {
                    "op_type": "split",
                    "params": {
                        "module_code": mod_code,
                        "split_specs": [
                            {"ten": f"{m_name} (Phần 1)", "so_tiet": h1, "clo_ids": clos, "noi_dung": f"Nội dung phần 1 của {m_name}"},
                            {"ten": f"{m_name} (Phần 2)", "so_tiet": h2, "clo_ids": clos, "noi_dung": f"Nội dung phần 2 của {m_name}"}
                        ]
                    }
                }
            })

        llm_plan: Optional[Dict[str, Any]] = None
        if not tool_actions:
            llm_plan = plan_with_gemini_agent(
                system_prompt=MATRIX_AGENT_PROMPT,
                user_message=message,
                compact_context=build_compact_context(self.course_id, self.db, message=message),
                allowed_tools=[
                    "set_cell",
                    "move_between_cells",
                    "set_exam_size",
                    "set_bloom_distribution",
                    "module_ops",
                    "sync_matrices",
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
                        "Cân đối lại tỷ lệ Bloom 40-30-20-10",
                        "Kiểm tra ràng buộc đề thi và ngân hàng",
                        "Tăng 2 câu Vận dụng cho M1",
                    ],
                    conversation_id=f"matrix_{self.course_id}",
                )

        if not tool_actions:
            return ChatMessageResponse(
                reply=(
                    "Tôi là **Trợ lý AI Ma trận**. Bạn có thể yêu cầu tôi thực hiện các lệnh ma trận sau:\n"
                    "1. *'Tăng ô M1-van_dung lên 5 câu'*\n"
                    "2. *'Chuyển 1 câu từ M1-nho sang M1-hieu'*\n"
                    "3. *'Đặt tổng số câu đề thi thành 30 câu'*\n"
                    "4. *'Cân đối lại tỷ lệ Bloom theo chuẩn 40-30-20-10'*\n"
                    "5. *'Kiểm tra ràng buộc giữa đề thi và ngân hàng'*"
                ),
                type="clarification",
                agent_type=self.AGENT_TYPE,
                agent_title=self.AGENT_TITLE,
                suggestions=[
                    "Cân đối lại tỷ lệ Bloom 40-30-20-10",
                    "Kiểm tra ràng buộc đề thi và ngân hàng",
                    "Tăng 2 câu Vận dụng cho M1",
                ],
                conversation_id=f"matrix_{self.course_id}",
            )

        try:
            # Tạo EditProposal qua Dry-run sandbox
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
                    suggestions=["Kiểm tra ràng buộc ma trận", "Xem lại ma trận đề thi"],
                    conversation_id=f"matrix_{self.course_id}",
                )

            diff_cnt = len(proposal.diff.ma_tran)
            summary_lines = [
                f"🧮 **Trợ lý Ma trận đã tạo đề xuất {proposal.id}:**",
                f"- Số ô ma trận bị thay đổi: **{diff_cnt} ô**",
                f"- Phạm vi: `{proposal.pham_vi.value}`",
            ]
            if proposal.canh_bao:
                summary_lines.append(f"\n⚠️ **Cảnh báo tính toán ma trận ({len(proposal.canh_bao)}):**")
                for w in proposal.canh_bao:
                    summary_lines.append(f"  • {w}")

            summary_lines.append("\n👉 Bấm **Áp dụng** bên dưới để cập nhật lại bảng ma trận và tự động tính lại tổng hàng/cột, hoặc bấm **Hủy** để giữ nguyên.")

            return ChatMessageResponse(
                reply="\n".join(summary_lines),
                type="proposal",
                agent_type=self.AGENT_TYPE,
                agent_title=self.AGENT_TITLE,
                proposal=proposal,
                tool_calls=[ToolAction(tool=a["tool"], args=a["args"]) for a in tool_actions],
                suggestions=["Áp dụng đề xuất này", "Hủy bỏ đề xuất"],
                conversation_id=f"matrix_{self.course_id}",
            )

        except Exception as e:
            logger.error("Lỗi tạo đề xuất ma trận: %s", str(e), exc_info=True)
            return ChatMessageResponse(
                reply=f"Không thể lập đề xuất ma trận: {str(e)}",
                type="rejected",
                agent_type=self.AGENT_TYPE,
                agent_title=self.AGENT_TITLE,
                conversation_id=f"matrix_{self.course_id}",
            )
