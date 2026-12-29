"""API routes for Matrix generation, Bloom distribution, manual cell editing, and approval."""

from typing import Any, Dict, Optional
from fastapi import APIRouter, Body, Depends, File, Form, Query, UploadFile, status
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.errors import AQBBException, EntityNotFoundException, MatrixConstraintException
from app.core.security import require_course_role
from app.models.course import CourseModel
from app.models.matrix import MatrixModel
from app.models.proposal import AuditLogModel
from app.models.user import UserModel
from app.schemas.matrix import (
    BloomDistributionRequest,
    GenerateMatrixRequest,
    MatrixType,
    RejectMatrixRequest,
    SaveMatricesRequest,
)
from app.services.matrix.bm01_importer import import_bm01_matrices, preview_bm01_matrices
from app.services.matrix.calculator import MatrixCalculator
from app.services.matrix.service import (
    approve_matrices,
    generate_matrices_for_course,
    get_course_bloom_distribution,
    get_matrices_for_course,
    save_and_approve_matrices,
    sync_matrices_for_course,
    update_cell_value,
    validate_bloom_distribution,
)

router = APIRouter(prefix="/api/v1/courses/{course_id}/matrix", tags=["Matrix Engine"])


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


def _extract_rows_from_save_req(req: SaveMatricesRequest):
    exam_rows = req.exam_rows
    bank_rows = req.bank_rows
    if not exam_rows and isinstance(req.exam_matrix, dict):
        exam_rows = req.exam_matrix.get("rows", []) or []
    if not bank_rows and isinstance(req.bank_matrix, dict):
        bank_rows = req.bank_matrix.get("rows", []) or []
    return exam_rows, bank_rows


@router.get("", status_code=status.HTTP_200_OK)
def get_matrices_endpoint(
    course_id: int,
    current_user: UserModel = Depends(require_course_role("giang_vien", "hoi_dong", "admin")),
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    """Truy xuất cả hai ma trận bank_matrix, exam_matrix và bloom_distribution của học phần."""
    course = db.query(CourseModel).filter_by(id=course_id).first()
    if not course:
        raise EntityNotFoundException("Học phần", str(course_id))
    matrices = get_matrices_for_course(course_id, db)
    return {
        "course_id": course_id,
        "bank_matrix": matrices["bank_matrix"].model_dump() if matrices["bank_matrix"] else None,
        "exam_matrix": matrices["exam_matrix"].model_dump() if matrices["exam_matrix"] else None,
        "bloom_distribution": get_course_bloom_distribution(course),
    }


@router.post("/generate", status_code=status.HTTP_201_CREATED)
def generate_matrices_endpoint(
    course_id: int,
    req: Optional[GenerateMatrixRequest] = Body(default=None),
    current_user: UserModel = Depends(require_course_role("giang_vien", "admin")),
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    """Tự động tính toán phân bổ 2 ma trận bằng thuật toán 2D Largest Remainder xác định."""
    custom_bloom = req.bloom_distribution if req else None
    bank_m, exam_m = generate_matrices_for_course(
        course_id,
        db,
        bloom_distribution=custom_bloom,
        actor=current_user.username,
    )
    course = db.query(CourseModel).filter_by(id=course_id).first()
    return {
        "status": "success",
        "course_id": course_id,
        "bank_matrix": bank_m.model_dump(),
        "exam_matrix": exam_m.model_dump(),
        "bloom_distribution": get_course_bloom_distribution(course),
    }


@router.put("/bloom-distribution", status_code=status.HTTP_200_OK)
def update_bloom_distribution_endpoint(
    course_id: int,
    req: BloomDistributionRequest,
    current_user: UserModel = Depends(require_course_role("giang_vien", "admin")),
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    """Cập nhật tỷ lệ phân bổ Bloom 6 mức (tổng = 1.0 ± 0.001) và tính lại 2 ma trận."""
    course = db.query(CourseModel).filter_by(id=course_id).first()
    if not course:
        raise EntityNotFoundException("Học phần", str(course_id))

    validated = validate_bloom_distribution(req.bloom_distribution)
    bank_m, exam_m = generate_matrices_for_course(
        course_id,
        db,
        bloom_distribution=validated,
        actor=current_user.username,
    )
    return {
        "status": "success",
        "course_id": course_id,
        "bloom_distribution": validated,
        "bank_matrix": bank_m.model_dump(),
        "exam_matrix": exam_m.model_dump(),
    }


@router.put("/cell", status_code=status.HTTP_200_OK)
def update_cell_endpoint(
    course_id: int,
    req: UpdateCellRequest,
    current_user: UserModel = Depends(require_course_role("giang_vien", "admin")),
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    """Chỉnh sửa thủ công 1 ô ma trận; backend tự động tính lại tổng hàng/cột và tỷ lệ % chuẩn 100%."""
    recalculated_matrix, warnings = update_cell_value(
        course_id=course_id,
        matrix_type=req.matrix_type,
        module_id=req.module_id,
        bloom_level=req.bloom_level,
        new_value=req.new_value,
        auto_sync=req.auto_sync,
        db=db,
        actor=current_user.username,
    )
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
    current_user: UserModel = Depends(require_course_role("giang_vien", "admin")),
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    """Đồng bộ hoàn toàn giữa hai ma trận để đảm bảo tỉ lệ câu hỏi luôn tương ứng."""
    bank_m, exam_m = sync_matrices_for_course(
        course_id=course_id,
        direction=req.direction,
        target_total=req.target_total,
        db=db,
        actor=current_user.username,
    )
    return {
        "status": "success",
        "course_id": course_id,
        "bank_matrix": bank_m.model_dump(),
        "exam_matrix": exam_m.model_dump(),
        "message": f"Đã đồng bộ thành công theo hướng {req.direction}. Tỉ lệ câu hỏi hiện hoàn toàn tương ứng.",
    }


@router.post("/submit-review", status_code=status.HTTP_200_OK)
def submit_matrices_for_review_endpoint(
    course_id: int,
    current_user: UserModel = Depends(require_course_role("giang_vien", "admin")),
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    """Chuyển trạng thái ma trận từ 'draft' sang 'pending_review' sau khi kiểm tra không có lỗi chặn."""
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

    db.add(
        AuditLogModel(
            course_id=course_id,
            entity_type="matrix",
            entity_id=str(course_id),
            action="submit_review",
            user_id=current_user.username,
        )
    )
    db.commit()

    return {
        "status": "pending_review",
        "course_id": course_id,
        "message": "Ma trận đã được gửi thẩm định (chuyển sang trạng thái pending_review).",
    }


@router.post("/reject", status_code=status.HTTP_200_OK)
def reject_matrices_endpoint(
    course_id: int,
    req: Optional[RejectMatrixRequest] = Body(default=None),
    reason: Optional[str] = Query(default=None),
    current_user: UserModel = Depends(require_course_role("hoi_dong", "admin")),
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    """Trả ma trận về trạng thái 'draft' (chưa duyệt) kèm lý do yêu cầu chỉnh sửa (HĐ/ADMIN)."""
    resolved_reason = (req.reason if req and req.reason else None) or reason or "Cần chỉnh sửa lại"
    for rec in db.query(MatrixModel).filter_by(course_id=course_id).all():
        rec.status = "draft"

    db.add(
        AuditLogModel(
            course_id=course_id,
            entity_type="matrix",
            entity_id=str(course_id),
            action="reject_matrix",
            after_state={"reason": resolved_reason},
            user_id=current_user.username,
        )
    )
    db.commit()

    return {
        "status": "draft",
        "course_id": course_id,
        "reason": resolved_reason,
        "message": f"Ma trận đã được trả về trạng thái dự thảo: {resolved_reason}",
    }


@router.put("/save", status_code=status.HTTP_200_OK)
def save_matrices_endpoint(
    course_id: int,
    req: SaveMatricesRequest,
    current_user: UserModel = Depends(require_course_role("giang_vien", "admin")),
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    """Lưu toàn bộ dữ liệu 2 ma trận (hỗ trợ cả {exam_matrix, bank_matrix} và {exam_rows, bank_rows})."""
    exam_rows, bank_rows = _extract_rows_from_save_req(req)
    return save_and_approve_matrices(
        course_id=course_id,
        exam_rows=exam_rows,
        bank_rows=bank_rows,
        approve=req.approve,
        db=db,
        actor=current_user.username,
    )


@router.post("/approve", status_code=status.HTTP_200_OK)
def approve_matrices_endpoint(
    course_id: int,
    req: Optional[SaveMatricesRequest] = Body(default=None),
    current_user: UserModel = Depends(require_course_role("hoi_dong", "admin")),
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    """Phê duyệt ma trận sau khi kiểm tra không vi phạm ràng buộc exam_matrix <= bank_matrix (HĐ/ADMIN)."""
    if req:
        exam_rows, bank_rows = _extract_rows_from_save_req(req)
        if exam_rows and bank_rows:
            return save_and_approve_matrices(
                course_id=course_id,
                exam_rows=exam_rows,
                bank_rows=bank_rows,
                approve=True,
                db=db,
                actor=current_user.username,
            )
    return approve_matrices(course_id, db, actor=current_user.username)


@router.post("/upload-bm01", status_code=status.HTTP_200_OK)
async def upload_bm01_matrix_endpoint(
    course_id: int,
    file: UploadFile = File(..., description="File Word biểu mẫu BM-NHCHT-01 (.docx)"),
    sync_bank_if_empty: bool = Form(
        default=True,
        description="Tự động đồng bộ ma trận ngân hàng theo tỉ lệ đề thi nếu Mục 6 chưa có số liệu",
    ),
    current_user: UserModel = Depends(require_course_role("giang_vien", "admin")),
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    """Tải lên file BM-NHCHT-01 (.docx) để cập nhật ma trận cấu trúc đề thi và ma trận ngân hàng."""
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
        user_id=current_user.username,
    )


@router.post("/parse-bm01", status_code=status.HTTP_200_OK)
async def parse_bm01_preview_endpoint(
    course_id: int,
    file: UploadFile = File(..., description="File biểu mẫu BM-NHCHT-01 (.docx hoặc .pdf)"),
    sync_bank_if_empty: bool = Form(
        default=True,
        description="Tự động gợi ý ma trận ngân hàng theo tỉ lệ đề thi nếu Mục 6 chưa có số liệu",
    ),
    use_ai: bool = Form(
        default=True,
        description="Dùng AI hỗ trợ trích xuất khi tệp là PDF hoặc không khớp mẫu DOCX chuẩn",
    ),
    current_user: UserModel = Depends(require_course_role("giang_vien", "admin")),
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    """Đọc tạm tệp BM-NHCHT-01 (.docx/.pdf) để điền vào bảng chỉnh sửa (CHƯA lưu CSDL)."""
    if not file.filename:
        raise AQBBException(code="INVALID_FILE", message="Tệp tải lên không hợp lệ.", status_code=400)
    file_bytes = await file.read()
    return await preview_bm01_matrices(
        course_id=course_id,
        file_bytes=file_bytes,
        filename=file.filename,
        db=db,
        sync_bank_if_empty=sync_bank_if_empty,
        use_ai=use_ai,
    )
