"""API routes for Syllabus upload, parsing, review, and confirmation."""

from typing import Any, Dict, Optional
from fastapi import APIRouter, Depends, File, Form, Request, UploadFile, status, Query
from sqlalchemy.orm import Session
from app.core.database import get_db
from app.schemas.syllabus import Syllabus
from app.services.ingestion.service import (
    process_syllabus_upload,
    process_sample_syllabus,
    process_initial_course_attachments,
    get_syllabus_by_course_id,
    update_syllabus,
    confirm_syllabus,
)

router = APIRouter(prefix="/api/v1/syllabus", tags=["Syllabus Ingestion"])


@router.post("/upload", status_code=status.HTTP_201_CREATED)
async def upload_syllabus_endpoint(
    file: UploadFile = File(..., description="Tệp đề cương chi tiết (PDF hoặc DOCX)"),
    bm01_file: Optional[UploadFile] = File(
        default=None,
        description="Tệp ma trận cấu trúc BM-NHCHT-01 (.docx) tùy chọn tải kèm khi tạo học phần",
    ),
    bank_file: Optional[UploadFile] = File(
        default=None,
        description="Tệp ngân hàng câu hỏi thi có sẵn (.docx, .xlsx, .csv, .json, .txt) tùy chọn tải kèm",
    ),
    sync_bank_if_empty: bool = Form(
        default=True,
        description="Tự động đồng bộ ma trận ngân hàng theo tỉ lệ đề thi nếu file BM-01 thiếu Mục 6",
    ),
    replace_existing_bank: bool = Form(
        default=True,
        description="Ghi đè ngân hàng câu hỏi hiện có của học phần khi tải kèm ngân hàng câu hỏi",
    ),
    force_fallback: bool = Query(default=False, description="Ép buộc dùng parser fallback ngoại tuyến"),
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    """Upload tệp đề cương chi tiết bắt buộc, kèm tùy chọn tải luôn BM-NHCHT-01 và ngân hàng câu hỏi có sẵn."""
    course, syllabus, file_info = await process_syllabus_upload(file, db, force_fallback=force_fallback)

    attachments = await process_initial_course_attachments(
        course_id=course.id,
        db=db,
        bm01_file=bm01_file,
        bank_file=bank_file,
        sync_bank_if_empty=sync_bank_if_empty,
        replace_existing_bank=replace_existing_bank,
    )
    if attachments["bm01_import"] is not None or attachments["bank_import"] is not None:
        syllabus = get_syllabus_by_course_id(course.id, db)

    return {
        "status": "success",
        "course_id": course.id,
        "ma_hoc_phan": course.ma_hoc_phan,
        "ten_hoc_phan": course.ten_hoc_phan,
        "syllabus": syllabus.model_dump(),
        "file_info": {
            "original_filename": file_info.original_filename,
            "stored_filename": file_info.safe_filename,
            "file_hash": file_info.file_hash,
            "file_size_bytes": file_info.file_size_bytes,
        },
        "bm01_import": attachments["bm01_import"],
        "bank_import": attachments["bank_import"],
    }


@router.post("/sample", status_code=status.HTTP_201_CREATED)
async def load_sample_syllabus_endpoint(
    request: Request,
    sample_name: str = Query(..., description="Tên tệp mẫu trong thư mục samples/"),
    force_fallback: bool = Query(default=True, description="Dùng rule-based fallback parser"),
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    """Phân tích đề cương từ tệp mẫu có sẵn trong thư mục samples/ (hỗ trợ tùy chọn gửi kèm bm01_file và bank_file qua multipart/form-data)."""
    course, syllabus = process_sample_syllabus(sample_name, db, force_fallback=force_fallback)

    bm01_file: Optional[UploadFile] = None
    bank_file: Optional[UploadFile] = None
    sync_bank_if_empty = True
    replace_existing_bank = True

    content_type = (request.headers.get("content-type") or "").lower()
    if "multipart/form-data" in content_type:
        form = await request.form()
        raw_bm01 = form.get("bm01_file")
        if hasattr(raw_bm01, "filename") and hasattr(raw_bm01, "read"):
            bm01_file = raw_bm01  # type: ignore[assignment]
        raw_bank = form.get("bank_file")
        if hasattr(raw_bank, "filename") and hasattr(raw_bank, "read"):
            bank_file = raw_bank  # type: ignore[assignment]
        raw_sync = form.get("sync_bank_if_empty")
        if raw_sync is not None:
            sync_bank_if_empty = str(raw_sync).strip().lower() not in {"false", "0", "no"}
        raw_replace = form.get("replace_existing_bank")
        if raw_replace is not None:
            replace_existing_bank = str(raw_replace).strip().lower() not in {"false", "0", "no"}

    attachments = await process_initial_course_attachments(
        course_id=course.id,
        db=db,
        bm01_file=bm01_file,
        bank_file=bank_file,
        sync_bank_if_empty=sync_bank_if_empty,
        replace_existing_bank=replace_existing_bank,
    )
    if attachments["bm01_import"] is not None or attachments["bank_import"] is not None:
        syllabus = get_syllabus_by_course_id(course.id, db)

    return {
        "status": "success",
        "course_id": course.id,
        "ma_hoc_phan": course.ma_hoc_phan,
        "ten_hoc_phan": course.ten_hoc_phan,
        "syllabus": syllabus.model_dump(),
        "bm01_import": attachments["bm01_import"],
        "bank_import": attachments["bank_import"],
    }


@router.get("/{course_id}", status_code=status.HTTP_200_OK, response_model=Syllabus)
def get_syllabus_endpoint(
    course_id: int,
    db: Session = Depends(get_db),
) -> Syllabus:
    """Truy xuất thông tin đề cương chi tiết và danh sách module của một học phần."""
    return get_syllabus_by_course_id(course_id, db)


@router.put("/{course_id}", status_code=status.HTTP_200_OK, response_model=Syllabus)
def update_syllabus_endpoint(
    course_id: int,
    syllabus: Syllabus,
    db: Session = Depends(get_db),
) -> Syllabus:
    """Cho phép giảng viên chỉnh sửa hoặc bổ sung các trường thông tin trích xuất trước khi xác nhận."""
    return update_syllabus(course_id, syllabus, db)


@router.post("/{course_id}/confirm", status_code=status.HTTP_200_OK)
def confirm_syllabus_endpoint(
    course_id: int,
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    """Giảng viên bấm xác nhận đề cương để chính thức kích hoạt bước kế tiếp (Exam Policy & Ma trận)."""
    return confirm_syllabus(course_id, db)
