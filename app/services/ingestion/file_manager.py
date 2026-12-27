"""Secure file upload, validation, and storage manager."""

import hashlib
import os
import re
from dataclasses import dataclass
from pathlib import Path
from typing import List, Tuple
from fastapi import UploadFile
from app.core.config import get_settings, get_app_config
from app.core.errors import AQBBException

settings = get_settings()
app_config = get_app_config()

# Danh sách MIME type và extension hợp lệ cho đề cương
ALLOWED_EXTENSIONS = {".pdf", ".docx"}
ALLOWED_MIME_TYPES = {
    "application/pdf",
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    "application/msword",
    "application/octet-stream",  # Dự phòng khi browser gửi generic mime
}


def get_max_upload_size_bytes() -> int:
    """Lấy giới hạn kích thước tệp upload thống nhất (mặc định 30MB = 31457280 bytes)."""
    return int(app_config.critic_thresholds.get("limits", {}).get("max_upload_size_bytes", 31457280))


def validate_magic_bytes(header: bytes, extension: str) -> None:
    """Kiểm tra chữ ký magic bytes của tệp tải lên để chống giả mạo định dạng."""
    ext = extension.lower().strip()
    if ext == ".pdf":
        stripped = header.lstrip(b"\xef\xbb\xbf\r\n\t ")
        if not stripped.startswith(b"%PDF-"):
            raise AQBBException(
                code="INVALID_FILE_SIGNATURE",
                message="Nội dung tệp không khớp chữ ký định dạng PDF (%PDF-) hợp lệ.",
                status_code=400,
            )
    elif ext in {".docx", ".xlsx", ".pptx"}:
        if not header.startswith(b"PK\x03\x04"):
            raise AQBBException(
                code="INVALID_FILE_SIGNATURE",
                message=f"Nội dung tệp không khớp chữ ký định dạng Office Open XML ({ext}) hợp lệ.",
                status_code=400,
            )


@dataclass
class UploadedFileInfo:
    """Thông tin tệp đã upload và lưu trữ an toàn."""
    original_filename: str
    safe_filename: str
    file_path: Path
    file_hash: str
    file_size_bytes: int
    extension: str
    mime_type: str


def sanitize_filename(filename: str) -> str:
    """Làm sạch tên file, chống path traversal và ký tự nguy hiểm (AGENTS.md N8)."""
    # Lấy tên file gốc không có đường dẫn
    name = os.path.basename(filename)
    # Loại bỏ các ký tự null byte và điều khiển
    name = re.sub(r"[\x00-\x1f\x7f]", "", name)
    # Thay thế dấu gạch chéo ngược hoặc xuôi
    name = name.replace("/", "_").replace("\\", "_").replace("..", "_")
    # Giữ lại các ký tự chữ, số, tiếng Việt, gạch ngang, gạch dưới, khoảng trắng, dấu chấm
    name = re.sub(r"[^\w\s\.\-\(\)]", "_", name, flags=re.UNICODE)
    name = re.sub(r"\s+", " ", name).strip()
    return name or "uploaded_document"


async def save_uploaded_syllabus(upload_file: UploadFile) -> UploadedFileInfo:
    """Xác thực định dạng, kiểm tra dung lượng, tính hash SHA-256 và lưu trữ tệp đề cương."""
    original_name = upload_file.filename or "unknown_syllabus"
    safe_name = sanitize_filename(original_name)
    extension = Path(safe_name).suffix.lower()

    # 1. Kiểm tra extension
    if extension not in ALLOWED_EXTENSIONS:
        raise AQBBException(
            code="INVALID_FILE_EXTENSION",
            message=f"Định dạng tệp không được hỗ trợ ({extension}). Chỉ chấp nhận tệp .pdf hoặc .docx.",
            status_code=400,
        )

    # 2. Kiểm tra MIME type
    content_type = upload_file.content_type or "application/octet-stream"
    if content_type not in ALLOWED_MIME_TYPES:
        raise AQBBException(
            code="INVALID_MIME_TYPE",
            message=f"MIME type không hợp lệ: {content_type}.",
            status_code=400,
        )

    max_size = get_max_upload_size_bytes()
    upload_dir = Path(settings.UPLOAD_DIR)
    upload_dir.mkdir(parents=True, exist_ok=True)

    # 3. Đọc dữ liệu theo chunk, tính SHA-256 và kiểm tra dung lượng + magic bytes
    hasher = hashlib.sha256()
    total_bytes = 0
    temp_chunks: List[bytes] = []
    header_buf = bytearray()

    chunk_size = 1024 * 1024  # 1MB per chunk
    while True:
        chunk = await upload_file.read(chunk_size)
        if not chunk:
            break
        total_bytes += len(chunk)
        if total_bytes > max_size:
            raise AQBBException(
                code="FILE_TOO_LARGE",
                message=f"Dung lượng tệp vượt quá giới hạn cho phép ({max_size // (1024 * 1024)}MB).",
                status_code=400,
            )
        if len(header_buf) < 64:
            header_buf.extend(chunk[: 64 - len(header_buf)])
        hasher.update(chunk)
        temp_chunks.append(chunk)

    if total_bytes == 0:
        raise AQBBException(
            code="EMPTY_DOCUMENT_TEXT",
            message="Tệp tải lên rỗng (0 bytes).",
            status_code=400,
        )

    validate_magic_bytes(bytes(header_buf), extension)

    file_hash = hasher.hexdigest()
    # Tên lưu trữ gắn hash ở đầu để chống trùng lặp và bảo toàn tính duy nhất
    stored_filename = f"{file_hash[:16]}_{safe_name}"
    final_path = upload_dir / stored_filename

    # 4. Ghi file an toàn vào thư mục upload
    with open(final_path, "wb") as f:
        for chunk in temp_chunks:
            f.write(chunk)

    return UploadedFileInfo(
        original_filename=original_name,
        safe_filename=stored_filename,
        file_path=final_path,
        file_hash=file_hash,
        file_size_bytes=total_bytes,
        extension=extension,
        mime_type=content_type,
    )

