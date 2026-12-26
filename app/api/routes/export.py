"""API routes for Document Export (BM-01 and Questions Word files) (Prompt 10)."""

import io
import os
import zipfile
from pathlib import Path
from typing import Any, Dict, Optional
from fastapi import APIRouter, Depends, Query, status
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.database import get_db
from app.core.errors import EntityNotFoundException, AQBBException
from app.core.logging import get_logger
from app.models.course import CourseModel
from app.models.matrix import ExamConfigModel, ModuleModel
from app.models.proposal import AuditLogModel
from app.models.question import QuestionModel
from app.services.export.bm01_exporter import generate_bm01_docx
from app.services.export.question_docx_exporter import (
    export_mcq_docx,
    export_essay_docx,
    export_module_bloom_docx,
    export_all_modules_bloom_zip,
    BLOOM_VN_INFO,
)
from app.services.export.verifier import verify_bm01_docx, verify_mcq_docx
from app.services.matrix.calculator import BLOOM_ORDER

logger = get_logger(__name__)
settings = get_settings()

router = APIRouter(prefix="/api/v1/courses/{course_id}/export", tags=["Document Export"])


@router.get("/bm01")
def export_bm01_endpoint(course_id: int, db: Session = Depends(get_db)):
    """Xuất và tải về biểu mẫu BM-NHCHT-01 hoàn chỉnh định dạng Word (.docx)."""
    course = db.query(CourseModel).filter_by(id=course_id).first()
    if not course:
        raise EntityNotFoundException("Học phần", str(course_id))

    file_path = generate_bm01_docx(course_id, db)

    # Ghi audit log
    audit = AuditLogModel(
        course_id=course_id,
        entity_type="export",
        entity_id=str(course_id),
        action="export_bm01",
        after_state={"file_path": file_path},
        user_id="giang_vien",
    )
    db.add(audit)
    db.commit()

    return FileResponse(
        path=file_path,
        media_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        filename=f"BM-NHCHT-01_{course.ma_hoc_phan}.docx",
    )


@router.get("/bm02/{review_id}")
def export_bm02_endpoint(course_id: int, review_id: int):
    """Xuất Phiếu nhận xét BM-NHCHT-02 (.docx) (v2 contract stub, Wave 2)."""
    raise AQBBException(
        code="NOT_IMPLEMENTED",
        message="Tính năng xuất biểu mẫu BM-NHCHT-02 đang được hoàn thiện ở Wave 2.",
        status_code=status.HTTP_501_NOT_IMPLEMENTED,
    )


@router.get("/bm03")
def export_bm03_endpoint(course_id: int):
    """Xuất Biên bản họp hội đồng BM-NHCHT-03 (.docx) (v2 contract stub, Wave 2)."""
    raise AQBBException(
        code="NOT_IMPLEMENTED",
        message="Tính năng xuất biểu mẫu BM-NHCHT-03 đang được hoàn thiện ở Wave 2.",
        status_code=status.HTTP_501_NOT_IMPLEMENTED,
    )


@router.get("/bm04")
def export_bm04_endpoint(course_id: int):
    """Xuất Báo cáo chỉnh sửa sau nghiệm thu BM-NHCHT-04 (.docx) (v2 contract stub, Wave 2)."""
    raise AQBBException(
        code="NOT_IMPLEMENTED",
        message="Tính năng xuất biểu mẫu BM-NHCHT-04 đang được hoàn thiện ở Wave 2.",
        status_code=status.HTTP_501_NOT_IMPLEMENTED,
    )


@router.get("/acceptance-bundle")
def export_acceptance_bundle_endpoint(
    course_id: int,
    only_approved: bool = Query(default=True, description="Chỉ xuất câu hỏi đã duyệt"),
):
    """Xuất trọn bộ hồ sơ nghiệm thu ZIP (BM-01..04 + Câu hỏi) (v2 contract stub, Wave 2)."""
    raise AQBBException(
        code="NOT_IMPLEMENTED",
        message="Tính năng xuất gói hồ sơ nghiệm thu đang được hoàn thiện ở Wave 2.",
        status_code=status.HTTP_501_NOT_IMPLEMENTED,
    )


@router.get("/questions")
def export_questions_endpoint(
    course_id: int,
    only_approved: bool = Query(default=True, description="Chỉ xuất câu hỏi đã duyệt (approved)"),
    db: Session = Depends(get_db),
):
    """Xuất danh sách câu hỏi kèm đáp án theo mẫu Word của Trường."""
    course = db.query(CourseModel).filter_by(id=course_id).first()
    if not course:
        raise EntityNotFoundException("Học phần", str(course_id))

    q_query = db.query(QuestionModel).filter_by(course_id=course_id)
    if only_approved:
        q_query = q_query.filter_by(status="approved")
    else:
        q_query = q_query.filter(QuestionModel.status != "archived")

    questions = q_query.order_by(QuestionModel.id.asc()).all()
    if not questions:
        raise AQBBException(code="NO_QUESTIONS_TO_EXPORT", message="Không có câu hỏi nào để xuất file Word.")

    config = db.query(ExamConfigModel).filter_by(course_id=course_id).first()
    hinh_thuc = config.hinh_thuc if config else "trac_nghiem"

    mcq_questions = [q for q in questions if q.loai == "trac_nghiem"]
    essay_questions = [q for q in questions if q.loai in {"tu_luan", "van_dap"}]

    out_dir = Path(settings.DATA_DIR) / "banks" / course.ma_hoc_phan
    out_dir.mkdir(parents=True, exist_ok=True)

    # 1. Nếu chỉ có trắc nghiệm
    if hinh_thuc == "trac_nghiem" or (mcq_questions and not essay_questions):
        file_path = export_mcq_docx(course_id, mcq_questions)
        return FileResponse(
            path=file_path,
            media_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
            filename=f"Mau_TracNghiem_{course.ma_hoc_phan}.docx",
        )

    # 2. Nếu chỉ có tự luận / vấn đáp
    if hinh_thuc in {"tu_luan", "van_dap"} or (essay_questions and not mcq_questions):
        file_path = export_essay_docx(course_id, essay_questions)
        return FileResponse(
            path=file_path,
            media_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
            filename=f"Mau_TuLuan_{course.ma_hoc_phan}.docx",
        )

    # 3. Nếu là kết hợp: xuất cả 2 file và nén thành ZIP
    mcq_path = export_mcq_docx(course_id, mcq_questions)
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


@router.post("/verify", status_code=status.HTTP_200_OK)
def verify_export_data_endpoint(course_id: int, db: Session = Depends(get_db)) -> Dict[str, Any]:
    """Hậu kiểm dữ liệu và cấu trúc các file Word trước khi xuất chính thức (SPEC N13)."""
    course = db.query(CourseModel).filter_by(id=course_id).first()
    if not course:
        raise EntityNotFoundException("Học phần", str(course_id))

    # Tự động xuất tạm để verify
    bm01_path = generate_bm01_docx(course_id, db)
    mod_count = db.query(ModuleModel).filter_by(course_id=course_id).count()
    app_count = db.query(QuestionModel).filter_by(course_id=course_id, status="approved").count()

    bm01_check = verify_bm01_docx(bm01_path, expected_module_count=mod_count, expected_total_questions=app_count)

    return {
        "course_id": course_id,
        "bm01_verification": bm01_check,
        "is_ready_for_release": bm01_check["is_valid"],
    }


@router.get("/module-bloom")
def export_module_bloom_endpoint(
    course_id: int,
    module_id: str = Query(..., description="Mã module (ví dụ: M1, M2...)"),
    bloom_level: str = Query(..., description="Mức độ Bloom (nho, hieu, van_dung, phan_tich, danh_gia, sang_tao)"),
    only_approved: bool = Query(default=True, description="Chỉ xuất câu hỏi đã duyệt (approved)"),
    db: Session = Depends(get_db),
):
    """Xuất file Word danh sách câu hỏi của một Module cụ thể theo mức độ Bloom."""
    course = db.query(CourseModel).filter_by(id=course_id).first()
    if not course:
        raise EntityNotFoundException("Học phần", str(course_id))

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
        bloom_vn, bloom_num = BLOOM_VN_INFO.get(bloom_level, (bloom_level, ""))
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

    bloom_vn, bloom_num = BLOOM_VN_INFO.get(bloom_level, (bloom_level, 1))
    filename = f"{course.ma_hoc_phan}_{module_id}_Muc{bloom_num}_{bloom_level}.docx"

    return FileResponse(
        path=file_path,
        media_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        filename=filename,
    )


@router.get("/modules-bloom-zip")
def export_modules_bloom_zip_endpoint(
    course_id: int,
    only_approved: bool = Query(default=True, description="Chỉ xuất câu hỏi đã duyệt (approved)"),
    db: Session = Depends(get_db),
):
    """Xuất trọn gói file ZIP chứa các file Word phân loại theo từng Module và từng mức Bloom."""
    course = db.query(CourseModel).filter_by(id=course_id).first()
    if not course:
        raise EntityNotFoundException("Học phần", str(course_id))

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
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    """Lấy bảng thống kê số câu hỏi theo từng ô Module x Bloom kèm đường dẫn tải về."""
    course = db.query(CourseModel).filter_by(id=course_id).first()
    if not course:
        raise EntityNotFoundException("Học phần", str(course_id))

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


