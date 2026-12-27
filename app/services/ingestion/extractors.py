"""Text and table extractors for DOCX and PDF syllabi (including Gemini File API OCR)."""

import asyncio
from pathlib import Path
from typing import List, Optional, Tuple
import docx
import pypdf
from app.core.llm_client import (
    build_generation_config,
    generate_content_with_fallback,
    get_gemini_client,
    resolve_api_key,
    run_with_key_pool,
)
from app.core.logging import get_logger

logger = get_logger(__name__)

_PDF_FILE_API_PROMPT = (
    "Hãy trích xuất toàn bộ nội dung văn bản và bảng biểu từ tệp PDF đề cương chi tiết học phần này bằng tiếng Việt.\n"
    "Yêu cầu:\n"
    "1. Giữ nguyên văn nội dung các Chuẩn đầu ra (CLO), tên học phần, mã học phần, số tín chỉ, hình thức thi, thời gian thi.\n"
    "2. Với mỗi bảng biểu, định dạng rõ ràng theo khối:\n"
    "--- [BẢNG 1] ---\n"
    "Cột 1 | Cột 2 | ...\n"
    "--- [HẾT BẢNG] ---\n"
    "3. Ghi rõ đánh số trang '--- Trang X ---' nếu có thể.\n"
    "4. Không tóm tắt, không bỏ sót chương/module/số tiết, không tự bịa thêm thông tin không có trong tài liệu."
)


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
    """Trích xuất text layer từ tệp PDF bằng pypdf. Nhận diện bản scan nếu thiếu text layer."""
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


def _extract_pdf_via_gemini_file_api_sync(file_path: Path, api_key: Optional[str] = None) -> Tuple[str, List[str]]:
    """Trích xuất nội dung PDF (kể cả PDF scan và bảng phức tạp) qua Gemini File API đồng bộ.

    Đảm bảo key affinity: upload -> generate_content -> delete chạy trên cùng 1 API key;
    nếu key chạm 429/401/403 thì tự động quay vòng sang key khỏe kế tiếp trong GeminiKeyPool.
    """
    warnings: List[str] = []

    def _run_on_client(client, bound_key: str) -> Tuple[str, str]:
        uploaded = None
        try:
            uploaded = client.files.upload(file=str(file_path))
            gen_cfg = build_generation_config("syllabus_parser", temperature=0.1)
            resp, used_model = generate_content_with_fallback(
                role="syllabus_parser",
                contents=[uploaded, _PDF_FILE_API_PROMPT],
                config=gen_cfg,
                client=client,
                api_key=bound_key,
                timeout_ms=60000,
            )
            extracted = (getattr(resp, "text", None) or "").strip()
            return extracted, used_model
        finally:
            if uploaded is not None and getattr(uploaded, "name", None):
                try:
                    client.files.delete(name=uploaded.name)
                except Exception as del_exc:
                    logger.warning("Không thể xóa tệp tạm trên Gemini File API (%s): %s", uploaded.name, str(del_exc))

    try:
        extracted, used_model = run_with_key_pool(
            _run_on_client,
            timeout_ms=60000,
            api_key=api_key,
            operation_name="pdf_file_api",
        )
        if not extracted:
            warnings.append(f"Gemini File API ({used_model}) trả về nội dung rỗng cho tệp PDF.")
        else:
            logger.info("Đã trích xuất PDF qua Gemini File API (%s): %d ký tự.", used_model, len(extracted))
        return extracted, warnings
    except Exception as exc:
        logger.warning("Gemini File API trích xuất PDF thất bại: %s", str(exc))
        return "", [f"Gemini File API không trích xuất được PDF: {str(exc)}"]


def extract_document_text(file_path: Path, extension: str) -> Tuple[str, List[str], bool]:
    """Hàm đồng bộ trích xuất văn bản từ DOCX hoặc PDF (dùng cho CLI/test đồng bộ)."""
    ext = extension.lower()
    if ext == ".docx":
        text, warnings = extract_text_from_docx(file_path)
        return text, warnings, False
    elif ext == ".pdf":
        return extract_text_from_pdf(file_path)
    else:
        return "", [f"Định dạng tệp không được hỗ trợ: {ext}"], False


async def extract_document_text_async(
    file_path: Path,
    extension: str,
    use_gemini_file_api: bool = True,
) -> Tuple[str, List[str], bool]:
    """Trích xuất văn bản bất đồng bộ (dùng asyncio.to_thread, không chặn event loop FastAPI)."""
    ext = extension.lower()
    if ext == ".docx":
        text, warnings = await asyncio.to_thread(extract_text_from_docx, file_path)
        return text, warnings, False

    if ext != ".pdf":
        return "", [f"Định dạng tệp không được hỗ trợ: {ext}"], False

    local_text, local_warnings, is_scanned = await asyncio.to_thread(extract_text_from_pdf, file_path)
    has_api_key = bool(resolve_api_key()) if use_gemini_file_api else False

    if has_api_key:
        gem_text, gem_warnings = await asyncio.to_thread(
            _extract_pdf_via_gemini_file_api_sync,
            file_path,
            None,
        )
        if gem_text and len(gem_text.strip()) >= 50:
            merged_warnings = list(gem_warnings)
            if is_scanned:
                merged_warnings.append("Tệp PDF là bản scan; đã được OCR bằng Gemini File API, vui lòng rà soát số liệu.")
            return gem_text, merged_warnings, is_scanned
        # Nếu File API thất bại nhưng local_text có lớp text đủ dùng (>= 100 ký tự), fallback về local_text
        if not is_scanned and len(local_text.strip()) >= 100:
            return local_text, local_warnings + gem_warnings, False
        # Nếu là bản scan hoặc file lỗi không có text layer và File API cũng rỗng/lỗi -> trả rỗng để báo 400 EMPTY_DOCUMENT_TEXT
        return "", local_warnings + gem_warnings, is_scanned

    # Không có API key / force_fallback=True
    if is_scanned or len(local_text.strip()) < 20:
        return "", local_warnings, is_scanned
    return local_text, local_warnings, False
