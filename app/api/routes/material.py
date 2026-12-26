"""API routes for optional Reference Materials (PDF, DOCX, PPTX) and RAG."""

import hashlib
import os
import shutil
from pathlib import Path
from typing import Any, Dict, List
from fastapi import APIRouter, Depends, File, UploadFile, status
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.database import get_db
from app.core.errors import EntityNotFoundException, AQBBException
from app.core.logging import get_logger
from app.models.course import CourseModel
from app.models.material import MaterialModel, MaterialChunkModel
from app.models.matrix import ModuleModel
from app.models.proposal import AuditLogModel
from app.schemas.material import (
    MaterialInfo,
    MaterialChunk,
    RetrievalQuery,
    RetrievalResult,
    MaterialFileType,
    UpdateChunkMappingRequest,
)
from app.services.ingestion.file_manager import sanitize_filename
from app.services.material.extractor import extract_material_chunks
from app.services.material.matcher import match_chunk_to_module
from app.services.material.retriever import retrieve

logger = get_logger(__name__)
settings = get_settings()

router = APIRouter(prefix="/api/v1/courses/{course_id}/materials", tags=["Materials & RAG"])

ALLOWED_MATERIAL_EXTS = {".pdf", ".docx", ".pptx"}
MAX_MATERIAL_SIZE_BYTES = 50 * 1024 * 1024  # 50 MB


@router.post("/upload", status_code=status.HTTP_201_CREATED, response_model=MaterialInfo)
async def upload_material_endpoint(
    course_id: int,
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
) -> MaterialInfo:
    """Tải lên tài liệu giáo trình/bài giảng tham khảo (.pdf, .docx, .pptx)."""
    course = db.query(CourseModel).filter_by(id=course_id).first()
    if not course:
        raise EntityNotFoundException("Học phần", str(course_id))

    original_filename = file.filename or "tailieu"
    safe_filename = sanitize_filename(original_filename)
    file_ext = Path(safe_filename).suffix.lower()

    if file_ext not in ALLOWED_MATERIAL_EXTS:
        raise AQBBException(
            code="UNSUPPORTED_FILE_TYPE",
            message=f"Định dạng tệp '{file_ext}' không được hỗ trợ. Chỉ chấp nhận .pdf, .docx, .pptx.",
        )

    # Đọc nội dung và kiểm tra kích thước
    content = await file.read()
    if len(content) > MAX_MATERIAL_SIZE_BYTES:
        raise AQBBException(
            code="FILE_TOO_LARGE",
            message=f"Kích thước tệp vượt quá giới hạn cho phép (tối đa 50MB).",
        )
    if len(content) == 0:
        raise AQBBException(code="EMPTY_FILE", message="Tệp tải lên rỗng.")

    file_hash = hashlib.sha256(content).hexdigest()

    # Kiểm tra file đã tải lên trước đó chưa
    existing = db.query(MaterialModel).filter_by(course_id=course_id, file_hash=file_hash).first()
    if existing:
        return MaterialInfo(
            id=existing.id,
            course_id=existing.course_id,
            file_name=existing.file_name,
            file_type=MaterialFileType(existing.file_type),
            file_size_bytes=existing.file_size_bytes,
            file_hash=existing.file_hash,
            total_chunks=existing.total_chunks,
            created_at=existing.created_at,
        )

    # Lưu file vật lý
    storage_dir = Path(settings.UPLOAD_DIR) / "courses" / str(course_id) / "materials"
    storage_dir.mkdir(parents=True, exist_ok=True)
    saved_path = storage_dir / f"{file_hash[:12]}_{safe_filename}"
    with open(saved_path, "wb") as f:
        f.write(content)

    clean_file_type = file_ext.replace(".", "")

    # Trích xuất các chunks
    try:
        raw_chunks = extract_material_chunks(str(saved_path), safe_filename, clean_file_type)
    except Exception as e:
        if saved_path.exists():
            saved_path.unlink()
        raise AQBBException(code="EXTRACTION_FAILED", message=f"Lỗi khi trích xuất tài liệu: {str(e)}")

    # Lấy danh sách module hiện tại của học phần để gán module/CLO
    modules = db.query(ModuleModel).filter_by(course_id=course_id).all()

    # Lưu bản ghi Material
    material_rec = MaterialModel(
        course_id=course_id,
        file_name=safe_filename,
        file_path=str(saved_path),
        file_type=clean_file_type,
        file_size_bytes=len(content),
        file_hash=file_hash,
        total_chunks=len(raw_chunks),
    )
    db.add(material_rec)
    db.flush()

    # Lưu từng chunk
    for r_chunk in raw_chunks:
        mod_id, clos, needs_rev = match_chunk_to_module(r_chunk, modules)
        chunk_rec = MaterialChunkModel(
            course_id=course_id,
            material_id=material_rec.id,
            chunk_id=r_chunk.chunk_id,
            file_name=r_chunk.file_name,
            page_or_slide=r_chunk.page_or_slide,
            text=r_chunk.text,
            module_id=mod_id,
            clo_ids=clos,
            needs_review=needs_rev,
            chunk_hash=r_chunk.chunk_hash,
        )
        db.add(chunk_rec)

    # Ghi audit log
    audit = AuditLogModel(
        course_id=course_id,
        entity_type="material",
        entity_id=str(material_rec.id),
        action="upload_material",
        after_state={"file_name": safe_filename, "chunks_count": len(raw_chunks)},
        user_id="giang_vien",
    )
    db.add(audit)
    db.commit()
    db.refresh(material_rec)

    return MaterialInfo(
        id=material_rec.id,
        course_id=material_rec.course_id,
        file_name=material_rec.file_name,
        file_type=MaterialFileType(material_rec.file_type),
        file_size_bytes=material_rec.file_size_bytes,
        file_hash=material_rec.file_hash,
        total_chunks=material_rec.total_chunks,
        created_at=material_rec.created_at,
    )


@router.get("", status_code=status.HTTP_200_OK, response_model=List[MaterialInfo])
def list_materials_endpoint(course_id: int, db: Session = Depends(get_db)) -> List[MaterialInfo]:
    """Danh sách các tài liệu tham khảo đã tải lên của học phần."""
    records = db.query(MaterialModel).filter_by(course_id=course_id).order_by(MaterialModel.id.desc()).all()
    return [
        MaterialInfo(
            id=r.id,
            course_id=r.course_id,
            file_name=r.file_name,
            file_type=MaterialFileType(r.file_type),
            file_size_bytes=r.file_size_bytes,
            file_hash=r.file_hash,
            total_chunks=r.total_chunks,
            created_at=r.created_at,
        )
        for r in records
    ]


@router.delete("/{material_id}", status_code=status.HTTP_200_OK)
def delete_material_endpoint(course_id: int, material_id: int, db: Session = Depends(get_db)) -> Dict[str, Any]:
    """Xóa một tài liệu tham khảo và toàn bộ các chunks liên quan."""
    rec = db.query(MaterialModel).filter_by(id=material_id, course_id=course_id).first()
    if not rec:
        raise EntityNotFoundException("Tài liệu", str(material_id))

    # Xóa file vật lý trên đĩa
    file_path = Path(rec.file_path)
    if file_path.exists():
        try:
            file_path.unlink()
        except Exception as e:
            logger.warning("Không thể xóa file vật lý %s: %s", rec.file_path, str(e))

    # Ghi audit log
    audit = AuditLogModel(
        course_id=course_id,
        entity_type="material",
        entity_id=str(material_id),
        action="delete_material",
        after_state={"file_name": rec.file_name},
        user_id="giang_vien",
    )
    db.add(audit)
    db.delete(rec)
    db.commit()

    return {"message": f"Đã xóa tài liệu '{rec.file_name}' thành công.", "material_id": material_id}


@router.post("/retrieve", status_code=status.HTTP_200_OK, response_model=RetrievalResult)
def retrieve_endpoint(
    course_id: int,
    query_body: RetrievalQuery,
    db: Session = Depends(get_db),
) -> RetrievalResult:
    """Tra cứu ngữ cảnh phục vụ sinh câu hỏi (kiểm tra RAG hoặc Fallback về đề cương)."""
    return retrieve(
        course_id=course_id,
        module_id=query_body.module_id,
        clo_ids=query_body.clo_ids,
        query=query_body.query,
        top_k=query_body.top_k,
        db=db,
    )


@router.get("/{material_id}/chunks", status_code=status.HTTP_200_OK, response_model=List[MaterialChunk])
def get_material_chunks_endpoint(
    course_id: int,
    material_id: int,
    db: Session = Depends(get_db),
) -> List[MaterialChunk]:
    """Xem danh sách các chunks của tài liệu để rà soát phân đoạn và gán module."""
    chunks = db.query(MaterialChunkModel).filter_by(course_id=course_id, material_id=material_id).all()
    return [
        MaterialChunk(
            id=c.id,
            material_id=c.material_id,
            chunk_id=c.chunk_id,
            file_name=c.file_name,
            page_or_slide=c.page_or_slide,
            text=c.text,
            module_id=c.module_id,
            clo_ids=c.clo_ids or [],
            needs_review=bool(c.needs_review),
            chunk_hash=c.chunk_hash,
        )
        for c in chunks
    ]


@router.put("/{material_id}/chunks/{chunk_id}", status_code=status.HTTP_200_OK, response_model=MaterialChunk)
def update_material_chunk_mapping_endpoint(
    course_id: int,
    material_id: int,
    chunk_id: int,
    req: UpdateChunkMappingRequest,
) -> MaterialChunk:
    """Gán lại module/CLO cho chunk và gỡ cờ needs_review (v2 contract stub, Wave 1)."""
    raise AQBBException(
        code="NOT_IMPLEMENTED",
        message="Tính năng gán lại module cho chunk đang được hoàn thiện ở Wave 1.",
        status_code=status.HTTP_501_NOT_IMPLEMENTED,
    )

