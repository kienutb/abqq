"""Exporter for Question list Word documents (Prompt 10, SPEC N10, N14, N15, N16, Q-001)."""

import re
from pathlib import Path
from typing import List, Optional
import zipfile
import docx
from sqlalchemy.orm import Session

from app.core.config import get_app_config, get_settings
from app.core.errors import AQBBException, EntityNotFoundException
from app.core.logging import get_logger
from app.models.course import CourseModel
from app.models.question import QuestionModel
from app.services.export.metadata import apply_docx_metadata, get_bank_export_dir, resolve_template_path

logger = get_logger(__name__)
settings = get_settings()

TEMPLATE_MCQ_FILENAME = "Mau_TracNghiem.docx"
TEMPLATE_ESSAY_FILENAME = "Mau_TuLuan_VanDap.docx"


def _get_default_mcq_loai_cau() -> str:
    """Lấy giá trị mặc định cột 'Loại câu' từ config/qd1059.yaml (Q-001: mặc định rỗng '')."""
    try:
        qd = get_app_config().qd1059 or {}
        val = qd.get("export", {}).get("default_mcq_loai_cau", "")
        return "" if val is None else str(val)
    except Exception:
        return ""


def _clear_template_data_rows(table) -> None:
    """Xóa các dòng dữ liệu minh họa trong bảng mẫu (giữ lại dòng tiêu đề 0)."""
    for row in table.rows[1:]:
        tr = row._tr
        tr.getparent().remove(tr)


def _format_vn_score(val: float, force_decimal: bool = True) -> str:
    """Định dạng điểm theo chuẩn tiếng Việt trong mẫu (vd: '2,0 điểm' hoặc '1 điểm')."""
    rounded = round(float(val), 2)
    if not force_decimal and abs(rounded - round(rounded)) < 0.001:
        return f"{int(round(rounded))} điểm"
    if abs(rounded - round(rounded, 1)) < 0.001:
        return f"{rounded:.1f} điểm".replace(".", ",")
    return f"{rounded:.2f} điểm".rstrip("0").rstrip(".").replace(".", ",")


def _populate_mcq_table_rows(
    table,
    questions: List[QuestionModel],
    include_explanation: bool = False,
) -> None:
    """Điền danh sách câu hỏi trắc nghiệm vào bảng theo mẫu Mau_TracNghiem.docx (SPEC N15 & Q-001)."""
    _clear_template_data_rows(table)
    default_loai_cau = _get_default_mcq_loai_cau()

    for idx, q in enumerate(questions, 1):
        row = table.add_row()
        cells = row.cells

        cells[0].text = str(idx)
        cells[1].text = q.ma

        options_text = ""
        if q.phuong_an:
            if isinstance(q.phuong_an, list):
                formatted_opts = []
                for opt in q.phuong_an:
                    if isinstance(opt, dict):
                        formatted_opts.append(f"{opt.get('key', '')}. {opt.get('text', '')}")
                    else:
                        formatted_opts.append(str(opt))
                options_text = "\n" + "\n".join(formatted_opts)
            elif isinstance(q.phuong_an, dict):
                options_text = "\n" + "\n".join(f"{k}. {v}" for k, v in q.phuong_an.items())
        cells[2].text = f"{q.noi_dung}{options_text}"
        answer_text = q.dap_an_dung or ""
        if include_explanation and isinstance(q.giai_thich, str) and q.giai_thich.strip():
            answer_text = f"{answer_text}\nGiải thích: {q.giai_thich.strip()}".strip()
        cells[3].text = answer_text
        # Q-001: cột 'Loại câu' mặc định trống "" (chỉ điền khi người dùng nhập tường minh)
        cells[4].text = q.loai_cau.strip() if isinstance(q.loai_cau, str) and q.loai_cau.strip() else default_loai_cau
        cells[5].text = ", ".join(q.co_dinh) if q.co_dinh else ""


def _populate_essay_table_rows(table, questions: List[QuestionModel]) -> None:
    """Điền danh sách câu tự luận/vấn đáp vào bảng đúng mẫu Mau_TuLuan_VanDap.docx:
    Mỗi câu có dòng đầu là đề bài (câu hỏi) + tổng điểm, các dòng sau (để trống cột Mã câu) là HƯỚNG DẪN CHẤM và từng ý điểm.
    """
    _clear_template_data_rows(table)
    has_stt_header = bool(table.rows and len(table.rows[0].cells) > 0 and "stt" in table.rows[0].cells[0].text.lower())

    for idx, q in enumerate(questions, 1):
        diem_val = float(q.diem or 2.0)

        # 1. Dòng đầu của câu hỏi: ĐỀ BÀI (câu hỏi) + tổng điểm
        row_q = table.add_row()
        q_cells = row_q.cells
        if len(q_cells) > 0:
            q_cells[0].text = str(idx) if has_stt_header else ""
        if len(q_cells) > 1:
            q_cells[1].text = q.ma
        if len(q_cells) > 2:
            q_cells[2].text = (q.noi_dung or "").strip()
        if len(q_cells) > 3:
            q_cells[3].text = _format_vn_score(diem_val, force_decimal=True)

        # 2. Các dòng sau: ĐÁP ÁN / HƯỚNG DẪN CHẤM (để trống cột Mã câu hỏi theo mẫu Word)
        if q.huong_dan_cham:
            for r_idx, r in enumerate(q.huong_dan_cham, 1):
                row_ans = table.add_row()
                a_cells = row_ans.cells
                y_num = r.get("y", r_idx)
                y_text = str(r.get("noi_dung", "")).strip()
                y_diem = float(r.get("diem", 0.0) or 0.0)
                y_diem_str = _format_vn_score(y_diem, force_decimal=True)

                item_line = y_text if re.match(r"^\d+[\.\)]\s+", y_text) else f"{y_num}. {y_text}"
                if r_idx == 1 and not y_text.upper().startswith(("HƯỚNG DẪN CHẤM", "HUONG DAN CHAM")):
                    ans_content = f"HƯỚNG DẪN CHẤM\n{item_line}"
                else:
                    ans_content = item_line

                if len(a_cells) > 0:
                    a_cells[0].text = ""
                if len(a_cells) > 1:
                    a_cells[1].text = ""
                if len(a_cells) > 2:
                    a_cells[2].text = ans_content
                if len(a_cells) > 3:
                    a_cells[3].text = y_diem_str
        elif q.giai_thich and q.giai_thich.strip():
            g_text = q.giai_thich.strip()
            ans_content = g_text if g_text.upper().startswith(("HƯỚNG DẪN CHẤM", "HUONG DAN CHAM")) else f"HƯỚNG DẪN CHẤM\n{g_text}"
            row_ans = table.add_row()
            a_cells = row_ans.cells
            if len(a_cells) > 0:
                a_cells[0].text = ""
            if len(a_cells) > 1:
                a_cells[1].text = ""
            if len(a_cells) > 2:
                a_cells[2].text = ans_content
            if len(a_cells) > 3:
                a_cells[3].text = _format_vn_score(diem_val, force_decimal=True)


def export_mcq_docx(
    course_id: int,
    questions: List[QuestionModel],
    output_path: Optional[str] = None,
    include_explanation: bool = False,
) -> str:
    """Xuất danh sách câu hỏi trắc nghiệm theo mẫu Mau_TracNghiem.docx (SPEC N15 & Q-001)."""
    course = questions[0].course if questions else None
    course_code = course.ma_hoc_phan if course else f"HP_{course_id}"

    template_path = resolve_template_path(TEMPLATE_MCQ_FILENAME)
    if not template_path.exists():
        raise AQBBException(code="TEMPLATE_NOT_FOUND", message=f"Không tìm thấy mẫu trắc nghiệm tại {template_path}")

    doc = docx.Document(str(template_path))
    if not doc.tables:
        raise AQBBException(code="INVALID_TEMPLATE", message="Mẫu trắc nghiệm không chứa bảng dữ liệu.")

    _populate_mcq_table_rows(doc.tables[0], questions, include_explanation=include_explanation)

    if not output_path:
        out_dir = get_bank_export_dir(settings.DATA_DIR, course_id, course_code)
        output_path = str(out_dir / f"Mau_TracNghiem_{course_code}.docx")

    doc.save(output_path)
    apply_docx_metadata(output_path)
    logger.info("Đã xuất file Word câu hỏi trắc nghiệm thành công: %s (%d câu)", output_path, len(questions))
    return output_path


def export_essay_docx(
    course_id: int,
    questions: List[QuestionModel],
    output_path: Optional[str] = None,
) -> str:
    """Xuất danh sách câu hỏi tự luận/vấn đáp theo mẫu Mau_TuLuan_VanDap.docx (SPEC N16)."""
    course = questions[0].course if questions else None
    course_code = course.ma_hoc_phan if course else f"HP_{course_id}"

    template_path = resolve_template_path(TEMPLATE_ESSAY_FILENAME)
    if not template_path.exists():
        raise AQBBException(code="TEMPLATE_NOT_FOUND", message=f"Không tìm thấy mẫu tự luận tại {template_path}")

    doc = docx.Document(str(template_path))
    if not doc.tables:
        raise AQBBException(code="INVALID_TEMPLATE", message="Mẫu tự luận không chứa bảng dữ liệu.")

    _populate_essay_table_rows(doc.tables[0], questions)

    if not output_path:
        out_dir = get_bank_export_dir(settings.DATA_DIR, course_id, course_code)
        output_path = str(out_dir / f"Mau_TuLuan_{course_code}.docx")

    doc.save(output_path)
    apply_docx_metadata(output_path)
    logger.info("Đã xuất file Word câu hỏi tự luận/vấn đáp thành công: %s (%d câu)", output_path, len(questions))
    return output_path


BLOOM_VN_INFO = {
    "nho": ("Nhớ", 1),
    "hieu": ("Hiểu", 2),
    "van_dung": ("Vận dụng", 3),
    "phan_tich": ("Phân tích", 4),
    "danh_gia": ("Đánh giá", 5),
    "sang_tao": ("Sáng tạo", 6),
}


def _export_single_type_module_bloom_docx(
    course_id: int,
    module_id: str,
    bloom_level: str,
    questions: List[QuestionModel],
    is_essay: bool,
    output_path: str,
    module_name: str,
    course_name: str,
    course_code: str,
) -> str:
    bloom_vn, bloom_num = BLOOM_VN_INFO.get(bloom_level, (bloom_level, ""))
    template_path = resolve_template_path(TEMPLATE_ESSAY_FILENAME if is_essay else TEMPLATE_MCQ_FILENAME)
    if not template_path.exists():
        raise AQBBException(code="TEMPLATE_NOT_FOUND", message=f"Không tìm thấy file mẫu tại {template_path}")

    doc = docx.Document(str(template_path))
    if not doc.tables:
        raise AQBBException(code="INVALID_TEMPLATE", message="File mẫu Word không chứa bảng dữ liệu.")

    table = doc.tables[0]

    p_top = doc.paragraphs[0].insert_paragraph_before()
    r_top = p_top.add_run("BỘ CÂU HỎI THI THEO MODULE VÀ MỨC ĐỘ BLOOM\n")
    r_top.bold = True
    r_top.font.size = docx.shared.Pt(14)
    r_top.font.color.rgb = docx.shared.RGBColor(40, 53, 147)

    p_meta = doc.paragraphs[1].insert_paragraph_before()
    p_meta.add_run("Học phần: ").bold = True
    p_meta.add_run(f"{course_name} (Mã HP: {course_code})\n")
    p_meta.add_run("Module/Chương: ").bold = True
    p_meta.add_run(f"{module_id} — {module_name}\n")
    p_meta.add_run("Mức độ nhận thức (Bloom): ").bold = True
    p_meta.add_run(f"Mức {bloom_num} — {bloom_vn}\n")
    p_meta.add_run("Số lượng câu hỏi: ").bold = True
    p_meta.add_run(f"{len(questions)} câu\n")

    if is_essay:
        _populate_essay_table_rows(table, questions)
    else:
        _populate_mcq_table_rows(table, questions)

    Path(output_path).parent.mkdir(parents=True, exist_ok=True)
    doc.save(output_path)
    apply_docx_metadata(output_path)
    return output_path


def export_module_bloom_docx(
    course_id: int,
    module_id: str,
    bloom_level: str,
    questions: List[QuestionModel],
    output_path: Optional[str] = None,
    module_name: Optional[str] = None,
    course_name: Optional[str] = None,
    course_code: Optional[str] = None,
) -> str:
    """Xuất danh sách câu hỏi của một Module cụ thể theo từng mức Bloom.
    Nếu có cả trắc nghiệm và tự luận/vấn đáp (tn_ket_hop_tl), tách thành 2 file Word trong ZIP.
    """
    if not questions:
        raise AQBBException(
            code="NO_QUESTIONS_IN_CELL",
            message=f"Không có câu hỏi nào thuộc Module {module_id} ở mức Bloom '{bloom_level}' để xuất file Word.",
        )

    first_q = questions[0]
    course = first_q.course
    c_code = course_code or (course.ma_hoc_phan if course else f"HP_{course_id}")
    c_name = course_name or (course.ten_hoc_phan if course else "")

    _, bloom_num = BLOOM_VN_INFO.get(bloom_level, (bloom_level, ""))
    m_name = module_name or f"Module {module_id}"

    mcq_qs = [q for q in questions if q.loai == "trac_nghiem"]
    essay_qs = [q for q in questions if q.loai in {"tu_luan", "van_dap"}]

    out_dir = get_bank_export_dir(settings.DATA_DIR, course_id, c_code) / "by_module_bloom"
    out_dir.mkdir(parents=True, exist_ok=True)
    safe_bloom = bloom_level.lower()

    if mcq_qs and essay_qs and not output_path:
        mcq_name = f"{c_code}_{module_id}_Muc{bloom_num}_{safe_bloom}_TracNghiem.docx"
        essay_name = f"{c_code}_{module_id}_Muc{bloom_num}_{safe_bloom}_TuLuan.docx"
        mcq_path = _export_single_type_module_bloom_docx(
            course_id, module_id, bloom_level, mcq_qs, False, str(out_dir / mcq_name), m_name, c_name, c_code
        )
        essay_path = _export_single_type_module_bloom_docx(
            course_id, module_id, bloom_level, essay_qs, True, str(out_dir / essay_name), m_name, c_name, c_code
        )
        zip_path = str(out_dir / f"{c_code}_{module_id}_Muc{bloom_num}_{safe_bloom}.zip")
        with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as zf:
            zf.write(mcq_path, arcname=mcq_name)
            zf.write(essay_path, arcname=essay_name)
        return zip_path

    is_essay = bool(essay_qs and not mcq_qs)
    target_qs = essay_qs if is_essay else (mcq_qs or questions)
    if not output_path:
        output_path = str(out_dir / f"{c_code}_{module_id}_Muc{bloom_num}_{safe_bloom}.docx")

    _export_single_type_module_bloom_docx(
        course_id, module_id, bloom_level, target_qs, is_essay, output_path, m_name, c_name, c_code
    )
    logger.info("Đã xuất file Word Module-Bloom: %s (%d câu)", output_path, len(target_qs))
    return output_path


def export_all_modules_bloom_zip(
    course_id: int,
    db: Session,
    only_approved: bool = True,
    output_path: Optional[str] = None,
) -> str:
    """Tạo và đóng gói tất cả các file Word theo từng Module và từng mức độ Bloom thành 1 file ZIP."""
    from app.models.matrix import ModuleModel
    from app.services.matrix.calculator import BLOOM_ORDER

    course = db.query(CourseModel).filter_by(id=course_id).first()
    if not course:
        raise EntityNotFoundException("Học phần", str(course_id))

    c_code = course.ma_hoc_phan
    out_dir = get_bank_export_dir(settings.DATA_DIR, course.id, c_code)
    temp_docs_dir = out_dir / "by_module_bloom"
    temp_docs_dir.mkdir(parents=True, exist_ok=True)

    modules = db.query(ModuleModel).filter_by(course_id=course_id).order_by(ModuleModel.module_code.asc()).all()

    generated_files = []

    for m in modules:
        m_code = m.module_code
        m_name = m.ten
        safe_m_name = re.sub(r'[\\/*?:"<>|]', "", m_name).replace(" ", "_")

        for b in BLOOM_ORDER:
            q_query = db.query(QuestionModel).filter_by(
                course_id=course_id,
                module_id=m_code,
                bloom=b,
            )
            if only_approved:
                q_query = q_query.filter_by(status="approved")
            else:
                q_query = q_query.filter(QuestionModel.status != "archived")

            questions = q_query.order_by(QuestionModel.ma.asc(), QuestionModel.id.asc()).all()
            if not questions:
                continue

            _, bloom_num = BLOOM_VN_INFO.get(b, (b, 1))
            mcq_qs = [q for q in questions if q.loai == "trac_nghiem"]
            essay_qs = [q for q in questions if q.loai in {"tu_luan", "van_dap"}]

            if mcq_qs and essay_qs:
                mcq_name = f"{c_code}_{m_code}_Muc{bloom_num}_{b}_TracNghiem.docx"
                essay_name = f"{c_code}_{m_code}_Muc{bloom_num}_{b}_TuLuan.docx"
                mcq_path = _export_single_type_module_bloom_docx(
                    course_id, m_code, b, mcq_qs, False, str(temp_docs_dir / mcq_name), m_name, course.ten_hoc_phan, c_code
                )
                essay_path = _export_single_type_module_bloom_docx(
                    course_id, m_code, b, essay_qs, True, str(temp_docs_dir / essay_name), m_name, course.ten_hoc_phan, c_code
                )
                generated_files.append((mcq_path, f"Module_{m_code}_{safe_m_name}/{mcq_name}"))
                generated_files.append((essay_path, f"Module_{m_code}_{safe_m_name}/{essay_name}"))
            else:
                filename = f"{c_code}_{m_code}_Muc{bloom_num}_{b}.docx"
                file_path = str(temp_docs_dir / filename)
                export_module_bloom_docx(
                    course_id=course_id,
                    module_id=m_code,
                    bloom_level=b,
                    questions=questions,
                    output_path=file_path,
                    module_name=m_name,
                    course_name=course.ten_hoc_phan,
                    course_code=c_code,
                )
                arcname = f"Module_{m_code}_{safe_m_name}/{filename}"
                generated_files.append((file_path, arcname))

    if not generated_files:
        raise AQBBException(
            code="NO_QUESTIONS_TO_EXPORT",
            message="Chưa có câu hỏi nào trong ngân hàng để xuất file Word theo từng Module và mức độ Bloom.",
        )

    if not output_path:
        output_path = str(out_dir / f"NganHang_TungModule_Bloom_{c_code}.zip")

    with zipfile.ZipFile(output_path, "w", zipfile.ZIP_DEFLATED) as zf:
        for fpath, arcname in generated_files:
            zf.write(fpath, arcname=arcname)

    logger.info("Đã đóng gói ZIP câu hỏi theo Module & Bloom thành công: %s (%d files)", output_path, len(generated_files))
    return output_path
