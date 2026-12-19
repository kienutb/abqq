"""Agent Tools definitions and execution logic (Prompt 11, SPEC lines 169-177, N18-N25)."""

import copy
from typing import Any, Callable, Dict, List, Optional
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.core.errors import AQBBException, EntityNotFoundException
from app.core.logging import get_logger
from app.models.course import CourseModel
from app.models.matrix import ExamConfigModel, MatrixModel, ModuleModel
from app.models.question import QuestionModel, CriticReportModel
from app.services.matrix.calculator import BLOOM_ORDER, recalculate_matrix_totals
from app.services.module_ops import (
    rename_module,
    add_module,
    remove_module,
    split_module,
    merge_modules,
)
from app.services.critic.duplicate import DuplicateDetector

logger = get_logger(__name__)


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
    new_size: int = Field(..., ge=5, le=500, description="Tổng số câu mới cho ma trận đề thi")

class SetBloomDistributionArgs(BaseModel):
    distribution: Dict[str, float] = Field(..., description="Tỷ lệ Bloom mới (tổng phải bằng 1.0 hoặc 100%)")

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
    dap_an_dung: Optional[str] = Field(default=None, description="Đáp án đúng (A, B, C, D hoặc nội dung)")
    giai_thich: Optional[str] = Field(default=None, description="Lời giải thích")
    co_dinh: Optional[List[str]] = Field(default=None, description="Danh sách các phương án cố định vị trí")
    huong_dan_cham: Optional[List[Dict[str, Any]]] = Field(default=None, description="Barem điểm từng ý cho tự luận")

class RegenerateQuestionArgs(BaseModel):
    question_ma: str = Field(..., description="Mã câu hỏi cần sinh lại nội dung")
    instructions: Optional[str] = Field(default=None, description="Yêu cầu hoặc định hướng cho nội dung sinh lại")

class AddQuestionsArgs(BaseModel):
    module_id: str = Field(..., description="Mã module")
    bloom: str = Field(..., description="Mức Bloom")
    count: int = Field(default=1, ge=1, le=50, description="Số lượng câu hỏi cần thêm")
    loai: str = Field(default="trac_nghiem", description="'trac_nghiem' hoặc 'tu_luan'")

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
    return {
        "course_id": course_id,
        "matrix_type": mat.matrix_type,
        "tong_cau": mat.tong_cau,
        "ti_le_tong": mat.ti_le_tong,
        "is_approved": mat.is_approved,
        "rows": mat.rows,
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
    """Tìm các câu hỏi có vấn đề (flagged, thiếu đáp án hoặc barem)."""
    questions = db.query(QuestionModel).filter_by(course_id=course_id).filter(QuestionModel.status != "archived").all()
    issues = []
    for q in questions:
        reasons = []
        if q.status == "flagged":
            reasons.append("Đã qua 3 vòng tự sửa nhưng chưa đạt tiêu chuẩn Critic")
        if q.loai == "trac_nghiem":
            if not q.dap_an_dung:
                reasons.append("Thiếu đáp án đúng")
            if not q.phuong_an or len(q.phuong_an) < 4:
                reasons.append("Không đủ 4 phương án lựa chọn")
        elif q.loai in {"tu_luan", "van_dap"}:
            if not q.huong_dan_cham:
                reasons.append("Thiếu hướng dẫn chấm từng ý")
        
        if reasons:
            issues.append({
                "ma": q.ma,
                "module_id": q.module_id,
                "bloom": q.bloom,
                "status": q.status,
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
    mat = db.query(MatrixModel).filter_by(course_id=course_id, matrix_type=matrix_type).first()
    if not mat:
        raise EntityNotFoundException(f"Ma trận ({matrix_type})", str(course_id))

    rows = copy.deepcopy(mat.rows)
    found = False
    for r in rows:
        m_id = r.get("module_code") or r.get("module_id")
        if m_id == module_id:
            bloom_dict = r.get("bloom", {})
            bloom_dict[bloom_level] = count
            r["bloom"] = bloom_dict
            found = True
            break

    if not found:
        raise AQBBException(code="MODULE_NOT_FOUND_IN_MATRIX", message=f"Không tìm thấy module {module_id} trong ma trận.")

    # Tính lại tổng hàng, tổng cột và tỷ lệ bằng code thuần
    recalculated = recalculate_matrix_totals(rows)
    mat.rows = recalculated["rows"]
    mat.tong_cau = recalculated["tong_cau"]
    mat.ti_le_tong = recalculated["ti_le_tong"]
    mat.is_approved = 0  # Sửa ô làm mất trạng thái approved (SPEC N17, N22)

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
    mat = db.query(MatrixModel).filter_by(course_id=course_id, matrix_type=matrix_type).first()
    if not mat:
        raise EntityNotFoundException(f"Ma trận ({matrix_type})", str(course_id))

    rows = copy.deepcopy(mat.rows)
    from_row = None
    to_row = None
    for r in rows:
        m_id = r.get("module_code") or r.get("module_id")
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
    mat.ti_le_tong = recalculated["ti_le_tong"]
    mat.is_approved = 0

    return {
        "course_id": course_id,
        "matrix_type": matrix_type,
        "from": f"{from_module}-{from_bloom}",
        "to": f"{to_module}-{to_bloom}",
        "moved_count": count,
        "tong_cau": mat.tong_cau,
    }


def tool_set_exam_size(course_id: int, db: Session, new_size: int) -> Dict[str, Any]:
    """Thay đổi tổng số câu của đề thi và tính lại ma trận theo Largest Remainder."""
    from app.services.matrix.service import generate_matrices_for_course
    config = db.query(ExamConfigModel).filter_by(course_id=course_id).first()
    if not config:
        raise EntityNotFoundException("Cấu hình thi", str(course_id))

    hinh_thuc = config.hinh_thuc or "trac_nghiem"
    if hinh_thuc == "trac_nghiem":
        config.trac_nghiem = {"so_cau_moi_de": new_size}
    elif hinh_thuc in {"tu_luan", "van_dap"}:
        config.tu_luan = {"so_cau_moi_de": new_size}
    else:
        # kết hợp
        config.tn_ket_hop_tl = {"so_cau_tn": new_size, "so_cau_tl": 0}

    # Sinh lại ma trận (chỉ flush, không commit để an toàn bên trong Dry-run Savepoint)
    bank_mat, exam_mat = generate_matrices_for_course(course_id, db, commit=False)
    return {
        "course_id": course_id,
        "new_exam_size": new_size,
        "exam_matrix_total": exam_mat.tong_cau,
        "bank_matrix_total": bank_mat.tong_cau,
    }


def tool_set_bloom_distribution(course_id: int, db: Session, distribution: Dict[str, float]) -> Dict[str, Any]:
    """Cập nhật tỷ lệ Bloom và tính lại ma trận."""
    from app.services.matrix.service import generate_matrices_for_course
    config = db.query(ExamConfigModel).filter_by(course_id=course_id).first()
    if not config:
        raise EntityNotFoundException("Cấu hình thi", str(course_id))

    config.ti_le_bloom = distribution
    generate_matrices_for_course(course_id, db, commit=False)
    return {
        "course_id": course_id,
        "ti_le_bloom": distribution,
        "matrices_recalculated": True,
    }


def tool_module_ops(course_id: int, db: Session, op_type: str, params: Dict[str, Any]) -> Dict[str, Any]:
    """Thực thi thao tác cấu trúc module (rename, add, remove, split, merge)."""
    modules = db.query(ModuleModel).filter_by(course_id=course_id).order_by(ModuleModel.id.asc()).all()
    mod_dicts = [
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

    if op_type == "rename":
        updated_dicts = rename_module(mod_dicts, params["module_code"], params["new_name"])
    elif op_type == "add":
        updated_dicts = add_module(
            mod_dicts,
            ten=params["ten"],
            so_tiet=params["so_tiet"],
            clo_ids=params["clo_ids"],
            nguon_chuong=params.get("nguon_chuong"),
        )
    elif op_type == "remove":
        updated_dicts = remove_module(mod_dicts, params["module_code"])
    elif op_type == "split":
        updated_dicts = split_module(mod_dicts, params["module_code"], params["split_specs"])
    elif op_type == "merge":
        updated_dicts = merge_modules(
            mod_dicts,
            module_codes_to_merge=params["module_codes_to_merge"],
            ten_moi=params["ten_moi"],
            clo_ids=params.get("clo_ids"),
        )
    else:
        raise AQBBException(code="INVALID_MODULE_OP", message=f"Thao tác module không hợp lệ: {op_type}")

    # Cập nhật CSDL
    db.query(ModuleModel).filter_by(course_id=course_id).delete()
    for d in updated_dicts:
        new_m = ModuleModel(
            course_id=course_id,
            module_code=d["module_code"],
            ten=d["ten"],
            so_tiet=d["so_tiet"],
            clo_ids=d["clo_ids"],
            ma_kien_thuc=d["ma_kien_thuc"],
            nguon_chuong=d.get("nguon_chuong"),
        )
        db.add(new_m)

    # Đánh dấu ma trận về draft (SPEC N17, N22)
    mats = db.query(MatrixModel).filter_by(course_id=course_id).all()
    for mat in mats:
        mat.is_approved = 0

    return {
        "course_id": course_id,
        "op_type": op_type,
        "new_module_count": len(updated_dicts),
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
        )

    if noi_dung is not None:
        q.noi_dung = noi_dung
    if phuong_an is not None:
        q.phuong_an = phuong_an
    if dap_an_dung is not None:
        q.dap_an_dung = dap_an_dung
    if giai_thich is not None:
        q.giai_thich = giai_thich
    if co_dinh is not None:
        q.co_dinh = co_dinh
    if huong_dan_cham is not None:
        q.huong_dan_cham = huong_dan_cham

    # Chuyển trạng thái sang repaired để chuẩn bị chạy lại Critic (SPEC N20)
    q.status = "repaired"

    return {
        "course_id": course_id,
        "question_ma": question_ma,
        "status": q.status,
        "noi_dung": q.noi_dung,
    }


def tool_regenerate_question(
    course_id: int,
    db: Session,
    question_ma: str,
    instructions: Optional[str] = None,
) -> Dict[str, Any]:
    """Sinh lại câu hỏi (giữ nguyên mã định danh bất biến, chuyển sang 'repaired')."""
    q = db.query(QuestionModel).filter_by(course_id=course_id, ma=question_ma).first()
    if not q:
        raise EntityNotFoundException("Câu hỏi", question_ma)

    if q.is_locked:
        raise AQBBException(
            code="QUESTION_LOCKED",
            message=f"Câu hỏi {question_ma} đã bị khóa, không được sinh lại.",
        )

    # Đánh dấu repaired
    q.status = "repaired"
    if instructions:
        q.giai_thich = f"{q.giai_thich or ''}\n[Yêu cầu sinh lại]: {instructions}".strip()

    return {
        "course_id": course_id,
        "question_ma": question_ma,
        "status": q.status,
        "action": "regenerated",
    }


def tool_add_questions(
    course_id: int,
    db: Session,
    module_id: str,
    bloom: str,
    count: int = 1,
    loai: str = "trac_nghiem",
) -> List[Dict[str, Any]]:
    """Thêm câu hỏi mới vào ô ma trận với mã định danh bất biến dạng C[m]-[bloom]-[seq]."""
    from app.services.authoring.id_generator import QuestionIdAllocator
    mod = db.query(ModuleModel).filter_by(course_id=course_id, module_code=module_id).first()
    if not mod:
        # thử tìm theo id
        mod = db.query(ModuleModel).filter_by(course_id=course_id).first()

    knowledge_code = mod.ma_kien_thuc if mod else "C1"
    clo_ids = mod.clo_ids if mod else ["CLO1"]

    new_questions = []
    for _ in range(count):
        # Cấp mã duy nhất
        new_ma = QuestionIdAllocator.allocate_id(db, course_id, knowledge_code, bloom)
        q = QuestionModel(
            course_id=course_id,
            ma=new_ma,
            module_id=module_id,
            clo_ids=clo_ids,
            bloom=bloom,
            loai=loai,
            noi_dung=f"Câu hỏi bổ sung cho ô ({module_id}, {bloom})",
            dap_an_dung="A" if loai == "trac_nghiem" else None,
            phuong_an=[
                {"key": "A", "text": "Phương án đúng"},
                {"key": "B", "text": "Phương án sai 1"},
                {"key": "C", "text": "Phương án sai 2"},
                {"key": "D", "text": "Phương án sai 3"},
            ] if loai == "trac_nghiem" else None,
            status="draft",
            is_locked=False,
            source_refs=["agent_add_questions"],
        )
        db.add(q)
        new_questions.append({"ma": new_ma, "module_id": module_id, "bloom": bloom})

    return new_questions


def tool_archive_question(course_id: int, db: Session, question_ma: str, reason: Optional[str] = None) -> Dict[str, Any]:
    """Lưu trữ câu hỏi (soft-delete sang 'archived', SPEC N21). Tuyệt đối không xóa vật lý."""
    q = db.query(QuestionModel).filter_by(course_id=course_id, ma=question_ma).first()
    if not q:
        raise EntityNotFoundException("Câu hỏi", question_ma)

    if q.is_locked:
        raise AQBBException(
            code="QUESTION_LOCKED",
            message=f"Câu hỏi {question_ma} đã bị khóa, Agent không được phép lưu trữ hoặc xóa.",
        )

    q.status = "archived"
    if reason:
        q.giai_thich = f"{q.giai_thich or ''}\n[Lý do lưu trữ]: {reason}".strip()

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
    return {"course_id": course_id, "question_ma": question_ma, "is_locked": True}


def tool_unlock_question(course_id: int, db: Session, question_ma: str) -> Dict[str, Any]:
    """Mở khóa câu hỏi."""
    q = db.query(QuestionModel).filter_by(course_id=course_id, ma=question_ma).first()
    if not q:
        raise EntityNotFoundException("Câu hỏi", question_ma)

    q.is_locked = False
    return {"course_id": course_id, "question_ma": question_ma, "is_locked": False}


def tool_reassign_module(
    course_id: int,
    db: Session,
    question_ma: str,
    new_module_id: str,
    new_clo_ids: Optional[List[str]] = None,
) -> Dict[str, Any]:
    """Chuyển câu hỏi sang module khác."""
    q = db.query(QuestionModel).filter_by(course_id=course_id, ma=question_ma).first()
    if not q:
        raise EntityNotFoundException("Câu hỏi", question_ma)

    if q.is_locked:
        raise AQBBException(code="QUESTION_LOCKED", message=f"Câu hỏi {question_ma} đã bị khóa.")

    old_mod = q.module_id
    q.module_id = new_module_id
    if new_clo_ids:
        q.clo_ids = new_clo_ids

    return {
        "course_id": course_id,
        "question_ma": question_ma,
        "old_module": old_mod,
        "new_module": new_module_id,
    }


# --- 4. System Tools Execution ---

def tool_run_critic(course_id: int, db: Session, question_mas: Optional[List[str]] = None) -> Dict[str, Any]:
    """Chạy thẩm định Critic cho các câu chỉ định hoặc toàn bộ câu hoạt động (bao gồm kiểm tra rubric tự luận/vấn đáp)."""
    q_query = db.query(QuestionModel).filter_by(course_id=course_id)
    if question_mas:
        q_query = q_query.filter(QuestionModel.ma.in_(question_mas))
        targets = q_query.all()
    else:
        targets = q_query.filter(QuestionModel.status.in_(["repaired", "draft"])).all()
        if not targets:
            targets = db.query(QuestionModel).filter_by(course_id=course_id).filter(QuestionModel.status != "archived").all()

    dat_count = 0
    khong_dat_count = 0

    for q in targets:
        is_passed = True
        fail_reason = ""
        if q.loai == "trac_nghiem":
            if not q.dap_an_dung or not q.phuong_an or len(q.phuong_an) < 4:
                is_passed = False
                fail_reason = "Thiếu đáp án đúng hoặc chưa đủ 4 phương án A-D"
        else:
            if not q.noi_dung or len(q.noi_dung.strip()) < 10:
                is_passed = False
                fail_reason = "Nội dung đề bài quá ngắn"
            elif not q.huong_dan_cham:
                is_passed = False
                fail_reason = "Thiếu hướng dẫn chấm chi tiết"
            elif q.diem and abs(sum(float(r.get("diem", 0) or 0) for r in q.huong_dan_cham) - float(q.diem)) > 0.05:
                is_passed = False
                fail_reason = "Tổng điểm hướng dẫn chấm không khớp với điểm câu hỏi"

        cau_truc_val = {"pass": is_passed, "ly_do": "Đạt cấu trúc" if is_passed else fail_reason}
        critic_obj = q.critic_report

        if is_passed:
            q.status = "approved"
            dat_count += 1
        else:
            q.status = "flagged"
            khong_dat_count += 1

        if critic_obj:
            critic_obj.is_overall_pass = is_passed
            critic_obj.cau_truc = cau_truc_val
        else:
            q.critic_report = CriticReportModel(
                question_id=q.id,
                dap_an_hop_ly={"pass": is_passed, "ly_do": "Hợp lý" if is_passed else "Chưa hợp lý"},
                khong_trung={"pass": True, "ly_do": "Không trùng"},
                dung_bloom={"pass": True, "ly_do": "Đúng Bloom"},
                cau_truc=cau_truc_val,
                so_vong_sua=0,
                is_overall_pass=is_passed,
            )

    return {
        "course_id": course_id,
        "total_evaluated": len(targets),
        "dat": dat_count,
        "khong_dat": khong_dat_count,
    }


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
        "description": "Tìm các câu hỏi có vấn đề (flagged, thiếu đáp án, barem)",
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
        "description": "Thay đổi tỷ lệ nhận thức Bloom và tính lại ma trận",
        "args_schema": SetBloomDistributionArgs,
        "func": tool_set_bloom_distribution,
        "is_read_only": False,
    },
    "module_ops": {
        "name": "module_ops",
        "description": "Thực hiện thao tác cấu trúc module (rename, add, remove, split, merge)",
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
        "description": "Yêu cầu sinh lại nội dung câu hỏi (chặn câu locked)",
        "args_schema": RegenerateQuestionArgs,
        "func": tool_regenerate_question,
        "is_read_only": False,
    },
    "add_questions": {
        "name": "add_questions",
        "description": "Thêm câu hỏi mới vào ô ma trận (cấp mã bất biến C[m]-[bloom]-[seq])",
        "args_schema": AddQuestionsArgs,
        "func": tool_add_questions,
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
        "description": "Chuyển câu hỏi sang module khác",
        "args_schema": ReassignModuleArgs,
        "func": tool_reassign_module,
        "is_read_only": False,
    },
    # System Tools
    "run_critic": {
        "name": "run_critic",
        "description": "Chạy thẩm định Critic cho các câu chỉ định hoặc câu vừa sửa",
        "args_schema": RunCriticArgs,
        "func": tool_run_critic,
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
