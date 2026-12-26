"""Post-export independent verifier for BM-01, Question DOCX, Metadata & QĐ-1059 Điều 24.2 (N13)."""

from pathlib import Path
import re
import tempfile
from typing import Any, Dict, List, Optional
import docx
from sqlalchemy.orm import Session

from app.core.errors import AQBBException
from app.core.logging import get_logger
from app.models.course import CourseModel
from app.models.matrix import ExamConfigModel, MatrixModel, ModuleModel
from app.models.question import QuestionModel
from app.schemas.acceptance import ExportVerifyResponse, N13CheckItem
from app.services.export.bm01_exporter import generate_bm01_docx
from app.services.export.metadata import AUTHOR_NAME
from app.services.export.question_docx_exporter import export_essay_docx, export_mcq_docx
from app.services.matrix.calculator import BLOOM_ORDER

logger = get_logger(__name__)

_MA_PATTERN = re.compile(r"^C\d+-[1-6]-\d{3,}$")


def _parse_int(val: str) -> Optional[int]:
    s = (val or "").strip()
    if re.fullmatch(r"\d+", s):
        return int(s)
    return None


def _parse_pct(val: str) -> Optional[float]:
    s = (val or "").strip().replace("%", "").replace(",", ".").strip()
    try:
        return float(s)
    except ValueError:
        return None


def _unique_row_cells(row) -> List[Any]:
    seen = set()
    res = []
    for c in row.cells:
        tid = id(c._tc)
        if tid not in seen:
            seen.add(tid)
            res.append(c)
    return res


def _check_docx_no_unrendered_jinja(doc: docx.Document) -> List[str]:
    issues: List[str] = []
    for idx, p in enumerate(doc.paragraphs):
        if "{{" in p.text or "{%" in p.text:
            issues.append(f"Đoạn P[{idx}] còn sót thẻ Jinja2 chưa render: '{p.text[:60]}'")
    for t_idx, tbl in enumerate(doc.tables):
        for r_idx, row in enumerate(tbl.rows):
            for c_idx, cell in enumerate(row.cells):
                if "{{" in cell.text or "{%" in cell.text:
                    issues.append(f"Bảng {t_idx} ({r_idx},{c_idx}) còn sót thẻ Jinja2 chưa render: '{cell.text[:60]}'")
    return issues


def _check_docx_metadata(doc: docx.Document, label: str) -> List[str]:
    errors: List[str] = []
    author = (doc.core_properties.author or "").strip()
    last_mod = (doc.core_properties.last_modified_by or "").strip()
    if author != AUTHOR_NAME:
        errors.append(f"{label}: core_properties.author là '{author}', kỳ vọng '{AUTHOR_NAME}'.")
    if last_mod != AUTHOR_NAME:
        errors.append(f"{label}: core_properties.last_modified_by là '{last_mod}', kỳ vọng '{AUTHOR_NAME}'.")
    return errors


def _verify_bm01_matrix_table(
    table,
    table_label: str,
    expected_module_count: int,
    expected_total: Optional[int] = None,
) -> tuple[List[str], str, str]:
    """Kiểm tra độc lập từng hàng, từng cột, tổng cộng và tổng 100.0% trong bảng ma trận BM-01."""
    errors: List[str] = []
    if len(table.rows) < 3:
        errors.append(f"{table_label}: thiếu dòng dữ liệu/tổng cộng ({len(table.rows)} dòng).")
        return errors, "", ""

    data_rows = table.rows[2:-1]
    if len(data_rows) != expected_module_count:
        errors.append(
            f"{table_label}: số dòng module thực tế ({len(data_rows)}) không khớp số module ({expected_module_count})."
        )

    col_sums = [0] * 6
    sum_row_totals = 0
    sum_pct = 0.0

    for idx, row in enumerate(data_rows, 1):
        u_cells = _unique_row_cells(row)
        if len(u_cells) < 10:
            errors.append(f"{table_label} dòng {idx}: số ô logic ({len(u_cells)}) < 10.")
            continue

        bloom_vals: List[int] = []
        for b_i in range(6):
            raw_b = u_cells[2 + b_i].text.strip()
            v = _parse_int(raw_b)
            if v is None:
                errors.append(f"{table_label} dòng {idx} cột Bloom {b_i + 1}: giá trị '{raw_b}' không phải số nguyên.")
                v = 0
            bloom_vals.append(v)
            col_sums[b_i] += v

        row_total_str = u_cells[8].text.strip()
        row_total = _parse_int(row_total_str)
        if row_total is None:
            errors.append(f"{table_label} dòng {idx}: cột Tổng '{row_total_str}' không phải số nguyên.")
            row_total = 0
        elif row_total != sum(bloom_vals):
            errors.append(
                f"{table_label} dòng {idx}: Tổng hàng ({row_total}) != tổng 6 mức Bloom ({sum(bloom_vals)})."
            )
        sum_row_totals += row_total

        pct_str = u_cells[9].text.strip()
        pct_val = _parse_pct(pct_str)
        if pct_val is None:
            errors.append(f"{table_label} dòng {idx}: tỉ lệ '{pct_str}' không hợp lệ.")
        else:
            sum_pct += pct_val

    # Hàng Tổng cộng (hàng cuối cùng)
    last_u = _unique_row_cells(table.rows[-1])
    if len(last_u) < 9:
        errors.append(f"{table_label} hàng Tổng cộng: cấu trúc ô không hợp lệ ({len(last_u)} < 9).")
        return errors, "", ""

    for b_i in range(6):
        tot_b_str = last_u[1 + b_i].text.strip()
        tot_b = _parse_int(tot_b_str)
        if tot_b is None:
            errors.append(f"{table_label} hàng Tổng cộng cột Bloom {b_i + 1}: '{tot_b_str}' không phải số nguyên.")
        elif tot_b != col_sums[b_i]:
            errors.append(
                f"{table_label} hàng Tổng cộng cột {BLOOM_ORDER[b_i]}: {tot_b} != tổng cột các dòng ({col_sums[b_i]})."
            )

    grand_tot_str = last_u[7].text.strip()
    grand_tot = _parse_int(grand_tot_str)
    grand_pct_str = last_u[8].text.strip()
    grand_pct = _parse_pct(grand_pct_str)

    if grand_tot is None:
        errors.append(f"{table_label} hàng Tổng cộng: tổng câu '{grand_tot_str}' không phải số nguyên.")
    else:
        if grand_tot != sum_row_totals:
            errors.append(
                f"{table_label} hàng Tổng cộng: tổng câu ({grand_tot}) != tổng các dòng ({sum_row_totals})."
            )
        if expected_total is not None and grand_tot != expected_total:
            errors.append(
                f"{table_label} hàng Tổng cộng: tổng câu ({grand_tot}) != số câu kỳ vọng ({expected_total})."
            )

    if grand_pct is None:
        errors.append(f"{table_label} hàng Tổng cộng: tỉ lệ '{grand_pct_str}' không hợp lệ.")
    elif grand_tot and grand_tot > 0:
        if abs(grand_pct - 100.0) > 0.1:
            errors.append(f"{table_label} hàng Tổng cộng: tổng tỉ lệ là {grand_pct}%, phải bằng 100.0%.")
        if data_rows and abs(sum_pct - 100.0) > 0.5:
            errors.append(f"{table_label}: tổng tỉ lệ các dòng module là {sum_pct:.1f}%, phải bằng 100.0%.")

    return errors, grand_tot_str, grand_pct_str


def verify_bm01_docx(
    file_path: str,
    expected_module_count: int,
    expected_total_questions: int,
    require_metadata: bool = True,
) -> Dict[str, Any]:
    """Hậu kiểm độc lập file Word BM-01: cấu trúc bảng, số module, tổng hàng/cột, 100.0%, không sót tag, metadata."""
    p = Path(file_path)
    if not p.exists():
        raise AQBBException(code="FILE_NOT_FOUND", message=f"Không tìm thấy file {file_path}")

    doc = docx.Document(file_path)

    if len(doc.tables) < 2:
        raise AQBBException(
            code="INVALID_BM01_TABLES",
            message=f"BM-01 phải có ít nhất 2 bảng ma trận (tìm thấy {len(doc.tables)}).",
        )

    tbl_exam = doc.tables[0]
    tbl_bank = doc.tables[1]

    if len(tbl_exam.columns) < 14:
        raise AQBBException(
            code="INVALID_COLUMNS",
            message=f"Bảng ma trận Mục 5 thiếu cột ({len(tbl_exam.columns)} < 14).",
        )

    errors: List[str] = []
    errors.extend(_check_docx_no_unrendered_jinja(doc))
    if require_metadata:
        errors.extend(_check_docx_metadata(doc, "BM-01"))

    exam_errs, exam_tot_str, exam_pct_str = _verify_bm01_matrix_table(
        tbl_exam, "Bảng Mục 5 (exam_matrix)", expected_module_count, expected_total=None
    )
    errors.extend(exam_errs)

    bank_errs, total_val_str, total_pct_str = _verify_bm01_matrix_table(
        tbl_bank, "Bảng Mục 6 (bank_actual)", expected_module_count, expected_total=expected_total_questions
    )
    errors.extend(bank_errs)

    return {
        "is_valid": len(errors) == 0,
        "tables_count": len(doc.tables),
        "exam_total_str": exam_tot_str,
        "exam_pct_str": exam_pct_str,
        "total_actual_str": total_val_str,
        "total_pct_str": total_pct_str,
        "errors": errors,
    }


def verify_mcq_docx(
    file_path: str,
    expected_count: int,
    require_empty_loai_cau: bool = False,
    require_metadata: bool = True,
) -> Dict[str, Any]:
    """Hậu kiểm cấu trúc file Word câu hỏi trắc nghiệm Mau_TracNghiem.docx (SPEC N14, N15, Q-001)."""
    p = Path(file_path)
    if not p.exists():
        raise AQBBException(code="FILE_NOT_FOUND", message=f"Không tìm thấy file {file_path}")

    doc = docx.Document(file_path)
    if not doc.tables:
        raise AQBBException(code="INVALID_MCQ_DOCX", message="File trắc nghiệm không chứa bảng dữ liệu.")

    tbl = doc.tables[0]
    data_rows = tbl.rows[1:]
    actual_count = len(data_rows)

    errors: List[str] = []
    if require_metadata:
        errors.extend(_check_docx_metadata(doc, "Mau_TracNghiem"))

    if actual_count != expected_count:
        errors.append(f"Số lượng dòng câu hỏi ({actual_count}) không khớp với số câu kỳ vọng ({expected_count}).")

    for idx, r in enumerate(data_rows, 1):
        cells = r.cells
        ma = cells[1].text.strip()
        noi_dung = cells[2].text.strip()
        dap_an = cells[3].text.strip()
        loai_cau = cells[4].text.strip() if len(cells) > 4 else ""
        co_dinh = cells[5].text.strip() if len(cells) > 5 else ""

        if not _MA_PATTERN.match(ma):
            errors.append(f"Dòng {idx}: Mã câu hỏi '{ma}' không đúng chuẩn C[m]-[bloom]-[seq].")
        if not ("A." in noi_dung and "B." in noi_dung and "C." in noi_dung and "D." in noi_dung):
            errors.append(f"Dòng {idx} ({ma}): Nội dung thiếu các phương án trắc nghiệm A, B, C, D.")
        if dap_an not in {"A", "B", "C", "D"}:
            errors.append(f"Dòng {idx} ({ma}): Đáp án '{dap_an}' không hợp lệ.")
        if require_empty_loai_cau and loai_cau != "":
            errors.append(f"Dòng {idx} ({ma}): Cột 'Loại câu' phải để trống mặc định theo Q-001 (đang là '{loai_cau}').")
        if co_dinh:
            tokens = [t.strip().upper() for t in co_dinh.split(",") if t.strip()]
            invalid_tokens = [t for t in tokens if t not in {"A", "B", "C", "D"}]
            if invalid_tokens:
                errors.append(f"Dòng {idx} ({ma}): Cột 'Cố định' chứa ký tự không hợp lệ {invalid_tokens}.")

    return {
        "is_valid": len(errors) == 0,
        "actual_count": actual_count,
        "errors": errors,
    }


def _parse_docx_score(score_text: str) -> float:
    """Chuyển chuỗi điểm '2,0 điểm' hoặc '1 điểm' sang float."""
    cleaned = (score_text or "").strip().replace(",", ".")
    m = re.search(r"(\d+(?:\.\d+)?)", cleaned)
    return float(m.group(1)) if m else 0.0


def verify_essay_docx(
    file_path: str,
    expected_count: int,
    require_metadata: bool = True,
) -> Dict[str, Any]:
    """Hậu kiểm cấu trúc file Word tự luận/vấn đáp Mau_TuLuan_VanDap.docx (SPEC N14, N16)."""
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

    errors: List[str] = []
    if require_metadata:
        errors.extend(_check_docx_metadata(doc, "Mau_TuLuan_VanDap"))

    actual_count = len(order)
    if actual_count != expected_count:
        errors.append(f"Số lượng câu hỏi tự luận/vấn đáp ({actual_count}) không khớp kỳ vọng ({expected_count}).")

    for ma in order:
        items = grouped[ma]
        if not _MA_PATTERN.match(ma):
            errors.append(f"Mã câu hỏi '{ma}' không đúng chuẩn C[m]-[bloom]-[seq].")
        if len(items) < 2:
            errors.append(f"Câu {ma}: phải có dòng đầu là đề bài và ít nhất 1 dòng sau là đáp án/hướng dẫn chấm.")
            continue
        q_score = items[0]["score"]
        ans_scores = [it["score"] for it in items[1:]]
        ans_sum = round(sum(ans_scores), 2)
        if q_score <= 0:
            errors.append(f"Câu {ma}: điểm đề bài không hợp lệ ({q_score}).")
        elif any(s <= 0 for s in ans_scores):
            errors.append(f"Câu {ma}: mọi ý hướng dẫn chấm phải có điểm > 0 (SPEC N16).")
        elif abs(q_score - ans_sum) > 0.05:
            errors.append(f"Câu {ma}: tổng điểm các dòng đáp án ({ans_sum}) không khớp điểm đề bài ({q_score}).")

    return {
        "is_valid": len(errors) == 0,
        "actual_count": actual_count,
        "errors": errors,
    }


def verify_course_export_readiness(course_id: int, db: Session) -> ExportVerifyResponse:
    """Hậu kiểm toàn diện sẵn sàng phát hành theo QĐ-1059 Điều 24.2 (N13) và các file DOCX xuất thử."""
    course = db.query(CourseModel).filter_by(id=course_id).first()
    if not course:
        raise AQBBException(code="NOT_FOUND", message=f"Không tìm thấy học phần {course_id}", status_code=404)

    config = db.query(ExamConfigModel).filter_by(course_id=course_id).first()
    exam_mat = db.query(MatrixModel).filter_by(course_id=course_id, matrix_type="exam_matrix").first()
    bank_mat = db.query(MatrixModel).filter_by(course_id=course_id, matrix_type="bank_matrix").first()
    mod_count = db.query(ModuleModel).filter_by(course_id=course_id).count()
    approved_qs = (
        db.query(QuestionModel)
        .filter_by(course_id=course_id, status="approved")
        .order_by(QuestionModel.ma.asc())
        .all()
    )

    mcq_qs = [q for q in approved_qs if q.loai == "trac_nghiem"]
    essay_qs = [q for q in approved_qs if q.loai in {"tu_luan", "van_dap"}]

    n13_checks: List[N13CheckItem] = []
    missing_items: List[str] = []

    # 1. N13_QUESTIONS: Có câu hỏi đã duyệt
    has_questions = len(approved_qs) > 0
    n13_checks.append(N13CheckItem(
        code="N13_QUESTIONS",
        label="Ngân hàng có câu hỏi đã duyệt (approved)",
        passed=has_questions,
        detail=f"Hiện có {len(approved_qs)} câu đã duyệt." if has_questions else "Chưa có câu hỏi ở trạng thái approved.",
    ))
    if not has_questions:
        missing_items.append("Chưa có câu hỏi nào ở trạng thái đã duyệt (approved).")

    # 2. N13_MATRIX: Cấu trúc đề & ma trận ngân hàng
    matrix_ok = bool(exam_mat and exam_mat.rows and exam_mat.tong_cau > 0)
    n13_checks.append(N13CheckItem(
        code="N13_MATRIX",
        label="Ma trận cấu trúc đề thi (exam_matrix) & ngân hàng",
        passed=matrix_ok,
        detail=(
            f"Ma trận đề {exam_mat.tong_cau} câu, ngân hàng {bank_mat.tong_cau if bank_mat else 0} câu."
            if matrix_ok
            else "Thiếu ma trận cấu trúc đề thi hợp lệ."
        ),
    ))
    if not matrix_ok:
        missing_items.append("Chưa có ma trận cấu trúc đề thi (exam_matrix).")

    # 3. N13_DURATION: Thời gian làm bài theo Điều 10
    duration_ok = False
    duration_detail = "Chưa cấu hình thời gian làm bài."
    if config:
        if config.hinh_thuc == "van_dap":
            vd = config.van_dap or {}
            if vd.get("chuan_bi_phut") and vd.get("tra_loi_phut"):
                duration_ok = True
                duration_detail = f"Vấn đáp: {vd['chuan_bi_phut']}p chuẩn bị, {vd['tra_loi_phut']}p trả lời."
        elif config.thoi_gian_lam_bai_phut and config.thoi_gian_lam_bai_phut > 0:
            duration_ok = True
            duration_detail = f"{config.thoi_gian_lam_bai_phut} phút ({config.hinh_thuc})."
    n13_checks.append(N13CheckItem(
        code="N13_DURATION",
        label="Thời gian làm bài thi (Điều 10 QĐ-1059)",
        passed=duration_ok,
        detail=duration_detail,
    ))
    if not duration_ok:
        missing_items.append("Chưa cấu hình thời gian làm bài hợp lệ theo Điều 10.")

    # 4. N13_ANSWERS: Đáp án chi tiết cho mọi câu hỏi
    missing_answers: List[str] = []
    for q in approved_qs:
        if q.loai == "trac_nghiem":
            if (q.dap_an_dung or "").strip().upper() not in {"A", "B", "C", "D"}:
                missing_answers.append(q.ma)
        else:
            has_rubric = bool(q.huong_dan_cham) or bool(q.giai_thich and q.giai_thich.strip())
            if not has_rubric:
                missing_answers.append(q.ma)
    answers_ok = has_questions and len(missing_answers) == 0
    n13_checks.append(N13CheckItem(
        code="N13_ANSWERS",
        label="Đáp án / hướng dẫn chấm chi tiết từng câu",
        passed=answers_ok,
        detail=(
            "Đủ đáp án/hướng dẫn chấm cho 100% câu hỏi."
            if answers_ok
            else ("Chưa có câu hỏi." if not has_questions else f"Thiếu đáp án ở các câu: {', '.join(missing_answers[:5])}")
        ),
    ))
    if not answers_ok and has_questions:
        missing_items.append(f"Thiếu đáp án chi tiết ở câu: {', '.join(missing_answers[:5])}")

    # 5. N13_RUBRIC_SCORE: Thang điểm rõ ràng từng câu (N16)
    rubric_errors: List[str] = []
    if not config or float(config.thang_diem or 0) <= 0:
        rubric_errors.append("Chưa thiết lập thang điểm đề thi.")
    for q in essay_qs:
        q_diem = float(q.diem or 0)
        if q_diem <= 0:
            rubric_errors.append(f"{q.ma}: thiếu điểm câu.")
        elif q.huong_dan_cham:
            parts = [float(it.get("diem", 0) or 0) for it in q.huong_dan_cham]
            if any(s <= 0 for s in parts) or abs(sum(parts) - q_diem) > 0.05:
                rubric_errors.append(f"{q.ma}: tổng điểm hướng dẫn chấm ({sum(parts)}) != điểm câu ({q_diem}).")
        else:
            rubric_errors.append(f"{q.ma}: thiếu hướng dẫn chấm thành phần.")
    rubric_ok = has_questions and len(rubric_errors) == 0
    n13_checks.append(N13CheckItem(
        code="N13_RUBRIC_SCORE",
        label="Thang điểm rõ ràng cho từng câu hỏi (N16)",
        passed=rubric_ok,
        detail="Thang điểm hợp lệ." if rubric_ok else "; ".join(rubric_errors[:3]) or "Chưa có câu hỏi.",
    ))
    if not rubric_ok and rubric_errors:
        missing_items.extend(rubric_errors[:3])

    # 6. N13_ALLOWED_MATERIALS: Thông tin tài liệu được/không được sử dụng (Điều 24.2)
    materials_info = (config.tai_lieu_duoc_su_dung or "").strip() if config else ""
    materials_ok = bool(materials_info)
    n13_checks.append(N13CheckItem(
        code="N13_ALLOWED_MATERIALS",
        label="Thông tin tài liệu được hoặc không được sử dụng (Điều 24.2)",
        passed=materials_ok,
        detail=materials_info if materials_ok else "Chưa ghi rõ quy định sử dụng tài liệu thi.",
    ))
    if not materials_ok:
        missing_items.append("Thiếu thông tin tài liệu được hoặc không được sử dụng (tai_lieu_duoc_su_dung).")

    # 7. Xuất thử & hậu kiểm DOCX (BM-01 + MCQ + Essay)
    bm01_verification: Dict[str, Any] = {"is_valid": False, "errors": ["Chưa kiểm tra BM-01."]}
    questions_verification: Dict[str, Any] = {"is_valid": has_questions, "mcq": None, "essay": None, "errors": []}

    with tempfile.TemporaryDirectory() as td:
        td_path = Path(td)
        if exam_mat:
            bm01_tmp = str(td_path / "verify_bm01.docx")
            generate_bm01_docx(course_id, db, output_path=bm01_tmp)
            bm01_verification = verify_bm01_docx(
                bm01_tmp,
                expected_module_count=mod_count,
                expected_total_questions=len(approved_qs),
                require_metadata=True,
            )
        else:
            bm01_verification = {
                "is_valid": False,
                "tables_count": 0,
                "total_actual_str": "0",
                "total_pct_str": "0.0%",
                "errors": ["Chưa có ma trận cấu trúc đề thi (exam_matrix) để xuất BM-01."],
            }

        if mcq_qs:
            mcq_tmp = str(td_path / "verify_mcq.docx")
            export_mcq_docx(course_id, mcq_qs, output_path=mcq_tmp)
            # Kiểm tra chuẩn mặc định Q-001 nếu tất cả câu đều chưa nhập loai_cau
            all_unset_loai = all(not (isinstance(q.loai_cau, str) and q.loai_cau.strip()) for q in mcq_qs)
            mcq_check = verify_mcq_docx(
                mcq_tmp,
                expected_count=len(mcq_qs),
                require_empty_loai_cau=all_unset_loai,
                require_metadata=True,
            )
            questions_verification["mcq"] = mcq_check
            if not mcq_check["is_valid"]:
                questions_verification["is_valid"] = False
                questions_verification["errors"].extend(mcq_check["errors"])

        if essay_qs:
            essay_tmp = str(td_path / "verify_essay.docx")
            export_essay_docx(course_id, essay_qs, output_path=essay_tmp)
            essay_check = verify_essay_docx(essay_tmp, expected_count=len(essay_qs), require_metadata=True)
            questions_verification["essay"] = essay_check
            if not essay_check["is_valid"]:
                questions_verification["is_valid"] = False
                questions_verification["errors"].extend(essay_check["errors"])

    docx_ok = bool(bm01_verification.get("is_valid")) and bool(questions_verification.get("is_valid"))
    n13_checks.append(N13CheckItem(
        code="N13_DOCX_INTEGRITY",
        label="Hậu kiểm cấu trúc, tổng 100.0% và metadata biểu mẫu Word",
        passed=docx_ok,
        detail="Tất cả file Word hợp lệ." if docx_ok else "; ".join(
            (bm01_verification.get("errors") or []) + (questions_verification.get("errors") or [])
        ),
    ))
    if not docx_ok:
        for err in (bm01_verification.get("errors") or []) + (questions_verification.get("errors") or []):
            if err not in missing_items:
                missing_items.append(err)

    is_ready = all(c.passed for c in n13_checks)

    return ExportVerifyResponse(
        is_ready_for_release=is_ready,
        n13_checks=n13_checks,
        bm01_verification=bm01_verification,
        questions_verification=questions_verification,
        missing_items=missing_items,
    )
