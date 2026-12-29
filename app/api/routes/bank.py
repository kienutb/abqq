"""API routes for Question Bank Management & Review (Prompt 09, SPEC N6, N7, N14, N21)."""

from typing import Any, Dict, List, Optional
from fastapi import APIRouter, Depends, Query, status
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.logging import get_logger
from app.models.question import QuestionModel
from app.schemas.common import BloomLevel
from app.schemas.question import (
    Question,
    QuestionStatus,
    Option,
    ReassignModuleRequest,
    RubricItem,
)
from app.services.bank.rbac_compat import get_actor_username, require_course_access
from app.services.bank.service import (
    _model_to_q_schema,
    get_question_by_code,
    update_question,
    set_question_lock,
    archive_question,
    restore_question,
    reassign_question_module,
    approve_question_manually,
    reject_question_manually,
    get_bank_actual_matrix,
    replenish_missing_questions,
)

logger = get_logger(__name__)

router = APIRouter(prefix="/api/v1/courses/{course_id}/bank", tags=["Bank Management"])


class UpdateQuestionRequest(BaseModel):
    """Yêu cầu cập nhật câu hỏi thủ công."""
    noi_dung: Optional[str] = None
    phuong_an: Optional[List[Option]] = None
    dap_an_dung: Optional[str] = None
    giai_thich: Optional[str] = None
    co_dinh: Optional[List[str]] = None
    loai_cau: Optional[str] = None
    bloom: Optional[BloomLevel] = None
    diem: Optional[float] = None
    huong_dan_cham: Optional[List[RubricItem]] = None
    clo_ids: Optional[List[str]] = None
    status: Optional[QuestionStatus] = None


class RejectQuestionRequest(BaseModel):
    """Lý do từ chối câu hỏi."""
    reason: str = Field(..., min_length=1, description="Lý do từ chối câu hỏi để giảng viên sửa lại")


class UnlockQuestionRequest(BaseModel):
    """Lý do mở khóa câu hỏi (SPEC N21 & API_CONTRACT)."""
    reason: str = Field(..., min_length=1, description="Lý do mở khóa câu hỏi để ghi nhật ký kiểm toán")


@router.get("/questions", status_code=status.HTTP_200_OK)
def list_bank_questions_endpoint(
    course_id: int,
    query: Optional[str] = Query(default=None, description="Tìm kiếm từ khóa trong nội dung/mã câu"),
    module_id: Optional[str] = Query(default=None, description="Lọc theo module"),
    bloom: Optional[str] = Query(default=None, description="Lọc theo mức Bloom"),
    status_filter: Optional[str] = Query(default=None, alias="status", description="Lọc theo trạng thái"),
    loai: Optional[str] = Query(default=None, description="Lọc theo loại câu"),
    is_locked: Optional[bool] = Query(default=None, description="Lọc theo trạng thái khóa"),
    page: int = Query(default=1, ge=1, description="Số trang"),
    page_size: int = Query(default=50, ge=1, le=200, description="Số lượng mỗi trang"),
    db: Session = Depends(get_db),
    actor: Any = Depends(require_course_access(system_roles=("giang_vien", "hoi_dong", "admin"))),
) -> Dict[str, Any]:
    """Danh sách câu hỏi trong ngân hàng có phân trang, tìm kiếm và lọc đa chiều."""
    q_query = db.query(QuestionModel).filter_by(course_id=course_id)

    if query:
        search_kw = f"%{query.strip()}%"
        q_query = q_query.filter(
            (QuestionModel.ma.ilike(search_kw)) |
            (QuestionModel.noi_dung.ilike(search_kw)) |
            (QuestionModel.giai_thich.ilike(search_kw))
        )
    if module_id:
        q_query = q_query.filter_by(module_id=module_id)
    if bloom:
        q_query = q_query.filter_by(bloom=bloom)
    if status_filter:
        q_query = q_query.filter_by(status=status_filter)
    if loai:
        q_query = q_query.filter_by(loai=loai)
    if is_locked is not None:
        q_query = q_query.filter_by(is_locked=is_locked)

    total_count = q_query.count()
    records = q_query.order_by(QuestionModel.id.asc()).offset((page - 1) * page_size).limit(page_size).all()

    items = [_model_to_q_schema(r, db) for r in records]
    return {
        "course_id": course_id,
        "total": total_count,
        "page": page,
        "page_size": page_size,
        "items": items,
    }


@router.get("/questions/{question_code}", status_code=status.HTTP_200_OK, response_model=Question)
def get_bank_question_endpoint(
    course_id: int,
    question_code: str,
    db: Session = Depends(get_db),
    actor: Any = Depends(require_course_access(system_roles=("giang_vien", "hoi_dong", "admin"))),
) -> Question:
    """Xem chi tiết một câu hỏi theo mã bất biến."""
    q = get_question_by_code(course_id, question_code, db)
    return _model_to_q_schema(q, db)


@router.put("/questions/{question_code}", status_code=status.HTTP_200_OK, response_model=Question)
def update_bank_question_endpoint(
    course_id: int,
    question_code: str,
    req: UpdateQuestionRequest,
    db: Session = Depends(get_db),
    actor: Any = Depends(require_course_access(system_roles=("giang_vien", "admin"))),
) -> Question:
    """Cập nhật nội dung câu hỏi (chặn 409 nếu câu hỏi đã khóa, kiểm tra N10/N11/N15/N16)."""
    from app.services.acceptance.revision_snapshots import maybe_ensure_baseline_for_post_review

    actor_name = get_actor_username(actor, "giang_vien")
    maybe_ensure_baseline_for_post_review(course_id, actor_name, db)
    updated = update_question(
        course_id=course_id,
        question_code=question_code,
        data=req.model_dump(exclude_unset=True),
        db=db,
        user_id=actor_name,
    )
    return _model_to_q_schema(updated, db)


@router.post("/questions/{question_code}/lock", status_code=status.HTTP_200_OK, response_model=Question)
def lock_question_endpoint(
    course_id: int,
    question_code: str,
    db: Session = Depends(get_db),
    actor: Any = Depends(
        require_course_access(
            system_roles=("giang_vien", "hoi_dong", "admin"),
            allow_system_or_course_roles=(
                ("hoi_dong", None),
                ("giang_vien", ("chu_tri",)),
            ),
        )
    ),
) -> Question:
    """Khóa câu hỏi để ngăn chặn AI tự ý sửa hoặc xóa (SPEC N21)."""
    locked_q = set_question_lock(
        course_id,
        question_code,
        locked=True,
        db=db,
        user_id=get_actor_username(actor, "giang_vien"),
    )
    return _model_to_q_schema(locked_q, db)


@router.post("/questions/{question_code}/unlock", status_code=status.HTTP_200_OK, response_model=Question)
def unlock_question_endpoint(
    course_id: int,
    question_code: str,
    req: UnlockQuestionRequest,
    db: Session = Depends(get_db),
    actor: Any = Depends(
        require_course_access(
            system_roles=("hoi_dong", "admin"),
            allow_system_or_course_roles=(("hoi_dong", ("chu_tich",)),),
        )
    ),
) -> Question:
    """Mở khóa câu hỏi (bắt buộc nhập lý do mở khóa để ghi nhật ký)."""
    unlocked_q = set_question_lock(
        course_id,
        question_code,
        locked=False,
        db=db,
        user_id=get_actor_username(actor, "admin"),
        reason=req.reason,
    )
    return _model_to_q_schema(unlocked_q, db)


@router.post("/questions/{question_code}/approve", status_code=status.HTTP_200_OK, response_model=Question)
def approve_question_endpoint(
    course_id: int,
    question_code: str,
    db: Session = Depends(get_db),
    actor: Any = Depends(require_course_access(system_roles=("giang_vien", "hoi_dong", "admin"))),
) -> Question:
    """Duyệt thủ công câu hỏi sang trạng thái approved."""
    app_q = approve_question_manually(
        course_id,
        question_code,
        db=db,
        user_id=get_actor_username(actor, "giang_vien"),
    )
    return _model_to_q_schema(app_q, db)


@router.post("/questions/{question_code}/reject", status_code=status.HTTP_200_OK, response_model=Question)
def reject_question_endpoint(
    course_id: int,
    question_code: str,
    req: RejectQuestionRequest,
    db: Session = Depends(get_db),
    actor: Any = Depends(require_course_access(system_roles=("hoi_dong", "admin"))),
) -> Question:
    """Từ chối duyệt câu hỏi chuyển về flagged kèm lý do."""
    rej_q = reject_question_manually(
        course_id,
        question_code,
        reason=req.reason,
        db=db,
        user_id=get_actor_username(actor, "hoi_dong"),
    )
    return _model_to_q_schema(rej_q, db)


@router.post("/questions/{question_code}/archive", status_code=status.HTTP_200_OK, response_model=Question)
def archive_question_endpoint(
    course_id: int,
    question_code: str,
    db: Session = Depends(get_db),
    actor: Any = Depends(require_course_access(system_roles=("giang_vien", "admin"))),
) -> Question:
    """Lưu trữ mềm (soft-delete) câu hỏi, bảo toàn mã vĩnh viễn (SPEC N14 & AGENTS.md Điều 6)."""
    arc_q = archive_question(
        course_id,
        question_code,
        db=db,
        user_id=get_actor_username(actor, "giang_vien"),
    )
    return _model_to_q_schema(arc_q, db)


@router.post("/questions/{question_code}/restore", status_code=status.HTTP_200_OK, response_model=Question)
def restore_question_endpoint(
    course_id: int,
    question_code: str,
    db: Session = Depends(get_db),
    actor: Any = Depends(require_course_access(system_roles=("giang_vien", "admin"))),
) -> Question:
    """Khôi phục câu hỏi từ trạng thái archived về draft."""
    res_q = restore_question(
        course_id,
        question_code,
        db=db,
        user_id=get_actor_username(actor, "giang_vien"),
    )
    return _model_to_q_schema(res_q, db)


@router.post("/questions/{question_code}/reassign-module", status_code=status.HTTP_200_OK, response_model=Question)
def reassign_question_module_endpoint(
    course_id: int,
    question_code: str,
    req: ReassignModuleRequest,
    db: Session = Depends(get_db),
    actor: Any = Depends(require_course_access(system_roles=("giang_vien", "admin"))),
) -> Question:
    """Chuyển câu hỏi sang module mới và cập nhật CLO, giữ nguyên mã định danh bất biến (N14)."""
    updated_q = reassign_question_module(
        course_id=course_id,
        question_code=question_code,
        new_module_id=req.new_module_id,
        new_clo_ids=req.new_clo_ids,
        db=db,
        user_id=get_actor_username(actor, "giang_vien"),
    )
    return _model_to_q_schema(updated_q, db)


@router.get("/actual-matrix", status_code=status.HTTP_200_OK)
def get_actual_matrix_endpoint(
    course_id: int,
    db: Session = Depends(get_db),
    actor: Any = Depends(require_course_access(system_roles=("giang_vien", "hoi_dong", "admin"))),
) -> Dict[str, Any]:
    """Thống kê ma trận thực tế của ngân hàng (Mục 6 của BM-01: đếm câu approved, chuẩn hóa 100.0%) (SPEC N7)."""
    return get_bank_actual_matrix(course_id, db)


@router.post("/replenish", status_code=status.HTTP_200_OK)
async def replenish_bank_endpoint(
    course_id: int,
    db: Session = Depends(get_db),
    actor: Any = Depends(require_course_access(system_roles=("giang_vien", "admin"))),
) -> Dict[str, Any]:
    """Tự động sinh bù câu hỏi cho các ô ma trận chưa đủ chỉ tiêu approved."""
    return await replenish_missing_questions(course_id, db)
