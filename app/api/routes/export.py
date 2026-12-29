"""API routes for Document Export (BM-01..04, Questions Word files, Acceptance Bundle & N13 Verify)."""

from pathlib import Path
from typing import Any, Dict, List
import zipfile
from fastapi import APIRouter, Depends, Query, status
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.database import get_db
from app.core.errors import AQBBException, EntityNotFoundException
from app.core.logging import get_logger
from app.core.security import require_course_role
from app.models.acceptance import (
    CouncilMinutesBM03Model,
    CouncilReviewBM02Model,
    RevisionReportBM04Model,
)
from app.models.course import CourseModel
from app.models.matrix import ExamConfigModel, MatrixModel, ModuleModel
from app.models.proposal import AuditLogModel
from app.models.question import QuestionModel
from app.models.user import UserModel
from app.schemas.acceptance import ExportVerifyResponse
from app.services.export.acceptance_exporter import (
    generate_bm02_docx,
    generate_bm03_docx,
    generate_bm04_docx,
)
from app.services.export.bm01_exporter import generate_bm01_docx
from app.services.export.metadata import get_bank_export_dir
from app.services.export.question_docx_exporter import (
    BLOOM_VN_INFO,
    export_all_modules_bloom_zip,
    export_essay_docx,
    export_mcq_docx,
    export_module_bloom_docx,
)
from app.services.export.verifier import verify_course_export_readiness
from app.services.matrix.calculator import BLOOM_ORDER

logger = get_logger(__name__)
settings = get_settings()

router = APIRouter(prefix="/api/v1/courses/{course_id}/export", tags=["Document Export"])

_DOCX_MEDIA_TYPE = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"


def _get_course_or_404(course_id: int, db: Session) -> CourseModel:
    course = db.query(CourseModel).filter_by(id=course_id).first()
    if not course:
        raise EntityNotFoundException("Học phần", str(course_id))
    return course


@router.get("/bm01")
def export_bm01_endpoint(
    course_id: int,
    current_user: UserModel = Depends(require_course_role("giang_vien", "hoi_dong", "admin")),
    db: Session = Depends(get_db),
):
    """Xuất và tải về biểu mẫu BM-NHCHT-01 hoàn chỉnh định dạng Word (.docx)."""
    course = _get_course_or_404(course_id, db)
    file_path = generate_bm01_docx(course_id, db)

    db.add(
        AuditLogModel(
            course_id=course_id,
            entity_type="export",
            entity_id=str(course_id),
            action="export_bm01",
            after_state={"file_path": file_path},
            user_id=current_user.username,
        )
    )
    db.commit()

    return FileResponse(
        path=file_path,
        media_type=_DOCX_MEDIA_TYPE,
        filename=f"BM-NHCHT-01_{course.ma_hoc_phan}.docx",
    )


@router.get("/bm02/{review_id}")
def export_bm02_endpoint(
    course_id: int,
    review_id: int,
    current_user: UserModel = Depends(require_course_role("giang_vien", "hoi_dong", "admin")),
    db: Session = Depends(get_db),
):
    """Xuất Phiếu nhận xét BM-NHCHT-02 (.docx)."""
    course = _get_course_or_404(course_id, db)
    file_path = generate_bm02_docx(course_id, review_id, db)

    db.add(
        AuditLogModel(
            course_id=course_id,
            entity_type="export",
            entity_id=str(review_id),
            action="export_bm02",
            after_state={"file_path": file_path},
            user_id=current_user.username,
        )
    )
    db.commit()

    return FileResponse(
        path=file_path,
        media_type=_DOCX_MEDIA_TYPE,
        filename=f"BM-NHCHT-02_{course.ma_hoc_phan}_R{review_id}.docx",
    )


@router.get("/bm03")
def export_bm03_endpoint(
    course_id: int,
    current_user: UserModel = Depends(require_course_role("giang_vien", "hoi_dong", "admin")),
    db: Session = Depends(get_db),
):
    """Xuất Biên bản họp hội đồng BM-NHCHT-03 (.docx)."""
    course = _get_course_or_404(course_id, db)
    file_path = generate_bm03_docx(course_id, db)

    db.add(
        AuditLogModel(
            course_id=course_id,
            entity_type="export",
            entity_id=str(course_id),
            action="export_bm03",
            after_state={"file_path": file_path},
            user_id=current_user.username,
        )
    )
    db.commit()

    return FileResponse(
        path=file_path,
        media_type=_DOCX_MEDIA_TYPE,
        filename=f"BM-NHCHT-03_{course.ma_hoc_phan}.docx",
    )


@router.get("/bm04")
def export_bm04_endpoint(
    course_id: int,
    current_user: UserModel = Depends(require_course_role("giang_vien", "hoi_dong", "admin")),
    db: Session = Depends(get_db),
):
    """Xuất Báo cáo chỉnh sửa sau nghiệm thu BM-NHCHT-04 (.docx)."""
    course = _get_course_or_404(course_id, db)
    file_path = generate_bm04_docx(course_id, db)

    db.add(
        AuditLogModel(
            course_id=course_id,
            entity_type="export",
            entity_id=str(course_id),
            action="export_bm04",
            after_state={"file_path": file_path},
            user_id=current_user.username,
        )
    )
    db.commit()

    return FileResponse(
        path=file_path,
        media_type=_DOCX_MEDIA_TYPE,
        filename=f"BM-NHCHT-04_{course.ma_hoc_phan}.docx",
    )


@router.get("/acceptance-bundle")
def export_acceptance_bundle_endpoint(
    course_id: int,
    only_approved: bool = Query(default=True, description="Chỉ xuất câu hỏi đã duyệt"),
    current_user: UserModel = Depends(require_course_role("giang_vien", "hoi_dong", "admin")),
    db: Session = Depends(get_db),
):
    """Xuất trọn bộ hồ sơ nghiệm thu ZIP (BM-01 + BM-02 + BM-03 + BM-04 + Câu hỏi Word)."""
    course = _get_course_or_404(course_id, db)
    out_dir = get_bank_export_dir(settings.DATA_DIR, course.id, course.ma_hoc_phan)

    bundle_files: List[tuple[str, str]] = []

    # 1. BM-01 (nếu có ma trận)
    exam_mat = db.query(MatrixModel).filter_by(course_id=course_id, matrix_type="exam_matrix").first()
    if exam_mat:
        bm01_path = generate_bm01_docx(course_id, db)
        bundle_files.append((bm01_path, f"BM-NHCHT-01_{course.ma_hoc_phan}.docx"))

    # 2. Tất cả phiếu BM-02
    reviews = db.query(CouncilReviewBM02Model).filter_by(course_id=course_id).order_by(CouncilReviewBM02Model.id.asc()).all()
    for rev in reviews:
        bm02_path = generate_bm02_docx(course_id, rev.id, db)
        bundle_files.append((bm02_path, f"BM-NHCHT-02_{course.ma_hoc_phan}_R{rev.id}.docx"))

    # 3. BM-03 (nếu có)
    minutes = db.query(CouncilMinutesBM03Model).filter_by(course_id=course_id).first()
    if minutes:
        bm03_path = generate_bm03_docx(course_id, db)
        bundle_files.append((bm03_path, f"BM-NHCHT-03_{course.ma_hoc_phan}.docx"))

    # 4. BM-04 (nếu có)
    rev_report = db.query(RevisionReportBM04Model).filter_by(course_id=course_id).first()
    if rev_report:
        bm04_path = generate_bm04_docx(course_id, db)
        bundle_files.append((bm04_path, f"BM-NHCHT-04_{course.ma_hoc_phan}.docx"))

    # 5. Danh sách câu hỏi (tách riêng Trắc nghiệm và Tự luận/Vấn đáp)
    q_query = db.query(QuestionModel).filter_by(course_id=course_id)
    if only_approved:
        q_query = q_query.filter_by(status="approved")
    else:
        q_query = q_query.filter(QuestionModel.status != "archived")
    questions = q_query.order_by(QuestionModel.ma.asc(), QuestionModel.id.asc()).all()

    mcq_questions = [q for q in questions if q.loai == "trac_nghiem"]
    essay_questions = [q for q in questions if q.loai in {"tu_luan", "van_dap"}]

    if mcq_questions:
        mcq_path = export_mcq_docx(course_id, mcq_questions)
        bundle_files.append((mcq_path, f"Mau_TracNghiem_{course.ma_hoc_phan}.docx"))
    if essay_questions:
        essay_path = export_essay_docx(course_id, essay_questions)
        bundle_files.append((essay_path, f"Mau_TuLuan_{course.ma_hoc_phan}.docx"))

    if not bundle_files:
        raise AQBBException(
            code="EMPTY_ACCEPTANCE_BUNDLE",
            message="Chưa có dữ liệu ma trận, câu hỏi hoặc hồ sơ nghiệm thu để đóng gói ZIP.",
            status_code=400,
        )

    zip_path = out_dir / f"HoSoNghiemThu_{course.ma_hoc_phan}.zip"
    with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as zf:
        for fpath, arcname in bundle_files:
            zf.write(fpath, arcname=arcname)

    db.add(
        AuditLogModel(
            course_id=course_id,
            entity_type="export",
            entity_id=str(course_id),
            action="export_acceptance_bundle",
            after_state={"files_count": len(bundle_files), "zip_path": str(zip_path)},
            user_id=current_user.username,
        )
    )
    db.commit()

    return FileResponse(
        path=str(zip_path),
        media_type="application/zip",
        filename=f"HoSoNghiemThu_{course.ma_hoc_phan}.zip",
    )


@router.get("/questions")
def export_questions_endpoint(
    course_id: int,
    only_approved: bool = Query(default=True, description="Chỉ xuất câu hỏi đã duyệt (approved)"),
    include_explanation: bool = Query(default=False, description="Kèm giải thích đáp án (trắc nghiệm)"),
    current_user: UserModel = Depends(require_course_role("giang_vien", "hoi_dong", "admin")),
    db: Session = Depends(get_db),
):
    """Xuất danh sách câu hỏi kèm đáp án theo mẫu Word của Trường."""
    course = _get_course_or_404(course_id, db)

    q_query = db.query(QuestionModel).filter_by(course_id=course_id)
    if only_approved:
        q_query = q_query.filter_by(status="approved")
    else:
        q_query = q_query.filter(QuestionModel.status != "archived")

    questions = q_query.order_by(QuestionModel.ma.asc(), QuestionModel.id.asc()).all()
    if not questions:
        raise AQBBException(code="NO_QUESTIONS_TO_EXPORT", message="Không có câu hỏi nào để xuất file Word.")

    config = db.query(ExamConfigModel).filter_by(course_id=course_id).first()
    hinh_thuc = config.hinh_thuc if config else "trac_nghiem"

    mcq_questions = [q for q in questions if q.loai == "trac_nghiem"]
    essay_questions = [q for q in questions if q.loai in {"tu_luan", "van_dap"}]

    out_dir = get_bank_export_dir(settings.DATA_DIR, course.id, course.ma_hoc_phan)

    db.add(
        AuditLogModel(
            course_id=course_id,
            entity_type="export",
            entity_id=str(course_id),
            action="export_questions",
            after_state={
                "only_approved": only_approved,
                "include_explanation": include_explanation,
                "count": len(questions),
            },
            user_id=current_user.username,
        )
    )
    db.commit()

    # Nếu có cả 2 loại (hoặc tn_ket_hop_tl có cả TN và TL), tách thành 2 file Word trong ZIP
    if mcq_questions and essay_questions:
        mcq_path = export_mcq_docx(course_id, mcq_questions, include_explanation=include_explanation)
        essay_path = export_essay_docx(course_id, essay_questions)
        zip_path = out_dir / f"NganHangCauHoi_{course.ma_hoc_phan}.zip"
        with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as zf:
            zf.write(mcq_path, arcname=f"Mau_TracNghiem_{course.ma_hoc_phan}.docx")
            zf.write(essay_path, arcname=f"Mau_TuLuan_{course.ma_hoc_phan}.docx")
        return FileResponse(
            path=str(zip_path),
            media_type="application/zip",
            filename=f"NganHangCauHoi_{course.ma_hoc_phan}.zip",
        )

    if mcq_questions and (hinh_thuc == "trac_nghiem" or not essay_questions):
        file_path = export_mcq_docx(course_id, mcq_questions, include_explanation=include_explanation)
        return FileResponse(
            path=file_path,
            media_type=_DOCX_MEDIA_TYPE,
            filename=f"Mau_TracNghiem_{course.ma_hoc_phan}.docx",
        )

    file_path = export_essay_docx(course_id, essay_questions)
    return FileResponse(
        path=file_path,
        media_type=_DOCX_MEDIA_TYPE,
        filename=f"Mau_TuLuan_{course.ma_hoc_phan}.docx",
    )


@router.post("/verify", response_model=ExportVerifyResponse, status_code=status.HTTP_200_OK)
def verify_export_data_endpoint(
    course_id: int,
    current_user: UserModel = Depends(require_course_role("giang_vien", "hoi_dong", "admin")),
    db: Session = Depends(get_db),
) -> ExportVerifyResponse:
    """Hậu kiểm dữ liệu, cấu trúc các file Word và tiêu chí QĐ-1059 Điều 24.2 (SPEC N13)."""
    _get_course_or_404(course_id, db)
    return verify_course_export_readiness(course_id, db)


@router.get("/module-bloom")
def export_module_bloom_endpoint(
    course_id: int,
    module_id: str = Query(..., description="Mã module (ví dụ: M1, M2...)"),
    bloom_level: str = Query(..., description="Mức độ Bloom (nho, hieu, van_dung, phan_tich, danh_gia, sang_tao)"),
    only_approved: bool = Query(default=True, description="Chỉ xuất câu hỏi đã duyệt (approved)"),
    current_user: UserModel = Depends(require_course_role("giang_vien", "hoi_dong", "admin")),
    db: Session = Depends(get_db),
):
    """Xuất file Word (hoặc ZIP nếu có cả TN & TL) danh sách câu hỏi của một Module theo mức độ Bloom."""
    course = _get_course_or_404(course_id, db)

    module = db.query(ModuleModel).filter_by(course_id=course_id, module_code=module_id).first()
    module_name = module.ten if module else f"Module {module_id}"

    q_query = db.query(QuestionModel).filter_by(
        course_id=course_id,
        module_id=module_id,
        bloom=bloom_level,
    )
    if only_approved:
        q_query = q_query.filter_by(status="approved")
    else:
        q_query = q_query.filter(QuestionModel.status != "archived")

    questions = q_query.order_by(QuestionModel.ma.asc(), QuestionModel.id.asc()).all()
    if not questions:
        bloom_vn, _ = BLOOM_VN_INFO.get(bloom_level, (bloom_level, ""))
        raise AQBBException(
            code="NO_QUESTIONS_IN_CELL",
            message=f"Không có câu hỏi nào thuộc {module_id} ở mức Bloom '{bloom_vn}' để xuất file Word.",
        )

    file_path = export_module_bloom_docx(
        course_id=course_id,
        module_id=module_id,
        bloom_level=bloom_level,
        questions=questions,
        module_name=module_name,
        course_name=course.ten_hoc_phan,
        course_code=course.ma_hoc_phan,
    )

    _, bloom_num = BLOOM_VN_INFO.get(bloom_level, (bloom_level, 1))
    if file_path.endswith(".zip"):
        return FileResponse(
            path=file_path,
            media_type="application/zip",
            filename=f"{course.ma_hoc_phan}_{module_id}_Muc{bloom_num}_{bloom_level}.zip",
        )

    filename = f"{course.ma_hoc_phan}_{module_id}_Muc{bloom_num}_{bloom_level}.docx"
    return FileResponse(
        path=file_path,
        media_type=_DOCX_MEDIA_TYPE,
        filename=filename,
    )


@router.get("/modules-bloom-zip")
def export_modules_bloom_zip_endpoint(
    course_id: int,
    only_approved: bool = Query(default=True, description="Chỉ xuất câu hỏi đã duyệt (approved)"),
    current_user: UserModel = Depends(require_course_role("giang_vien", "hoi_dong", "admin")),
    db: Session = Depends(get_db),
):
    """Xuất trọn gói file ZIP chứa các file Word phân loại theo từng Module và từng mức Bloom."""
    course = _get_course_or_404(course_id, db)

    zip_path = export_all_modules_bloom_zip(
        course_id=course_id,
        db=db,
        only_approved=only_approved,
    )

    filename = f"NganHang_TungModule_Bloom_{course.ma_hoc_phan}.zip"
    return FileResponse(
        path=zip_path,
        media_type="application/zip",
        filename=filename,
    )


@router.get("/modules-bloom-summary")
def get_modules_bloom_summary_endpoint(
    course_id: int,
    only_approved: bool = Query(default=True, description="Chỉ tính câu hỏi đã duyệt"),
    current_user: UserModel = Depends(require_course_role("giang_vien", "hoi_dong", "admin")),
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    """Lấy bảng thống kê số câu hỏi theo từng ô Module x Bloom kèm đường dẫn tải về."""
    course = _get_course_or_404(course_id, db)

    modules = db.query(ModuleModel).filter_by(course_id=course_id).order_by(ModuleModel.module_code.asc()).all()

    cells = []
    total_q = 0
    cells_with_questions = 0

    for m in modules:
        for b in BLOOM_ORDER:
            q_query = db.query(QuestionModel).filter_by(
                course_id=course_id,
                module_id=m.module_code,
                bloom=b,
            )
            if only_approved:
                q_query = q_query.filter_by(status="approved")
            else:
                q_query = q_query.filter(QuestionModel.status != "archived")

            count = q_query.count()
            bloom_vn, bloom_num = BLOOM_VN_INFO.get(b, (b, 1))

            cell_info = {
                "module_id": m.module_code,
                "module_name": m.ten,
                "bloom_level": b,
                "bloom_name": bloom_vn,
                "bloom_num": bloom_num,
                "question_count": count,
                "download_url": f"/api/v1/courses/{course_id}/export/module-bloom?module_id={m.module_code}&bloom_level={b}&only_approved={str(only_approved).lower()}",
                "filename": f"{course.ma_hoc_phan}_{m.module_code}_Muc{bloom_num}_{b}.docx",
            }
            cells.append(cell_info)
            if count > 0:
                cells_with_questions += 1
                total_q += count

    return {
        "course_id": course_id,
        "course_code": course.ma_hoc_phan,
        "course_name": course.ten_hoc_phan,
        "total_modules": len(modules),
        "total_cells_with_questions": cells_with_questions,
        "total_questions": total_q,
        "cells": cells,
        "zip_download_url": f"/api/v1/courses/{course_id}/export/modules-bloom-zip?only_approved={str(only_approved).lower()}",
    }
