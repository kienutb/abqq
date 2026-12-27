"""Acceptance workflow routes BM-NHCHT-02 / 03 / 04 (SPEC N5, N8, Q-008, API_CONTRACT.md §3.8)."""

from typing import List, Optional
from fastapi import APIRouter, Depends, status
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.security import require_course_role
from app.models.user import UserModel
from app.schemas.acceptance import (
    CouncilMinutesBM03,
    CouncilMinutesUpdateRequest,
    CouncilReviewBM02,
    CouncilReviewCreateRequest,
    LinkProposalToRevisionRequest,
    RevisionReportBM04,
    RevisionReportUpdateRequest,
)
from app.services.acceptance.service import (
    approve_revision_report,
    compute_minutes_averages,
    create_review,
    finalize_minutes,
    get_minutes,
    get_revision_report,
    init_revision_report_from_reviews,
    link_proposal_to_revision_item,
    list_reviews,
    submit_review,
    update_minutes,
    update_review,
    update_revision_report,
)

router = APIRouter(prefix="/api/v1/courses/{course_id}/acceptance", tags=["Acceptance (BM-02/03/04)"])


@router.get("/reviews", response_model=List[CouncilReviewBM02], status_code=status.HTTP_200_OK)
def list_bm02_reviews_endpoint(
    course_id: int,
    current_user: UserModel = Depends(require_course_role("giang_vien", "hoi_dong", "admin")),
    db: Session = Depends(get_db),
) -> List[CouncilReviewBM02]:
    """Danh sách phiếu nhận xét BM-NHCHT-02 của học phần."""
    return list_reviews(course_id, db)


@router.post("/reviews", response_model=CouncilReviewBM02, status_code=status.HTTP_201_CREATED)
def create_bm02_review_endpoint(
    course_id: int,
    req: CouncilReviewCreateRequest,
    current_user: UserModel = Depends(require_course_role("hoi_dong", "admin")),
    db: Session = Depends(get_db),
) -> CouncilReviewBM02:
    """Tạo mới phiếu nhận xét BM-NHCHT-02 (tổng điểm tính bằng code Python)."""
    return create_review(course_id, req, current_user, db)


@router.put("/reviews/{review_id}", response_model=CouncilReviewBM02, status_code=status.HTTP_200_OK)
def update_bm02_review_endpoint(
    course_id: int,
    review_id: int,
    req: CouncilReviewCreateRequest,
    current_user: UserModel = Depends(require_course_role("hoi_dong", "admin")),
    db: Session = Depends(get_db),
) -> CouncilReviewBM02:
    """Cập nhật phiếu nhận xét BM-NHCHT-02."""
    return update_review(course_id, review_id, req, current_user, db)


@router.post("/reviews/{review_id}/submit", response_model=CouncilReviewBM02, status_code=status.HTTP_200_OK)
def submit_bm02_review_endpoint(
    course_id: int,
    review_id: int,
    current_user: UserModel = Depends(require_course_role("hoi_dong", "admin")),
    db: Session = Depends(get_db),
) -> CouncilReviewBM02:
    """Nộp chính thức phiếu nhận xét BM-NHCHT-02."""
    return submit_review(course_id, review_id, current_user, db)


@router.get("/minutes", response_model=Optional[CouncilMinutesBM03], status_code=status.HTTP_200_OK)
def get_bm03_minutes_endpoint(
    course_id: int,
    current_user: UserModel = Depends(require_course_role("giang_vien", "hoi_dong", "admin")),
    db: Session = Depends(get_db),
) -> Optional[CouncilMinutesBM03]:
    """Lấy biên bản họp hội đồng BM-NHCHT-03."""
    return get_minutes(course_id, db)


@router.post("/minutes/compute-averages", response_model=CouncilMinutesBM03, status_code=status.HTTP_200_OK)
def compute_bm03_averages_endpoint(
    course_id: int,
    current_user: UserModel = Depends(
        require_course_role("hoi_dong", "admin", allowed_course_roles=("thu_ky", "chu_tich"))
    ),
    db: Session = Depends(get_db),
) -> CouncilMinutesBM03:
    """Tính điểm trung bình cộng BM-NHCHT-03 từ các phiếu BM-02 đã nộp."""
    return compute_minutes_averages(course_id, current_user, db)


@router.put("/minutes", response_model=CouncilMinutesBM03, status_code=status.HTTP_200_OK)
def update_bm03_minutes_endpoint(
    course_id: int,
    req: CouncilMinutesUpdateRequest,
    current_user: UserModel = Depends(
        require_course_role("hoi_dong", "admin", allowed_course_roles=("thu_ky", "chu_tich"))
    ),
    db: Session = Depends(get_db),
) -> CouncilMinutesBM03:
    """Cập nhật biên bản họp hội đồng BM-NHCHT-03."""
    return update_minutes(course_id, req, current_user, db)


@router.post("/minutes/finalize", response_model=CouncilMinutesBM03, status_code=status.HTTP_200_OK)
def finalize_bm03_minutes_endpoint(
    course_id: int,
    current_user: UserModel = Depends(
        require_course_role("hoi_dong", "admin", allowed_course_roles=("chu_tich",))
    ),
    db: Session = Depends(get_db),
) -> CouncilMinutesBM03:
    """Chốt biên bản họp hội đồng BM-NHCHT-03."""
    return finalize_minutes(course_id, current_user, db)


@router.get("/revision-report", response_model=Optional[RevisionReportBM04], status_code=status.HTTP_200_OK)
def get_bm04_revision_report_endpoint(
    course_id: int,
    current_user: UserModel = Depends(require_course_role("giang_vien", "hoi_dong", "admin")),
    db: Session = Depends(get_db),
) -> Optional[RevisionReportBM04]:
    """Lấy báo cáo chỉnh sửa sau nghiệm thu BM-NHCHT-04."""
    return get_revision_report(course_id, db)


@router.post("/revision-report/init-from-reviews", response_model=RevisionReportBM04, status_code=status.HTTP_200_OK)
def init_bm04_from_reviews_endpoint(
    course_id: int,
    current_user: UserModel = Depends(require_course_role("giang_vien", "admin")),
    db: Session = Depends(get_db),
) -> RevisionReportBM04:
    """Khởi tạo báo cáo chỉnh sửa BM-NHCHT-04 từ góp ý BM-02 Mục 4, BM-03 Mục 8 và đề xuất chỉnh sửa."""
    return init_revision_report_from_reviews(course_id, current_user, db)


@router.put("/revision-report", response_model=RevisionReportBM04, status_code=status.HTTP_200_OK)
def update_bm04_revision_report_endpoint(
    course_id: int,
    req: RevisionReportUpdateRequest,
    current_user: UserModel = Depends(require_course_role("giang_vien", "admin")),
    db: Session = Depends(get_db),
) -> RevisionReportBM04:
    """Cập nhật nội dung giải trình BM-NHCHT-04."""
    return update_revision_report(course_id, req, current_user, db)


@router.post("/revision-report/link-proposal", response_model=RevisionReportBM04, status_code=status.HTTP_200_OK)
def link_proposal_to_bm04_endpoint(
    course_id: int,
    req: LinkProposalToRevisionRequest,
    current_user: UserModel = Depends(require_course_role("giang_vien", "admin")),
    db: Session = Depends(get_db),
) -> RevisionReportBM04:
    """Gắn kết một EditProposal vào dòng góp ý BM-NHCHT-04 và tự động điền nội dung giải trình."""
    return link_proposal_to_revision_item(
        course_id=course_id,
        item_tt=req.item_tt,
        proposal_id=req.proposal_id,
        current_user=current_user,
        db=db,
        auto_fill_explanation=req.auto_fill_explanation,
    )


@router.post("/revision-report/approve", response_model=RevisionReportBM04, status_code=status.HTTP_200_OK)
def approve_bm04_revision_report_endpoint(
    course_id: int,
    current_user: UserModel = Depends(
        require_course_role("hoi_dong", "admin", allowed_course_roles=("chu_tich",))
    ),
    db: Session = Depends(get_db),
) -> RevisionReportBM04:
    """Phê duyệt báo cáo chỉnh sửa BM-NHCHT-04 (Chủ tịch Hội đồng)."""
    return approve_revision_report(course_id, current_user, db)
