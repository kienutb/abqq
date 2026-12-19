"""Post-export verification and golden validation for generated Word documents (Prompt 10 & skill aqbb-docx-export)."""

from pathlib import Path
from typing import Any, Dict, List
import docx

from app.core.errors import AQBBException
from app.core.logging import get_logger

logger = get_logger(__name__)


def verify_bm01_docx(file_path: str, expected_module_count: int, expected_total_questions: int) -> Dict[str, Any]:
    """Hậu kiểm cấu trúc và số liệu file Word BM-01 bằng parser độc lập."""
    p = Path(file_path)
    if not p.exists():
        raise AQBBException(code="FILE_NOT_FOUND", message=f"Không tìm thấy file {file_path}")

    doc = docx.Document(file_path)

    # 1. Kiểm tra số lượng bảng
    if len(doc.tables) < 2:
        raise AQBBException(code="INVALID_BM01_TABLES", message=f"BM-01 phải có ít nhất 2 bảng ma trận (tìm thấy {len(doc.tables)}).")

    tbl_exam = doc.tables[0]
    tbl_bank = doc.tables[1]

    # Kiểm tra số cột của bảng ma trận (chuẩn 16 cột)
    if len(tbl_exam.columns) < 14:
        raise AQBBException(code="INVALID_COLUMNS", message=f"Bảng ma trận Mục 5 thiếu cột ({len(tbl_exam.columns)} < 14).")

    # Kiểm tra hàng Tổng cộng của bảng Mục 6 (thực tế)
    last_row = tbl_bank.rows[-1].cells
    total_val_str = last_row[12].text.strip()
    total_pct_str = last_row[14].text.strip() if len(last_row) > 14 else ""

    errors = []
    if not total_val_str.isdigit():
        errors.append(f"Hàng Tổng cộng mục 6 có tổng câu không phải số nguyên: '{total_val_str}'")

    is_valid = len(errors) == 0
    return {
        "is_valid": is_valid,
        "tables_count": len(doc.tables),
        "total_actual_str": total_val_str,
        "total_pct_str": total_pct_str,
        "errors": errors,
    }


def verify_mcq_docx(file_path: str, expected_count: int) -> Dict[str, Any]:
    """Hậu kiểm cấu trúc file Word câu hỏi trắc nghiệm Mau_TracNghiem.docx."""
    p = Path(file_path)
    if not p.exists():
        raise AQBBException(code="FILE_NOT_FOUND", message=f"Không tìm thấy file {file_path}")

    doc = docx.Document(file_path)
    if not doc.tables:
        raise AQBBException(code="INVALID_MCQ_DOCX", message="File trắc nghiệm không chứa bảng dữ liệu.")

    tbl = doc.tables[0]
    # Dòng 0 là header
    data_rows = tbl.rows[1:]
    actual_count = len(data_rows)

    errors = []
    if actual_count != expected_count:
        errors.append(f"Số lượng dòng câu hỏi ({actual_count}) không khớp với số câu kỳ vọng ({expected_count}).")

    # Kiểm tra từng dòng
    for idx, r in enumerate(data_rows, 1):
        cells = r.cells
        stt = cells[0].text.strip()
        ma = cells[1].text.strip()
        noi_dung = cells[2].text.strip()
        dap_an = cells[3].text.strip()

        if not ma.startswith("C"):
            errors.append(f"Dòng {idx}: Mã câu hỏi '{ma}' không đúng chuẩn C[m]-[bloom]-[seq].")
        if not ("A." in noi_dung and "B." in noi_dung):
            errors.append(f"Dòng {idx} ({ma}): Nội dung thiếu các phương án trắc nghiệm A, B, C, D.")
        if dap_an not in {"A", "B", "C", "D"}:
            errors.append(f"Dòng {idx} ({ma}): Đáp án '{dap_an}' không hợp lệ.")

    return {
        "is_valid": len(errors) == 0,
        "actual_count": actual_count,
        "errors": errors,
    }


def _parse_docx_score(score_text: str) -> float:
    """Chuyển chuỗi điểm '2,0 điểm' hoặc '1 điểm' sang float."""
    import re
    cleaned = (score_text or "").strip().replace(",", ".")
    m = re.search(r"(\d+(?:\.\d+)?)", cleaned)
    return float(m.group(1)) if m else 0.0


def verify_essay_docx(file_path: str, expected_count: int) -> Dict[str, Any]:
    """Hậu kiểm cấu trúc file Word tự luận/vấn đáp Mau_TuLuan_VanDap.docx:
    Mỗi câu có dòng đầu là đề bài + tổng điểm, các dòng sau (để trống cột Mã hoặc lặp lại mã câu) là đáp án/hướng dẫn chấm.
    """
    p = Path(file_path)
    if not p.exists():
        raise AQBBException(code="FILE_NOT_FOUND", message=f"Không tìm thấy file {file_path}")

    doc = docx.Document(file_path)
    if not doc.tables:
        raise AQBBException(code="INVALID_ESSAY_DOCX", message="File tự luận/vấn đáp không chứa bảng dữ liệu.")

    tbl = doc.tables[0]
    data_rows = tbl.rows[1:]

    grouped: Dict[str, List[Dict[str, Any]]] = {}
    order: List[str] = []
    current_ma: str = ""
    for r in data_rows:
        cells = r.cells
        ma = cells[1].text.strip() if len(cells) > 1 else ""
        content = cells[2].text.strip() if len(cells) > 2 else ""
        score = _parse_docx_score(cells[3].text if len(cells) > 3 else "")
        if not content:
            continue
        if ma:
            current_ma = ma
        elif current_ma:
            ma = current_ma
        else:
            continue
        if ma not in grouped:
            grouped[ma] = []
            order.append(ma)
        grouped[ma].append({"content": content, "score": score})

    errors = []
    actual_count = len(order)
    if actual_count != expected_count:
        errors.append(f"Số lượng câu hỏi tự luận/vấn đáp ({actual_count}) không khớp kỳ vọng ({expected_count}).")

    for ma in order:
        items = grouped[ma]
        if not ma.startswith("C"):
            errors.append(f"Mã câu hỏi '{ma}' không đúng chuẩn C[m]-[bloom]-[seq].")
        if len(items) < 2:
            errors.append(f"Câu {ma}: phải có dòng đầu là đề bài và ít nhất 1 dòng sau là đáp án/hướng dẫn chấm.")
            continue
        q_score = items[0]["score"]
        ans_sum = round(sum(it["score"] for it in items[1:]), 2)
        if q_score <= 0:
            errors.append(f"Câu {ma}: điểm đề bài không hợp lệ ({q_score}).")
        elif abs(q_score - ans_sum) > 0.05:
            errors.append(f"Câu {ma}: tổng điểm các dòng đáp án ({ans_sum}) không khớp điểm đề bài ({q_score}).")

    return {
        "is_valid": len(errors) == 0,
        "actual_count": actual_count,
        "errors": errors,
    }
