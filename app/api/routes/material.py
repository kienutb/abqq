"""API routes for optional Reference Materials (PDF, DOCX, PPTX) and RAG."""

import hashlib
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
from app.services.bank.rbac_compat import get_actor_username, require_course_access
from app.services.ingestion.file_manager import (
    get_max_upload_size_bytes,
    sanitize_filename,
    validate_magic_bytes,
)
from app.services.material.embeddings import embed_texts_async, is_faiss_available
from app.services.material.extractor import extract_material_chunks
from app.services.material.matcher import match_chunk_to_module
from app.services.material.retriever import invalidate_course_material_index, retrieve

logger = get_logger(__name__)
settings = get_settings()

router = APIRouter(prefix="/api/v1/courses/{course_id}/materials", tags=["Materials & RAG"])

ALLOWED_MATERIAL_EXTS = {".pdf", ".docx", ".pptx"}


def _material_embedding_status(material_id: int, db: Session) -> str:
    if not is_faiss_available():
        return "bm25_fallback"
    has_emb = (
        db.query(MaterialChunkModel.id)
        .filter(
            MaterialChunkModel.material_id == material_id,
            MaterialChunkModel.embedding.isnot(None),
        )
        .first()
    )
    return "faiss" if has_emb else "bm25_fallback"


@router.post("/upload", status_code=status.HTTP_201_CREATED, response_model=MaterialInfo)
async def upload_material_endpoint(
    course_id: int,
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
    actor: Any = Depends(require_course_access(system_roles=("giang_vien", "admin"))),
) -> MaterialInfo:
    """Tải lên tài liệu giáo trình/bài giảng tham khảo (.pdf, .docx, .pptx, tối đa 30MB)."""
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

    max_size = get_max_upload_size_bytes()
    hasher = hashlib.sha256()
    total_bytes = 0
    chunks_buf: List[bytes] = []
    header_buf = bytearray()

    while True:
        chunk = await file.read(1024 * 1024)
        if not chunk:
            break
        total_bytes += len(chunk)
        if total_bytes > max_size:
            raise AQBBException(
                code="FILE_TOO_LARGE",
                message=f"Kích thước tệp vượt quá giới hạn cho phép (tối đa {max_size // (1024 * 1024)}MB).",
            )
        if len(header_buf) < 64:
            header_buf.extend(chunk[: 64 - len(header_buf)])
        hasher.update(chunk)
        chunks_buf.append(chunk)

    if total_bytes == 0:
        raise AQBBException(code="EMPTY_FILE", message="Tệp tải lên rỗng.")

    validate_magic_bytes(bytes(header_buf), file_ext)
    content = b"".join(chunks_buf)
    file_hash = hasher.hexdigest()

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
            embedding_status=_material_embedding_status(existing.id, db),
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

    # Tính embedding bằng Gemini Embedding API (gemini-embedding-2 -> gemini-embedding-001)
    embeddings = await embed_texts_async(
        [rc.text for rc in raw_chunks],
        task_type="RETRIEVAL_DOCUMENT",
    )
    emb_status = "faiss" if (embeddings is not None and is_faiss_available() and len(raw_chunks) > 0) else "bm25_fallback"

    modules = db.query(ModuleModel).filter_by(course_id=course_id).all()

    material_rec = MaterialModel(
        course_id=course_id,
        file_name=safe_filename,
        file_path=str(saved_path),
        file_type=clean_file_type,
        file_size_bytes=total_bytes,
        file_hash=file_hash,
        total_chunks=len(raw_chunks),
    )
    db.add(material_rec)
    db.flush()

    for idx, r_chunk in enumerate(raw_chunks):
        mod_id, clos, needs_rev = match_chunk_to_module(r_chunk, modules)
        emb_vec = embeddings[idx] if (embeddings is not None and idx < len(embeddings)) else None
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
            embedding=emb_vec,
        )
        db.add(chunk_rec)

    audit = AuditLogModel(
        course_id=course_id,
        entity_type="material",
        entity_id=str(material_rec.id),
        action="upload_material",
        after_state={"file_name": safe_filename, "chunks_count": len(raw_chunks), "embedding_status": emb_status},
        user_id=get_actor_username(actor, "giang_vien"),
    )
    db.add(audit)
    db.commit()
    db.refresh(material_rec)

    invalidate_course_material_index(course_id)

    return MaterialInfo(
        id=material_rec.id,
        course_id=material_rec.course_id,
        file_name=material_rec.file_name,
        file_type=MaterialFileType(material_rec.file_type),
        file_size_bytes=material_rec.file_size_bytes,
        file_hash=material_rec.file_hash,
        total_chunks=material_rec.total_chunks,
        embedding_status=emb_status,
        created_at=material_rec.created_at,
    )


@router.get("", status_code=status.HTTP_200_OK, response_model=List[MaterialInfo])
def list_materials_endpoint(
    course_id: int,
    db: Session = Depends(get_db),
    actor: Any = Depends(require_course_access(system_roles=("giang_vien", "hoi_dong", "admin"))),
) -> List[MaterialInfo]:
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
            embedding_status=_material_embedding_status(r.id, db),
            created_at=r.created_at,
        )
        for r in records
    ]


@router.delete("/{material_id}", status_code=status.HTTP_200_OK)
def delete_material_endpoint(
    course_id: int,
    material_id: int,
    db: Session = Depends(get_db),
    actor: Any = Depends(require_course_access(system_roles=("giang_vien", "admin"))),
) -> Dict[str, Any]:
    """Xóa một tài liệu tham khảo và toàn bộ các chunks liên quan."""
    rec = db.query(MaterialModel).filter_by(id=material_id, course_id=course_id).first()
    if not rec:
        raise EntityNotFoundException("Tài liệu", str(material_id))

    file_path = Path(rec.file_path)
    if file_path.exists():
        try:
            file_path.unlink()
        except Exception as e:
            logger.warning("Không thể xóa file vật lý %s: %s", rec.file_path, str(e))

    audit = AuditLogModel(
        course_id=course_id,
        entity_type="material",
        entity_id=str(material_id),
        action="delete_material",
        after_state={"file_name": rec.file_name},
        user_id=get_actor_username(actor, "giang_vien"),
    )
    db.add(audit)
    db.delete(rec)
    db.commit()

    invalidate_course_material_index(course_id)

    return {"message": f"Đã xóa tài liệu '{rec.file_name}' thành công.", "material_id": material_id}


@router.post("/retrieve", status_code=status.HTTP_200_OK, response_model=RetrievalResult)
def retrieve_endpoint(
    course_id: int,
    query_body: RetrievalQuery,
    db: Session = Depends(get_db),
    actor: Any = Depends(require_course_access(system_roles=("giang_vien", "hoi_dong", "admin"))),
) -> RetrievalResult:
    """Tra cứu ngữ cảnh phục vụ sinh câu hỏi (FAISS Vector RAG / BM25 fallback / Fallback đề cương)."""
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
    actor: Any = Depends(require_course_access(system_roles=("giang_vien", "hoi_dong", "admin"))),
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
    db: Session = Depends(get_db),
    actor: Any = Depends(require_course_access(system_roles=("giang_vien", "admin"))),
) -> MaterialChunk:
    """Gán lại module/CLO cho chunk và gỡ cờ needs_review, đồng thời làm mới FAISS index."""
    chunk = (
        db.query(MaterialChunkModel)
        .filter_by(id=chunk_id, material_id=material_id, course_id=course_id)
        .first()
    )
    if not chunk:
        raise EntityNotFoundException("Đoạn tài liệu", str(chunk_id))

    if req.module_id:
        mod = db.query(ModuleModel).filter_by(course_id=course_id, module_code=req.module_id).first()
        if not mod:
            raise EntityNotFoundException("Module", req.module_id)

    before_state = {
        "module_id": chunk.module_id,
        "clo_ids": chunk.clo_ids or [],
        "needs_review": bool(chunk.needs_review),
    }

    chunk.module_id = req.module_id
    chunk.clo_ids = list(req.clo_ids or [])
    chunk.needs_review = False

    audit = AuditLogModel(
        course_id=course_id,
        entity_type="material_chunk",
        entity_id=str(chunk.id),
        action="update_chunk_mapping",
        before_state=before_state,
        after_state={"module_id": chunk.module_id, "clo_ids": chunk.clo_ids, "needs_review": False},
        user_id=get_actor_username(actor, "giang_vien"),
    )
    db.add(audit)
    db.commit()
    db.refresh(chunk)

    invalidate_course_material_index(course_id)

    return MaterialChunk(
        id=chunk.id,
        material_id=chunk.material_id,
        chunk_id=chunk.chunk_id,
        file_name=chunk.file_name,
        page_or_slide=chunk.page_or_slide,
        text=chunk.text,
        module_id=chunk.module_id,
        clo_ids=chunk.clo_ids or [],
        needs_review=bool(chunk.needs_review),
        chunk_hash=chunk.chunk_hash,
    )
