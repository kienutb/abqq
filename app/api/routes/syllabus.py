"""API routes for Syllabus upload, sample loading (traversal-safe), review, and confirmation."""

from pathlib import Path
from typing import Any, Dict, Optional
from fastapi import APIRouter, Depends, File, Form, Query, Request, UploadFile, status
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.errors import AQBBException, EntityNotFoundException, SecurityException
from app.core.security import require_course_role, require_roles
from app.models.course import CourseModel, SyllabusModel
from app.models.matrix import MatrixModel, ModuleModel
from app.models.proposal import AuditLogModel
from app.models.user import CourseMemberModel, UserModel
from app.schemas.syllabus import Syllabus
from app.services.ingestion.extractors import extract_document_text_async
from app.services.ingestion.file_manager import save_uploaded_syllabus
from app.services.ingestion.parser import PARSER_PROMPT_VERSION, SyllabusParser
from app.services.ingestion.service import get_syllabus_by_course_id, process_initial_course_attachments

router = APIRouter(prefix="/api/v1/syllabus", tags=["Syllabus Ingestion"])

SAMPLES_DIR = Path("samples").resolve()


def _validate_sample_filename(sample_name: str) -> Path:
    """Chặn Path Traversal trên /syllabus/sample bằng whitelist nghiêm ngặt trong samples/."""
    raw = (sample_name or "").strip()
    if (
        not raw
        or "\x00" in raw
        or "/" in raw
        or "\\" in raw
        or ".." in raw
        or Path(raw).name != raw
    ):
        raise SecurityException(
            message="Tên tệp mẫu không hợp lệ (đường dẫn bị từ chối).",
            details={"sample_name": sample_name},
        )

    if not SAMPLES_DIR.exists():
        raise EntityNotFoundException("Thư mục tệp mẫu", "samples")

    allowed_files = {
        p.name: p.resolve()
        for p in SAMPLES_DIR.iterdir()
        if p.is_file() and p.suffix.lower() in {".pdf", ".docx"}
    }
    if raw not in allowed_files:
        raise EntityNotFoundException("Tệp mẫu đề cương", raw)

    resolved = allowed_files[raw]
    if resolved.parent != SAMPLES_DIR:
        raise SecurityException(message="Truy cập tệp ngoài thư mục samples/ bị từ chối.")
    return resolved


def _ensure_course_creator_membership(course_id: int, user: UserModel, db: Session) -> None:
    """Gán giảng viên tạo học phần làm 'chu_tri' trong course_members để truy cập các bước tiếp theo."""
    if user.role == "admin":
        return
    existing = db.query(CourseMemberModel).filter_by(course_id=course_id, user_id=user.id).first()
    if not existing:
        db.add(
            CourseMemberModel(
                course_id=course_id,
                user_id=user.id,
                course_role="chu_tri",
            )
        )


def _persist_parsed_syllabus(
    syllabus: Syllabus,
    raw_text: str,
    file_path: str,
    file_hash: str,
    allow_overwrite: bool,
    current_user: UserModel,
    action_name: str,
    db: Session,
    create_new_version: bool = True,
    version_label: Optional[str] = None,
) -> CourseModel:
    """Lưu Course (hỗ trợ tạo nhiều phiên bản ngân hàng cùng ma_hoc_phan), Syllabus và Modules."""
    cleaned_label = (version_label or "").strip() or None
    existing_courses = (
        db.query(CourseModel)
        .filter_by(ma_hoc_phan=syllabus.ma_hoc_phan)
        .order_by(CourseModel.bank_version.desc(), CourseModel.id.desc())
        .all()
    )
    resolved_action = action_name
    if not existing_courses:
        course = CourseModel(
            ma_hoc_phan=syllabus.ma_hoc_phan,
            ten_hoc_phan=syllabus.ten_hoc_phan,
            so_tin_chi=syllabus.so_tin_chi,
            doi_tuong=syllabus.doi_tuong,
            bank_version=1,
            version_label=cleaned_label,
        )
        db.add(course)
        db.flush()
    elif allow_overwrite:
        course = existing_courses[0]
        if current_user.role != "admin":
            is_member = (
                db.query(CourseMemberModel)
                .filter_by(course_id=course.id, user_id=current_user.id)
                .first()
            )
            if not is_member:
                raise AQBBException(
                    code="FORBIDDEN",
                    message="Bạn không có quyền ghi đè học phần của giảng viên khác.",
                    status_code=403,
                )
        course.ten_hoc_phan = syllabus.ten_hoc_phan
        course.so_tin_chi = syllabus.so_tin_chi
        course.doi_tuong = syllabus.doi_tuong
        if cleaned_label is not None:
            course.version_label = cleaned_label
        db.add(course)
        db.flush()
    elif create_new_version:
        next_version = max(int(c.bank_version or 1) for c in existing_courses) + 1
        course = CourseModel(
            ma_hoc_phan=syllabus.ma_hoc_phan,
            ten_hoc_phan=syllabus.ten_hoc_phan,
            so_tin_chi=syllabus.so_tin_chi,
            doi_tuong=syllabus.doi_tuong,
            bank_version=next_version,
            version_label=cleaned_label,
        )
        db.add(course)
        db.flush()
        resolved_action = "create_new_bank_version"
    else:
        latest = existing_courses[0]
        raise AQBBException(
            code="COURSE_CONFLICT",
            message=(
                f"Học phần mã '{syllabus.ma_hoc_phan}' đã tồn tại (phiên bản mới nhất: v{latest.bank_version}). "
                "Bật 'Tạo phiên bản ngân hàng mới' hoặc 'Cho phép ghi đè'."
            ),
            status_code=409,
            details={"ma_hoc_phan": syllabus.ma_hoc_phan, "existing_course_id": latest.id},
        )

    _ensure_course_creator_membership(course.id, current_user, db)

    syllabus_record = db.query(SyllabusModel).filter_by(course_id=course.id).first()
    if not syllabus_record:
        syllabus_record = SyllabusModel(
            course_id=course.id,
            file_path=file_path,
            file_hash=file_hash,
            parser_version=PARSER_PROMPT_VERSION,
            hinh_thuc_thi=syllabus.hinh_thuc_thi,
            thoi_gian_thi_phut=syllabus.thoi_gian_thi_phut,
            raw_text=raw_text[:100000],
            clos=[clo.model_dump() for clo in syllabus.clos],
            warnings=syllabus.warnings,
            is_confirmed=0,
        )
        db.add(syllabus_record)
    else:
        syllabus_record.file_path = file_path
        syllabus_record.file_hash = file_hash
        syllabus_record.parser_version = PARSER_PROMPT_VERSION
        syllabus_record.hinh_thuc_thi = syllabus.hinh_thuc_thi
        syllabus_record.thoi_gian_thi_phut = syllabus.thoi_gian_thi_phut
        syllabus_record.raw_text = raw_text[:100000]
        syllabus_record.clos = [clo.model_dump() for clo in syllabus.clos]
        syllabus_record.warnings = syllabus.warnings
        syllabus_record.is_confirmed = 0
        db.add(syllabus_record)

    db.query(ModuleModel).filter_by(course_id=course.id).delete()
    for mod in syllabus.modules:
        db.add(
            ModuleModel(
                course_id=course.id,
                module_code=mod.id,
                ten=mod.ten,
                so_tiet=mod.so_tiet,
                clo_ids=[c if isinstance(c, str) else c.id for c in mod.clo_ids],
                noi_dung=mod.noi_dung,
                ma_kien_thuc=mod.ma_kien_thuc or f"C{mod.id[1:]}",
                nguon_chuong=mod.nguon_chuong or [mod.ten],
            )
        )

    db.add(
        AuditLogModel(
            course_id=course.id,
            entity_type="syllabus",
            entity_id=str(course.id),
            action=resolved_action,
            after_state={
                "ma_hoc_phan": course.ma_hoc_phan,
                "bank_version": course.bank_version,
                "version_label": course.version_label,
                "modules_count": len(syllabus.modules),
            },
            user_id=current_user.username,
        )
    )
    db.commit()
    db.refresh(course)
    return course


def _load_full_syllabus(course_id: int, db: Session) -> Syllabus:
    """Nạp Syllabus đầy đủ kèm hinh_thuc_thi, thoi_gian_thi_phut, is_confirmed từ SyllabusModel."""
    syl = get_syllabus_by_course_id(course_id, db)
    rec = db.query(SyllabusModel).filter_by(course_id=course_id).first()
    if rec:
        syl.hinh_thuc_thi = rec.hinh_thuc_thi
        syl.thoi_gian_thi_phut = rec.thoi_gian_thi_phut
        syl.is_confirmed = bool(rec.is_confirmed)
    return syl


@router.post("/upload", status_code=status.HTTP_201_CREATED)
async def upload_syllabus_endpoint(
    request: Request,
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
    allow_overwrite: bool = Form(
        default=False,
        description="Cho phép ghi đè học phần mới nhất nếu trùng ma_hoc_phan",
    ),
    create_new_version: bool = Form(
        default=True,
        description="Tự động tạo phiên bản ngân hàng câu hỏi mới (v2, v3...) nếu trùng mã học phần đã có",
    ),
    version_label: Optional[str] = Form(
        default=None,
        description="Nhãn mô tả phiên bản ngân hàng câu hỏi (tùy chọn)",
    ),
    force_fallback: bool = Query(default=False, description="Ép buộc dùng parser fallback ngoại tuyến"),
    current_user: UserModel = Depends(require_roles("giang_vien", "admin")),
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    """Upload tệp đề cương chi tiết bắt buộc, kèm tùy chọn tải luôn BM-NHCHT-01 và ngân hàng câu hỏi có sẵn."""
    query_overwrite = request.query_params.get("allow_overwrite")
    if query_overwrite is not None:
        allow_overwrite = str(query_overwrite).strip().lower() in {"true", "1", "yes"}
    query_new_ver = request.query_params.get("create_new_version")
    if query_new_ver is not None:
        create_new_version = str(query_new_ver).strip().lower() not in {"false", "0", "no"}
    query_label = request.query_params.get("version_label")
    if query_label is not None and not version_label:
        version_label = query_label

    file_info = await save_uploaded_syllabus(file)
    text, extract_warnings, is_scanned = await extract_document_text_async(
        file_info.file_path,
        file_info.extension,
        use_gemini_file_api=not force_fallback,
    )
    if not text:
        raise AQBBException(
            code="EMPTY_DOCUMENT_TEXT",
            message="Không thể trích xuất văn bản từ tệp đề cương được tải lên.",
            status_code=400,
            details=extract_warnings,
        )

    parser = SyllabusParser()
    syllabus = await parser.parse_async(text, is_scanned=is_scanned, force_fallback=force_fallback)
    syllabus.warnings.extend(extract_warnings)

    course = _persist_parsed_syllabus(
        syllabus=syllabus,
        raw_text=text,
        file_path=str(file_info.file_path),
        file_hash=file_info.file_hash,
        allow_overwrite=allow_overwrite,
        current_user=current_user,
        action_name="upload_and_parse",
        db=db,
        create_new_version=create_new_version,
        version_label=version_label,
    )

    attachments = await process_initial_course_attachments(
        course_id=course.id,
        db=db,
        bm01_file=bm01_file,
        bank_file=bank_file,
        sync_bank_if_empty=sync_bank_if_empty,
        replace_existing_bank=replace_existing_bank,
    )
    syllabus = _load_full_syllabus(course.id, db)

    return {
        "status": "success",
        "course_id": course.id,
        "ma_hoc_phan": course.ma_hoc_phan,
        "ten_hoc_phan": course.ten_hoc_phan,
        "bank_version": course.bank_version,
        "version_label": course.version_label,
        "is_sample": False,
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
    sample_name: str = Query(..., description="Tên tệp mẫu an toàn trong thư mục samples/"),
    force_fallback: bool = Query(default=True, description="Dùng rule-based fallback parser"),
    allow_overwrite: bool = Query(default=False, description="Cho phép ghi đè nếu trùng ma_hoc_phan"),
    create_new_version: bool = Query(default=True, description="Tạo phiên bản ngân hàng mới nếu trùng mã học phần"),
    version_label: Optional[str] = Query(default=None, description="Nhãn phiên bản ngân hàng câu hỏi (tùy chọn)"),
    current_user: UserModel = Depends(require_roles("giang_vien", "admin")),
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    """Phân tích đề cương từ tệp mẫu whitelist trong thư mục samples/ (gắn cờ is_sample=true)."""
    sample_path = _validate_sample_filename(sample_name)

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
        raw_overwrite = form.get("allow_overwrite")
        if raw_overwrite is not None:
            allow_overwrite = str(raw_overwrite).strip().lower() in {"true", "1", "yes"}
        raw_new_ver = form.get("create_new_version")
        if raw_new_ver is not None:
            create_new_version = str(raw_new_ver).strip().lower() not in {"false", "0", "no"}
        raw_label = form.get("version_label")
        if raw_label is not None:
            version_label = str(raw_label)

    text, extract_warnings, is_scanned = await extract_document_text_async(
        sample_path,
        sample_path.suffix.lower(),
        use_gemini_file_api=not force_fallback,
    )
    if not text:
        raise AQBBException(
            code="EMPTY_DOCUMENT_TEXT",
            message=f"Không thể trích xuất văn bản từ tệp mẫu {sample_name}",
            status_code=400,
        )

    parser = SyllabusParser()
    syllabus = await parser.parse_async(text, is_scanned=is_scanned, force_fallback=force_fallback)
    syllabus.warnings.extend(extract_warnings)

    course = _persist_parsed_syllabus(
        syllabus=syllabus,
        raw_text=text,
        file_path=str(sample_path),
        file_hash=f"sample_{sample_path.name}",
        allow_overwrite=allow_overwrite,
        current_user=current_user,
        action_name="load_sample_syllabus",
        db=db,
        create_new_version=create_new_version,
        version_label=version_label,
    )

    attachments = await process_initial_course_attachments(
        course_id=course.id,
        db=db,
        bm01_file=bm01_file,
        bank_file=bank_file,
        sync_bank_if_empty=sync_bank_if_empty,
        replace_existing_bank=replace_existing_bank,
    )
    syllabus = _load_full_syllabus(course.id, db)

    return {
        "status": "success",
        "course_id": course.id,
        "ma_hoc_phan": course.ma_hoc_phan,
        "ten_hoc_phan": course.ten_hoc_phan,
        "bank_version": course.bank_version,
        "version_label": course.version_label,
        "is_sample": True,
        "syllabus": syllabus.model_dump(),
        "bm01_import": attachments["bm01_import"],
        "bank_import": attachments["bank_import"],
    }


@router.get("/{course_id}", status_code=status.HTTP_200_OK, response_model=Syllabus)
def get_syllabus_endpoint(
    course_id: int,
    current_user: UserModel = Depends(require_course_role("giang_vien", "hoi_dong", "admin")),
    db: Session = Depends(get_db),
) -> Syllabus:
    """Truy xuất thông tin đề cương chi tiết và danh sách module của một học phần."""
    return _load_full_syllabus(course_id, db)


@router.put("/{course_id}", status_code=status.HTTP_200_OK, response_model=Syllabus)
def update_syllabus_endpoint(
    course_id: int,
    syllabus: Syllabus,
    current_user: UserModel = Depends(require_course_role("giang_vien", "admin")),
    db: Session = Depends(get_db),
) -> Syllabus:
    """Cho phép giảng viên chỉnh sửa đề cương, đồng bộ hinh_thuc_thi/thoi_gian_thi_phut và đưa ma trận về draft."""
    course = db.query(CourseModel).filter_by(id=course_id).first()
    if not course:
        raise EntityNotFoundException("Học phần", str(course_id))

    syllabus_record = db.query(SyllabusModel).filter_by(course_id=course.id).first()
    if not syllabus_record:
        raise EntityNotFoundException("Đề cương", str(course_id))

    course.ten_hoc_phan = syllabus.ten_hoc_phan
    course.so_tin_chi = syllabus.so_tin_chi
    course.doi_tuong = syllabus.doi_tuong

    syllabus_record.hinh_thuc_thi = syllabus.hinh_thuc_thi
    syllabus_record.thoi_gian_thi_phut = syllabus.thoi_gian_thi_phut
    syllabus_record.clos = [clo.model_dump() for clo in syllabus.clos]
    syllabus_record.warnings = syllabus.warnings

    db.query(ModuleModel).filter_by(course_id=course.id).delete()
    for mod in syllabus.modules:
        db.add(
            ModuleModel(
                course_id=course.id,
                module_code=mod.id,
                ten=mod.ten,
                so_tiet=mod.so_tiet,
                clo_ids=mod.clo_ids,
                noi_dung=mod.noi_dung,
                ma_kien_thuc=mod.ma_kien_thuc,
                nguon_chuong=mod.nguon_chuong,
            )
        )

    for mat in db.query(MatrixModel).filter_by(course_id=course.id).all():
        if mat.status != "draft":
            mat.status = "draft"

    db.add(
        AuditLogModel(
            course_id=course.id,
            entity_type="syllabus",
            entity_id=str(course.id),
            action="user_edit_syllabus",
            after_state={"clos_count": len(syllabus.clos), "modules_count": len(syllabus.modules)},
            user_id=current_user.username,
        )
    )
    db.commit()
    return _load_full_syllabus(course.id, db)


@router.post("/{course_id}/confirm", status_code=status.HTTP_200_OK)
def confirm_syllabus_endpoint(
    course_id: int,
    current_user: UserModel = Depends(require_course_role("giang_vien", "admin")),
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    """Giảng viên bấm xác nhận đề cương để chính thức kích hoạt bước kế tiếp (Exam Policy & Ma trận)."""
    course = db.query(CourseModel).filter_by(id=course_id).first()
    if not course:
        raise EntityNotFoundException("Học phần", str(course_id))

    syllabus_record = db.query(SyllabusModel).filter_by(course_id=course.id).first()
    if not syllabus_record:
        raise EntityNotFoundException("Đề cương", str(course_id))

    syllabus_record.is_confirmed = 1
    db.add(
        AuditLogModel(
            course_id=course.id,
            entity_type="syllabus",
            entity_id=str(course.id),
            action="confirm_syllabus",
            user_id=current_user.username,
        )
    )
    db.commit()

    return {
        "status": "confirmed",
        "course_id": course.id,
        "ma_hoc_phan": course.ma_hoc_phan,
        "ten_hoc_phan": course.ten_hoc_phan,
        "message": "Đề cương chi tiết đã được xác nhận thành công.",
    }
