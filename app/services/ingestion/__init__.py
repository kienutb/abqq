"""Ingestion services package."""

from app.services.ingestion.file_manager import save_uploaded_syllabus, sanitize_filename, UploadedFileInfo
from app.services.ingestion.extractors import extract_document_text, extract_text_from_docx, extract_text_from_pdf
from app.services.ingestion.parser import SyllabusParser, PARSER_PROMPT_VERSION
from app.services.ingestion.service import (
    process_syllabus_upload,
    get_syllabus_by_course_id,
    update_syllabus,
    confirm_syllabus,
)

__all__ = [
    "save_uploaded_syllabus",
    "sanitize_filename",
    "UploadedFileInfo",
    "extract_document_text",
    "extract_text_from_docx",
    "extract_text_from_pdf",
    "SyllabusParser",
    "PARSER_PROMPT_VERSION",
    "process_syllabus_upload",
    "get_syllabus_by_course_id",
    "update_syllabus",
    "confirm_syllabus",
]

