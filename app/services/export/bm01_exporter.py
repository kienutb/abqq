"""Exporter for BM-NHCHT-01 Word document (Prompt 10, SPEC N1-N8 & skill aqbb-docx-export)."""

import copy
import os
from pathlib import Path
from typing import Any, Dict, List, Optional
import docx
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.shared import Inches, Pt, RGBColor
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.errors import AQBBException, EntityNotFoundException
from app.core.logging import get_logger
from app.models.course import CourseModel, SyllabusModel
from app.models.council import CouncilModel
from app.models.matrix import ExamConfigModel, MatrixModel, ModuleModel
from app.models.question import QuestionModel
from app.services.bank.service import get_bank_actual_matrix
from app.services.matrix.calculator import BLOOM_ORDER

logger = get_logger(__name__)
settings = get_settings()

TEMPLATE_BM01_PATH = Path("templates/BM-NHCHT-01_NHCHT.docx")


def _format_bloom_val(val: int) -> str:
    return str(val) if val > 0 else "0"


def _format_pct(val: float) -> str:
    return f"{val:.1f}%".replace(".0%", "%")


def generate_bm01_docx(course_id: int, db: Session, output_path: Optional[str] = None) -> str:
    """Tạo file Word BM-NHCHT-01 hoàn chỉnh từ dữ liệu CSDL của học phần."""
    course = db.query(CourseModel).filter_by(id=course_id).first()
    if not course:
        raise EntityNotFoundException("Học phần", str(course_id))

    syllabus = db.query(SyllabusModel).filter_by(course_id=course_id).first()
    config = db.query(ExamConfigModel).filter_by(course_id=course_id).first()
    council = db.query(CouncilModel).filter_by(course_id=course_id).first()
    exam_mat_rec = db.query(MatrixModel).filter_by(course_id=course_id, matrix_type="exam_matrix").first()
    
    if not exam_mat_rec:
        raise AQBBException(code="MISSING_EXAM_MATRIX", message="Chưa có ma trận cấu trúc đề thi (exam_matrix) để xuất BM-01.")

    # Lấy ma trận thực tế (Mục 6 - SPEC N7)
    actual_data = get_bank_actual_matrix(course_id, db)

    # Nạp template gốc
    if not TEMPLATE_BM01_PATH.exists():
        raise AQBBException(code="TEMPLATE_NOT_FOUND", message=f"Không tìm thấy mẫu BM-01 tại {TEMPLATE_BM01_PATH}")

    doc = docx.Document(str(TEMPLATE_BM01_PATH))

    # 1. Điền Mục 1: Thông tin chung
    # Thay thế các đoạn văn bản chứa placeholder hoặc dấu chấm
    hinh_thuc_str = "Trắc nghiệm"
    thoi_gian_str = "60 phút"
    if config:
        hinh_thuc_map = {
            "trac_nghiem": "Trắc nghiệm",
            "tu_luan": "Tự luận",
            "tn_ket_hop_tl": "Trắc nghiệm kết hợp tự luận",
            "van_dap": "Vấn đáp",
        }
        hinh_thuc_str = hinh_thuc_map.get(config.hinh_thuc, config.hinh_thuc)
        if config.hinh_thuc == "van_dap" and isinstance(config.van_dap, dict) and (
            "chuan_bi_phut" in config.van_dap or "tra_loi_phut" in config.van_dap
        ):
            cb = config.van_dap.get("chuan_bi_phut", 15)
            tl = config.van_dap.get("tra_loi_phut", 10)
            thoi_gian_str = f"{cb} phút chuẩn bị, {tl} phút trả lời"
        else:
            thoi_gian_str = f"{config.thoi_gian_lam_bai_phut or 60} phút"

    # Duyệt qua các paragraphs và thay thế text
    for p in doc.paragraphs:
        txt = p.text
        if "- Tên học phần:" in txt:
            p.text = f"- Tên học phần: {course.ten_hoc_phan}     Mã học phần: {course.ma_hoc_phan}     Số tín chỉ: {course.so_tin_chi}"
        elif "- Dành cho:" in txt:
            p.text = f"- Dành cho: {course.doi_tuong or 'Sinh viên đại học chính quy'}"
        elif "- Hình thức thi:" in txt:
            p.text = f"- Hình thức thi: {hinh_thuc_str}     Thời gian làm bài: {thoi_gian_str}"
        elif "- Tổng số câu hỏi trong NHCHT:" in txt:
            p.text = f"- Tổng số câu hỏi trong NHCHT: {actual_data['actual_approved_total']} câu (Kế hoạch: {actual_data['planned_total']} câu)"

    # 2. Điền Mục 2: Chuẩn đầu ra (CLO)
    clo_lines = []
    if syllabus and syllabus.clos:
        for c in syllabus.clos:
            cid = c.get("id") or c.get("code") or "CLO"
            desc = c.get("noi_dung") or c.get("description") or ""
            clo_lines.append(f"●     {cid}: {desc}")

    # Tìm vị trí Mục 2 và điền CLO
    target_idx = -1
    for idx, p in enumerate(doc.paragraphs):
        if "2. Chuẩn đầu ra học phần (CLO):" in p.text:
            target_idx = idx
            break

    if target_idx != -1 and clo_lines:
        # Xóa các dòng placeholder phía dưới mục 2
        for offset in range(1, 3):
            if target_idx + offset < len(doc.paragraphs):
                p_next = doc.paragraphs[target_idx + offset]
                if p_next.text.strip().startswith("●"):
                    p_next.text = ""

        # Ghi các dòng CLO thực tế
        for c_text in clo_lines:
            target_idx += 1
            new_p = doc.paragraphs[target_idx] if target_idx < len(doc.paragraphs) and doc.paragraphs[target_idx].text == "" else doc.add_paragraph()
            new_p.text = c_text

    # 3. Điền Mục 3: Giảng viên biên soạn
    if council and council.giang_vien_bien_soan:
        gv_lines = []
        for gv in council.giang_vien_bien_soan:
            if isinstance(gv, dict):
                hoten = gv.get("ho_ten", "")
                donvi = gv.get("don_vi", "")
            else:
                hoten = str(gv)
                donvi = ""
            gv_lines.append(f"- Họ và tên: {hoten}          Đơn vị: {donvi}")
        
        gv_idx = -1
        for idx, p in enumerate(doc.paragraphs):
            if "3. Giảng viên biên soạn" in p.text:
                gv_idx = idx
                break
        if gv_idx != -1:
            for i, line in enumerate(gv_lines):
                target_p_idx = gv_idx + 1 + i
                if target_p_idx < len(doc.paragraphs) and "- Họ và tên:" in doc.paragraphs[target_p_idx].text:
                    doc.paragraphs[target_p_idx].text = line

    # 4. Điền Mục 4: Hội đồng nghiệm thu
    if council:
        for p in doc.paragraphs:
            txt = p.text
            if "- Chủ tịch:" in txt:
                p.text = f"- Chủ tịch: {council.chu_tich or '....................'}"
            elif "- Thư ký:" in txt:
                p.text = f"- Thư ký: {council.thu_ky or '....................'}"
            elif "- Ủy viên phản biện:" in txt:
                pb_str = ", ".join(council.uy_vien_phan_bien or [])
                p.text = f"- Ủy viên phản biện: {pb_str or '....................'}"
            elif "- Ủy viên:" in txt and "- Ủy viên phản biện:" not in txt:
                uv_str = ", ".join(council.uy_vien or [])
                p.text = f"- Ủy viên: {uv_str or '....................'}"
            elif "- Quyết định số:" in txt or "Quyết định số" in txt:
                p.text = f"Quyết định số: {council.so_quyet_dinh or '..../QĐ-ĐHT'} ngày {council.ngay_quyet_dinh or '.../.../20..'} của Hiệu trưởng Trường Đại học Tây Bắc"
            elif "- Ngày nghiệm thu:" in txt or "Thời gian nghiệm thu:" in txt:
                p.text = f"- Thời gian nghiệm thu: {council.ngay_nghiem_thu or '.../.../20..'}          Địa điểm: {council.dia_diem or 'Phòng họp Hội đồng'}"

    # 5. Điền Table 0: Ma trận cấu trúc đề thi (exam_matrix - Mục 5)
    # Lấy rows của exam_matrix
    exam_rows = exam_mat_rec.rows or []
    if len(doc.tables) >= 1:
        tbl_exam = doc.tables[0]
        _fill_matrix_table(tbl_exam, exam_rows, total_questions=exam_mat_rec.tong_cau, total_pct=exam_mat_rec.ti_le_tong)

    # 6. Điền Table 1: Ma trận thực tế của ngân hàng (Mục 6 - SPEC N7: đếm các câu approved)
    actual_rows = actual_data.get("rows", [])
    if len(doc.tables) >= 2:
        tbl_bank = doc.tables[1]
        _fill_matrix_table(tbl_bank, actual_rows, total_questions=actual_data["actual_approved_total"], total_pct=100.0 if actual_data["actual_approved_total"] > 0 else 0.0)

    # Lưu file đầu ra
    if not output_path:
        out_dir = Path(settings.DATA_DIR) / "banks" / course.ma_hoc_phan
        out_dir.mkdir(parents=True, exist_ok=True)
        output_path = str(out_dir / f"BM-NHCHT-01_{course.ma_hoc_phan}.docx")

    doc.save(output_path)
    logger.info("Đã xuất file Word BM-NHCHT-01 thành công: %s", output_path)
    return output_path


def _unique_row_cells(row) -> List[Any]:
    """Trả về danh sách các cell vật lý duy nhất theo thứ tự trái-sang-phải (tránh ghi đè cell đã merge)."""
    seen_tcs = set()
    unique = []
    for cell in row.cells:
        tc_id = id(cell._tc)
        if tc_id not in seen_tcs:
            seen_tcs.add(tc_id)
            unique.append(cell)
    return unique


def _set_cell_if_distinct(row_cells: List[Any], idx: int, text: str, written_tcs: set) -> None:
    """Ghi văn bản vào ô tại idx chỉ khi chưa có ô nào dùng chung _tc đã được ghi."""
    if idx < len(row_cells):
        tc_id = id(row_cells[idx]._tc)
        if tc_id not in written_tcs:
            row_cells[idx].text = text
            written_tcs.add(tc_id)


def _fill_matrix_table(table, rows_data: List[Dict[str, Any]], total_questions: int, total_pct: float) -> None:
    """Điền dữ liệu các ô vào bảng ma trận BM-01 (Mục 5 hoặc Mục 6), giữ nguyên định dạng cell merge."""
    START_ROW = 2
    M = len(rows_data)
    # Số dòng module mẫu ban đầu trong template (trừ 2 dòng header và 1 dòng tổng cộng)
    K = len(table.rows) - 3

    if M < K:
        # Xóa các dòng module thừa ở giữa
        for r in table.rows[START_ROW + M : -1]:
            tr = r._tr
            tr.getparent().remove(tr)
    elif M > K:
        # Thêm các dòng module mới bằng cách clone row mẫu 2 và chèn trước dòng cuối
        last_tr = table.rows[-1]._tr
        for _ in range(M - K):
            new_tr = copy.deepcopy(table.rows[START_ROW]._tr)
            last_tr.addprevious(new_tr)

    col_totals: Dict[str, int] = {b: 0 for b in BLOOM_ORDER}

    for idx, r_data in enumerate(rows_data):
        row_idx = START_ROW + idx
        row_obj = table.rows[row_idx]
        u_cells = _unique_row_cells(row_obj)

        ten = r_data.get("ten_module") or r_data.get("noi_dung") or r_data.get("module_id", "")
        clos = r_data.get("clo_ids", [])
        clos_str = ", ".join(clos) if isinstance(clos, list) else str(clos)

        bloom_dict = r_data.get("bloom", {})
        for b_key in BLOOM_ORDER:
            col_totals[b_key] += bloom_dict.get(b_key, 0)

        mod_total = r_data.get("tong", sum(bloom_dict.values()))
        pct = r_data.get("ti_le", 0.0)

        if len(u_cells) == 10:
            # Template chuẩn BM-NHCHT-01 đã gộp TN/TL thành 10 ô logic trên mỗi dòng module
            u_cells[0].text = ten
            u_cells[1].text = clos_str
            u_cells[2].text = _format_bloom_val(bloom_dict.get("nho", 0))
            u_cells[3].text = _format_bloom_val(bloom_dict.get("hieu", 0))
            u_cells[4].text = _format_bloom_val(bloom_dict.get("van_dung", 0))
            u_cells[5].text = _format_bloom_val(bloom_dict.get("phan_tich", 0))
            u_cells[6].text = _format_bloom_val(bloom_dict.get("danh_gia", 0))
            u_cells[7].text = _format_bloom_val(bloom_dict.get("sang_tao", 0))
            u_cells[8].text = str(mod_total)
            u_cells[9].text = _format_pct(pct)
        else:
            row_cells = row_obj.cells
            written: set = set()
            _set_cell_if_distinct(row_cells, 0, ten, written)
            _set_cell_if_distinct(row_cells, 1, clos_str, written)
            _set_cell_if_distinct(row_cells, 2, _format_bloom_val(bloom_dict.get("nho", 0)), written)
            _set_cell_if_distinct(row_cells, 3, "0", written)
            _set_cell_if_distinct(row_cells, 4, _format_bloom_val(bloom_dict.get("hieu", 0)), written)
            _set_cell_if_distinct(row_cells, 5, "0", written)
            _set_cell_if_distinct(row_cells, 6, _format_bloom_val(bloom_dict.get("van_dung", 0)), written)
            _set_cell_if_distinct(row_cells, 7, "0", written)
            _set_cell_if_distinct(row_cells, 8, _format_bloom_val(bloom_dict.get("phan_tich", 0)), written)
            _set_cell_if_distinct(row_cells, 9, _format_bloom_val(bloom_dict.get("danh_gia", 0)), written)
            _set_cell_if_distinct(row_cells, 10, _format_bloom_val(bloom_dict.get("sang_tao", 0)), written)
            _set_cell_if_distinct(row_cells, 11, "0", written)
            _set_cell_if_distinct(row_cells, 12, str(mod_total), written)
            _set_cell_if_distinct(row_cells, 13, _format_pct(pct), written)

    # Điền Hàng Tổng cộng (Hàng cuối cùng của bảng)
    last_row_obj = table.rows[-1]
    u_last = _unique_row_cells(last_row_obj)
    if len(u_last) == 9:
        # u_last[0] giữ 'Tổng cộng'
        u_last[1].text = str(col_totals["nho"])
        u_last[2].text = str(col_totals["hieu"])
        u_last[3].text = str(col_totals["van_dung"])
        u_last[4].text = str(col_totals["phan_tich"])
        u_last[5].text = str(col_totals["danh_gia"])
        u_last[6].text = str(col_totals["sang_tao"])
        u_last[7].text = str(total_questions)
        u_last[8].text = _format_pct(total_pct)
    else:
        last_row = last_row_obj.cells
        written_last = {id(last_row[0]._tc)} if last_row else set()
        _set_cell_if_distinct(last_row, 3, str(col_totals["nho"]), written_last)
        _set_cell_if_distinct(last_row, 4, "0", written_last)
        _set_cell_if_distinct(last_row, 5, str(col_totals["hieu"]), written_last)
        _set_cell_if_distinct(last_row, 6, "0", written_last)
        _set_cell_if_distinct(last_row, 7, str(col_totals["van_dung"]), written_last)
        _set_cell_if_distinct(last_row, 8, str(col_totals["phan_tich"]), written_last)
        _set_cell_if_distinct(last_row, 9, str(col_totals["danh_gia"]), written_last)
        _set_cell_if_distinct(last_row, 10, str(col_totals["sang_tao"]), written_last)
        _set_cell_if_distinct(last_row, 11, "0", written_last)
        _set_cell_if_distinct(last_row, 12, str(total_questions), written_last)
        _set_cell_if_distinct(last_row, 14, _format_pct(total_pct), written_last)
