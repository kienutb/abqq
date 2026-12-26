"""Dry-run sandbox, full course snapshotter, and diff engine for EditProposals (SPEC N18, N19, N21, N22, N23)."""

import copy
import uuid
from datetime import datetime
from typing import Any, Dict, List, Optional, Tuple
from sqlalchemy.orm import Session

from app.core.errors import AQBBException
from app.core.logging import get_logger
from app.models.course import CourseModel
from app.models.matrix import ExamConfigModel, MatrixModel, ModuleModel
from app.models.question import QuestionModel
from app.schemas.proposal import (
    EditProposal,
    ProposalCriticSummary,
    ProposalDiff,
    ProposalScope,
    ProposalStatus,
    QuestionDiff,
    ToolAction,
)
from app.services.agent.tools import BLOOM_ORDER, TOOL_REGISTRY

logger = get_logger(__name__)


def _extract_question_snapshot(q: QuestionModel) -> Dict[str, Any]:
    """Chụp snapshot đầy đủ trạng thái hiện tại của câu hỏi (bao gồm clo_ids, needs_regen, critic_report)."""
    rep = getattr(q, "critic_report", None)
    critic_snap = None
    if rep is not None:
        critic_snap = {
            "dap_an_hop_ly": rep.dap_an_hop_ly,
            "khong_trung": rep.khong_trung,
            "dung_bloom": rep.dung_bloom,
            "cau_truc": rep.cau_truc,
            "so_vong_sua": rep.so_vong_sua,
            "is_overall_pass": rep.is_overall_pass,
        }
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
        "loai_cau": q.loai_cau,
        "diem": q.diem,
        "huong_dan_cham": list(q.huong_dan_cham) if q.huong_dan_cham else [],
        "source_refs": list(q.source_refs) if q.source_refs else ["de_cuong"],
        "needs_regen": bool(getattr(q, "needs_regen", False)),
        "status": q.status,
        "is_locked": q.is_locked,
        "critic_report": critic_snap,
    })


def _extract_matrix_snapshot(mat: Optional[MatrixModel]) -> Dict[str, Any]:
    """Chụp snapshot đầy đủ ma trận (bao gồm tong_cot và status)."""
    if not mat:
        return {
            "rows": [],
            "tong_cau": 0,
            "tong_cot": {},
            "ti_le_tong": 0.0,
            "status": "draft",
            "is_approved": 0,
        }
    return {
        "rows": copy.deepcopy(mat.rows) if mat.rows else [],
        "tong_cau": mat.tong_cau,
        "tong_cot": copy.deepcopy(mat.tong_cot) if mat.tong_cot else {},
        "ti_le_tong": mat.ti_le_tong,
        "status": mat.status,
        "is_approved": mat.is_approved,
    }


def _extract_modules_snapshot(modules: List[ModuleModel]) -> List[Dict[str, Any]]:
    """Chụp snapshot danh sách module."""
    return [
        copy.deepcopy({
            "module_code": m.module_code,
            "ten": m.ten,
            "so_tiet": m.so_tiet,
            "clo_ids": list(m.clo_ids) if m.clo_ids else [],
            "noi_dung": m.noi_dung or "",
            "ma_kien_thuc": m.ma_kien_thuc,
            "nguon_chuong": list(m.nguon_chuong) if m.nguon_chuong else [],
        })
        for m in modules
    ]


def _extract_exam_config_snapshot(cfg: Optional[ExamConfigModel]) -> Optional[Dict[str, Any]]:
    """Chụp snapshot cấu hình thi."""
    if not cfg:
        return None
    return copy.deepcopy({
        "hinh_thuc": cfg.hinh_thuc,
        "thoi_gian_lam_bai_phut": cfg.thoi_gian_lam_bai_phut,
        "thang_diem": cfg.thang_diem,
        "trac_nghiem": cfg.trac_nghiem,
        "tu_luan": cfg.tu_luan,
        "van_dap": cfg.van_dap,
        "quy_mo_ngan_hang": cfg.quy_mo_ngan_hang,
        "tai_lieu_duoc_su_dung": cfg.tai_lieu_duoc_su_dung,
        "nguon": cfg.nguon,
        "ly_do_ngoai_le": cfg.ly_do_ngoai_le,
        "is_confirmed": cfg.is_confirmed,
    })


def capture_course_snapshot(course_id: int, db: Session) -> Dict[str, Any]:
    """Chụp toàn bộ trạng thái học phần phục vụ hoàn tác LIFO (SPEC N23)."""
    course = db.query(CourseModel).filter_by(id=course_id).first()
    if not course:
        raise AQBBException(code="COURSE_NOT_FOUND", message=f"Không tìm thấy học phần {course_id}")

    exam_mat = db.query(MatrixModel).filter_by(course_id=course_id, matrix_type="exam_matrix").first()
    bank_mat = db.query(MatrixModel).filter_by(course_id=course_id, matrix_type="bank_matrix").first()
    modules = db.query(ModuleModel).filter_by(course_id=course_id).order_by(ModuleModel.id.asc()).all()
    exam_cfg = db.query(ExamConfigModel).filter_by(course_id=course_id).first()
    questions = db.query(QuestionModel).filter_by(course_id=course_id).all()

    return {
        "course_id": course_id,
        "bank_version": course.bank_version,
        "bloom_distribution": copy.deepcopy(course.bloom_distribution),
        "exam_matrix": _extract_matrix_snapshot(exam_mat),
        "bank_matrix": _extract_matrix_snapshot(bank_mat),
        "modules": _extract_modules_snapshot(modules),
        "exam_config": _extract_exam_config_snapshot(exam_cfg),
        "questions": {q.ma: _extract_question_snapshot(q) for q in questions},
    }


class DryRunSandbox:
    """Môi trường mô phỏng Dry-run thực thi danh sách ToolActions và sinh bản Diff hoàn chỉnh."""

    def __init__(self, course_id: int, db: Session):
        self.course_id = course_id
        self.db = db

    async def execute_dry_run_async(
        self,
        lenh_goc: str,
        tool_actions: List[Dict[str, Any]],
        user_id: str = "giang_vien",
    ) -> Tuple[EditProposal, Dict[str, Any]]:
        """Phiên bản bất đồng bộ cho FastAPI / LangGraph."""
        return await self._execute_dry_run_impl(lenh_goc=lenh_goc, tool_actions=tool_actions, user_id=user_id)

    def execute_dry_run(
        self,
        lenh_goc: str,
        tool_actions: List[Dict[str, Any]],
        user_id: str = "giang_vien",
    ) -> Tuple[EditProposal, Dict[str, Any]]:
        """
        Mô phỏng thực thi các tool actions trong một nested transaction (SAVEPOINT).
        Bảo đảm 100% không commit dữ liệu vào CSDL thật (SPEC N18, N19).
        """
        import asyncio
        try:
            asyncio.get_running_loop()
            raise RuntimeError("Gọi execute_dry_run_async trong ngữ cảnh async.")
        except RuntimeError as exc:
            if "ngữ cảnh async" in str(exc):
                raise
            return asyncio.run(
                self._execute_dry_run_impl(lenh_goc=lenh_goc, tool_actions=tool_actions, user_id=user_id)
            )

    async def _execute_dry_run_impl(
        self,
        lenh_goc: str,
        tool_actions: List[Dict[str, Any]],
        user_id: str,
    ) -> Tuple[EditProposal, Dict[str, Any]]:
        full_before_snapshot = capture_course_snapshot(self.course_id, self.db)
        before_exam_snap = full_before_snapshot["exam_matrix"]
        before_bank_snap = full_before_snapshot["bank_matrix"]
        before_questions_map = full_before_snapshot["questions"]

        savepoint = self.db.begin_nested()
        warnings: List[str] = []
        executed_actions: List[ToolAction] = []
        critic_summary = {"dat": 0, "khong_dat": 0}

        try:
            for act_dict in tool_actions:
                tool_name = act_dict.get("tool")
                args = act_dict.get("args", {})

                if tool_name not in TOOL_REGISTRY:
                    raise AQBBException(code="UNKNOWN_TOOL", message=f"Công cụ '{tool_name}' không tồn tại trong hệ thống.")

                tool_meta = TOOL_REGISTRY[tool_name]
                schema_cls = tool_meta["args_schema"]
                validated_args = schema_cls(**args)

                if "async_func" in tool_meta:
                    res = await tool_meta["async_func"](self.course_id, self.db, **validated_args.model_dump())
                else:
                    res = tool_meta["func"](self.course_id, self.db, **validated_args.model_dump())

                executed_actions.append(ToolAction(tool=tool_name, args=validated_args.model_dump()))

                if tool_name == "run_critic" and isinstance(res, dict):
                    critic_summary["dat"] += res.get("dat", 0)
                    critic_summary["khong_dat"] += res.get("khong_dat", 0)

            self.db.flush()
            exam_mat_after = self.db.query(MatrixModel).filter_by(course_id=self.course_id, matrix_type="exam_matrix").first()
            bank_mat_after = self.db.query(MatrixModel).filter_by(course_id=self.course_id, matrix_type="bank_matrix").first()
            questions_after = self.db.query(QuestionModel).filter_by(course_id=self.course_id).all()

            after_exam_snap = _extract_matrix_snapshot(exam_mat_after)
            after_bank_snap = _extract_matrix_snapshot(bank_mat_after)
            after_questions_map: Dict[str, Dict[str, Any]] = {
                q.ma: _extract_question_snapshot(q) for q in questions_after
            }

            diff_exam, exam_changed = self._compute_matrix_diff(before_exam_snap, after_exam_snap, matrix_type="exam_matrix")
            diff_bank, bank_changed = self._compute_matrix_diff(before_bank_snap, after_bank_snap, matrix_type="bank_matrix")
            diff_matrix = diff_exam + diff_bank
            matrix_changed = exam_changed or bank_changed
            diff_questions, questions_changed, archive_count = self._compute_question_diff(
                before_questions_map, after_questions_map
            )

            total_affected_q = len(diff_questions)
            has_archive_action = any(a.tool == "archive_question" for a in executed_actions) or archive_count > 0
            requires_large_batch_confirm = (total_affected_q >= 10) or has_archive_action

            if total_affected_q >= 10:
                warnings.append(f"Thao tác lớn ảnh hưởng {total_affected_q} câu hỏi (vượt ngưỡng 10 câu), cần xác nhận riêng.")
            if archive_count > 0 or has_archive_action:
                warnings.append(f"Có {max(1, archive_count)} câu hỏi sẽ được chuyển vào lưu trữ (archived), cần xác nhận lớp 2.")

            if matrix_changed:
                warnings.append("Ma trận đã thay đổi và tự động chuyển về trạng thái 'chưa duyệt' (draft). Biểu mẫu BM-01 cần xuất lại.")
                matrix_impact_warnings = self._analyze_matrix_impact(
                    exam_snap=after_exam_snap,
                    bank_snap=after_bank_snap,
                    questions_map=after_questions_map,
                    exam_changed=exam_changed,
                    bank_changed=bank_changed,
                )
                warnings.extend(matrix_impact_warnings)

            if matrix_changed and questions_changed:
                scope = ProposalScope.CA_HAI
            elif matrix_changed:
                scope = ProposalScope.MA_TRAN
            else:
                scope = ProposalScope.NGAN_HANG

            proposal_id = f"prop_{uuid.uuid4().hex[:12]}"
            proposal = EditProposal(
                id=proposal_id,
                course_id=self.course_id,
                lenh_goc=lenh_goc,
                pham_vi=scope,
                thao_tac=executed_actions,
                diff=ProposalDiff(
                    ma_tran=diff_matrix,
                    cau_hoi=diff_questions,
                ),
                canh_bao=warnings,
                critic=ProposalCriticSummary(**critic_summary),
                requires_large_batch_confirm=requires_large_batch_confirm,
                affected_question_count=total_affected_q,
                trang_thai=ProposalStatus.PENDING,
                nguoi_dung=user_id,
                thoi_gian=datetime.utcnow(),
                applied_at=None,
            )

            return proposal, full_before_snapshot

        finally:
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

        b_rows = {r.get("module_id") or r.get("module_code"): r for r in before_snap.get("rows", [])}
        a_rows = {r.get("module_id") or r.get("module_code"): r for r in after_snap.get("rows", [])}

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

        if before_snap.get("tong_cau") != after_snap.get("tong_cau") or len(b_rows) != len(a_rows):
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
                diff_list.append(QuestionDiff(
                    ma=ma,
                    truoc={},
                    sau={
                        "ma": ma,
                        "noi_dung": q_a.get("noi_dung"),
                        "module_id": q_a.get("module_id"),
                        "clo_ids": q_a.get("clo_ids"),
                        "bloom": q_a.get("bloom"),
                        "loai": q_a.get("loai"),
                        "phuong_an": q_a.get("phuong_an"),
                        "dap_an_dung": q_a.get("dap_an_dung"),
                        "giai_thich": q_a.get("giai_thich"),
                        "co_dinh": q_a.get("co_dinh"),
                        "loai_cau": q_a.get("loai_cau"),
                        "diem": q_a.get("diem"),
                        "huong_dan_cham": q_a.get("huong_dan_cham"),
                        "source_refs": q_a.get("source_refs"),
                        "status": q_a.get("status"),
                    },
                ))
            elif q_b and q_a:
                has_diff = False
                diff_truoc = {}
                diff_sau = {}

                for key in ["noi_dung", "dap_an_dung", "giai_thich", "diem", "status", "bloom", "module_id", "is_locked", "needs_regen"]:
                    val_b = q_b.get(key)
                    val_a = q_a.get(key)
                    if val_b != val_a:
                        has_diff = True
                        diff_truoc[key] = val_b
                        diff_sau[key] = val_a

                for list_key in ["phuong_an", "huong_dan_cham", "clo_ids", "co_dinh", "source_refs"]:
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
        bank_snap: Dict[str, Any],
        questions_map: Dict[str, Dict[str, Any]],
        exam_changed: bool = True,
        bank_changed: bool = True,
    ) -> List[str]:
        """Phân tích tác động của ma trận mới so với bank_matrix và câu hỏi approved hiện có (SPEC N3, N22)."""
        impact_warnings: List[str] = []

        # 1. Đếm số câu approved hiện có theo từng ô (module_id, bloom)
        actual_cell_counts: Dict[Tuple[str, str], int] = {}
        for q in questions_map.values():
            if q.get("status") == "approved":
                key = (q.get("module_id") or "", q.get("bloom") or "")
                actual_cell_counts[key] = actual_cell_counts.get(key, 0) + 1

        # 2. Kiểm tra ràng buộc exam_matrix <= bank_matrix (N3)
        bank_rows_map = {
            (r.get("module_id") or r.get("module_code") or ""): r.get("bloom", {})
            for r in bank_snap.get("rows", [])
        }
        for r in exam_snap.get("rows", []):
            m_code = r.get("module_id") or r.get("module_code") or ""
            b_bloom = bank_rows_map.get(m_code, {})
            for b_key, e_cnt in (r.get("bloom") or {}).items():
                b_cnt = int(b_bloom.get(b_key, 0) or 0)
                if int(e_cnt or 0) > b_cnt:
                    impact_warnings.append(
                        f"Vi phạm ràng buộc N3 tại ô ({m_code}, {b_key}): Đề thi ({e_cnt}) vượt quá kế hoạch ngân hàng ({b_cnt})."
                    )

        # 3. Phân tích thừa/thiếu so với bank_matrix (SPEC N22)
        for r in bank_snap.get("rows", []):
            m_code = r.get("module_id") or r.get("module_code") or ""
            for b_key, required_cnt in (r.get("bloom") or {}).items():
                req = int(required_cnt or 0)
                current_cnt = actual_cell_counts.get((m_code, b_key), 0)
                if current_cnt < req:
                    diff_cnt = req - current_cnt
                    impact_warnings.append(
                        f"[bank_matrix] Ô ({m_code}, {b_key}): Thiếu {diff_cnt} câu so với ma trận ngân hàng (hiện có {current_cnt}/{req} câu approved). Đề xuất: sinh bù câu hỏi."
                    )
                elif current_cnt > req and req > 0:
                    surplus = current_cnt - req
                    impact_warnings.append(
                        f"[bank_matrix] Ô ({m_code}, {b_key}): Dư {surplus} câu approved so với ma trận ngân hàng ({current_cnt}/{req}). Đề xuất: lưu trữ câu thừa hoặc chuyển mức Bloom."
                    )

        # 4. Nếu exam_matrix thay đổi, báo tác động cho exam_matrix
        if exam_changed:
            for r in exam_snap.get("rows", []):
                m_code = r.get("module_id") or r.get("module_code") or ""
                for b_key, required_cnt in (r.get("bloom") or {}).items():
                    req = int(required_cnt or 0)
                    current_cnt = actual_cell_counts.get((m_code, b_key), 0)
                    if current_cnt < req:
                        diff_cnt = req - current_cnt
                        impact_warnings.append(
                            f"Ô ({m_code}, {b_key}): Thiếu {diff_cnt} câu so với ma trận mới (hiện có {current_cnt}/{req} câu approved). Đề xuất: sinh bù câu hỏi."
                        )
                    elif current_cnt > req and req > 0:
                        surplus = current_cnt - req
                        impact_warnings.append(
                            f"Ô ({m_code}, {b_key}): Dư {surplus} câu approved so với ma trận mới ({current_cnt}/{req}). Đề xuất: giữ làm ngân hàng dự phòng hoặc chuyển mức Bloom."
                        )

        return impact_warnings
