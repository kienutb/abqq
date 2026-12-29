"""Acceptance workflow routes BM-NHCHT-02 / 03 / 04 & post-review revision snapshots (SPEC N5, N8, Q-008)."""

import asyncio
from typing import List, Optional
from fastapi import APIRouter, Body, Depends, File, Form, UploadFile, status
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.errors import AQBBException
from app.core.security import require_course_role
from app.models.user import UserModel
from app.schemas.acceptance import (
    AddRevisionQuestionsRequest,
    CouncilMinutesBM03,
    CouncilMinutesUpdateRequest,
    CouncilReviewBM02,
    CouncilReviewCreateRequest,
    FormAiAssistRequest,
    FormAiAssistResponse,
    FormParsePreviewResponse,
    LinkProposalToRevisionRequest,
    QuestionAiSuggestRequest,
    QuestionAiSuggestResponse,
    RevisionCheckpointCreateRequest,
    RevisionFileCompareResponse,
    RevisionOverviewResponse,
    RevisionQuestionsListResponse,
    RevisionReportBM04,
    RevisionReportUpdateRequest,
    RevisionRestoreResponse,
    RevisionSnapshotDetail,
    RevisionSnapshotSummary,
    RevisionUnlockRequest,
    RevisionUnlockResponse,
)
from app.services.acceptance.form_importer import (
    ai_assist_acceptance_form,
    parse_acceptance_form_file,
)
from app.services.acceptance.revision_questions import (
    add_manual_revision_questions,
    ai_suggest_question_revision,
    compare_uploaded_questions_for_revision,
    list_revision_questions,
    remove_manual_revision_question,
    unlock_revision_question,
)
from app.services.acceptance.revision_snapshots import (
    ensure_pre_revision_baseline,
    get_revision_overview,
    get_revision_snapshot_detail,
    restore_revision_snapshot,
    save_revision_checkpoint,
    _snapshot_to_summary,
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
    current_user: UserModel = Depends(require_course_role("giang_vien", "hoi_dong", "admin")),
    db: Session = Depends(get_db),
) -> CouncilReviewBM02:
    """Tạo mới phiếu nhận xét BM-NHCHT-02 (cho phép giảng viên nhập/tải bản mềm từ hội đồng; tổng điểm tính bằng Python)."""
    return create_review(course_id, req, current_user, db)


@router.put("/reviews/{review_id}", response_model=CouncilReviewBM02, status_code=status.HTTP_200_OK)
def update_bm02_review_endpoint(
    course_id: int,
    review_id: int,
    req: CouncilReviewCreateRequest,
    current_user: UserModel = Depends(require_course_role("giang_vien", "hoi_dong", "admin")),
    db: Session = Depends(get_db),
) -> CouncilReviewBM02:
    """Cập nhật phiếu nhận xét BM-NHCHT-02 (chỉ tác giả phiếu hoặc admin)."""
    return update_review(course_id, review_id, req, current_user, db)


@router.post("/reviews/{review_id}/submit", response_model=CouncilReviewBM02, status_code=status.HTTP_200_OK)
def submit_bm02_review_endpoint(
    course_id: int,
    review_id: int,
    current_user: UserModel = Depends(require_course_role("giang_vien", "hoi_dong", "admin")),
    db: Session = Depends(get_db),
) -> CouncilReviewBM02:
    """Nộp chính thức phiếu nhận xét BM-NHCHT-02 (chỉ tác giả phiếu hoặc admin)."""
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
    current_user: UserModel = Depends(require_course_role("giang_vien", "hoi_dong", "admin")),
    db: Session = Depends(get_db),
) -> CouncilMinutesBM03:
    """Tính điểm trung bình cộng BM-NHCHT-03 từ các phiếu BM-02 đã nộp."""
    return compute_minutes_averages(course_id, current_user, db)


@router.put("/minutes", response_model=CouncilMinutesBM03, status_code=status.HTTP_200_OK)
def update_bm03_minutes_endpoint(
    course_id: int,
    req: CouncilMinutesUpdateRequest,
    current_user: UserModel = Depends(require_course_role("giang_vien", "hoi_dong", "admin")),
    db: Session = Depends(get_db),
) -> CouncilMinutesBM03:
    """Cập nhật nháp biên bản họp hội đồng BM-NHCHT-03 (quyền chốt vẫn thuộc Chủ tịch/Admin)."""
    return update_minutes(course_id, req, current_user, db)


@router.post("/minutes/finalize", response_model=CouncilMinutesBM03, status_code=status.HTTP_200_OK)
def finalize_bm03_minutes_endpoint(
    course_id: int,
    current_user: UserModel = Depends(
        require_course_role("hoi_dong", "admin", allowed_course_roles=("chu_tich",))
    ),
    db: Session = Depends(get_db),
) -> CouncilMinutesBM03:
    """Chốt biên bản họp hội đồng BM-NHCHT-03 (chỉ Chủ tịch Hội đồng hoặc Quản trị viên)."""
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


@router.post("/reviews/parse-file", response_model=FormParsePreviewResponse, status_code=status.HTTP_200_OK)
async def parse_bm02_file_endpoint(
    course_id: int,
    file: UploadFile = File(..., description="Tệp phiếu nhận xét BM-NHCHT-02 (.docx hoặc .pdf)"),
    use_ai: bool = Form(default=True, description="Dùng AI hỗ trợ trích xuất thông tin"),
    current_user: UserModel = Depends(require_course_role("giang_vien", "hoi_dong", "admin")),
) -> FormParsePreviewResponse:
    """Trích xuất tạm dữ liệu BM-NHCHT-02 từ tệp tải lên để điền vào form (CHƯA lưu CSDL)."""
    file_bytes = await file.read()
    res = await parse_acceptance_form_file("bm02", file_bytes, file.filename or "", use_ai=use_ai)
    return FormParsePreviewResponse(**res)


@router.post("/minutes/parse-file", response_model=FormParsePreviewResponse, status_code=status.HTTP_200_OK)
async def parse_bm03_file_endpoint(
    course_id: int,
    file: UploadFile = File(..., description="Tệp biên bản họp BM-NHCHT-03 (.docx hoặc .pdf)"),
    use_ai: bool = Form(default=True, description="Dùng AI hỗ trợ trích xuất thông tin"),
    current_user: UserModel = Depends(require_course_role("giang_vien", "hoi_dong", "admin")),
) -> FormParsePreviewResponse:
    """Trích xuất tạm dữ liệu BM-NHCHT-03 từ tệp tải lên để điền vào form (CHƯA lưu CSDL)."""
    file_bytes = await file.read()
    res = await parse_acceptance_form_file("bm03", file_bytes, file.filename or "", use_ai=use_ai)
    return FormParsePreviewResponse(**res)


@router.post("/revision-report/parse-file", response_model=FormParsePreviewResponse, status_code=status.HTTP_200_OK)
async def parse_bm04_file_endpoint(
    course_id: int,
    file: UploadFile = File(..., description="Tệp báo cáo giải trình BM-NHCHT-04 (.docx hoặc .pdf)"),
    use_ai: bool = Form(default=True, description="Dùng AI hỗ trợ trích xuất thông tin"),
    current_user: UserModel = Depends(require_course_role("giang_vien", "admin")),
) -> FormParsePreviewResponse:
    """Trích xuất tạm dữ liệu BM-NHCHT-04 từ tệp tải lên để điền vào form (CHƯA lưu CSDL)."""
    file_bytes = await file.read()
    res = await parse_acceptance_form_file("bm04", file_bytes, file.filename or "", use_ai=use_ai)
    return FormParsePreviewResponse(**res)


@router.post("/ai-assist", response_model=FormAiAssistResponse, status_code=status.HTTP_200_OK)
async def ai_assist_acceptance_form_endpoint(
    course_id: int,
    req: FormAiAssistRequest,
    current_user: UserModel = Depends(require_course_role("giang_vien", "hoi_dong", "admin")),
    db: Session = Depends(get_db),
) -> FormAiAssistResponse:
    """Dùng AI hỗ trợ rà soát, chỉnh sửa, hoàn thiện nội dung biểu mẫu BM-02/03/04 trước khi lưu."""
    if current_user.role != "admin":
        if req.form_type == "bm04" and current_user.role != "giang_vien":
            raise AQBBException(
                code="FORBIDDEN",
                message="Chỉ giảng viên biên soạn hoặc quản trị viên được dùng AI hỗ trợ báo cáo BM-04.",
                status_code=403,
            )

    res = await ai_assist_acceptance_form(
        course_id=course_id,
        form_type=req.form_type,
        current_data=req.current_data,
        instruction=req.instruction,
        db=db,
    )
    return FormAiAssistResponse(**res)


# ---------------------------------------------------------------------------
# Bước Chỉnh sửa sau nghiệm thu: Bản dữ liệu trước chỉnh sửa & các đợt đã lưu
# ---------------------------------------------------------------------------

@router.get("/snapshots", response_model=RevisionOverviewResponse, status_code=status.HTTP_200_OK)
def get_revision_snapshots_overview_endpoint(
    course_id: int,
    current_user: UserModel = Depends(require_course_role("giang_vien", "hoi_dong", "admin")),
    db: Session = Depends(get_db),
) -> RevisionOverviewResponse:
    """Lấy bản chụp trước chỉnh sửa, danh sách đợt chỉnh sửa đã lưu và diff trực tiếp hiện tại."""
    return RevisionOverviewResponse(**get_revision_overview(course_id, db))


@router.post("/snapshots/baseline", response_model=RevisionSnapshotSummary, status_code=status.HTTP_201_CREATED)
def capture_pre_revision_baseline_endpoint(
    course_id: int,
    req: Optional[RevisionCheckpointCreateRequest] = Body(default=None),
    current_user: UserModel = Depends(require_course_role("giang_vien", "admin")),
    db: Session = Depends(get_db),
) -> RevisionSnapshotSummary:
    """Chốt bản dữ liệu gốc trước chỉnh sửa (idempotent — tuyệt đối không ghi đè bản gốc đã chốt)."""
    model = ensure_pre_revision_baseline(
        course_id=course_id,
        actor=current_user.username,
        db=db,
        label=req.label if req else None,
        summary=req.summary if req else "",
        commit=True,
    )
    return RevisionSnapshotSummary(**_snapshot_to_summary(model))


@router.post("/snapshots/checkpoint", response_model=RevisionSnapshotSummary, status_code=status.HTTP_201_CREATED)
def save_revision_checkpoint_endpoint(
    course_id: int,
    req: Optional[RevisionCheckpointCreateRequest] = Body(default=None),
    current_user: UserModel = Depends(require_course_role("giang_vien", "admin")),
    db: Session = Depends(get_db),
) -> RevisionSnapshotSummary:
    """Lưu lại một đợt chỉnh sửa sau nghiệm thu kèm bản chụp đầy đủ và diff so với trước chỉnh sửa."""
    data = save_revision_checkpoint(
        course_id=course_id,
        label=req.label if req else None,
        summary=req.summary if req else "",
        actor=current_user.username,
        db=db,
    )
    return RevisionSnapshotSummary(**data)


@router.get("/snapshots/{snapshot_id}", response_model=RevisionSnapshotDetail, status_code=status.HTTP_200_OK)
def get_revision_snapshot_detail_endpoint(
    course_id: int,
    snapshot_id: int,
    current_user: UserModel = Depends(require_course_role("giang_vien", "hoi_dong", "admin")),
    db: Session = Depends(get_db),
) -> RevisionSnapshotDetail:
    """Xem hoặc tải xuống đầy đủ JSON của một bản lưu trước/sau chỉnh sửa."""
    return RevisionSnapshotDetail(**get_revision_snapshot_detail(course_id, snapshot_id, db))


@router.post("/snapshots/{snapshot_id}/restore", response_model=RevisionRestoreResponse, status_code=status.HTTP_200_OK)
def restore_revision_snapshot_endpoint(
    course_id: int,
    snapshot_id: int,
    current_user: UserModel = Depends(require_course_role("giang_vien", "admin")),
    db: Session = Depends(get_db),
) -> RevisionRestoreResponse:
    """Khôi phục câu hỏi, ma trận, chính sách thi và BM-04 về bản lưu (tự sao lưu trước khi khôi phục)."""
    return RevisionRestoreResponse(**restore_revision_snapshot(course_id, snapshot_id, current_user.username, db))


# ---------------------------------------------------------------------------
# Bảng các câu hỏi cần chỉnh sửa (theo ý kiến hội đồng + tự chọn thêm + AI gợi ý)
# ---------------------------------------------------------------------------

@router.get("/revision-questions", response_model=RevisionQuestionsListResponse, status_code=status.HTTP_200_OK)
def list_revision_questions_endpoint(
    course_id: int,
    current_user: UserModel = Depends(require_course_role("giang_vien", "hoi_dong", "admin")),
    db: Session = Depends(get_db),
) -> RevisionQuestionsListResponse:
    """Lấy danh sách câu hỏi cần chỉnh sửa (tổng hợp từ BM-02/03/04, flagged và câu tự chọn)."""
    return RevisionQuestionsListResponse(**list_revision_questions(course_id, db))


@router.post("/revision-questions", response_model=RevisionQuestionsListResponse, status_code=status.HTTP_201_CREATED)
def add_revision_questions_endpoint(
    course_id: int,
    req: AddRevisionQuestionsRequest,
    current_user: UserModel = Depends(require_course_role("giang_vien", "admin")),
    db: Session = Depends(get_db),
) -> RevisionQuestionsListResponse:
    """Thêm 1 hoặc nhiều câu hỏi tự chọn vào danh sách cần chỉnh sửa."""
    return RevisionQuestionsListResponse(
        **add_manual_revision_questions(
            course_id=course_id,
            question_mas=req.question_mas,
            reason=req.reason,
            actor=current_user.username,
            db=db,
        )
    )


@router.post("/revision-questions/compare-file", response_model=RevisionFileCompareResponse, status_code=status.HTTP_200_OK)
async def compare_revision_questions_file_endpoint(
    course_id: int,
    file: UploadFile = File(..., description="Tệp danh sách câu hỏi & đáp án (.docx, .xlsx, .csv, .json, .txt)"),
    auto_add_targets: bool = Form(
        default=True,
        description="Tự động thêm các câu khác bản cũ vào danh sách cần chỉnh sửa",
    ),
    current_user: UserModel = Depends(require_course_role("giang_vien", "admin")),
    db: Session = Depends(get_db),
) -> RevisionFileCompareResponse:
    """Tải tệp câu hỏi & đáp án để đối chiếu với câu cũ và tự thêm câu khác vào danh sách cần chỉnh sửa."""
    file_bytes = await file.read()
    if not file_bytes:
        raise AQBBException(
            code="EMPTY_BANK_FILE",
            message="Tệp câu hỏi tải lên đang rỗng.",
            status_code=400,
        )
    if len(file_bytes) > 20 * 1024 * 1024:
        raise AQBBException(
            code="FILE_TOO_LARGE",
            message="Dung lượng tệp vượt quá giới hạn 20MB.",
            status_code=400,
        )
    res = await asyncio.to_thread(
        compare_uploaded_questions_for_revision,
        course_id=course_id,
        filename=file.filename or "questions.docx",
        file_bytes=file_bytes,
        auto_add_targets=auto_add_targets,
        actor=current_user.username,
        db=db,
    )
    return RevisionFileCompareResponse(**res)


@router.delete("/revision-questions/{question_ma}", response_model=RevisionQuestionsListResponse, status_code=status.HTTP_200_OK)
def remove_revision_question_endpoint(
    course_id: int,
    question_ma: str,
    current_user: UserModel = Depends(require_course_role("giang_vien", "admin")),
    db: Session = Depends(get_db),
) -> RevisionQuestionsListResponse:
    """Bỏ câu hỏi tự chọn khỏi danh sách cần chỉnh sửa (không xóa câu trong ngân hàng)."""
    return RevisionQuestionsListResponse(
        **remove_manual_revision_question(
            course_id=course_id,
            question_ma=question_ma,
            actor=current_user.username,
            db=db,
        )
    )


@router.post("/revision-questions/{question_ma}/ai-suggest", response_model=QuestionAiSuggestResponse, status_code=status.HTTP_200_OK)
async def ai_suggest_question_revision_endpoint(
    course_id: int,
    question_ma: str,
    req: QuestionAiSuggestRequest,
    current_user: UserModel = Depends(require_course_role("giang_vien", "admin")),
    db: Session = Depends(get_db),
) -> QuestionAiSuggestResponse:
    """Dùng AI gợi ý chỉnh sửa 1 câu hỏi theo ý kiến Hội đồng (chưa ghi CSDL)."""
    res = await ai_suggest_question_revision(
        course_id=course_id,
        question_ma=question_ma,
        instruction=req.instruction,
        council_comments=req.council_comments,
        current_draft=req.current_draft,
        db=db,
    )
    return QuestionAiSuggestResponse(**res)


@router.post("/revision-questions/{question_ma}/unlock", response_model=RevisionUnlockResponse, status_code=status.HTTP_200_OK)
def unlock_revision_question_endpoint(
    course_id: int,
    question_ma: str,
    req: RevisionUnlockRequest,
    current_user: UserModel = Depends(require_course_role("giang_vien", "hoi_dong", "admin")),
    db: Session = Depends(get_db),
) -> RevisionUnlockResponse:
    """Mở khóa câu hỏi thuộc diện chỉnh sửa sau nghiệm thu (bắt buộc nhập lý do mở khóa)."""
    return RevisionUnlockResponse(
        **unlock_revision_question(
            course_id=course_id,
            question_ma=question_ma,
            reason=req.reason,
            current_user=current_user,
            db=db,
        )
    )
