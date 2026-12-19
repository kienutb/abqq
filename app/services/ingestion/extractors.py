"""Text and table extractors for DOCX and PDF syllabi."""

from pathlib import Path
from typing import List, Tuple
import docx
import pypdf
from app.core.logging import get_logger

logger = get_logger(__name__)


def extract_text_from_docx(file_path: Path) -> Tuple[str, List[str]]:
    """Trích xuất toàn diện đoạn văn (paragraphs) và các bảng (tables) từ tệp DOCX (SPEC N17)."""
    warnings: List[str] = []
    lines: List[str] = []

    try:
        doc = docx.Document(str(file_path))
    except Exception as e:
        logger.error("Lỗi khi mở tệp DOCX %s: %s", file_path, e)
        return "", [f"Không thể đọc tệp DOCX: {str(e)}"]

    # 1. Trích xuất đoạn văn bản thông thường
    for para in doc.paragraphs:
        text = para.text.strip()
        if text:
            lines.append(text)

    # 2. Trích xuất nội dung các bảng biểu
    for table_idx, table in enumerate(doc.tables, 1):
        lines.append(f"\n--- [BẢNG {table_idx}] ---")
        for row in table.rows:
            # Lấy text từng ô, loại bỏ trùng lặp nếu ô bị merge
            cell_texts = []
            prev_text = None
            for cell in row.cells:
                ctext = cell.text.strip().replace("\n", " ")
                if ctext != prev_text:
                    cell_texts.append(ctext)
                    prev_text = ctext
            if cell_texts and any(cell_texts):
                lines.append(" | ".join(cell_texts))
        lines.append("--- [HẾT BẢNG] ---\n")

    full_text = "\n".join(lines).strip()
    if not full_text:
        warnings.append("Tệp DOCX không chứa văn bản hoặc rỗng.")

    return full_text, warnings


def extract_text_from_pdf(file_path: Path) -> Tuple[str, List[str], bool]:
    """Trích xuất text layer từ tệp PDF. Tự động nhận diện bản scan nếu không có text layer."""
    warnings: List[str] = []
    lines: List[str] = []
    is_scanned = False

    try:
        reader = pypdf.PdfReader(str(file_path))
        num_pages = len(reader.pages)
        if num_pages == 0:
            return "", ["Tệp PDF không có trang nào."], False

        for page_idx, page in enumerate(reader.pages, 1):
            ptext = page.extract_text() or ""
            ptext = ptext.strip()
            if ptext:
                lines.append(f"--- Trang {page_idx} ---\n{ptext}")

        full_text = "\n\n".join(lines).strip()

        # Kiểm tra nếu dung lượng văn bản quá ít (< 100 ký tự trên toàn bộ file)
        if len(full_text) < 100:
            is_scanned = True
            warnings.append(
                "Tệp PDF không có lớp văn bản (text layer) khả dụng hoặc là bản scan ảnh. "
                "Cần sử dụng quy trình OCR / Vision của Gemini File API."
            )

        return full_text, warnings, is_scanned

    except Exception as e:
        logger.error("Lỗi khi đọc tệp PDF %s: %s", file_path, e)
        return "", [f"Lỗi khi xử lý tệp PDF: {str(e)}"], False


def extract_document_text(file_path: Path, extension: str) -> Tuple[str, List[str], bool]:
    """Hàm tổng hợp trích xuất văn bản từ DOCX hoặc PDF."""
    ext = extension.lower()
    if ext == ".docx":
        text, warnings = extract_text_from_docx(file_path)
        return text, warnings, False
    elif ext == ".pdf":
        return extract_text_from_pdf(file_path)
    else:
        return "", [f"Định dạng tệp không được hỗ trợ: {ext}"], False

