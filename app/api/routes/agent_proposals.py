"""API routes for Edit Agent Proposals and Tool execution (Prompt 11, SPEC N18-N23)."""

from typing import Any, Dict, List, Optional
from fastapi import APIRouter, Body, Depends, Query, status
from pydantic import AliasChoices, BaseModel, Field
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.errors import EntityNotFoundException
from app.core.logging import get_logger
from app.models.course import CourseModel
from app.models.proposal import EditProposalModel
from app.schemas.proposal import ApplyProposalRequest, EditProposal
from app.services.agent.proposal_engine import (
    create_proposal,
    apply_proposal,
    reject_proposal,
    undo_proposal,
    _db_model_to_schema,
)
from app.services.agent.tools import TOOL_REGISTRY

logger = get_logger(__name__)

router = APIRouter(prefix="/api/v1/courses/{course_id}/proposals", tags=["Edit Proposals & Agent Tools"])


class CreateProposalRequest(BaseModel):
    """Yêu cầu tạo đề xuất chỉnh sửa sau lượt chạy mô phỏng Dry-run."""
    lenh_goc: str = Field(..., description="Câu lệnh tự nhiên ban đầu của người dùng hoặc agent")
    tool_actions: List[Dict[str, Any]] = Field(
        ...,
        validation_alias=AliasChoices("thao_tac", "tool_actions"),
        description="Danh sách các công cụ dự kiến thực thi",
    )


@router.post("/dry-run", response_model=EditProposal, status_code=status.HTTP_201_CREATED)
def dry_run_create_proposal_endpoint(
    course_id: int,
    request: CreateProposalRequest,
    db: Session = Depends(get_db),
) -> EditProposal:
    """
    Thực thi mô phỏng Dry-run 100% không ghi CSDL thật và tạo bản đề xuất EditProposal.
    Bao gồm diff trước/sau, cảnh báo rủi ro, phân tích tác động ma trận (SPEC N18, N19, N22).
    """
    course = db.query(CourseModel).filter_by(id=course_id).first()
    if not course:
        raise EntityNotFoundException("Học phần", str(course_id))

    return create_proposal(
        course_id=course_id,
        lenh_goc=request.lenh_goc,
        tool_actions=request.tool_actions,
        db=db,
        user_id="giang_vien",
    )


@router.get("", response_model=List[EditProposal], status_code=status.HTTP_200_OK)
def list_proposals_endpoint(
    course_id: int,
    trang_thai: Optional[str] = Query(default=None, description="Lọc theo trạng thái: pending, applied, rejected, undone"),
    db: Session = Depends(get_db),
) -> List[EditProposal]:
    """Lấy danh sách các bản đề xuất của học phần."""
    query = db.query(EditProposalModel).filter_by(course_id=course_id)
    if trang_thai:
        query = query.filter_by(trang_thai=trang_thai)

    props = query.order_by(EditProposalModel.created_at.desc()).all()
    return [_db_model_to_schema(p) for p in props]


@router.get("/{proposal_id}", response_model=EditProposal, status_code=status.HTTP_200_OK)
def get_proposal_endpoint(
    course_id: int,
    proposal_id: str,
    db: Session = Depends(get_db),
) -> EditProposal:
    """Lấy chi tiết một bản đề xuất."""
    prop = db.query(EditProposalModel).filter_by(id=proposal_id, course_id=course_id).first()
    if not prop:
        raise EntityNotFoundException("Bản đề xuất", proposal_id)
    return _db_model_to_schema(prop)


@router.post("/{proposal_id}/apply", response_model=EditProposal, status_code=status.HTTP_200_OK)
def apply_proposal_endpoint(
    course_id: int,
    proposal_id: str,
    req: Optional[ApplyProposalRequest] = Body(default=None),
    db: Session = Depends(get_db),
) -> EditProposal:
    """
    Xác nhận áp dụng bản đề xuất vào CSDL thật (All-or-Nothing transaction).
    Chặn câu locked, chạy lại Critic cho câu sửa, tăng bank_version và ghi Audit Log (SPEC N19-N23).
    """
    return apply_proposal(proposal_id=proposal_id, db=db, user_id="giang_vien")


@router.post("/{proposal_id}/reject", response_model=EditProposal, status_code=status.HTTP_200_OK)
def reject_proposal_endpoint(
    course_id: int,
    proposal_id: str,
    db: Session = Depends(get_db),
) -> EditProposal:
    """Từ chối / Hủy bản đề xuất chỉnh sửa."""
    return reject_proposal(proposal_id=proposal_id, db=db, user_id="giang_vien")


@router.post("/{proposal_id}/undo", status_code=status.HTTP_200_OK)
def undo_proposal_endpoint(
    course_id: int,
    proposal_id: str,
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    """Hoàn tác một đề xuất đã áp dụng theo thứ tự LIFO (SPEC N23)."""
    return undo_proposal(course_id=course_id, proposal_id=proposal_id, db=db, user_id="giang_vien")


@router.get("/tools/metadata", status_code=status.HTTP_200_OK)
def get_available_tools_metadata(course_id: int) -> List[Dict[str, Any]]:
    """Lấy danh mục metadata của tất cả các công cụ phục vụ AI Agent Function Calling (SPEC lines 171-177)."""
    tools_list = []
    for name, t_meta in TOOL_REGISTRY.items():
        tools_list.append({
            "name": name,
            "description": t_meta["description"],
            "is_read_only": t_meta["is_read_only"],
            "parameters": t_meta["args_schema"].model_json_schema(),
        })
    return tools_list

