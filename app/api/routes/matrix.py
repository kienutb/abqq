"""API routes for Matrix generation, inspection, manual cell editing, and approval."""

from typing import Any, Dict, List, Optional
from fastapi import APIRouter, Depends, File, Form, Query, UploadFile, status
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session
from app.core.database import get_db
from app.core.errors import AQBBException
from app.schemas.matrix import BloomDistributionRequest, Matrix, MatrixType
from app.services.matrix.bm01_importer import import_bm01_matrices
from app.services.matrix.service import (
    generate_matrices_for_course,
    get_matrices_for_course,
    update_cell_value,
    sync_matrices_for_course,
    approve_matrices,
    save_and_approve_matrices,
)

router = APIRouter(prefix="/api/v1/courses/{course_id}/matrix", tags=["Matrix Engine"])


class SaveMatricesRequest(BaseModel):
    """Payload lưu toàn bộ các hàng ma trận đề thi và ngân hàng."""
    exam_rows: List[Dict[str, Any]] = Field(default_factory=list, description="Danh sách các hàng ma trận đề thi")
    bank_rows: List[Dict[str, Any]] = Field(default_factory=list, description="Danh sách các hàng ma trận ngân hàng")
    approve: bool = Field(default=False, description="Tự động kiểm tra ràng buộc và phê duyệt ma trận")


class UpdateCellRequest(BaseModel):
    """Payload yêu cầu sửa giá trị 1 ô ma trận."""
    matrix_type: MatrixType = Field(..., description="bank_matrix hoặc exam_matrix")
    module_id: str = Field(..., description="Mã module (M1, M2...)")
    bloom_level: str = Field(..., description="Mức Bloom (nho, hieu, van_dung, phan_tich, danh_gia, sang_tao)")
    new_value: int = Field(..., ge=0, description="Số lượng câu mới (phải >= 0)")
    auto_sync: bool = Field(default=False, description="Tự động đồng bộ ma trận còn lại để giữ tỉ lệ câu hỏi tương ứng")


class SyncMatrixRequest(BaseModel):
    """Payload yêu cầu đồng bộ hoàn toàn giữa hai ma trận."""
    direction: str = Field(default="exam_to_bank", description="exam_to_bank (mặc định) hoặc bank_to_exam")
    target_total: Optional[int] = Field(default=None, description="Tổng số câu mục tiêu (tùy chọn)")



@router.get("", status_code=status.HTTP_200_OK)
def get_matrices_endpoint(course_id: int, db: Session = Depends(get_db)) -> Dict[str, Any]:
    """Truy xuất cả hai ma trận bank_matrix và exam_matrix của học phần."""
    matrices = get_matrices_for_course(course_id, db)
    return {
        "course_id": course_id,
        "bank_matrix": matrices["bank_matrix"].model_dump() if matrices["bank_matrix"] else None,
        "exam_matrix": matrices["exam_matrix"].model_dump() if matrices["exam_matrix"] else None,
    }


@router.post("/generate", status_code=status.HTTP_201_CREATED)
def generate_matrices_endpoint(course_id: int, db: Session = Depends(get_db)) -> Dict[str, Any]:
    """Tự động tính toán phân bổ 2 ma trận bằng thuật toán Largest Remainder xác định."""
    bank_m, exam_m = generate_matrices_for_course(course_id, db)
    return {
        "status": "success",
        "course_id": course_id,
        "bank_matrix": bank_m.model_dump(),
        "exam_matrix": exam_m.model_dump(),
    }


@router.put("/bloom-distribution", status_code=status.HTTP_200_OK)
def update_bloom_distribution_endpoint(
    course_id: int,
    req: BloomDistributionRequest,
) -> Dict[str, Any]:
    """Cập nhật tỷ lệ phân bổ Bloom 6 mức và tính lại ma trận (v2 contract stub, Wave 1)."""
    raise AQBBException(
        code="NOT_IMPLEMENTED",
        message="Tính năng cấu hình tỷ lệ Bloom tùy chỉnh đang được hoàn thiện ở Wave 1.",
        status_code=status.HTTP_501_NOT_IMPLEMENTED,
    )


@router.put("/cell", status_code=status.HTTP_200_OK)
def update_cell_endpoint(
    course_id: int,
    req: UpdateCellRequest,
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    """Chỉnh sửa thủ công 1 ô ma trận; backend tự động tính lại tổng hàng/cột và tỷ lệ % chuẩn 100%.
    Nếu auto_sync=True, tự động đồng bộ sang ma trận còn lại để đảm bảo tỉ lệ câu hỏi tương ứng.
    """
    recalculated_matrix, warnings = update_cell_value(
        course_id=course_id,
        matrix_type=req.matrix_type,
        module_id=req.module_id,
        bloom_level=req.bloom_level,
        new_value=req.new_value,
        auto_sync=req.auto_sync,
        db=db,
    )
    # Lấy cả 2 ma trận để frontend cập nhật đồng bộ
    matrices = get_matrices_for_course(course_id, db)
    return {
        "status": "success",
        "matrix": recalculated_matrix.model_dump(),
        "bank_matrix": matrices["bank_matrix"].model_dump() if matrices["bank_matrix"] else None,
        "exam_matrix": matrices["exam_matrix"].model_dump() if matrices["exam_matrix"] else None,
        "warnings": warnings,
    }


@router.post("/sync", status_code=status.HTTP_200_OK)
def sync_matrices_endpoint(
    course_id: int,
    req: SyncMatrixRequest,
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    """Đồng bộ hoàn toàn giữa hai ma trận để đảm bảo tỉ lệ câu hỏi luôn tương ứng."""
    bank_m, exam_m = sync_matrices_for_course(
        course_id=course_id,
        direction=req.direction,
        target_total=req.target_total,
        db=db,
    )
    return {
        "status": "success",
        "course_id": course_id,
        "bank_matrix": bank_m.model_dump(),
        "exam_matrix": exam_m.model_dump(),
        "message": f"Đã đồng bộ thành công theo hướng {req.direction}. Tỉ lệ câu hỏi hiện hoàn toàn tương ứng.",
    }


@router.post("/submit-review", status_code=status.HTTP_200_OK)
def submit_matrices_for_review_endpoint(course_id: int, db: Session = Depends(get_db)) -> Dict[str, Any]:
    """Chuyển trạng thái ma trận từ 'draft' sang 'pending_review' sau khi kiểm tra không có lỗi chặn."""
    from app.services.matrix.service import get_matrices_for_course
    from app.services.matrix.calculator import MatrixCalculator
    from app.models.matrix import MatrixModel
    from app.models.proposal import AuditLogModel
    from app.core.errors import MatrixConstraintException, AQBBException

    matrices = get_matrices_for_course(course_id, db)
    bank_m = matrices["bank_matrix"]
    exam_m = matrices["exam_matrix"]
    if not bank_m or not exam_m:
        raise AQBBException(code="MISSING_MATRICES", message="Chưa tạo đủ cả 2 ma trận để gửi duyệt.")

    is_valid, errors = MatrixCalculator.validate_matrix_constraints(bank_m, exam_m)
    if not is_valid:
        raise MatrixConstraintException(message="Không thể gửi duyệt do vi phạm ràng buộc:", details=errors)

    for rec in db.query(MatrixModel).filter_by(course_id=course_id).all():
        rec.status = "pending_review"

    audit = AuditLogModel(
        course_id=course_id,
        entity_type="matrix",
        entity_id=str(course_id),
        action="submit_review",
        user_id="giang_vien",
    )
    db.add(audit)
    db.commit()

    return {
        "status": "pending_review",
        "course_id": course_id,
        "message": "Ma trận đã được gửi thẩm định (chuyển sang trạng thái pending_review)."
    }


@router.post("/reject", status_code=status.HTTP_200_OK)
def reject_matrices_endpoint(course_id: int, reason: str = Query(default="Cần chỉnh sửa lại"), db: Session = Depends(get_db)) -> Dict[str, Any]:
    """Trả ma trận về trạng thái 'draft' (chưa duyệt) kèm lý do yêu cầu chỉnh sửa."""
    from app.models.matrix import MatrixModel
    from app.models.proposal import AuditLogModel

    for rec in db.query(MatrixModel).filter_by(course_id=course_id).all():
        rec.status = "draft"

    audit = AuditLogModel(
        course_id=course_id,
        entity_type="matrix",
        entity_id=str(course_id),
        action="reject_matrix",
        after_state={"reason": reason},
        user_id="hoi_dong",
    )
    db.add(audit)
    db.commit()

    return {
        "status": "draft",
        "course_id": course_id,
        "message": f"Ma trận đã được trả về trạng thái dự thảo: {reason}"
    }


@router.put("/save", status_code=status.HTTP_200_OK)
def save_matrices_endpoint(
    course_id: int,
    req: SaveMatricesRequest,
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    """Lưu toàn bộ dữ liệu 2 ma trận sau khi người dùng sửa, tự động tính lại tổng hàng/cột và phê duyệt nếu req.approve=True."""
    return save_and_approve_matrices(
        course_id=course_id,
        exam_rows=req.exam_rows,
        bank_rows=req.bank_rows,
        approve=req.approve,
        db=db,
    )


@router.post("/approve", status_code=status.HTTP_200_OK)
def approve_matrices_endpoint(
    course_id: int,
    req: Optional[SaveMatricesRequest] = None,
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    """Phê duyệt ma trận sau khi kiểm tra không vi phạm ràng buộc exam_matrix <= bank_matrix.
    Nếu có truyền kèm req (exam_rows, bank_rows), sẽ lưu các thay đổi trước khi duyệt.
    """
    if req and req.exam_rows and req.bank_rows:
        return save_and_approve_matrices(
            course_id=course_id,
            exam_rows=req.exam_rows,
            bank_rows=req.bank_rows,
            approve=True,
            db=db,
        )
    return approve_matrices(course_id, db)


@router.post("/upload-bm01", status_code=status.HTTP_200_OK)
async def upload_bm01_matrix_endpoint(
    course_id: int,
    file: UploadFile = File(..., description="File Word biểu mẫu BM-NHCHT-01 (.docx)"),
    sync_bank_if_empty: bool = Form(
        default=True,
        description="Tự động đồng bộ ma trận ngân hàng theo tỉ lệ đề thi nếu Mục 6 chưa có số liệu",
    ),
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    """Tải lên file BM-NHCHT-01 (.docx) để cập nhật ma trận cấu trúc đề thi và ma trận phân bổ ngân hàng câu hỏi."""
    if not file.filename:
        raise AQBBException(code="INVALID_FILE", message="Tệp tải lên không hợp lệ.")

    file_bytes = await file.read()
    if len(file_bytes) == 0:
        raise AQBBException(code="EMPTY_FILE", message="Tệp tải lên rỗng.")
    if len(file_bytes) > 20 * 1024 * 1024:
        raise AQBBException(code="FILE_TOO_LARGE", message="Kích thước file BM-NHCHT-01 vượt quá giới hạn 20MB.")

    return import_bm01_matrices(
        course_id=course_id,
        file_bytes=file_bytes,
        filename=file.filename,
        db=db,
        sync_bank_if_empty=sync_bank_if_empty,
    )

