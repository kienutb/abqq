"""Agent Tools definitions and real execution logic (SPEC N17, N18-N25)."""

import asyncio
import copy
import re
from typing import Any, Coroutine, Dict, List, Optional, Set, Tuple, TypeVar
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.core.errors import AQBBException, EntityNotFoundException, MatrixConstraintException
from app.core.logging import get_logger
from app.models.course import CourseModel, SyllabusModel
from app.models.material import MaterialChunkModel
from app.models.matrix import ExamConfigModel, MatrixModel, ModuleModel
from app.models.proposal import AuditLogModel
from app.models.question import CriticReportModel, QuestionModel
from app.schemas.matrix import Matrix, MatrixRow, MatrixStatus, MatrixType
from app.schemas.module import (
    ModuleAddOp,
    ModuleItem,
    ModuleMergeOp,
    ModuleRemoveOp,
    ModuleRenameOp,
    ModuleSplitOp,
    ModuleSplitPart,
)
from app.schemas.question import Question, QuestionType
from app.services.authoring.generator import QuestionGeneratorEngine
from app.services.authoring.id_generator import QuestionIdAllocator
from app.services.bank.service import _model_to_q_schema
from app.services.critic.duplicate import DuplicateDetector
from app.services.critic.pipeline import CriticPipeline
from app.services.critic.structural import is_fixed_option_question
from app.services.material.retriever import retrieve
from app.services.matrix.calculator import BLOOM_ORDER, MatrixCalculator, recalculate_matrix_totals
from app.services.matrix.service import (
    generate_matrices_for_course,
    validate_bloom_distribution,
)
from app.services.module_ops.operations import (
    add_module,
    merge_modules,
    remove_module,
    rename_module,
    split_module,
    validate_modules,
)

logger = get_logger(__name__)
T = TypeVar("T")


def _run_async_in_sync(coro: Coroutine[Any, Any, T]) -> T:
    """Chạy coroutine trong ngữ cảnh đồng bộ (chỉ dùng khi chưa có event loop đang chạy)."""
    try:
        asyncio.get_running_loop()
    except RuntimeError:
        return asyncio.run(coro)
    raise RuntimeError(
        "Không thể gọi hàm đồng bộ khi event loop đang chạy; hãy dùng phiên bản async (`*_async`)."
    )


def _invalidate_faiss_index_safely(course_id: int) -> None:
    try:
        from app.services.material.retriever import invalidate_course_material_index
        invalidate_course_material_index(course_id)
    except (ImportError, AttributeError):
        pass


# ==============================================================================
# Pydantic Schemas for Tool Arguments
# ==============================================================================

# --- Read Tools Schemas ---

class GetMatrixArgs(BaseModel):
    matrix_type: str = Field(default="exam_matrix", description="Loại ma trận: 'exam_matrix' hoặc 'bank_matrix'")


class GetModulesArgs(BaseModel):
    pass


class BankStatsArgs(BaseModel):
    pass


class SearchQuestionsArgs(BaseModel):
    query: Optional[str] = Field(default=None, description="Từ khóa tìm kiếm trong nội dung hoặc phương án")
    module_id: Optional[str] = Field(default=None, description="Lọc theo module_id")
    bloom: Optional[str] = Field(default=None, description="Lọc theo mức độ Bloom (nho, hieu, van_dung, phan_tich, danh_gia, sang_tao)")
    status: Optional[str] = Field(default=None, description="Lọc theo trạng thái (draft, repaired, approved, flagged, archived)")
    limit: int = Field(default=20, ge=1, le=100, description="Số lượng câu tối đa trả về")
    offset: int = Field(default=0, ge=0, description="Vị trí bắt đầu")


class GetQuestionArgs(BaseModel):
    question_ma: str = Field(..., description="Mã định danh câu hỏi (e.g. 'C1-1-001')")


class FindDuplicatesArgs(BaseModel):
    threshold: float = Field(default=0.85, ge=0.5, le=1.0, description="Ngưỡng tương đồng cosine (mặc định 0.85)")


class FindIssuesArgs(BaseModel):
    pass


# --- Matrix Tools Schemas ---

class SetCellArgs(BaseModel):
    matrix_type: str = Field(..., description="'exam_matrix' hoặc 'bank_matrix'")
    module_id: str = Field(..., description="Mã module (e.g. 'M1')")
    bloom_level: str = Field(..., description="Mức Bloom (nho, hieu, van_dung, phan_tich, danh_gia, sang_tao)")
    count: int = Field(..., ge=0, description="Số lượng câu mới tại ô này")


class MoveBetweenCellsArgs(BaseModel):
    matrix_type: str = Field(..., description="'exam_matrix' hoặc 'bank_matrix'")
    from_module: str = Field(..., description="Mã module nguồn")
    from_bloom: str = Field(..., description="Mức Bloom nguồn")
    to_module: str = Field(..., description="Mã module đích")
    to_bloom: str = Field(..., description="Mức Bloom đích")
    count: int = Field(default=1, ge=1, description="Số câu cần chuyển")


class SetExamSizeArgs(BaseModel):
    new_size: int = Field(..., ge=1, le=500, description="Tổng số câu mới cho ma trận đề thi")


class SetBloomDistributionArgs(BaseModel):
    distribution: Dict[str, float] = Field(..., description="Tỷ lệ Bloom mới (6 mức, tổng phải bằng 1.0)")


class ModuleOpsArgs(BaseModel):
    op_type: str = Field(..., description="'rename', 'add', 'remove', 'split', 'merge'")
    params: Dict[str, Any] = Field(default_factory=dict, description="Các tham số cho thao tác module tương ứng")


class SyncMatricesArgs(BaseModel):
    direction: str = Field(default="exam_to_bank", description="'exam_to_bank' hoặc 'bank_to_exam'")
    target_total: Optional[int] = Field(default=None, description="Tổng số câu mục tiêu (tùy chọn)")


# --- Bank Tools Schemas ---

class UpdateQuestionArgs(BaseModel):
    question_ma: str = Field(..., description="Mã định danh câu hỏi cần sửa")
    noi_dung: Optional[str] = Field(default=None, description="Nội dung mới của câu hỏi")
    phuong_an: Optional[List[Dict[str, Any]]] = Field(default=None, description="Danh sách các phương án A-D")
    dap_an_dung: Optional[str] = Field(default=None, description="Đáp án đúng (A, B, C, D)")
    giai_thich: Optional[str] = Field(default=None, description="Lời giải thích")
    co_dinh: Optional[List[str]] = Field(default=None, description="Danh sách các phương án cố định vị trí")
    huong_dan_cham: Optional[List[Dict[str, Any]]] = Field(default=None, description="Barem điểm từng ý cho tự luận/vấn đáp")


class RegenerateQuestionArgs(BaseModel):
    question_ma: str = Field(..., description="Mã câu hỏi cần sinh lại nội dung")
    instructions: Optional[str] = Field(default=None, description="Yêu cầu hoặc định hướng cho nội dung sinh lại")


class AddQuestionsArgs(BaseModel):
    module_id: str = Field(..., description="Mã module")
    bloom: str = Field(..., description="Mức Bloom")
    count: int = Field(default=1, ge=1, le=50, description="Số lượng câu hỏi cần thêm")
    loai: str = Field(default="trac_nghiem", description="'trac_nghiem', 'tu_luan' hoặc 'van_dap'")


class ArchiveQuestionArgs(BaseModel):
    question_ma: str = Field(..., description="Mã câu hỏi cần lưu trữ")
    reason: Optional[str] = Field(default=None, description="Lý do lưu trữ")


class RestoreQuestionArgs(BaseModel):
    question_ma: str = Field(..., description="Mã câu hỏi cần khôi phục")


class LockQuestionArgs(BaseModel):
    question_ma: str = Field(..., description="Mã câu hỏi cần khóa bảo vệ")


class UnlockQuestionArgs(BaseModel):
    question_ma: str = Field(..., description="Mã câu hỏi cần mở khóa")


class ReassignModuleArgs(BaseModel):
    question_ma: str = Field(..., description="Mã câu hỏi cần chuyển module")
    new_module_id: str = Field(..., description="Mã module đích")
    new_clo_ids: Optional[List[str]] = Field(default=None, description="Danh sách CLO mới (nếu có)")


# --- System Tools Schemas ---

class RunCriticArgs(BaseModel):
    question_mas: Optional[List[str]] = Field(default=None, description="Danh sách mã câu hỏi cần thẩm định (nếu None, thẩm định các câu repaired/draft)")


class ExportPreviewArgs(BaseModel):
    pass


class UndoArgs(BaseModel):
    proposal_id: Optional[str] = Field(default=None, description="Mã proposal cần hoàn tác (mặc định là proposal gần nhất)")


# ==============================================================================
# Tool Execution Functions
# ==============================================================================

# --- 1. Read Tools Execution ---

def tool_get_matrix(course_id: int, db: Session, matrix_type: str = "exam_matrix") -> Dict[str, Any]:
    """Lấy dữ liệu ma trận (exam_matrix hoặc bank_matrix) của học phần."""
    mat = db.query(MatrixModel).filter_by(course_id=course_id, matrix_type=matrix_type).first()
    if not mat:
        raise EntityNotFoundException(f"Ma trận ({matrix_type})", str(course_id))

    mod_map = {m.module_code: m for m in db.query(ModuleModel).filter_by(course_id=course_id).all()}
    normalized_rows: List[Dict[str, Any]] = []
    for raw_r in (mat.rows or []):
        r = copy.deepcopy(raw_r)
        m_id = r.get("module_id") or r.get("module_code") or ""
        mod = mod_map.get(m_id)
        r["module_id"] = m_id
        r.setdefault("ten_module", mod.ten if mod else "")
        r.setdefault("ma_kien_thuc", mod.ma_kien_thuc if mod else "")
        r.setdefault("clo_ids", mod.clo_ids if mod else [])
        r.setdefault("tong", sum(int((r.get("bloom") or {}).get(b, 0) or 0) for b in BLOOM_ORDER))
        r.setdefault("ti_le", 0.0)
        normalized_rows.append(r)

    return {
        "course_id": course_id,
        "matrix_type": mat.matrix_type,
        "tong_cau": mat.tong_cau,
        "tong_cot": mat.tong_cot or {},
        "ti_le_tong": mat.ti_le_tong,
        "status": mat.status,
        "is_approved": mat.is_approved,
        "rows": normalized_rows,
    }


def tool_get_modules(course_id: int, db: Session) -> List[Dict[str, Any]]:
    """Lấy danh sách các module kiến thức của học phần."""
    modules = db.query(ModuleModel).filter_by(course_id=course_id).order_by(ModuleModel.id.asc()).all()
    return [
        {
            "id": m.id,
            "module_code": m.module_code,
            "ten": m.ten,
            "so_tiet": m.so_tiet,
            "clo_ids": m.clo_ids,
            "ma_kien_thuc": m.ma_kien_thuc,
            "nguon_chuong": m.nguon_chuong,
        }
        for m in modules
    ]


def tool_bank_stats(course_id: int, db: Session) -> Dict[str, Any]:
    """Thống kê chi tiết ngân hàng câu hỏi học phần."""
    questions = db.query(QuestionModel).filter_by(course_id=course_id).all()

    status_counts = {"approved": 0, "draft": 0, "repaired": 0, "flagged": 0, "archived": 0}
    bloom_counts = {b: 0 for b in BLOOM_ORDER}
    module_counts: Dict[str, int] = {}
    locked_count = 0

    for q in questions:
        st = q.status or "draft"
        if st in status_counts:
            status_counts[st] += 1
        if q.is_locked:
            locked_count += 1
        if st != "archived":
            b = q.bloom
            if b in bloom_counts:
                bloom_counts[b] += 1
            mod = q.module_id or "unknown"
            module_counts[mod] = module_counts.get(mod, 0) + 1

    return {
        "course_id": course_id,
        "total_all": len(questions),
        "total_active": len(questions) - status_counts["archived"],
        "status_counts": status_counts,
        "locked_count": locked_count,
        "bloom_distribution": bloom_counts,
        "module_distribution": module_counts,
    }


def tool_search_questions(
    course_id: int,
    db: Session,
    query: Optional[str] = None,
    module_id: Optional[str] = None,
    bloom: Optional[str] = None,
    status: Optional[str] = None,
    limit: int = 20,
    offset: int = 0,
) -> Dict[str, Any]:
    """Tìm kiếm câu hỏi trong ngân hàng theo các tiêu chí."""
    q_query = db.query(QuestionModel).filter_by(course_id=course_id)
    if module_id:
        q_query = q_query.filter_by(module_id=module_id)
    if bloom:
        q_query = q_query.filter_by(bloom=bloom)
    if status:
        q_query = q_query.filter_by(status=status)
    if query:
        q_query = q_query.filter(QuestionModel.noi_dung.ilike(f"%{query}%"))

    total = q_query.count()
    items = q_query.order_by(QuestionModel.id.asc()).offset(offset).limit(limit).all()

    return {
        "total": total,
        "limit": limit,
        "offset": offset,
        "items": [
            {
                "id": q.id,
                "ma": q.ma,
                "module_id": q.module_id,
                "bloom": q.bloom,
                "loai": q.loai,
                "noi_dung": q.noi_dung,
                "dap_an_dung": q.dap_an_dung,
                "status": q.status,
                "is_locked": q.is_locked,
            }
            for q in items
        ],
    }


def tool_get_question(course_id: int, db: Session, question_ma: str) -> Dict[str, Any]:
    """Lấy thông tin chi tiết một câu hỏi theo mã câu hỏi."""
    q = db.query(QuestionModel).filter_by(course_id=course_id, ma=question_ma).first()
    if not q:
        raise EntityNotFoundException("Câu hỏi", question_ma)
    return {
        "id": q.id,
        "ma": q.ma,
        "course_id": q.course_id,
        "module_id": q.module_id,
        "clo_ids": q.clo_ids,
        "bloom": q.bloom,
        "loai": q.loai,
        "noi_dung": q.noi_dung,
        "phuong_an": q.phuong_an,
        "dap_an_dung": q.dap_an_dung,
        "giai_thich": q.giai_thich,
        "co_dinh": q.co_dinh,
        "diem": q.diem,
        "huong_dan_cham": q.huong_dan_cham,
        "status": q.status,
        "is_locked": q.is_locked,
        "needs_regen": bool(getattr(q, "needs_regen", False)),
        "source_refs": q.source_refs,
        "critic_report": {
            "dap_an_hop_ly": q.critic_report.dap_an_hop_ly,
            "khong_trung": q.critic_report.khong_trung,
            "dung_bloom": q.critic_report.dung_bloom,
            "cau_truc": q.critic_report.cau_truc,
            "is_overall_pass": q.critic_report.is_overall_pass,
        } if q.critic_report else None,
    }


def tool_find_duplicates(course_id: int, db: Session, threshold: float = 0.85) -> List[Dict[str, Any]]:
    """Tìm các cặp câu hỏi có nguy cơ trùng lặp nội dung."""
    questions = db.query(QuestionModel).filter_by(course_id=course_id).filter(QuestionModel.status != "archived").all()
    detector = DuplicateDetector(threshold=threshold)
    pairs = detector.find_duplicate_pairs(questions)
    return [
        {
            "question_1": p["q1"].ma,
            "question_2": p["q2"].ma,
            "similarity": round(p["similarity"], 3),
            "text_preview_1": p["q1"].noi_dung[:60],
            "text_preview_2": p["q2"].noi_dung[:60],
        }
        for p in pairs
    ]


def tool_find_issues(course_id: int, db: Session) -> List[Dict[str, Any]]:
    """Tìm các câu hỏi có vấn đề (flagged, thiếu đáp án hoặc barem, cần sinh lại)."""
    questions = db.query(QuestionModel).filter_by(course_id=course_id).filter(QuestionModel.status != "archived").all()
    issues = []
    for q in questions:
        reasons = []
        if q.status == "flagged":
            reasons.append("Đã qua 3 vòng tự sửa nhưng chưa đạt tiêu chuẩn Critic")
        if getattr(q, "needs_regen", False):
            reasons.append("Module đã thay đổi, câu hỏi cần được sinh lại (needs_regen)")
        if q.loai == "trac_nghiem":
            if not q.dap_an_dung or str(q.dap_an_dung).strip().upper() not in {"A", "B", "C", "D"}:
                reasons.append("Thiếu hoặc sai định dạng đáp án đúng")
            if not q.phuong_an or len(q.phuong_an) != 4:
                reasons.append("Không đủ 4 phương án lựa chọn A-D")
        elif q.loai in {"tu_luan", "van_dap"}:
            if not q.huong_dan_cham:
                reasons.append("Thiếu hướng dẫn chấm từng ý")
            elif q.diem and abs(sum(float(r.get("diem", 0) or 0) for r in q.huong_dan_cham) - float(q.diem)) > 0.05:
                reasons.append("Tổng điểm hướng dẫn chấm không khớp điểm câu hỏi")

        if reasons:
            issues.append({
                "question_ma": q.ma,
                "ma": q.ma,
                "module_id": q.module_id,
                "bloom": q.bloom,
                "status": q.status,
                "reasons": reasons,
                "issues": reasons,
            })
    return issues


# --- 2. Matrix Tools Execution ---

def tool_set_cell(
    course_id: int,
    db: Session,
    matrix_type: str,
    module_id: str,
    bloom_level: str,
    count: int,
) -> Dict[str, Any]:
    """Cập nhật giá trị một ô ma trận và tự động tính lại tổng và tỷ lệ bằng thuật toán xác định."""
    if bloom_level not in BLOOM_ORDER:
        raise AQBBException(code="INVALID_BLOOM_LEVEL", message=f"Mức Bloom không hợp lệ: {bloom_level}")

    mat = db.query(MatrixModel).filter_by(course_id=course_id, matrix_type=matrix_type).first()
    if not mat:
        raise EntityNotFoundException(f"Ma trận ({matrix_type})", str(course_id))

    rows = copy.deepcopy(mat.rows)
    found = False
    for r in rows:
        m_id = r.get("module_id") or r.get("module_code")
        if m_id == module_id:
            bloom_dict = r.get("bloom", {})
            bloom_dict[bloom_level] = count
            r["bloom"] = bloom_dict
            found = True
            break

    if not found:
        raise AQBBException(code="MODULE_NOT_FOUND_IN_MATRIX", message=f"Không tìm thấy module {module_id} trong ma trận.")

    recalculated = recalculate_matrix_totals(rows)
    mat.rows = recalculated["rows"]
    mat.tong_cau = recalculated["tong_cau"]
    mat.tong_cot = recalculated["tong_cot"]
    mat.ti_le_tong = recalculated["ti_le_tong"]
    mat.status = "draft"

    return {
        "course_id": course_id,
        "matrix_type": matrix_type,
        "module_id": module_id,
        "bloom_level": bloom_level,
        "new_count": count,
        "tong_cau": mat.tong_cau,
        "ti_le_tong": mat.ti_le_tong,
    }


def tool_move_between_cells(
    course_id: int,
    db: Session,
    matrix_type: str,
    from_module: str,
    from_bloom: str,
    to_module: str,
    to_bloom: str,
    count: int = 1,
) -> Dict[str, Any]:
    """Di chuyển số câu giữa 2 ô ma trận, giữ nguyên tổng quy mô đề."""
    if from_bloom not in BLOOM_ORDER or to_bloom not in BLOOM_ORDER:
        raise AQBBException(code="INVALID_BLOOM_LEVEL", message="Mức Bloom nguồn hoặc đích không hợp lệ.")

    mat = db.query(MatrixModel).filter_by(course_id=course_id, matrix_type=matrix_type).first()
    if not mat:
        raise EntityNotFoundException(f"Ma trận ({matrix_type})", str(course_id))

    rows = copy.deepcopy(mat.rows)
    from_row = None
    to_row = None
    for r in rows:
        m_id = r.get("module_id") or r.get("module_code")
        if m_id == from_module:
            from_row = r
        if m_id == to_module:
            to_row = r

    if not from_row:
        raise AQBBException(code="MODULE_NOT_FOUND", message=f"Không tìm thấy module nguồn {from_module}")
    if not to_row:
        raise AQBBException(code="MODULE_NOT_FOUND", message=f"Không tìm thấy module đích {to_module}")

    current_from = from_row.get("bloom", {}).get(from_bloom, 0)
    if current_from < count:
        raise AQBBException(
            code="INSUFFICIENT_CELL_COUNT",
            message=f"Ô nguồn ({from_module}, {from_bloom}) chỉ có {current_from} câu, không thể chuyển {count} câu.",
        )

    from_row["bloom"][from_bloom] = current_from - count
    to_row["bloom"][to_bloom] = to_row.get("bloom", {}).get(to_bloom, 0) + count

    recalculated = recalculate_matrix_totals(rows)
    mat.rows = recalculated["rows"]
    mat.tong_cau = recalculated["tong_cau"]
    mat.tong_cot = recalculated["tong_cot"]
    mat.ti_le_tong = recalculated["ti_le_tong"]
    mat.status = "draft"

    return {
        "course_id": course_id,
        "matrix_type": matrix_type,
        "from": f"{from_module}-{from_bloom}",
        "to": f"{to_module}-{to_bloom}",
        "moved_count": count,
        "tong_cau": mat.tong_cau,
    }


def tool_set_exam_size(course_id: int, db: Session, new_size: int) -> Dict[str, Any]:
    """Thay đổi tổng số câu của đề thi, tính lại exam_matrix và kiểm tra ràng buộc với bank_matrix."""
    config = db.query(ExamConfigModel).filter_by(course_id=course_id).first()
    if not config:
        raise EntityNotFoundException("Cấu hình thi", str(course_id))

    hinh_thuc = config.hinh_thuc or "trac_nghiem"
    if hinh_thuc == "trac_nghiem":
        tn_cfg = dict(config.trac_nghiem or {})
        tn_cfg["so_cau_moi_de"] = new_size
        config.trac_nghiem = tn_cfg
    elif hinh_thuc == "tu_luan":
        tl_cfg = dict(config.tu_luan or {})
        tl_cfg["so_cau_moi_de"] = new_size
        if new_size > 0 and config.thang_diem:
            tl_cfg["diem_moi_cau"] = round(float(config.thang_diem) / new_size, 2)
        config.tu_luan = tl_cfg
    elif hinh_thuc == "van_dap":
        vd_cfg = dict(config.van_dap or {})
        vd_cfg["so_cau_moi_phieu"] = new_size
        config.van_dap = vd_cfg
    else:
        # tn_ket_hop_tl: giữ phần tự luận nếu hợp lý, điều chỉnh phần trắc nghiệm
        tl_cfg = dict(config.tu_luan or {})
        tn_cfg = dict(config.trac_nghiem or {})
        cur_tl = int(tl_cfg.get("so_cau_moi_de") or 0)
        if new_size > cur_tl and cur_tl > 0:
            tn_cfg["so_cau_moi_de"] = new_size - cur_tl
        else:
            tn_cfg["so_cau_moi_de"] = max(1, new_size - 1) if new_size > 1 else new_size
            tl_cfg["so_cau_moi_de"] = new_size - tn_cfg["so_cau_moi_de"]
        config.trac_nghiem = tn_cfg
        config.tu_luan = tl_cfg

    db.add(config)
    db.flush()

    bank_mat, exam_mat = generate_matrices_for_course(course_id, db, commit=False)
    is_valid, errors = MatrixCalculator.validate_matrix_constraints(bank_mat, exam_mat)
    if not is_valid:
        raise MatrixConstraintException(
            message="Số câu đề thi mới vi phạm ràng buộc so với quy mô ngân hàng:",
            details=errors,
        )

    return {
        "course_id": course_id,
        "new_exam_size": new_size,
        "exam_matrix_total": exam_mat.tong_cau,
        "bank_matrix_total": bank_mat.tong_cau,
        "is_valid": True,
    }


def tool_set_bloom_distribution(course_id: int, db: Session, distribution: Dict[str, float]) -> Dict[str, Any]:
    """Cập nhật tỷ lệ Bloom (tổng == 1.0) trên CourseModel và tính lại ma trận bằng code thuần."""
    course = db.query(CourseModel).filter_by(id=course_id).first()
    if not course:
        raise EntityNotFoundException("Học phần", str(course_id))

    validated = validate_bloom_distribution(distribution)
    bank_mat, exam_mat = generate_matrices_for_course(
        course_id,
        db,
        commit=False,
        bloom_distribution=validated,
    )
    return {
        "course_id": course_id,
        "bloom_distribution": validated,
        "exam_matrix_total": exam_mat.tong_cau,
        "bank_matrix_total": bank_mat.tong_cau,
        "matrices_recalculated": True,
    }


def _collect_historical_codes_for_tool(course_id: int, db: Session) -> Tuple[Set[str], Set[str]]:
    c_codes: Set[str] = set()
    m_ids: Set[str] = set()

    for mod in db.query(ModuleModel).filter_by(course_id=course_id).all():
        if mod.ma_kien_thuc:
            c_codes.add(mod.ma_kien_thuc.upper())
        if mod.module_code:
            m_ids.add(mod.module_code.upper())

    for q in db.query(QuestionModel.ma, QuestionModel.module_id).filter_by(course_id=course_id).all():
        if q.module_id:
            m_ids.add(q.module_id.upper())
        if q.ma:
            m = re.match(r"^(C\d+)-", q.ma.strip(), flags=re.IGNORECASE)
            if m:
                c_codes.add(m.group(1).upper())

    for log in (
        db.query(AuditLogModel)
        .filter(AuditLogModel.course_id == course_id, AuditLogModel.entity_type == "module")
        .all()
    ):
        for state in (log.before_state, log.after_state):
            if not isinstance(state, dict):
                continue
            for c in state.get("used_c_codes", []) or []:
                if isinstance(c, str):
                    c_codes.add(c.upper())
            for mid in state.get("used_m_ids", []) or []:
                if isinstance(mid, str):
                    m_ids.add(mid.upper())

    return c_codes, m_ids


def _sync_matrices_after_module_change(course_id: int, updated_modules: List[ModuleItem], db: Session) -> None:
    """Đặt ma trận về draft và tính lại sau khi thay đổi module (chỉ flush, không commit)."""
    if db.query(ExamConfigModel).filter_by(course_id=course_id).first():
        try:
            generate_matrices_for_course(course_id, db, commit=False)
            return
        except Exception as exc:
            logger.warning("Không thể sinh lại ma trận sau module_ops, fallback preserve cells: %s", exc)

    calc = MatrixCalculator()
    for mat_rec in db.query(MatrixModel).filter_by(course_id=course_id).all():
        old_rows_map = {
            r.get("module_id"): r
            for r in (mat_rec.rows or [])
            if isinstance(r, dict) and r.get("module_id")
        }
        new_rows: List[MatrixRow] = []
        for m in updated_modules:
            old = old_rows_map.get(m.id)
            if old and isinstance(old.get("bloom"), dict):
                bloom_dict = {b: int(old["bloom"].get(b, 0) or 0) for b in BLOOM_ORDER}
            else:
                bloom_dict = {b: 0 for b in BLOOM_ORDER}
            new_rows.append(
                MatrixRow(
                    module_id=m.id,
                    ten_module=m.ten,
                    ma_kien_thuc=m.ma_kien_thuc,
                    clo_ids=list(m.clo_ids or []),
                    bloom=bloom_dict,
                    tong=sum(bloom_dict.values()),
                    ti_le=0.0,
                )
            )
        mat_type = MatrixType.EXAM_MATRIX if mat_rec.matrix_type == MatrixType.EXAM_MATRIX.value else MatrixType.BANK_MATRIX
        recalc = calc.recalculate_matrix(
            Matrix(
                matrix_type=mat_type,
                tong_cau=sum(r.tong for r in new_rows),
                rows=new_rows,
                status=MatrixStatus.DRAFT,
            )
        )
        mat_rec.rows = [r.model_dump() for r in recalc.rows]
        mat_rec.tong_cau = recalc.tong_cau
        mat_rec.tong_cot = recalc.tong_cot
        mat_rec.ti_le_tong = recalc.ti_le_tong
        mat_rec.status = MatrixStatus.DRAFT.value
        db.add(mat_rec)
    db.flush()


def tool_module_ops(course_id: int, db: Session, op_type: str, params: Dict[str, Any]) -> Dict[str, Any]:
    """Thực thi thao tác cấu trúc module (rename, add, remove, split, merge) theo đúng SPEC N17."""
    modules = db.query(ModuleModel).filter_by(course_id=course_id).order_by(ModuleModel.id.asc()).all()
    current_items = [
        ModuleItem(
            id=m.module_code,
            ten=m.ten,
            so_tiet=m.so_tiet,
            clo_ids=m.clo_ids or [],
            noi_dung=m.noi_dung or "",
            ma_kien_thuc=m.ma_kien_thuc,
            nguon_chuong=m.nguon_chuong or [],
        )
        for m in modules
    ]
    hist_c, hist_m = _collect_historical_codes_for_tool(course_id, db)

    op_norm = (op_type or "").strip().lower()
    affected_module_ids: List[str] = []
    chunks_moved = False

    if op_norm == "rename":
        mod_id = params.get("module_id") or params.get("module_code")
        new_name = params.get("new_name") or params.get("ten_moi")
        op = ModuleRenameOp(module_id=mod_id, new_name=new_name)
        updated_items = rename_module(current_items, op)
        affected_module_ids.append(mod_id)

    elif op_norm == "add":
        op = ModuleAddOp(
            ten=params["ten"],
            so_tiet=int(params["so_tiet"]),
            clo_ids=list(params["clo_ids"]),
            noi_dung=params.get("noi_dung", ""),
        )
        updated_items = add_module(current_items, op, historical_c_codes=hist_c, historical_m_ids=hist_m)

    elif op_norm == "remove":
        mod_id = params.get("module_id") or params.get("module_code")
        question_action = (params.get("question_action") or "block").strip().lower()
        move_questions_to = params.get("move_questions_to")
        confirm_unlock = bool(params.get("confirm_unlock_questions", False))

        active_qs = (
            db.query(QuestionModel)
            .filter(
                QuestionModel.course_id == course_id,
                QuestionModel.module_id == mod_id,
                QuestionModel.status != "archived",
            )
            .all()
        )
        approved_cnt = sum(1 for q in active_qs if q.status == "approved")
        locked_qs = [q for q in active_qs if q.is_locked]

        if locked_qs and (question_action == "block" or not confirm_unlock):
            raise AQBBException(
                code="QUESTION_LOCKED",
                message=f"Không thể xóa module {mod_id} vì có {len(locked_qs)} câu hỏi đang bị khóa (SPEC N21).",
                status_code=409,
            )

        op = ModuleRemoveOp(
            module_id=mod_id,
            reallocate_hours_to=params.get("reallocate_hours_to"),
            reallocate_hours_mode=params.get("reallocate_hours_mode", "proportional"),
            manual_hours=params.get("manual_hours"),
            transfer_clos_to=params.get("transfer_clos_to"),
            question_action=question_action,
            move_questions_to=move_questions_to,
            confirm_unlock_questions=confirm_unlock,
        )
        updated_items = remove_module(
            current_items,
            op,
            approved_questions_count=(approved_cnt if question_action == "block" else 0),
        )

        if active_qs and question_action == "move":
            remaining_ids = {m.id for m in updated_items}
            if not move_questions_to or move_questions_to not in remaining_ids:
                raise AQBBException(code="INVALID_TARGET_MODULE", message="Module đích chuyển câu hỏi không hợp lệ.")
            for q in active_qs:
                q.module_id = move_questions_to
                if q.status == "draft":
                    q.needs_regen = True
                if q.is_locked and confirm_unlock:
                    q.is_locked = False
                db.add(q)
        elif active_qs and question_action == "archive":
            for q in active_qs:
                q.status = "archived"
                q.is_locked = False
                db.add(q)

    elif op_norm == "split":
        src_id = params.get("source_module_id") or params.get("module_id") or params.get("module_code")
        raw_parts = params.get("parts") or params.get("split_specs")
        if raw_parts:
            parts = [
                ModuleSplitPart(
                    ten=p["ten"],
                    so_tiet=int(p["so_tiet"]),
                    clo_ids=list(p["clo_ids"]),
                    noi_dung=p.get("noi_dung", ""),
                )
                for p in raw_parts
            ]
            op = ModuleSplitOp(
                source_module_id=src_id,
                parts=parts,
                question_reassignments=params.get("question_reassignments"),
            )
        else:
            op = ModuleSplitOp(source_module_id=src_id, **params)

        updated_items = split_module(current_items, op, historical_c_codes=hist_c, historical_m_ids=hist_m)
        existing_ids = {m.id for m in current_items}
        part_objs = [m for m in updated_items if m.id == src_id or m.id not in existing_ids]
        part_by_idx = {f"part_{i}": p.id for i, p in enumerate(part_objs)}
        valid_part_ids = {p.id for p in part_objs}
        part0_clos = set(part_objs[0].clo_ids) if part_objs else set()
        reassignments = op.question_reassignments or {}

        source_qs = (
            db.query(QuestionModel)
            .filter(
                QuestionModel.course_id == course_id,
                QuestionModel.module_id == src_id,
                QuestionModel.status != "archived",
            )
            .all()
        )
        for q in source_qs:
            target_mod = None
            if q.ma in reassignments:
                raw_target = str(reassignments[q.ma]).strip()
                if raw_target in part_by_idx:
                    target_mod = part_by_idx[raw_target]
                elif raw_target in valid_part_ids:
                    target_mod = raw_target
            elif q.clo_ids and not any(c in part0_clos for c in q.clo_ids):
                for cand in part_objs[1:]:
                    if any(c in (cand.clo_ids or []) for c in q.clo_ids):
                        target_mod = cand.id
                        break
            if target_mod and target_mod != q.module_id:
                q.module_id = target_mod
            if q.status == "draft":
                q.needs_regen = True
            db.add(q)

        chunks = (
            db.query(MaterialChunkModel)
            .filter(MaterialChunkModel.course_id == course_id, MaterialChunkModel.module_id == src_id)
            .all()
        )
        for ch in chunks:
            c_clos = ch.clo_ids or []
            if c_clos and not any(c in part0_clos for c in c_clos):
                for cand in part_objs[1:]:
                    if any(c in (cand.clo_ids or []) for c in c_clos):
                        ch.module_id = cand.id
                        db.add(ch)
                        chunks_moved = True
                        break

    elif op_norm == "merge":
        mod_ids = list(params.get("module_ids") or params.get("module_codes_to_merge") or [])
        merged_name = params.get("merged_name") or params.get("ten_moi")
        merged_noi_dung = params.get("merged_noi_dung")
        op = ModuleMergeOp(
            module_ids=mod_ids,
            merged_name=merged_name,
            merged_noi_dung=merged_noi_dung,
        )
        updated_items = merge_modules(current_items, op)
        lead_id = mod_ids[0]
        other_ids = [mid for mid in mod_ids if mid != lead_id]
        if other_ids:
            for q in (
                db.query(QuestionModel)
                .filter(QuestionModel.course_id == course_id, QuestionModel.module_id.in_(other_ids))
                .all()
            ):
                q.module_id = lead_id
                db.add(q)
            for ch in (
                db.query(MaterialChunkModel)
                .filter(MaterialChunkModel.course_id == course_id, MaterialChunkModel.module_id.in_(other_ids))
                .all()
            ):
                ch.module_id = lead_id
                db.add(ch)
                chunks_moved = True
        affected_module_ids.extend(mod_ids)

    else:
        raise AQBBException(code="INVALID_MODULE_OP", message=f"Thao tác module không hợp lệ: {op_type}")

    # Validate CLO coverage & constraints (N17)
    syl = db.query(SyllabusModel).filter_by(course_id=course_id).first()
    all_clos = [c.get("id") for c in (syl.clos or []) if isinstance(c, dict) and "id" in c] if syl else []
    is_valid, errors = validate_modules(updated_items, all_clos)
    if not is_valid:
        raise AQBBException(
            code="MODULES_INVALID",
            message="Danh sách module vi phạm ràng buộc:",
            status_code=400,
            details=errors,
        )

    if affected_module_ids:
        for q in (
            db.query(QuestionModel)
            .filter(
                QuestionModel.course_id == course_id,
                QuestionModel.module_id.in_(affected_module_ids),
                QuestionModel.status == "draft",
            )
            .all()
        ):
            q.needs_regen = True
            db.add(q)

    # Cập nhật bảng ModuleModel (chỉ flush để giữ Dry-run Savepoint an toàn)
    for old_m in db.query(ModuleModel).filter_by(course_id=course_id).all():
        db.delete(old_m)
    db.flush()
    for m in updated_items:
        hist_c.add(m.ma_kien_thuc.upper())
        hist_m.add(m.id.upper())
        db.add(
            ModuleModel(
                course_id=course_id,
                module_code=m.id,
                ten=m.ten,
                so_tiet=m.so_tiet,
                clo_ids=m.clo_ids,
                noi_dung=m.noi_dung,
                ma_kien_thuc=m.ma_kien_thuc,
                nguon_chuong=m.nguon_chuong,
            )
        )
    db.add(
        AuditLogModel(
            course_id=course_id,
            entity_type="module",
            entity_id=str(course_id),
            action=f"module_ops_{op_norm}",
            after_state={
                "modules_count": len(updated_items),
                "used_c_codes": sorted(hist_c),
                "used_m_ids": sorted(hist_m),
            },
            user_id="agent",
        )
    )
    db.flush()

    for mat in db.query(MatrixModel).filter_by(course_id=course_id).all():
        mat.status = "draft"
    _sync_matrices_after_module_change(course_id, updated_items, db)

    if chunks_moved:
        _invalidate_faiss_index_safely(course_id)

    return {
        "course_id": course_id,
        "op_type": op_norm,
        "new_module_count": len(updated_items),
        "modules": [m.model_dump() for m in updated_items],
        "matrices_invalidated": True,
    }


def tool_sync_matrices(
    course_id: int,
    db: Session,
    direction: str = "exam_to_bank",
    target_total: Optional[int] = None,
) -> Dict[str, Any]:
    """Đồng bộ ma trận để đảm bảo tỉ lệ câu hỏi luôn tương ứng giữa Đề thi và Ngân hàng câu hỏi."""
    from app.services.matrix.service import sync_matrices_for_course

    bank_m, exam_m = sync_matrices_for_course(
        course_id=course_id,
        direction=direction,
        target_total=target_total,
        db=db,
        commit=False,
    )
    return {
        "course_id": course_id,
        "direction": direction,
        "bank_total": bank_m.tong_cau,
        "exam_total": exam_m.tong_cau,
        "status": "synced",
    }


# --- 3. Bank Tools Execution ---

def tool_update_question(
    course_id: int,
    db: Session,
    question_ma: str,
    noi_dung: Optional[str] = None,
    phuong_an: Optional[List[Dict[str, Any]]] = None,
    dap_an_dung: Optional[str] = None,
    giai_thich: Optional[str] = None,
    co_dinh: Optional[List[str]] = None,
    huong_dan_cham: Optional[List[Dict[str, Any]]] = None,
) -> Dict[str, Any]:
    """Cập nhật nội dung câu hỏi. Chặn tuyệt đối câu hỏi bị khóa (SPEC N21). Chuyển sang 'repaired' (SPEC N20)."""
    q = db.query(QuestionModel).filter_by(course_id=course_id, ma=question_ma).first()
    if not q:
        raise EntityNotFoundException("Câu hỏi", question_ma)

    if q.is_locked:
        raise AQBBException(
            code="QUESTION_LOCKED",
            message=f"Câu hỏi {question_ma} đã bị khóa (is_locked=True), Agent không được phép chỉnh sửa.",
            status_code=409,
        )

    if noi_dung is not None:
        q.noi_dung = noi_dung
    if phuong_an is not None:
        q.phuong_an = phuong_an
    if dap_an_dung is not None:
        q.dap_an_dung = dap_an_dung.strip().upper()
    if giai_thich is not None:
        q.giai_thich = giai_thich
    if co_dinh is not None:
        q.co_dinh = co_dinh
    if huong_dan_cham is not None:
        q.huong_dan_cham = huong_dan_cham

    q.status = "repaired"
    q.needs_regen = False
    db.flush()

    return {
        "course_id": course_id,
        "question_ma": question_ma,
        "status": q.status,
        "noi_dung": q.noi_dung,
    }


async def tool_regenerate_question_async(
    course_id: int,
    db: Session,
    question_ma: str,
    instructions: Optional[str] = None,
    engine: Optional[QuestionGeneratorEngine] = None,
) -> Dict[str, Any]:
    """Sinh lại nội dung câu hỏi bằng QuestionGeneratorEngine thật (giữ mã bất biến, chặn câu locked)."""
    q = db.query(QuestionModel).filter_by(course_id=course_id, ma=question_ma).first()
    if not q:
        raise EntityNotFoundException("Câu hỏi", question_ma)

    if q.is_locked:
        raise AQBBException(
            code="QUESTION_LOCKED",
            message=f"Câu hỏi {question_ma} đã bị khóa, không được sinh lại.",
            status_code=409,
        )

    mod = db.query(ModuleModel).filter_by(course_id=course_id, module_code=q.module_id).first()
    if not mod:
        raise EntityNotFoundException("Module", q.module_id)

    rag_query = f"{mod.ten or ''} {instructions or q.noi_dung or ''}".strip()
    retrieval_res = retrieve(
        course_id=course_id,
        module_id=mod.module_code,
        clo_ids=q.clo_ids or mod.clo_ids or [],
        query=rag_query,
        top_k=3,
        db=db,
    )
    context = retrieval_res.context
    if instructions:
        context = f"{context}\n\nYêu cầu bổ sung từ giảng viên khi viết lại: {instructions}".strip()

    existing_recs = (
        db.query(QuestionModel)
        .filter(
            QuestionModel.course_id == course_id,
            QuestionModel.status != "archived",
            QuestionModel.ma != question_ma,
        )
        .all()
    )
    all_existing_texts = [r.noi_dung.strip() for r in existing_recs if r.noi_dung]
    module_existing_texts = [
        r.noi_dung.strip()
        for r in existing_recs
        if r.noi_dung and r.module_id == q.module_id
    ]
    existing_fixed_count = sum(1 for r in existing_recs if is_fixed_option_question(r))
    bank_mat = db.query(MatrixModel).filter_by(course_id=course_id, matrix_type="bank_matrix").first()
    total_bank_scope = max(bank_mat.tong_cau if bank_mat else 0, len(existing_recs) + 1)

    gen = engine or QuestionGeneratorEngine()
    q_type = QuestionType(q.loai or "trac_nghiem")
    score = float(q.diem or 2.0)

    items = await gen.generate_cell_items(
        module=mod,
        bloom_level=q.bloom,
        target_count=1,
        question_type=q_type,
        score_per_question=score,
        context=context,
        retrieval_chunks=retrieval_res.chunks if retrieval_res.has_material else None,
        all_existing_texts=all_existing_texts,
        module_existing_texts=module_existing_texts,
        existing_fixed_count=existing_fixed_count,
        total_bank_scope=total_bank_scope,
    )
    if not items:
        raise AQBBException(
            code="LLM_UNAVAILABLE",
            message=f"Không thể sinh lại nội dung cho câu hỏi {question_ma}.",
            status_code=503,
        )

    item = items[0]
    q.noi_dung = item["noi_dung"]
    q.phuong_an = item.get("phuong_an")
    q.dap_an_dung = item.get("dap_an_dung")
    q.co_dinh = item.get("co_dinh")
    q.giai_thich = item.get("giai_thich")
    if q_type != QuestionType.TRAC_NGHIEM:
        q.diem = item.get("diem", score)
        q.huong_dan_cham = item.get("huong_dan_cham")
    q.source_refs = retrieval_res.source_refs or ["de_cuong"]
    q.status = "repaired"
    q.needs_regen = False
    db.flush()

    return {
        "course_id": course_id,
        "question_ma": question_ma,
        "status": q.status,
        "noi_dung": q.noi_dung,
        "action": "regenerated",
    }


def tool_regenerate_question(
    course_id: int,
    db: Session,
    question_ma: str,
    instructions: Optional[str] = None,
) -> Dict[str, Any]:
    """Wrapper đồng bộ cho tool_regenerate_question_async."""
    return _run_async_in_sync(
        tool_regenerate_question_async(
            course_id=course_id,
            db=db,
            question_ma=question_ma,
            instructions=instructions,
        )
    )


async def tool_add_questions_async(
    course_id: int,
    db: Session,
    module_id: str,
    bloom: str,
    count: int = 1,
    loai: str = "trac_nghiem",
    engine: Optional[QuestionGeneratorEngine] = None,
) -> List[Dict[str, Any]]:
    """Sinh và thêm câu hỏi mới vào ô ma trận bằng QuestionGeneratorEngine + QuestionIdAllocator + db.flush()."""
    if bloom not in BLOOM_ORDER:
        raise AQBBException(code="INVALID_BLOOM_LEVEL", message=f"Mức Bloom không hợp lệ: {bloom}")

    mod = db.query(ModuleModel).filter_by(course_id=course_id, module_code=module_id).first()
    if not mod:
        raise EntityNotFoundException("Module", module_id)

    q_type = QuestionType(loai)
    config = db.query(ExamConfigModel).filter_by(course_id=course_id).first()
    score_per_question = 2.0
    if q_type != QuestionType.TRAC_NGHIEM and config and isinstance(config.tu_luan, dict):
        score_per_question = float(config.tu_luan.get("diem_moi_cau") or 2.0)

    rag_query = f"{mod.ten or ''} {mod.noi_dung or ''}".strip()
    retrieval_res = retrieve(
        course_id=course_id,
        module_id=mod.module_code,
        clo_ids=mod.clo_ids or [],
        query=rag_query,
        top_k=3,
        db=db,
    )

    existing_recs = (
        db.query(QuestionModel)
        .filter(QuestionModel.course_id == course_id, QuestionModel.status != "archived")
        .all()
    )
    all_existing_texts = [r.noi_dung.strip() for r in existing_recs if r.noi_dung]
    module_existing_texts = [
        r.noi_dung.strip()
        for r in existing_recs
        if r.noi_dung and r.module_id == mod.module_code
    ]
    existing_fixed_count = sum(1 for r in existing_recs if is_fixed_option_question(r))
    bank_mat = db.query(MatrixModel).filter_by(course_id=course_id, matrix_type="bank_matrix").first()
    total_bank_scope = max(bank_mat.tong_cau if bank_mat else 0, len(existing_recs) + count)

    gen = engine or QuestionGeneratorEngine()
    items = await gen.generate_cell_items(
        module=mod,
        bloom_level=bloom,
        target_count=count,
        question_type=q_type,
        score_per_question=score_per_question,
        context=retrieval_res.context,
        retrieval_chunks=retrieval_res.chunks if retrieval_res.has_material else None,
        all_existing_texts=all_existing_texts,
        module_existing_texts=module_existing_texts,
        existing_fixed_count=existing_fixed_count,
        total_bank_scope=total_bank_scope,
    )
    if not items:
        raise AQBBException(
            code="LLM_UNAVAILABLE",
            message=f"Không thể sinh thêm câu hỏi mới cho ô ({module_id}, {bloom}).",
            status_code=503,
        )

    allocated_ids = QuestionIdAllocator.allocate_ids_sync(
        course_id=course_id,
        ma_kien_thuc=mod.ma_kien_thuc or "C1",
        bloom_level=bloom,
        count=len(items),
        db=db,
    )

    new_questions: List[Dict[str, Any]] = []
    for new_ma, item in zip(allocated_ids, items):
        q = QuestionModel(
            course_id=course_id,
            ma=new_ma,
            module_id=mod.module_code,
            clo_ids=[item.get("clo_id")] if item.get("clo_id") else (mod.clo_ids or ["CLO1"]),
            bloom=bloom,
            loai=q_type.value,
            noi_dung=item["noi_dung"],
            phuong_an=item.get("phuong_an"),
            dap_an_dung=item.get("dap_an_dung"),
            co_dinh=item.get("co_dinh"),
            loai_cau=item.get("loai_cau"),
            giai_thich=item.get("giai_thich"),
            diem=item.get("diem") if q_type != QuestionType.TRAC_NGHIEM else None,
            huong_dan_cham=item.get("huong_dan_cham") if q_type != QuestionType.TRAC_NGHIEM else None,
            status="draft",
            is_locked=False,
            source_refs=retrieval_res.source_refs or ["de_cuong"],
        )
        db.add(q)
        new_questions.append({"ma": new_ma, "module_id": mod.module_code, "bloom": bloom})

    db.flush()
    return new_questions


def tool_add_questions(
    course_id: int,
    db: Session,
    module_id: str,
    bloom: str,
    count: int = 1,
    loai: str = "trac_nghiem",
) -> List[Dict[str, Any]]:
    """Wrapper đồng bộ cho tool_add_questions_async."""
    return _run_async_in_sync(
        tool_add_questions_async(
            course_id=course_id,
            db=db,
            module_id=module_id,
            bloom=bloom,
            count=count,
            loai=loai,
        )
    )


def tool_archive_question(course_id: int, db: Session, question_ma: str, reason: Optional[str] = None) -> Dict[str, Any]:
    """Lưu trữ câu hỏi (soft-delete sang 'archived', SPEC N21). Tuyệt đối không xóa vật lý."""
    q = db.query(QuestionModel).filter_by(course_id=course_id, ma=question_ma).first()
    if not q:
        raise EntityNotFoundException("Câu hỏi", question_ma)

    if q.is_locked:
        raise AQBBException(
            code="QUESTION_LOCKED",
            message=f"Câu hỏi {question_ma} đã bị khóa, Agent không được phép lưu trữ hoặc xóa.",
            status_code=409,
        )

    q.status = "archived"
    if reason:
        q.giai_thich = f"{q.giai_thich or ''}\n[Lý do lưu trữ]: {reason}".strip()
    db.flush()

    return {
        "course_id": course_id,
        "question_ma": question_ma,
        "status": "archived",
        "action": "soft_deleted",
    }


def tool_restore_question(course_id: int, db: Session, question_ma: str) -> Dict[str, Any]:
    """Khôi phục câu hỏi từ trạng thái archived về draft."""
    q = db.query(QuestionModel).filter_by(course_id=course_id, ma=question_ma).first()
    if not q:
        raise EntityNotFoundException("Câu hỏi", question_ma)

    q.status = "draft"
    db.flush()
    return {
        "course_id": course_id,
        "question_ma": question_ma,
        "status": "draft",
        "action": "restored",
    }


def tool_lock_question(course_id: int, db: Session, question_ma: str) -> Dict[str, Any]:
    """Khóa câu hỏi (is_locked = True) để bảo vệ (SPEC N21)."""
    q = db.query(QuestionModel).filter_by(course_id=course_id, ma=question_ma).first()
    if not q:
        raise EntityNotFoundException("Câu hỏi", question_ma)

    q.is_locked = True
    db.flush()
    return {"course_id": course_id, "question_ma": question_ma, "is_locked": True}


def tool_unlock_question(course_id: int, db: Session, question_ma: str) -> Dict[str, Any]:
    """Mở khóa câu hỏi."""
    q = db.query(QuestionModel).filter_by(course_id=course_id, ma=question_ma).first()
    if not q:
        raise EntityNotFoundException("Câu hỏi", question_ma)

    q.is_locked = False
    db.flush()
    return {"course_id": course_id, "question_ma": question_ma, "is_locked": False}


def tool_reassign_module(
    course_id: int,
    db: Session,
    question_ma: str,
    new_module_id: str,
    new_clo_ids: Optional[List[str]] = None,
) -> Dict[str, Any]:
    """Chuyển câu hỏi sang module khác (giữ mã câu hỏi bất biến N14)."""
    q = db.query(QuestionModel).filter_by(course_id=course_id, ma=question_ma).first()
    if not q:
        raise EntityNotFoundException("Câu hỏi", question_ma)

    if q.is_locked:
        raise AQBBException(
            code="QUESTION_LOCKED",
            message=f"Câu hỏi {question_ma} đã bị khóa.",
            status_code=409,
        )

    old_mod = q.module_id
    q.module_id = new_module_id
    if new_clo_ids:
        q.clo_ids = new_clo_ids
    db.flush()

    return {
        "course_id": course_id,
        "question_ma": question_ma,
        "old_module": old_mod,
        "new_module": new_module_id,
    }


# --- 4. System Tools Execution ---

def _apply_critic_result_flush_only(
    q_model: QuestionModel,
    q_schema: Question,
    report: Any,
    db: Session,
) -> None:
    """Cập nhật kết quả CriticPipeline vào ORM session (chỉ flush, không commit để an toàn với Dry-run Savepoint)."""
    if q_model.is_locked or q_model.status == "archived":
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

    db.flush()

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

    db.flush()


async def tool_run_critic_async(
    course_id: int,
    db: Session,
    question_mas: Optional[List[str]] = None,
    pipeline: Optional[CriticPipeline] = None,
) -> Dict[str, Any]:
    """Chạy CriticPipeline 4 lớp + Auto-Repair cho các câu chỉ định (bỏ qua is_locked & archived)."""
    active_q_models = (
        db.query(QuestionModel)
        .filter(QuestionModel.course_id == course_id, QuestionModel.status != "archived")
        .order_by(QuestionModel.id.asc())
        .all()
    )

    if question_mas:
        ma_set = set(question_mas)
        candidates = [qm for qm in active_q_models if qm.ma in ma_set]
    else:
        candidates = [qm for qm in active_q_models if qm.status in {"repaired", "draft"}]
        if not candidates:
            candidates = list(active_q_models)

    skipped_locked = sum(1 for qm in candidates if qm.is_locked)
    targets = [qm for qm in candidates if not qm.is_locked]

    if not targets:
        return {
            "course_id": course_id,
            "total_evaluated": 0,
            "dat": 0,
            "khong_dat": 0,
            "skipped_locked": skipped_locked,
        }

    all_schemas = [_model_to_q_schema(qm, db) for qm in active_q_models]
    modules_clos = {
        m.module_code: (m.clo_ids or [])
        for m in db.query(ModuleModel).filter_by(course_id=course_id).all()
    }
    critic = pipeline or CriticPipeline()

    dat_count = 0
    khong_dat_count = 0
    for q_model in targets:
        q_schema = _model_to_q_schema(q_model, db)
        clos = modules_clos.get(q_model.module_id, [])
        updated_q, report, passed = await critic.run_critic_and_repair(
            question=q_schema,
            bank_questions=all_schemas,
            module_clos=clos,
        )
        _apply_critic_result_flush_only(q_model, updated_q, report, db)
        if passed:
            dat_count += 1
        else:
            khong_dat_count += 1

    return {
        "course_id": course_id,
        "total_evaluated": len(targets),
        "dat": dat_count,
        "khong_dat": khong_dat_count,
        "skipped_locked": skipped_locked,
    }


def tool_run_critic(
    course_id: int,
    db: Session,
    question_mas: Optional[List[str]] = None,
) -> Dict[str, Any]:
    """Wrapper đồng bộ cho tool_run_critic_async."""
    return _run_async_in_sync(
        tool_run_critic_async(
            course_id=course_id,
            db=db,
            question_mas=question_mas,
        )
    )


def tool_export_preview(course_id: int, db: Session) -> Dict[str, Any]:
    """Xem trước dữ liệu chuẩn bị xuất BM-01 và Word mà không ghi file thật."""
    from app.services.bank.service import get_bank_actual_matrix

    actual_data = get_bank_actual_matrix(course_id, db)
    return {
        "course_id": course_id,
        "planned_total": actual_data["planned_total"],
        "actual_approved_total": actual_data["actual_approved_total"],
        "is_sufficient": actual_data["actual_approved_total"] >= actual_data["planned_total"],
        "summary_rows": len(actual_data["rows"]),
    }


def tool_undo(course_id: int, db: Session, proposal_id: Optional[str] = None) -> Dict[str, Any]:
    """Hoàn tác proposal gần nhất của học phần (SPEC N23)."""
    from app.services.agent.proposal_engine import undo_proposal

    return undo_proposal(course_id, proposal_id, db, user_id="agent")


# ==============================================================================
# Tool Registry Map
# ==============================================================================

TOOL_REGISTRY: Dict[str, Dict[str, Any]] = {
    # Read Tools
    "get_matrix": {
        "name": "get_matrix",
        "description": "Lấy ma trận đề thi (exam_matrix) hoặc ngân hàng (bank_matrix)",
        "args_schema": GetMatrixArgs,
        "func": tool_get_matrix,
        "is_read_only": True,
    },
    "get_modules": {
        "name": "get_modules",
        "description": "Lấy danh sách các module kiến thức kèm số tiết và chuẩn đầu ra CLO",
        "args_schema": GetModulesArgs,
        "func": tool_get_modules,
        "is_read_only": True,
    },
    "bank_stats": {
        "name": "bank_stats",
        "description": "Thống kê số lượng câu hỏi theo trạng thái, mức Bloom, module và câu bị khóa",
        "args_schema": BankStatsArgs,
        "func": tool_bank_stats,
        "is_read_only": True,
    },
    "search_questions": {
        "name": "search_questions",
        "description": "Tìm kiếm câu hỏi trong ngân hàng theo từ khóa, module, bloom, trạng thái",
        "args_schema": SearchQuestionsArgs,
        "func": tool_search_questions,
        "is_read_only": True,
    },
    "get_question": {
        "name": "get_question",
        "description": "Xem chi tiết một câu hỏi theo mã định danh (e.g. C1-1-001)",
        "args_schema": GetQuestionArgs,
        "func": tool_get_question,
        "is_read_only": True,
    },
    "find_duplicates": {
        "name": "find_duplicates",
        "description": "Tìm các cặp câu hỏi trùng lặp tiềm năng (threshold >= 0.85)",
        "args_schema": FindDuplicatesArgs,
        "func": tool_find_duplicates,
        "is_read_only": True,
    },
    "find_issues": {
        "name": "find_issues",
        "description": "Tìm các câu hỏi có vấn đề (flagged, thiếu đáp án, barem, needs_regen)",
        "args_schema": FindIssuesArgs,
        "func": tool_find_issues,
        "is_read_only": True,
    },
    # Matrix Tools
    "set_cell": {
        "name": "set_cell",
        "description": "Điều chỉnh số lượng câu tại 1 ô ma trận (tự động tính lại tổng và tỷ lệ)",
        "args_schema": SetCellArgs,
        "func": tool_set_cell,
        "is_read_only": False,
    },
    "move_between_cells": {
        "name": "move_between_cells",
        "description": "Di chuyển số câu giữa 2 ô ma trận, bảo toàn tổng số câu đề",
        "args_schema": MoveBetweenCellsArgs,
        "func": tool_move_between_cells,
        "is_read_only": False,
    },
    "set_exam_size": {
        "name": "set_exam_size",
        "description": "Thay đổi tổng số câu của đề thi và tính lại ma trận",
        "args_schema": SetExamSizeArgs,
        "func": tool_set_exam_size,
        "is_read_only": False,
    },
    "set_bloom_distribution": {
        "name": "set_bloom_distribution",
        "description": "Thay đổi tỷ lệ nhận thức Bloom (tổng = 1.0) và tính lại ma trận",
        "args_schema": SetBloomDistributionArgs,
        "func": tool_set_bloom_distribution,
        "is_read_only": False,
    },
    "module_ops": {
        "name": "module_ops",
        "description": "Thực hiện thao tác cấu trúc module (rename, add, remove, split, merge) theo N17",
        "args_schema": ModuleOpsArgs,
        "func": tool_module_ops,
        "is_read_only": False,
    },
    "sync_matrices": {
        "name": "sync_matrices",
        "description": "Đồng bộ ma trận để đảm bảo tỉ lệ câu hỏi luôn tương ứng giữa Đề thi và Ngân hàng",
        "args_schema": SyncMatricesArgs,
        "func": tool_sync_matrices,
        "is_read_only": False,
    },
    # Bank Tools
    "update_question": {
        "name": "update_question",
        "description": "Chỉnh sửa nội dung, phương án hoặc đáp án câu hỏi (chặn câu locked)",
        "args_schema": UpdateQuestionArgs,
        "func": tool_update_question,
        "is_read_only": False,
    },
    "regenerate_question": {
        "name": "regenerate_question",
        "description": "Sinh lại nội dung câu hỏi bằng AI (chặn câu locked)",
        "args_schema": RegenerateQuestionArgs,
        "func": tool_regenerate_question,
        "async_func": tool_regenerate_question_async,
        "is_read_only": False,
    },
    "add_questions": {
        "name": "add_questions",
        "description": "Sinh thêm câu hỏi mới vào ô ma trận (cấp mã bất biến C[m]-[bloom]-[seq])",
        "args_schema": AddQuestionsArgs,
        "func": tool_add_questions,
        "async_func": tool_add_questions_async,
        "is_read_only": False,
    },
    "archive_question": {
        "name": "archive_question",
        "description": "Lưu trữ câu hỏi (soft-delete sang archived, không xóa hẳn, chặn câu locked)",
        "args_schema": ArchiveQuestionArgs,
        "func": tool_archive_question,
        "is_read_only": False,
    },
    "restore_question": {
        "name": "restore_question",
        "description": "Khôi phục câu hỏi từ lưu trữ về bản nháp (draft)",
        "args_schema": RestoreQuestionArgs,
        "func": tool_restore_question,
        "is_read_only": False,
    },
    "lock_question": {
        "name": "lock_question",
        "description": "Khóa câu hỏi để bảo vệ khỏi mọi thay đổi tự động",
        "args_schema": LockQuestionArgs,
        "func": tool_lock_question,
        "is_read_only": False,
    },
    "unlock_question": {
        "name": "unlock_question",
        "description": "Mở khóa câu hỏi",
        "args_schema": UnlockQuestionArgs,
        "func": tool_unlock_question,
        "is_read_only": False,
    },
    "reassign_module": {
        "name": "reassign_module",
        "description": "Chuyển câu hỏi sang module khác (mã câu hỏi bất biến)",
        "args_schema": ReassignModuleArgs,
        "func": tool_reassign_module,
        "is_read_only": False,
    },
    # System Tools
    "run_critic": {
        "name": "run_critic",
        "description": "Chạy thẩm định Critic 4 lớp cho các câu chỉ định hoặc câu vừa sửa",
        "args_schema": RunCriticArgs,
        "func": tool_run_critic,
        "async_func": tool_run_critic_async,
        "is_read_only": False,
    },
    "export_preview": {
        "name": "export_preview",
        "description": "Xem trước cấu trúc dữ liệu xuất BM-01 và số liệu Mục 5/6",
        "args_schema": ExportPreviewArgs,
        "func": tool_export_preview,
        "is_read_only": True,
    },
    "undo": {
        "name": "undo",
        "description": "Hoàn tác đề xuất đã áp dụng gần nhất (LIFO)",
        "args_schema": UndoArgs,
        "func": tool_undo,
        "is_read_only": False,
    },
}
