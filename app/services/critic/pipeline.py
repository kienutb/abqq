"""Quality Critic & Auto-Repair pipeline orchestrator (SPEC lines 112-119 & skill aqbb-quality-critic)."""

import asyncio
from typing import Dict, List, Optional, Tuple
from sqlalchemy.orm import Session

from app.core.logging import get_logger
from app.models.question import QuestionModel, CriticReportModel
from app.schemas.critic import BloomEvaluation, CriticReport, SubCriterionResult
from app.schemas.question import Question, QuestionStatus
from app.services.critic.bloom_evaluator import BloomEvaluator
from app.services.critic.duplicate import DuplicateDetector
from app.services.critic.repairer import AutoRepairer
from app.services.critic.solver import IndependentSolver
from app.services.critic.structural import validate_question_structure

logger = get_logger(__name__)


def _filter_active_bank(bank_questions: List[Question]) -> List[Question]:
    return [
        q for q in bank_questions
        if str(getattr(q.status, "value", q.status)).lower() != "archived"
    ]


class CriticPipeline:
    """Pipeline điều phối thẩm định 4 lớp và tự sửa câu hỏi theo vòng lặp."""

    def __init__(
        self,
        solver: Optional[IndependentSolver] = None,
        duplicate_detector: Optional[DuplicateDetector] = None,
        bloom_evaluator: Optional[BloomEvaluator] = None,
        repairer: Optional[AutoRepairer] = None,
        max_loops: int = 3,
        fail_fast: bool = True,
    ):
        self.solver = solver or IndependentSolver()
        self.duplicate_detector = duplicate_detector or DuplicateDetector()
        self.bloom_evaluator = bloom_evaluator or BloomEvaluator()
        self.repairer = repairer or AutoRepairer()
        self.max_loops = max_loops
        self.fail_fast = fail_fast

    async def evaluate_single_question(
        self,
        question: Question,
        bank_questions: List[Question],
        module_clos: Optional[List[str]] = None,
        current_repair_loop: int = 0,
        precomputed_bloom: Optional[BloomEvaluation] = None,
        precomputed_embeddings: Optional[Dict[str, List[float]]] = None,
    ) -> CriticReport:
        """Thực thi thẩm định 4 lớp: cấu trúc + trùng lặp (FAISS/offline) trước, sau đó chạy song song Solver & Bloom."""
        active_bank = _filter_active_bank(bank_questions)

        # 1. Lớp cấu trúc kỹ thuật + chống trùng lặp (loại trừ archived)
        struct_res = validate_question_structure(question, module_clos, bank_questions=active_bank)
        dup_res = await self.duplicate_detector.evaluate_async(
            question,
            active_bank,
            precomputed_embeddings=precomputed_embeddings,
        )

        if self.fail_fast and (not struct_res.pass_ or not dup_res.pass_):
            ans_res = SubCriterionResult(
                pass_=True,
                ly_do="Bỏ qua thẩm định LLM vì câu hỏi cần khắc phục lỗi cấu trúc/trùng lặp trước (tiết kiệm quota).",
            )
            bloom_res = precomputed_bloom or BloomEvaluation(
                pass_=True,
                bloom_du_doan=question.bloom.lower(),
                ly_do="Bỏ qua phân loại Bloom LLM vì câu hỏi cần khắc phục lỗi cấu trúc/trùng lặp trước.",
            )
            return CriticReport(
                dap_an_hop_ly=ans_res,
                khong_trung=dup_res,
                dung_bloom=bloom_res,
                cau_truc=struct_res,
                so_vong_sua=current_repair_loop,
            )

        # 2. Khi đạt fast-gate: chạy song song Solver & BloomEvaluator (hoặc dùng kết quả Bloom đã batch)
        if precomputed_bloom is not None:
            ans_res = await self.solver.solve_and_verify(question)
            bloom_res = precomputed_bloom
        else:
            ans_res, bloom_res = await asyncio.gather(
                self.solver.solve_and_verify(question),
                self.bloom_evaluator.evaluate(question),
            )

        return CriticReport(
            dap_an_hop_ly=ans_res,
            khong_trung=dup_res,
            dung_bloom=bloom_res,
            cau_truc=struct_res,
            so_vong_sua=current_repair_loop,
        )

    async def run_critic_and_repair(
        self,
        question: Question,
        bank_questions: List[Question],
        module_clos: Optional[List[str]] = None,
        initial_bloom: Optional[BloomEvaluation] = None,
        precomputed_embeddings: Optional[Dict[str, List[float]]] = None,
    ) -> Tuple[Question, CriticReport, bool]:
        """Quy trình vòng lặp: Critic -> (chưa đạt) -> Repair -> Critic (tối đa max_loops)."""
        active_bank = _filter_active_bank(bank_questions)
        cur_q = question.model_copy(deep=True)
        loop = 0
        final_report: Optional[CriticReport] = None

        while loop <= self.max_loops:
            report = await self.evaluate_single_question(
                question=cur_q,
                bank_questions=active_bank,
                module_clos=module_clos,
                current_repair_loop=loop,
                precomputed_bloom=initial_bloom if loop == 0 else None,
                precomputed_embeddings=precomputed_embeddings if loop == 0 else None,
            )
            final_report = report

            if report.is_all_passed:
                cur_q.status = QuestionStatus.APPROVED
                cur_q.critic = report
                logger.info("Câu hỏi %s ĐẠT toàn bộ 4 tiêu chuẩn chất lượng (Sau %d vòng sửa).", cur_q.id, loop)
                return cur_q, report, True

            if loop < self.max_loops:
                loop += 1
                logger.info("Câu hỏi %s không đạt tiêu chuẩn. Tiến hành Auto-Repair vòng %d/%d...", cur_q.id, loop, self.max_loops)
                cur_q = await self.repairer.repair_question(cur_q, report)
                cur_q.status = QuestionStatus.REPAIRED
            else:
                break

        cur_q.status = QuestionStatus.FLAGGED
        cur_q.critic = final_report
        logger.warning("Câu hỏi %s KHÔNG ĐẠT sau %d vòng tự sửa. Gắn cờ FLAGGED để giảng viên xử lý.", cur_q.id, self.max_loops)
        return cur_q, final_report, False


def save_critic_result_to_db(
    q_model: QuestionModel,
    q_schema: Question,
    report: CriticReport,
    db: Session,
) -> None:
    """Lưu kết quả câu hỏi sau sửa và báo cáo CriticReport vào CSDL (chuẩn alias 'pass')."""
    if q_model.is_locked:
        logger.warning("Bỏ qua ghi đè câu hỏi đã khóa %s trong save_critic_result_to_db (SPEC N21).", q_model.ma)
        return

    q_model.status = q_schema.status.value if hasattr(q_schema.status, "value") else q_schema.status
    q_model.noi_dung = q_schema.noi_dung
    q_model.phuong_an = [opt.model_dump() for opt in q_schema.phuong_an] if q_schema.phuong_an else None
    q_model.dap_an_dung = q_schema.dap_an_dung
    q_model.co_dinh = q_schema.co_dinh
    q_model.giai_thich = q_schema.giai_thich
    q_model.diem = q_schema.diem
    q_model.huong_dan_cham = [r.model_dump() for r in q_schema.huong_dan_cham] if q_schema.huong_dan_cham else None
    if hasattr(q_model, "needs_regen") and q_model.status == "approved":
        q_model.needs_regen = False

    existing_rep = db.query(CriticReportModel).filter_by(question_id=q_model.id).first()
    dap_an_dict = report.dap_an_hop_ly.model_dump(by_alias=True)
    dup_dict = report.khong_trung.model_dump(by_alias=True)
    bloom_dict = report.dung_bloom.model_dump(by_alias=True)
    struct_dict = report.cau_truc.model_dump(by_alias=True)

    if not existing_rep:
        existing_rep = CriticReportModel(
            question_id=q_model.id,
            dap_an_hop_ly=dap_an_dict,
            khong_trung=dup_dict,
            dung_bloom=bloom_dict,
            cau_truc=struct_dict,
            so_vong_sua=report.so_vong_sua,
            is_overall_pass=report.is_all_passed,
        )
        db.add(existing_rep)
    else:
        existing_rep.dap_an_hop_ly = dap_an_dict
        existing_rep.khong_trung = dup_dict
        existing_rep.dung_bloom = bloom_dict
        existing_rep.cau_truc = struct_dict
        existing_rep.so_vong_sua = report.so_vong_sua
        existing_rep.is_overall_pass = report.is_all_passed

    db.commit()
    db.refresh(q_model)
