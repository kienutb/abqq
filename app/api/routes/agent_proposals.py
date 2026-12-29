"""API routes for Edit Agent Proposals and Tool execution (LangGraph resume + RBAC/IDOR, SPEC N18-N23)."""

from typing import Any, Dict, List, Optional
from fastapi import APIRouter, Body, Depends, Query, status
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.errors import EntityNotFoundException
from app.core.logging import get_logger
from app.core.security import require_course_role
from app.models.acceptance import AgentChatMessageModel
from app.models.course import CourseModel
from app.models.proposal import EditProposalModel
from app.models.user import UserModel
from app.schemas.proposal import ApplyProposalRequest, CreateProposalRequest, EditProposal
from app.services.agent.graph import resume_proposal_in_graph
from app.services.agent.proposal_engine import (
    _db_model_to_schema,
    apply_proposal_async,
    create_proposal_async,
    reject_proposal,
    undo_proposal,
)
from app.services.agent.tools import TOOL_REGISTRY

logger = get_logger(__name__)

router = APIRouter(prefix="/api/v1/courses/{course_id}/proposals", tags=["Edit Proposals & Agent Tools"])


def _find_proposal_conversation_id(course_id: int, proposal_id: str, db: Session) -> Optional[str]:
    msg = (
        db.query(AgentChatMessageModel)
        .filter_by(course_id=course_id, proposal_id=proposal_id)
        .order_by(AgentChatMessageModel.id.desc())
        .first()
    )
    return msg.conversation_id if msg else None


@router.post("/dry-run", response_model=EditProposal, status_code=status.HTTP_201_CREATED)
async def dry_run_create_proposal_endpoint(
    course_id: int,
    request: CreateProposalRequest,
    current_user: UserModel = Depends(require_course_role("giang_vien", "admin")),
    db: Session = Depends(get_db),
) -> EditProposal:
    """
    Thực thi mô phỏng Dry-run 100% không ghi CSDL thật và tạo bản đề xuất EditProposal.
    Hỗ trợ cả trường `thao_tac` (API_CONTRACT.md) và `tool_actions`.
    """
    course = db.query(CourseModel).filter_by(id=course_id).first()
    if not course:
        raise EntityNotFoundException("Học phần", str(course_id))

    return await create_proposal_async(
        course_id=course_id,
        lenh_goc=request.lenh_goc,
        tool_actions=request.tool_actions,
        db=db,
        user_id=current_user.username,
    )


@router.get("/tools/metadata", status_code=status.HTTP_200_OK)
async def get_available_tools_metadata(
    course_id: int,
    current_user: UserModel = Depends(require_course_role("giang_vien", "hoi_dong", "admin")),
) -> List[Dict[str, Any]]:
    """Lấy danh mục metadata của tất cả các công cụ phục vụ AI Agent Function Calling."""
    tools_list = []
    for name, t_meta in TOOL_REGISTRY.items():
        tools_list.append({
            "name": name,
            "description": t_meta["description"],
            "is_read_only": t_meta["is_read_only"],
            "parameters": t_meta["args_schema"].model_json_schema(),
        })
    return tools_list


@router.get("", response_model=List[EditProposal], status_code=status.HTTP_200_OK)
async def list_proposals_endpoint(
    course_id: int,
    trang_thai: Optional[str] = Query(default=None, description="Lọc theo trạng thái: pending, applied, rejected, undone"),
    current_user: UserModel = Depends(require_course_role("giang_vien", "hoi_dong", "admin")),
    db: Session = Depends(get_db),
) -> List[EditProposal]:
    """Lấy danh sách các bản đề xuất của học phần (mới nhất trước)."""
    query = db.query(EditProposalModel).filter_by(course_id=course_id)
    if trang_thai:
        query = query.filter_by(trang_thai=trang_thai)

    props = query.order_by(EditProposalModel.created_at.desc()).all()
    return [_db_model_to_schema(p) for p in props]


@router.get("/{proposal_id}", response_model=EditProposal, status_code=status.HTTP_200_OK)
async def get_proposal_endpoint(
    course_id: int,
    proposal_id: str,
    current_user: UserModel = Depends(require_course_role("giang_vien", "hoi_dong", "admin")),
    db: Session = Depends(get_db),
) -> EditProposal:
    """Lấy chi tiết một bản đề xuất (cô lập theo course_id)."""
    prop = db.query(EditProposalModel).filter_by(id=proposal_id, course_id=course_id).first()
    if not prop:
        raise EntityNotFoundException("Bản đề xuất", proposal_id)
    return _db_model_to_schema(prop)


@router.post("/{proposal_id}/apply", response_model=EditProposal, status_code=status.HTTP_200_OK)
async def apply_proposal_endpoint(
    course_id: int,
    proposal_id: str,
    req: Optional[ApplyProposalRequest] = Body(default=None),
    current_user: UserModel = Depends(require_course_role("giang_vien", "admin")),
    db: Session = Depends(get_db),
) -> EditProposal:
    """
    Xác nhận áp dụng bản đề xuất vào CSDL thật (All-or-Nothing transaction).
    Nếu đề xuất đang tạm dừng tại LangGraph interrupt(), khôi phục graph qua Command(resume=...).
    Hỗ trợ xác nhận lớp 2 `confirm_large_batch` theo SPEC N19.
    """
    prop = db.query(EditProposalModel).filter_by(id=proposal_id, course_id=course_id).first()
    if not prop:
        raise EntityNotFoundException("Bản đề xuất", proposal_id)

    confirm_large_batch = bool(req.confirm_large_batch) if req is not None else False
    revision_item_tt = req.revision_item_tt if req is not None else None

    # Tự động chốt bản dữ liệu gốc trước chỉnh sửa nếu đang sửa sau nghiệm thu
    from app.services.acceptance.revision_snapshots import (
        ensure_pre_revision_baseline,
        maybe_ensure_baseline_for_post_review,
    )

    if revision_item_tt is not None:
        ensure_pre_revision_baseline(course_id, current_user.username, db, commit=False)
    else:
        maybe_ensure_baseline_for_post_review(course_id, current_user.username, db)

    conv_id = _find_proposal_conversation_id(course_id, proposal_id, db)
    applied_result: Optional[EditProposal] = None
    if conv_id:
        applied_result = await resume_proposal_in_graph(
            course_id=course_id,
            conversation_id=conv_id,
            proposal_id=proposal_id,
            decision="apply",
            user_id=current_user.username,
            db=db,
            confirm_large_batch=confirm_large_batch,
        )

    if applied_result is None:
        applied_result = await apply_proposal_async(
            proposal_id=proposal_id,
            db=db,
            user_id=current_user.username,
            course_id=course_id,
            confirm_large_batch=confirm_large_batch,
        )

    if revision_item_tt is not None:
        from app.services.acceptance.service import link_proposal_to_revision_item

        link_proposal_to_revision_item(
            course_id=course_id,
            item_tt=revision_item_tt,
            proposal_id=proposal_id,
            current_user=current_user,
            db=db,
            auto_fill_explanation=True,
        )

    return applied_result


@router.post("/{proposal_id}/reject", response_model=EditProposal, status_code=status.HTTP_200_OK)
async def reject_proposal_endpoint(
    course_id: int,
    proposal_id: str,
    current_user: UserModel = Depends(require_course_role("giang_vien", "admin")),
    db: Session = Depends(get_db),
) -> EditProposal:
    """Từ chối / Hủy bản đề xuất chỉnh sửa (khôi phục LangGraph interrupt nếu có, chống IDOR)."""
    prop = db.query(EditProposalModel).filter_by(id=proposal_id, course_id=course_id).first()
    if not prop:
        raise EntityNotFoundException("Bản đề xuất", proposal_id)

    conv_id = _find_proposal_conversation_id(course_id, proposal_id, db)
    if conv_id:
        resumed = await resume_proposal_in_graph(
            course_id=course_id,
            conversation_id=conv_id,
            proposal_id=proposal_id,
            decision="reject",
            user_id=current_user.username,
            db=db,
        )
        if resumed is not None:
            return resumed

    return reject_proposal(
        proposal_id=proposal_id,
        db=db,
        user_id=current_user.username,
        course_id=course_id,
    )


@router.post("/{proposal_id}/undo", status_code=status.HTTP_200_OK)
async def undo_proposal_endpoint(
    course_id: int,
    proposal_id: str,
    current_user: UserModel = Depends(require_course_role("giang_vien", "admin")),
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    """Hoàn tác một đề xuất đã áp dụng theo thứ tự LIFO dựa trên applied_at (SPEC N23)."""
    result = undo_proposal(
        course_id=course_id,
        proposal_id=proposal_id,
        db=db,
        user_id=current_user.username,
    )
    from app.services.acceptance.service import mark_proposal_undone_in_revision_report

    mark_proposal_undone_in_revision_report(
        course_id=course_id,
        proposal_id=proposal_id,
        actor=current_user.username,
        db=db,
    )
    return result
