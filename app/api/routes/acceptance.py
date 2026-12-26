"""Acceptance workflow routes BM-NHCHT-02 / 03 / 04 (v2 contract stub for Wave 0; implemented in Wave 2)."""

from typing import List, Optional
from fastapi import APIRouter, status
from app.core.errors import AQBBException
from app.schemas.acceptance import (
    CouncilMinutesBM03,
    CouncilMinutesUpdateRequest,
    CouncilReviewBM02,
    CouncilReviewCreateRequest,
    RevisionReportBM04,
    RevisionReportUpdateRequest,
)

router = APIRouter(prefix="/api/v1/courses/{course_id}/acceptance", tags=["Acceptance (BM-02/03/04)"])


def _not_implemented() -> AQBBException:
    return AQBBException(
        code="NOT_IMPLEMENTED",
        message="Quy trình nghiệm thu BM-NHCHT-02/03/04 đang được hoàn thiện ở Wave 2.",
        status_code=status.HTTP_501_NOT_IMPLEMENTED,
    )


@router.get("/reviews", response_model=List[CouncilReviewBM02], status_code=status.HTTP_200_OK)
def list_bm02_reviews_endpoint(course_id: int) -> List[CouncilReviewBM02]:
    """Danh sách phiếu nhận xét BM-NHCHT-02 của học phần."""
    raise _not_implemented()


@router.post("/reviews", response_model=CouncilReviewBM02, status_code=status.HTTP_201_CREATED)
def create_bm02_review_endpoint(course_id: int, req: CouncilReviewCreateRequest) -> CouncilReviewBM02:
    """Tạo mới phiếu nhận xét BM-NHCHT-02 (tổng điểm tính bằng code Python)."""
    raise _not_implemented()


@router.put("/reviews/{review_id}", response_model=CouncilReviewBM02, status_code=status.HTTP_200_OK)
def update_bm02_review_endpoint(course_id: int, review_id: int, req: CouncilReviewCreateRequest) -> CouncilReviewBM02:
    """Cập nhật phiếu nhận xét BM-NHCHT-02."""
    raise _not_implemented()


@router.post("/reviews/{review_id}/submit", response_model=CouncilReviewBM02, status_code=status.HTTP_200_OK)
def submit_bm02_review_endpoint(course_id: int, review_id: int) -> CouncilReviewBM02:
    """Nộp chính thức phiếu nhận xét BM-NHCHT-02."""
    raise _not_implemented()


@router.get("/minutes", response_model=Optional[CouncilMinutesBM03], status_code=status.HTTP_200_OK)
def get_bm03_minutes_endpoint(course_id: int) -> Optional[CouncilMinutesBM03]:
    """Lấy biên bản họp hội đồng BM-NHCHT-03."""
    raise _not_implemented()


@router.post("/minutes/compute-averages", response_model=CouncilMinutesBM03, status_code=status.HTTP_200_OK)
def compute_bm03_averages_endpoint(course_id: int) -> CouncilMinutesBM03:
    """Tính điểm trung bình cộng BM-NHCHT-03 từ các phiếu BM-02 đã nộp."""
    raise _not_implemented()


@router.put("/minutes", response_model=CouncilMinutesBM03, status_code=status.HTTP_200_OK)
def update_bm03_minutes_endpoint(course_id: int, req: CouncilMinutesUpdateRequest) -> CouncilMinutesBM03:
    """Cập nhật biên bản họp hội đồng BM-NHCHT-03."""
    raise _not_implemented()


@router.post("/minutes/finalize", response_model=CouncilMinutesBM03, status_code=status.HTTP_200_OK)
def finalize_bm03_minutes_endpoint(course_id: int) -> CouncilMinutesBM03:
    """Chốt biên bản họp hội đồng BM-NHCHT-03."""
    raise _not_implemented()


@router.get("/revision-report", response_model=Optional[RevisionReportBM04], status_code=status.HTTP_200_OK)
def get_bm04_revision_report_endpoint(course_id: int) -> Optional[RevisionReportBM04]:
    """Lấy báo cáo chỉnh sửa sau nghiệm thu BM-NHCHT-04."""
    raise _not_implemented()


@router.post("/revision-report/init-from-reviews", response_model=RevisionReportBM04, status_code=status.HTTP_200_OK)
def init_bm04_from_reviews_endpoint(course_id: int) -> RevisionReportBM04:
    """Khởi tạo báo cáo chỉnh sửa BM-NHCHT-04 từ góp ý BM-02 Mục 4 và BM-03 Mục 8."""
    raise _not_implemented()


@router.put("/revision-report", response_model=RevisionReportBM04, status_code=status.HTTP_200_OK)
def update_bm04_revision_report_endpoint(course_id: int, req: RevisionReportUpdateRequest) -> RevisionReportBM04:
    """Cập nhật nội dung giải trình BM-NHCHT-04."""
    raise _not_implemented()


@router.post("/revision-report/approve", response_model=RevisionReportBM04, status_code=status.HTTP_200_OK)
def approve_bm04_revision_report_endpoint(course_id: int) -> RevisionReportBM04:
    """Phê duyệt báo cáo chỉnh sửa BM-NHCHT-04 (Chủ tịch Hội đồng)."""
    raise _not_implemented()
