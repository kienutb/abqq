"""Extractor module for Reference Materials (PDF, DOCX, PPTX).

Tuân thủ nguyên tắc AGENTS.md:
- Trích xuất trung thực từ file người dùng tải lên, không suy đoán.
- Giữ metadata vị trí (Trang X, Slide Y, Tiêu đề mục).
- Tính mã băm SHA-256 cho từng chunk để truy vết và chống trùng lặp.
- Tách chunk theo ranh giới tự nhiên (trang, slide, đoạn).
"""

import hashlib
import os
from pathlib import Path
from typing import Dict, List, Optional
import docx
from pptx import Presentation
from pypdf import PdfReader

from app.core.errors import AQBBException
from app.core.logging import get_logger

logger = get_logger(__name__)


class RawChunk:
    """Đoạn văn bản trích xuất thô kèm vị trí nguồn."""
    def __init__(self, chunk_id: str, file_name: str, page_or_slide: str, text: str):
        self.chunk_id = chunk_id
        self.file_name = file_name
        self.page_or_slide = page_or_slide
        self.text = text.strip()
        self.chunk_hash = hashlib.sha256(self.text.encode("utf-8")).hexdigest()

    def to_dict(self) -> Dict[str, str]:
        return {
            "chunk_id": self.chunk_id,
            "file_name": self.file_name,
            "page_or_slide": self.page_or_slide,
            "text": self.text,
            "chunk_hash": self.chunk_hash,
        }


def _split_long_text(text: str, max_chars: int = 1500, overlap: int = 200) -> List[str]:
    """Tách văn bản quá dài thành các đoạn nhỏ hơn theo ranh giới câu hoặc dấu xuống dòng."""
    if len(text) <= max_chars:
        return [text]

    chunks: List[str] = []
    lines = text.split("\n")
    current_chunk = []
    current_len = 0

    for line in lines:
        line_clean = line.strip()
        if not line_clean:
            continue
        if current_len + len(line_clean) > max_chars and current_chunk:
            chunks.append("\n".join(current_chunk))
            # Giữ lại một ít câu trước làm overlap
            current_chunk = current_chunk[-1:] if overlap > 0 else []
            current_len = sum(len(c) for c in current_chunk)

        current_chunk.append(line_clean)
        current_len += len(line_clean)

    if current_chunk:
        chunks.append("\n".join(current_chunk))

    return chunks if chunks else [text]


def extract_pptx_chunks(file_path: str, file_name: str) -> List[RawChunk]:
    """Trích xuất nội dung bài giảng PPTX theo từng Slide."""
    chunks: List[RawChunk] = []
    try:
        prs = Presentation(file_path)
    except Exception as e:
        raise AQBBException(code="PPTX_EXTRACT_ERROR", message=f"Không thể đọc file trình chiếu PPTX: {str(e)}")

    base_name = Path(file_name).stem.replace(" ", "_")

    for idx, slide in enumerate(prs.slides, 1):
        slide_parts: List[str] = []
        for shape in slide.shapes:
            if shape.has_text_frame:
                for paragraph in shape.text_frame.paragraphs:
                    line = paragraph.text.strip()
                    if line:
                        slide_parts.append(line)

        slide_text = "\n".join(slide_parts).strip()
        if not slide_text:
            continue

        sub_texts = _split_long_text(slide_text, max_chars=1200)
        for seq, sub in enumerate(sub_texts, 1):
            chunk_id = f"{base_name}_SLIDE_{idx:02d}_{seq:02d}"
            chunks.append(
                RawChunk(
                    chunk_id=chunk_id,
                    file_name=file_name,
                    page_or_slide=f"Slide {idx}",
                    text=sub,
                )
            )

    logger.info("Đã trích xuất %d chunk từ bài giảng PPTX: %s", len(chunks), file_name)
    return chunks


def extract_docx_chunks(file_path: str, file_name: str) -> List[RawChunk]:
    """Trích xuất tài liệu giáo trình DOCX theo heading và đoạn văn bản."""
    chunks: List[RawChunk] = []
    try:
        doc = docx.Document(file_path)
    except Exception as e:
        raise AQBBException(code="DOCX_EXTRACT_ERROR", message=f"Không thể đọc file tài liệu DOCX: {str(e)}")

    base_name = Path(file_name).stem.replace(" ", "_")
    current_heading = "Mở đầu"
    buffer: List[str] = []
    seq_counter = 1

    def flush_buffer(heading_label: str):
        nonlocal seq_counter, buffer
        if not buffer:
            return
        combined_text = "\n".join(buffer).strip()
        buffer = []
        if not combined_text:
            return

        sub_texts = _split_long_text(combined_text, max_chars=1500)
        for sub in sub_texts:
            chunk_id = f"{base_name}_SEC_{seq_counter:03d}"
            chunks.append(
                RawChunk(
                    chunk_id=chunk_id,
                    file_name=file_name,
                    page_or_slide=heading_label,
                    text=sub,
                )
            )
            seq_counter += 1

    for para in doc.paragraphs:
        txt = para.text.strip()
        if not txt:
            continue

        style_name = para.style.name.lower() if para.style and para.style.name else ""
        if "heading" in style_name or "tiêu đề" in style_name or txt.startswith("Chương ") or txt.startswith("Bài "):
            flush_buffer(current_heading)
            current_heading = txt[:60]
            buffer.append(f"[{txt}]")
        else:
            buffer.append(txt)

    # Đọc các bảng biểu trong DOCX nếu có
    for table_idx, table in enumerate(doc.tables, 1):
        table_rows = []
        for row in table.rows:
            row_cells = [cell.text.strip() for cell in row.cells]
            if any(row_cells):
                table_rows.append(" | ".join(row_cells))
        if table_rows:
            buffer.append(f"\n[Bảng {table_idx}]:\n" + "\n".join(table_rows))

    flush_buffer(current_heading)
    logger.info("Đã trích xuất %d chunk từ tài liệu DOCX: %s", len(chunks), file_name)
    return chunks


def extract_pdf_chunks(file_path: str, file_name: str) -> List[RawChunk]:
    """Trích xuất tài liệu giáo trình PDF theo từng trang văn bản."""
    chunks: List[RawChunk] = []
    try:
        reader = PdfReader(file_path)
    except Exception as e:
        raise AQBBException(code="PDF_EXTRACT_ERROR", message=f"Không thể đọc file PDF tài liệu: {str(e)}")

    base_name = Path(file_name).stem.replace(" ", "_")

    for idx, page in enumerate(reader.pages, 1):
        txt = page.extract_text() or ""
        txt_clean = txt.strip()
        if not txt_clean:
            continue

        sub_texts = _split_long_text(txt_clean, max_chars=1500)
        for seq, sub in enumerate(sub_texts, 1):
            chunk_id = f"{base_name}_PAGE_{idx:03d}_{seq:02d}"
            chunks.append(
                RawChunk(
                    chunk_id=chunk_id,
                    file_name=file_name,
                    page_or_slide=f"Trang {idx}",
                    text=sub,
                )
            )

    logger.info("Đã trích xuất %d chunk từ tài liệu PDF: %s", len(chunks), file_name)
    return chunks


def extract_material_chunks(file_path: str, file_name: str, file_type: str) -> List[RawChunk]:
    """Hàm trích xuất chung tiếp nhận định dạng pdf, docx, pptx."""
    ft = file_type.lower()
    if ft == "pptx":
        return extract_pptx_chunks(file_path, file_name)
    elif ft == "docx":
        return extract_docx_chunks(file_path, file_name)
    elif ft == "pdf":
        return extract_pdf_chunks(file_path, file_name)
    else:
        raise AQBBException(
            code="UNSUPPORTED_MATERIAL_TYPE",
            message=f"Định dạng tài liệu '{file_type}' chưa được hỗ trợ. Chỉ chấp nhận .pdf, .docx, .pptx.",
        )

