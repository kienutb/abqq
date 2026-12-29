"""Ingestion service coordinating upload, text extraction, parsing, and database persistence."""

from pathlib import Path
from typing import Dict, Any, List, Optional, Tuple
from fastapi import UploadFile
from sqlalchemy.orm import Session
from app.core.errors import EntityNotFoundException, AQBBException
from app.core.logging import get_logger
from app.models.course import CourseModel, SyllabusModel
from app.models.matrix import ModuleModel
from app.models.proposal import AuditLogModel
from app.schemas.syllabus import Syllabus, CLO, ModuleSource
from app.services.ingestion.file_manager import (
    get_max_upload_size_bytes,
    save_uploaded_syllabus,
    UploadedFileInfo,
    validate_magic_bytes,
)
from app.services.ingestion.extractors import extract_document_text, extract_document_text_async
from app.services.ingestion.parser import SyllabusParser, PARSER_PROMPT_VERSION

logger = get_logger(__name__)


async def process_syllabus_upload(
    upload_file: UploadFile,
    db: Session,
    force_fallback: bool = False
) -> Tuple[CourseModel, Syllabus, UploadedFileInfo]:
    """Quy trình tiếp nhận tệp đề cương: lưu an toàn, trích xuất text, parse dữ liệu và lưu DB."""
    # 1. Lưu trữ và kiểm tra bảo mật tệp
    file_info = await save_uploaded_syllabus(upload_file)
    logger.info("Đã lưu tệp tải lên: %s (Hash: %s)", file_info.safe_filename, file_info.file_hash[:8])

    # 2. Trích xuất văn bản từ tệp DOCX / PDF (dùng async + Gemini File API cho PDF khi khả dụng)
    text, extract_warnings, is_scanned = await extract_document_text_async(
        file_info.file_path,
        file_info.extension,
        use_gemini_file_api=not force_fallback,
    )
    if not text or not text.strip():
        raise AQBBException(
            code="EMPTY_DOCUMENT_TEXT",
            message="Không thể trích xuất văn bản từ tệp đề cương được tải lên (tệp rỗng, hỏng hoặc PDF scan chưa có API OCR).",
            status_code=400,
            details=extract_warnings,
        )

    # 3. Phân tích cấu trúc thành đối tượng Syllabus
    parser = SyllabusParser()
    syllabus = await parser.parse_async(text, is_scanned=is_scanned, force_fallback=force_fallback)
    syllabus.warnings.extend(extract_warnings)

    # 4. Lưu trữ vào cơ sở dữ liệu
    course = db.query(CourseModel).filter_by(ma_hoc_phan=syllabus.ma_hoc_phan).first()
    if not course:
        course = CourseModel(
            ma_hoc_phan=syllabus.ma_hoc_phan,
            ten_hoc_phan=syllabus.ten_hoc_phan,
            so_tin_chi=syllabus.so_tin_chi,
            doi_tuong=syllabus.doi_tuong,
        )
        db.add(course)
        db.flush()
    else:
        course.ten_hoc_phan = syllabus.ten_hoc_phan
        course.so_tin_chi = syllabus.so_tin_chi
        course.doi_tuong = syllabus.doi_tuong

    # Cập nhật hoặc tạo SyllabusModel
    syllabus_record = db.query(SyllabusModel).filter_by(course_id=course.id).first()
    if not syllabus_record:
        syllabus_record = SyllabusModel(
            course_id=course.id,
            file_path=str(file_info.file_path),
            file_hash=file_info.file_hash,
            parser_version=PARSER_PROMPT_VERSION,
            raw_text=text[:100000],  # Lưu trữ văn bản thô để đối chiếu
            clos=[clo.model_dump() for clo in syllabus.clos],
            warnings=syllabus.warnings,
            is_confirmed=0,
        )
        if hasattr(syllabus_record, "hinh_thuc_thi"):
            syllabus_record.hinh_thuc_thi = syllabus.hinh_thuc_thi
        if hasattr(syllabus_record, "thoi_gian_thi_phut"):
            syllabus_record.thoi_gian_thi_phut = syllabus.thoi_gian_thi_phut
        db.add(syllabus_record)
    else:
        syllabus_record.file_path = str(file_info.file_path)
        syllabus_record.file_hash = file_info.file_hash
        syllabus_record.parser_version = PARSER_PROMPT_VERSION
        syllabus_record.raw_text = text[:100000]
        syllabus_record.clos = [clo.model_dump() for clo in syllabus.clos]
        syllabus_record.warnings = syllabus.warnings
        syllabus_record.is_confirmed = 0
        if hasattr(syllabus_record, "hinh_thuc_thi"):
            syllabus_record.hinh_thuc_thi = syllabus.hinh_thuc_thi
        if hasattr(syllabus_record, "thoi_gian_thi_phut"):
            syllabus_record.thoi_gian_thi_phut = syllabus.thoi_gian_thi_phut

    # Khởi tạo hoặc làm mới các module học phần (SPEC N17)
    db.query(ModuleModel).filter_by(course_id=course.id).delete()
    for mod in syllabus.modules:
        mod_record = ModuleModel(
            course_id=course.id,
            module_code=mod.id,
            ten=mod.ten,
            so_tiet=mod.so_tiet,
            clo_ids=mod.clo_ids,
            noi_dung=mod.noi_dung,
            ma_kien_thuc=mod.ma_kien_thuc,
            nguon_chuong=mod.nguon_chuong,
        )
        db.add(mod_record)

    # Ghi nhận nhật ký kiểm toán
    audit = AuditLogModel(
        course_id=course.id,
        entity_type="syllabus",
        entity_id=str(course.id),
        action="upload_and_parse",
        before_state=None,
        after_state={"ma_hoc_phan": course.ma_hoc_phan, "modules_count": len(syllabus.modules)},
        user_id="system",
    )
    db.add(audit)
    db.commit()
    db.refresh(course)

    return course, syllabus, file_info


def get_syllabus_by_course_id(course_id: int, db: Session) -> Syllabus:
    """Truy vấn đề cương chi tiết kèm danh sách module từ database."""
    course = db.query(CourseModel).filter_by(id=course_id).first()
    if not course:
        raise EntityNotFoundException("Học phần", str(course_id))

    syllabus_record = db.query(SyllabusModel).filter_by(course_id=course.id).first()
    if not syllabus_record:
        raise EntityNotFoundException("Đề cương", str(course_id))

    modules_records = db.query(ModuleModel).filter_by(course_id=course.id).order_by(ModuleModel.id).all()

    modules: List[ModuleSource] = [
        ModuleSource(
            id=m.module_code,
            ten=m.ten,
            so_tiet=m.so_tiet,
            clo_ids=m.clo_ids or [],
            noi_dung=m.noi_dung or "",
            ma_kien_thuc=m.ma_kien_thuc,
            nguon_chuong=m.nguon_chuong or [],
        )
        for m in modules_records
    ]

    clos = [CLO.model_validate(c) for c in (syllabus_record.clos or [])]

    return Syllabus(
        ten_hoc_phan=course.ten_hoc_phan,
        ma_hoc_phan=course.ma_hoc_phan,
        so_tin_chi=course.so_tin_chi,
        doi_tuong=course.doi_tuong,
        hinh_thuc_thi=getattr(syllabus_record, "hinh_thuc_thi", None),
        thoi_gian_thi_phut=getattr(syllabus_record, "thoi_gian_thi_phut", None),
        clos=clos,
        modules=modules,
        warnings=syllabus_record.warnings or [],
    )


def update_syllabus(course_id: int, updated: Syllabus, db: Session) -> Syllabus:
    """Cho phép người dùng chỉnh sửa thông tin đề cương, CLO hoặc Module trước khi duyệt."""
    course = db.query(CourseModel).filter_by(id=course_id).first()
    if not course:
        raise EntityNotFoundException("Học phần", str(course_id))

    syllabus_record = db.query(SyllabusModel).filter_by(course_id=course.id).first()
    if not syllabus_record:
        raise EntityNotFoundException("Đề cương", str(course_id))

    # Cập nhật thông tin học phần
    course.ten_hoc_phan = updated.ten_hoc_phan
    course.so_tin_chi = updated.so_tin_chi
    course.doi_tuong = updated.doi_tuong

    # Cập nhật CLOs và cảnh báo
    syllabus_record.clos = [clo.model_dump() for clo in updated.clos]
    syllabus_record.warnings = updated.warnings

    # Cập nhật lại các modules
    db.query(ModuleModel).filter_by(course_id=course.id).delete()
    for mod in updated.modules:
        mod_record = ModuleModel(
            course_id=course.id,
            module_code=mod.id,
            ten=mod.ten,
            so_tiet=mod.so_tiet,
            clo_ids=mod.clo_ids,
            noi_dung=mod.noi_dung,
            ma_kien_thuc=mod.ma_kien_thuc,
            nguon_chuong=mod.nguon_chuong,
        )
        db.add(mod_record)

    # Ghi log
    audit = AuditLogModel(
        course_id=course.id,
        entity_type="syllabus",
        entity_id=str(course.id),
        action="user_edit_syllabus",
        after_state={"clos_count": len(updated.clos), "modules_count": len(updated.modules)},
        user_id="giang_vien",
    )
    db.add(audit)
    db.commit()
    return get_syllabus_by_course_id(course.id, db)


def confirm_syllabus(course_id: int, db: Session) -> Dict[str, Any]:
    """Giảng viên bấm xác nhận đề cương chi tiết để chính thức chuyển sang bước kế tiếp."""
    course = db.query(CourseModel).filter_by(id=course_id).first()
    if not course:
        raise EntityNotFoundException("Học phần", str(course_id))

    syllabus_record = db.query(SyllabusModel).filter_by(course_id=course.id).first()
    if not syllabus_record:
        raise EntityNotFoundException("Đề cương", str(course_id))

    syllabus_record.is_confirmed = 1
    audit = AuditLogModel(
        course_id=course.id,
        entity_type="syllabus",
        entity_id=str(course.id),
        action="confirm_syllabus",
        user_id="giang_vien",
    )
    db.add(audit)
    db.commit()

    return {
        "status": "confirmed",
        "course_id": course.id,
        "ma_hoc_phan": course.ma_hoc_phan,
        "ten_hoc_phan": course.ten_hoc_phan,
        "message": "Đề cương chi tiết đã được xác nhận thành công."
    }


def process_sample_syllabus(
    sample_filename: str,
    db: Session,
    force_fallback: bool = True
) -> Tuple[CourseModel, Syllabus]:
    """Trích xuất và lưu trữ đề cương từ tệp mẫu có sẵn trong thư mục samples/."""
    sample_path = Path("samples") / sample_filename
    if not sample_path.exists():
        raise EntityNotFoundException("Tệp mẫu đề cương", sample_filename)

    ext = sample_path.suffix.lower()
    text, extract_warnings, is_scanned = extract_document_text(sample_path, ext)
    if not text:
        raise AQBBException(code="EMPTY_DOCUMENT_TEXT", message=f"Không thể trích xuất văn bản từ tệp mẫu {sample_filename}")

    parser = SyllabusParser()
    syllabus = parser.parse(text, is_scanned=is_scanned, force_fallback=force_fallback)
    syllabus.warnings.extend(extract_warnings)

    course = db.query(CourseModel).filter_by(ma_hoc_phan=syllabus.ma_hoc_phan).first()
    if not course:
        course = CourseModel(
            ma_hoc_phan=syllabus.ma_hoc_phan,
            ten_hoc_phan=syllabus.ten_hoc_phan,
            so_tin_chi=syllabus.so_tin_chi,
            doi_tuong=syllabus.doi_tuong,
        )
        db.add(course)
        db.flush()
    else:
        course.ten_hoc_phan = syllabus.ten_hoc_phan
        course.so_tin_chi = syllabus.so_tin_chi
        course.doi_tuong = syllabus.doi_tuong

    # Cập nhật SyllabusModel
    syllabus_record = db.query(SyllabusModel).filter_by(course_id=course.id).first()
    if not syllabus_record:
        syllabus_record = SyllabusModel(
            course_id=course.id,
            file_path=str(sample_path),
            file_hash=f"sample_{sample_filename}",
            parser_version=PARSER_PROMPT_VERSION,
            raw_text=text[:100000],
            clos=[clo.model_dump() for clo in syllabus.clos],
            warnings=syllabus.warnings,
            is_confirmed=0,
        )
        db.add(syllabus_record)
    else:
        syllabus_record.raw_text = text[:100000]
        syllabus_record.clos = [clo.model_dump() for clo in syllabus.clos]
        syllabus_record.warnings = syllabus.warnings

    # Cập nhật Modules
    db.query(ModuleModel).filter_by(course_id=course.id).delete()
    for m in syllabus.modules:
        mod = ModuleModel(
            course_id=course.id,
            module_code=m.id,
            ten=m.ten,
            so_tiet=m.so_tiet,
            clo_ids=[c if isinstance(c, str) else c.id for c in m.clo_ids],
            noi_dung=m.noi_dung,
            ma_kien_thuc=m.ma_kien_thuc or f"C{m.id[1:]}",
            nguon_chuong=m.nguon_chuong or [m.ten],
        )
        db.add(mod)

    db.commit()
    db.refresh(course)
    return course, syllabus


async def process_initial_course_attachments(
    course_id: int,
    db: Session,
    bm01_file: Optional[UploadFile] = None,
    bank_file: Optional[UploadFile] = None,
    sync_bank_if_empty: bool = True,
    replace_existing_bank: bool = True,
) -> Dict[str, Any]:
    """Xử lý tùy chọn tải kèm Ma trận cấu trúc (BM-NHCHT-01) và/hoặc Ngân hàng câu hỏi thi có sẵn ngay khi tạo học phần."""
    has_bm01 = bool(bm01_file and getattr(bm01_file, "filename", None) and bm01_file.filename.strip())
    has_bank = bool(bank_file and getattr(bank_file, "filename", None) and bank_file.filename.strip())

    if not has_bm01 and not has_bank:
        return {"bm01_import": None, "bank_import": None}

    from app.models.matrix import ExamConfigModel
    from app.services.policy.engine import propose_exam_policy
    from app.services.matrix.bm01_importer import import_bm01_matrices
    from app.services.authoring.bank_importer import import_bank_questions

    # 1. Tự động xác nhận đề cương và khởi tạo ExamConfig mặc định (nếu chưa có) để đồng bộ thông suốt
    syllabus_record = db.query(SyllabusModel).filter_by(course_id=course_id).first()
    if syllabus_record:
        syllabus_record.is_confirmed = 1
        db.add(syllabus_record)

    config_record = db.query(ExamConfigModel).filter_by(course_id=course_id).first()
    if not config_record:
        syllabus_obj = get_syllabus_by_course_id(course_id, db)
        proposed, _ = propose_exam_policy(syllabus_obj)
        config_record = ExamConfigModel(
            course_id=course_id,
            hinh_thuc=proposed.hinh_thuc.value,
            thoi_gian_lam_bai_phut=proposed.thoi_gian_lam_bai_phut,
            thang_diem=proposed.thang_diem,
            trac_nghiem=proposed.trac_nghiem.model_dump() if proposed.trac_nghiem else None,
            tu_luan=proposed.tu_luan.model_dump() if proposed.tu_luan else None,
            van_dap=proposed.van_dap.model_dump() if proposed.van_dap else None,
            quy_mo_ngan_hang=proposed.quy_mo_ngan_hang.model_dump(),
            tai_lieu_duoc_su_dung=proposed.tai_lieu_duoc_su_dung,
            nguon=proposed.nguon,
            ly_do_ngoai_le=proposed.ly_do_ngoai_le,
            is_confirmed=1,
        )
        db.add(config_record)
    else:
        config_record.is_confirmed = 1
        db.add(config_record)
    db.commit()

    bm01_result: Optional[Dict[str, Any]] = None
    bank_result: Optional[Dict[str, Any]] = None

    # 2. Nhập Ma trận cấu trúc BM-NHCHT-01 trước (hỗ trợ cả .docx và .pdf)
    max_upload = get_max_upload_size_bytes()
    if has_bm01 and bm01_file is not None:
        bm01_bytes = await bm01_file.read()
        if not bm01_bytes:
            raise AQBBException(
                code="EMPTY_BM01_FILE",
                message=f"Tệp BM-NHCHT-01 tải kèm ('{bm01_file.filename}') bị rỗng.",
            )
        if len(bm01_bytes) > max_upload:
            raise AQBBException(
                code="FILE_TOO_LARGE",
                message=f"Kích thước tệp BM-NHCHT-01 vượt quá giới hạn {max_upload // (1024 * 1024)}MB.",
            )
        bm01_ext = Path(bm01_file.filename).suffix.lower()
        validate_magic_bytes(bm01_bytes[:64], bm01_ext)
        if bm01_ext == ".pdf":
            from app.services.matrix.bm01_importer import preview_bm01_matrices, _sync_exam_config_from_matrices
            from app.services.matrix.service import save_and_approve_matrices
            from app.schemas.matrix import Matrix

            bm01_result = await preview_bm01_matrices(
                course_id=course_id,
                file_bytes=bm01_bytes,
                filename=bm01_file.filename,
                db=db,
                sync_bank_if_empty=sync_bank_if_empty,
                use_ai=True,
            )
            save_and_approve_matrices(
                course_id=course_id,
                exam_rows=bm01_result["exam_matrix"]["rows"],
                bank_rows=bm01_result["bank_matrix"]["rows"],
                approve=False,
                db=db,
            )
            _sync_exam_config_from_matrices(
                course_id=course_id,
                exam_matrix=Matrix.model_validate(bm01_result["exam_matrix"]),
                bank_matrix=Matrix.model_validate(bm01_result["bank_matrix"]),
                db=db,
            )
            db.commit()
        else:
            bm01_result = import_bm01_matrices(
                course_id=course_id,
                file_bytes=bm01_bytes,
                filename=bm01_file.filename,
                db=db,
                sync_bank_if_empty=sync_bank_if_empty,
            )

    # 3. Nhập Ngân hàng câu hỏi có sẵn (giữ nguyên ma trận BM-01 nếu vừa tải kèm BM-01, ngược lại tự hiệu chỉnh ma trận từ ngân hàng)
    if has_bank and bank_file is not None:
        bank_bytes = await bank_file.read()
        if not bank_bytes:
            raise AQBBException(
                code="EMPTY_BANK_FILE",
                message=f"Tệp ngân hàng câu hỏi tải kèm ('{bank_file.filename}') bị rỗng.",
            )
        if len(bank_bytes) > max_upload:
            raise AQBBException(
                code="FILE_TOO_LARGE",
                message=f"Kích thước tệp ngân hàng câu hỏi vượt quá giới hạn {max_upload // (1024 * 1024)}MB.",
            )
        bank_ext = Path(bank_file.filename).suffix.lower()
        if bank_ext in {".docx", ".xlsx"}:
            validate_magic_bytes(bank_bytes[:64], bank_ext)
        bank_result = import_bank_questions(
            course_id=course_id,
            filename=bank_file.filename,
            file_bytes=bank_bytes,
            replace_existing=replace_existing_bank,
            db=db,
            recalibrate_matrices=(bm01_result is None),
        )

    return {
        "bm01_import": bm01_result,
        "bank_import": bank_result,
    }
