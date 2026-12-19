"""Dry-run sandbox and diff engine for EditProposals (Prompt 11, SPEC N18, N19, N21, N22)."""

import copy
import uuid
from datetime import datetime
from typing import Any, Dict, List, Optional, Tuple
from sqlalchemy.orm import Session

from app.core.errors import AQBBException
from app.core.logging import get_logger
from app.models.course import CourseModel
from app.models.matrix import MatrixModel, ModuleModel
from app.models.question import QuestionModel
from app.schemas.proposal import EditProposal, ProposalDiff, ProposalScope, ProposalStatus, ToolAction, QuestionDiff, ProposalCriticSummary
from app.services.agent.tools import TOOL_REGISTRY, BLOOM_ORDER

logger = get_logger(__name__)


def _extract_question_snapshot(q: QuestionModel) -> Dict[str, Any]:
    """Chụp snapshot trạng thái hiện tại của câu hỏi."""
    return copy.deepcopy({
        "id": q.id,
        "ma": q.ma,
        "module_id": q.module_id,
        "clo_ids": list(q.clo_ids) if q.clo_ids else [],
        "bloom": q.bloom,
        "loai": q.loai,
        "noi_dung": q.noi_dung,
        "phuong_an": list(q.phuong_an) if q.phuong_an else [],
        "dap_an_dung": q.dap_an_dung,
        "giai_thich": q.giai_thich,
        "co_dinh": list(q.co_dinh) if q.co_dinh else [],
        "diem": q.diem,
        "huong_dan_cham": list(q.huong_dan_cham) if q.huong_dan_cham else [],
        "status": q.status,
        "is_locked": q.is_locked,
    })


def _extract_matrix_snapshot(mat: Optional[MatrixModel]) -> Dict[str, Any]:
    """Chụp snapshot ma trận."""
    if not mat:
        return {"rows": [], "tong_cau": 0, "ti_le_tong": 0.0, "status": "draft", "is_approved": 0}
    return {
        "rows": copy.deepcopy(mat.rows) if mat.rows else [],
        "tong_cau": mat.tong_cau,
        "ti_le_tong": mat.ti_le_tong,
        "status": mat.status,
        "is_approved": mat.is_approved,
    }


class DryRunSandbox:
    """Môi trường mô phỏng Dry-run thực thi danh sách ToolActions và sinh bản Diff hoàn chỉnh."""

    def __init__(self, course_id: int, db: Session):
        self.course_id = course_id
        self.db = db

    def execute_dry_run(
        self,
        lenh_goc: str,
        tool_actions: List[Dict[str, Any]],
        user_id: str = "giang_vien",
    ) -> Tuple[EditProposal, Dict[str, Any]]:
        """
        Mô phỏng thực thi các tool actions trong một nested transaction (SAVEPOINT).
        Bảo đảm 100% không commit dữ liệu vào CSDL thật (SPEC N18, N19).
        Trả về (EditProposal, full_before_snapshot_for_undo).
        """
        # 1. Chụp toàn bộ trạng thái ban đầu của học phần trước khi thực thi
        course = self.db.query(CourseModel).filter_by(id=self.course_id).first()
        if not course:
            raise AQBBException(code="COURSE_NOT_FOUND", message=f"Không tìm thấy học phần {self.course_id}")

        exam_mat_before = self.db.query(MatrixModel).filter_by(course_id=self.course_id, matrix_type="exam_matrix").first()
        bank_mat_before = self.db.query(MatrixModel).filter_by(course_id=self.course_id, matrix_type="bank_matrix").first()
        questions_before = self.db.query(QuestionModel).filter_by(course_id=self.course_id).all()

        before_exam_snap = _extract_matrix_snapshot(exam_mat_before)
        before_bank_snap = _extract_matrix_snapshot(bank_mat_before)
        before_questions_map: Dict[str, Dict[str, Any]] = {
            q.ma: _extract_question_snapshot(q) for q in questions_before
        }

        full_before_snapshot = {
            "course_id": self.course_id,
            "bank_version": course.bank_version,
            "exam_matrix": before_exam_snap,
            "bank_matrix": before_bank_snap,
            "questions": before_questions_map,
        }

        # 2. Bắt đầu Savepoint (Nested Transaction)
        savepoint = self.db.begin_nested()
        warnings: List[str] = []
        executed_actions: List[ToolAction] = []
        critic_summary = {"dat": 0, "khong_dat": 0}

        try:
            # Thực thi từng công cụ trên savepoint
            for act_dict in tool_actions:
                tool_name = act_dict.get("tool")
                args = act_dict.get("args", {})

                if tool_name not in TOOL_REGISTRY:
                    raise AQBBException(code="UNKNOWN_TOOL", message=f"Công cụ '{tool_name}' không tồn tại trong hệ thống.")

                tool_meta = TOOL_REGISTRY[tool_name]
                schema_cls = tool_meta["args_schema"]
                validated_args = schema_cls(**args)
                func = tool_meta["func"]

                # Chạy hàm thực thi của tool
                res = func(self.course_id, self.db, **validated_args.model_dump())
                executed_actions.append(ToolAction(tool=tool_name, args=args))

                # Thu thập thông tin critic nếu có
                if tool_name == "run_critic" and isinstance(res, dict):
                    critic_summary["dat"] += res.get("dat", 0)
                    critic_summary["khong_dat"] += res.get("khong_dat", 0)

            # 3. Lấy trạng thái sau khi thực thi
            self.db.flush()
            exam_mat_after = self.db.query(MatrixModel).filter_by(course_id=self.course_id, matrix_type="exam_matrix").first()
            bank_mat_after = self.db.query(MatrixModel).filter_by(course_id=self.course_id, matrix_type="bank_matrix").first()
            questions_after = self.db.query(QuestionModel).filter_by(course_id=self.course_id).all()

            after_exam_snap = _extract_matrix_snapshot(exam_mat_after)
            after_bank_snap = _extract_matrix_snapshot(bank_mat_after)
            after_questions_map: Dict[str, Dict[str, Any]] = {
                q.ma: _extract_question_snapshot(q) for q in questions_after
            }

            # 4. Sinh bản so sánh (Diff Engine cho cả exam_matrix và bank_matrix)
            diff_exam, exam_changed = self._compute_matrix_diff(before_exam_snap, after_exam_snap, matrix_type="exam_matrix")
            diff_bank, bank_changed = self._compute_matrix_diff(before_bank_snap, after_bank_snap, matrix_type="bank_matrix")
            diff_matrix = diff_exam + diff_bank
            matrix_changed = exam_changed or bank_changed
            diff_questions, questions_changed, archive_count = self._compute_question_diff(
                before_questions_map, after_questions_map
            )

            # 5. Phân tích rủi ro & cảnh báo nghiệp vụ (SPEC N19, N21, N22)
            total_affected_q = len(diff_questions)
            if total_affected_q >= 10:
                warnings.append(f"Thao tác lớn ảnh hưởng {total_affected_q} câu hỏi (vượt ngưỡng 10 câu), cần xác nhận riêng.")
            if archive_count > 0:
                warnings.append(f"Có {archive_count} câu hỏi sẽ được chuyển vào lưu trữ (archived).")

            if matrix_changed:
                warnings.append("Ma trận đã thay đổi và tự động chuyển về trạng thái 'chưa duyệt' (draft). Biểu mẫu BM-01 cần xuất lại.")
                # Phân tích tác động từng ô (SPEC N22)
                matrix_impact_warnings = self._analyze_matrix_impact(after_exam_snap, after_questions_map)
                warnings.extend(matrix_impact_warnings)

            # Xác định phạm vi
            if matrix_changed and questions_changed:
                scope = ProposalScope.CA_HAI
            elif matrix_changed:
                scope = ProposalScope.MA_TRAN
            else:
                scope = ProposalScope.NGAN_HANG

            proposal_id = f"prop_{uuid.uuid4().hex[:12]}"
            proposal = EditProposal(
                id=proposal_id,
                lenh_goc=lenh_goc,
                pham_vi=scope,
                thao_tac=executed_actions,
                diff=ProposalDiff(
                    ma_tran=diff_matrix,
                    cau_hoi=diff_questions,
                ),
                canh_bao=warnings,
                critic=ProposalCriticSummary(**critic_summary),
                trang_thai=ProposalStatus.PENDING,
                nguoi_dung=user_id,
                thoi_gian=datetime.utcnow(),
            )

            return proposal, full_before_snapshot

        finally:
            # 6. BẮT BUỘC ROLLBACK SAVEPOINT để không bao giờ ghi DB trong lượt chạy Dry-run (SPEC N18)
            savepoint.rollback()

    def _compute_matrix_diff(
        self,
        before_snap: Dict[str, Any],
        after_snap: Dict[str, Any],
        matrix_type: str = "exam_matrix",
    ) -> Tuple[List[Dict[str, Any]], bool]:
        """So sánh từng ô ma trận giữa trước và sau."""
        diff_list = []
        is_changed = False

        b_rows = {r.get("module_code") or r.get("module_id"): r for r in before_snap.get("rows", [])}
        a_rows = {r.get("module_code") or r.get("module_id"): r for r in after_snap.get("rows", [])}

        all_modules = sorted(set(b_rows.keys()) | set(a_rows.keys()))
        for m_code in all_modules:
            r_before = b_rows.get(m_code, {})
            r_after = a_rows.get(m_code, {})

            bloom_b = r_before.get("bloom", {})
            bloom_a = r_after.get("bloom", {})

            for b_key in BLOOM_ORDER:
                cnt_b = bloom_b.get(b_key, 0)
                cnt_a = bloom_a.get(b_key, 0)
                if cnt_b != cnt_a:
                    is_changed = True
                    delta = cnt_a - cnt_b
                    diff_list.append({
                        "matrix_type": matrix_type,
                        "module_id": m_code,
                        "bloom": b_key,
                        "truoc": cnt_b,
                        "sau": cnt_a,
                        "thay_doi": f"+{delta}" if delta > 0 else str(delta),
                    })

        if before_snap.get("tong_cau") != after_snap.get("tong_cau"):
            is_changed = True

        return diff_list, is_changed

    def _compute_question_diff(
        self,
        before_map: Dict[str, Dict[str, Any]],
        after_map: Dict[str, Dict[str, Any]],
    ) -> Tuple[List[QuestionDiff], bool, int]:
        """So sánh toàn bộ thuộc tính câu hỏi trước và sau (cả trắc nghiệm lẫn tự luận/vấn đáp)."""
        diff_list: List[QuestionDiff] = []
        archive_count = 0

        all_mas = sorted(set(before_map.keys()) | set(after_map.keys()))
        for ma in all_mas:
            q_b = before_map.get(ma)
            q_a = after_map.get(ma)

            if not q_b and q_a:
                # Câu hỏi mới sinh
                diff_list.append(QuestionDiff(
                    ma=ma,
                    truoc={},
                    sau={
                        "noi_dung": q_a.get("noi_dung"),
                        "module_id": q_a.get("module_id"),
                        "bloom": q_a.get("bloom"),
                        "diem": q_a.get("diem"),
                        "status": q_a.get("status"),
                    },
                ))
            elif q_b and q_a:
                has_diff = False
                diff_truoc = {}
                diff_sau = {}

                for key in ["noi_dung", "dap_an_dung", "giai_thich", "diem", "status", "bloom", "module_id", "is_locked"]:
                    val_b = q_b.get(key)
                    val_a = q_a.get(key)
                    if val_b != val_a:
                        has_diff = True
                        diff_truoc[key] = val_b
                        diff_sau[key] = val_a

                for list_key in ["phuong_an", "huong_dan_cham", "clo_ids", "co_dinh"]:
                    if q_b.get(list_key) != q_a.get(list_key):
                        has_diff = True
                        diff_truoc[list_key] = q_b.get(list_key)
                        diff_sau[list_key] = q_a.get(list_key)

                if has_diff:
                    if q_a.get("status") == "archived" and q_b.get("status") != "archived":
                        archive_count += 1
                    diff_list.append(QuestionDiff(
                        ma=ma,
                        truoc=diff_truoc,
                        sau=diff_sau,
                    ))

        return diff_list, len(diff_list) > 0, archive_count

    def _analyze_matrix_impact(
        self,
        exam_snap: Dict[str, Any],
        questions_map: Dict[str, Dict[str, Any]],
    ) -> List[str]:
        """Phân tích tác động của ma trận mới lên các câu hỏi hiện có trong ngân hàng (SPEC N22)."""
        impact_warnings = []
        # Đếm số câu hỏi approved hiện có theo từng ô (module_id, bloom)
        actual_cell_counts: Dict[Tuple[str, str], int] = {}
        for q in questions_map.values():
            if q.get("status") == "approved":
                key = (q.get("module_id") or "", q.get("bloom") or "")
                actual_cell_counts[key] = actual_cell_counts.get(key, 0) + 1

        for r in exam_snap.get("rows", []):
            m_code = r.get("module_code") or r.get("module_id") or ""
            bloom_dict = r.get("bloom", {})
            for b_key, required_cnt in bloom_dict.items():
                current_cnt = actual_cell_counts.get((m_code, b_key), 0)
                if current_cnt < required_cnt:
                    diff_cnt = required_cnt - current_cnt
                    impact_warnings.append(
                        f"Ô ({m_code}, {b_key}): Thiếu {diff_cnt} câu so với ma trận mới (hiện có {current_cnt}/{required_cnt} câu approved). Đề xuất: sinh bù câu hỏi."
                    )
                elif current_cnt > required_cnt and required_cnt > 0:
                    surplus = current_cnt - required_cnt
                    impact_warnings.append(
                        f"Ô ({m_code}, {b_key}): Dư {surplus} câu approved so với ma trận mới ({current_cnt}/{required_cnt}). Đề xuất: giữ làm ngân hàng dự phòng hoặc chuyển mức Bloom."
                    )

        return impact_warnings

