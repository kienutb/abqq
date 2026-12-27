"""Exporter for BM-NHCHT-01 Word document using docxtpl (SPEC N1-N8, Q-008, ADR-008)."""

from pathlib import Path
from typing import Any, Dict, List, Optional
from docxtpl import DocxTemplate
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.errors import AQBBException, EntityNotFoundException
from app.core.logging import get_logger
from app.models.course import CourseModel, SyllabusModel
from app.models.council import CouncilModel
from app.models.matrix import ExamConfigModel, MatrixModel, ModuleModel
from app.services.bank.service import get_bank_actual_matrix
from app.services.export.metadata import (
    apply_docx_metadata,
    build_council_context,
    format_exam_format_and_duration,
    parse_vn_date_parts,
    resolve_template_path,
)
from app.services.matrix.calculator import BLOOM_ORDER, _normalize_percentages

logger = get_logger(__name__)
settings = get_settings()

TEMPLATE_BM01_FILENAME = "BM-01.template.docx"


def _format_pct_1dec(val: float) -> str:
    return f"{float(val):.1f}%"


def _build_matrix_render_rows(
    raw_rows: List[Dict[str, Any]],
    module_names: Dict[str, str],
) -> tuple[List[Dict[str, Any]], Dict[str, Any]]:
    """Chuẩn hóa dữ liệu bảng ma trận và tính lại toàn bộ tổng/tỉ lệ bằng Python thuần (SPEC N4, N5)."""
    rendered: List[Dict[str, Any]] = []
    col_totals: Dict[str, int] = {b: 0 for b in BLOOM_ORDER}
    row_totals: List[int] = []

    for r in raw_rows:
        m_id = str(r.get("module_id") or "")
        ten_module = (
            r.get("ten_module")
            or r.get("module_name")
            or module_names.get(m_id)
            or r.get("noi_dung")
            or m_id
        )
        clos = r.get("clo_ids") or []
        clos_str = ", ".join(str(c) for c in clos) if isinstance(clos, list) else str(clos)
        bloom_dict = r.get("bloom") or {}

        counts = {b: int(bloom_dict.get(b, 0) or 0) for b in BLOOM_ORDER}
        for b in BLOOM_ORDER:
            col_totals[b] += counts[b]
        r_tong = sum(counts.values())
        row_totals.append(r_tong)

        rendered.append({
            "module_id": m_id,
            "module_name": ten_module,
            "ten_module": ten_module,
            "clo_ids": clos_str,
            "nho": counts["nho"],
            "hieu": counts["hieu"],
            "van_dung": counts["van_dung"],
            "phan_tich": counts["phan_tich"],
            "danh_gia": counts["danh_gia"],
            "sang_tao": counts["sang_tao"],
            "tong": r_tong,
            "ti_le": "0.0%",
        })

    grand_total = sum(row_totals)
    if grand_total > 0 and rendered:
        raw_pcts = [(rt / grand_total) * 100.0 for rt in row_totals]
        norm_pcts = _normalize_percentages(raw_pcts)
        for row_item, pct in zip(rendered, norm_pcts):
            row_item["ti_le"] = _format_pct_1dec(pct)
        total_pct_str = "100.0%"
    else:
        total_pct_str = "0.0%"

    totals_obj = {
        "nho": col_totals["nho"],
        "hieu": col_totals["hieu"],
        "van_dung": col_totals["van_dung"],
        "phan_tich": col_totals["phan_tich"],
        "danh_gia": col_totals["danh_gia"],
        "sang_tao": col_totals["sang_tao"],
        "tong": grand_total,
        "ti_le": total_pct_str,
    }
    return rendered, totals_obj


def generate_bm01_docx(course_id: int, db: Session, output_path: Optional[str] = None) -> str:
    """Tạo file Word BM-NHCHT-01 hoàn chỉnh bằng docxtpl từ dữ liệu CSDL của học phần."""
    course = db.query(CourseModel).filter_by(id=course_id).first()
    if not course:
        raise EntityNotFoundException("Học phần", str(course_id))

    syllabus = db.query(SyllabusModel).filter_by(course_id=course_id).first()
    config = db.query(ExamConfigModel).filter_by(course_id=course_id).first()
    council = db.query(CouncilModel).filter_by(course_id=course_id).first()
    exam_mat_rec = db.query(MatrixModel).filter_by(course_id=course_id, matrix_type="exam_matrix").first()

    if not exam_mat_rec:
        raise AQBBException(
            code="MISSING_EXAM_MATRIX",
            message="Chưa có ma trận cấu trúc đề thi (exam_matrix) để xuất BM-01.",
        )

    template_path = resolve_template_path(TEMPLATE_BM01_FILENAME)
    if not template_path.exists():
        raise AQBBException(
            code="TEMPLATE_NOT_FOUND",
            message=f"Không tìm thấy mẫu Jinja2 BM-01 tại {template_path}",
        )

    # Map module_code -> tên module thật
    modules = db.query(ModuleModel).filter_by(course_id=course_id).all()
    module_names = {m.module_code: m.ten for m in modules}

    # Mục 5: Ma trận cấu trúc đề thi (exam_matrix)
    exam_rows, exam_tot = _build_matrix_render_rows(exam_mat_rec.rows or [], module_names)

    # Mục 6: Thống kê thực tế NHCHT (chỉ đếm câu approved - SPEC N7)
    actual_data = get_bank_actual_matrix(course_id, db)
    bank_rows, bank_tot = _build_matrix_render_rows(actual_data.get("rows", []), module_names)

    # Mục 2: Danh sách đầy đủ N CLO
    clos_ctx: List[Dict[str, str]] = []
    if syllabus and syllabus.clos:
        for c in syllabus.clos:
            cid = str(c.get("id") or c.get("code") or "CLO").strip()
            desc = str(c.get("noi_dung") or c.get("description") or "").strip()
            clos_ctx.append({"id": cid, "noi_dung": desc})

    hinh_thuc_str, thoi_gian_str = format_exam_format_and_duration(config)
    council_ctx = build_council_context(council)
    ngay_ky, thang_ky, nam_ky = parse_vn_date_parts(council.ngay_nghiem_thu if council else None)

    context = {
        "ten_hoc_phan": course.ten_hoc_phan,
        "ma_hoc_phan": course.ma_hoc_phan,
        "so_tin_chi": course.so_tin_chi,
        "doi_tuong": course.doi_tuong or "Sinh viên đại học chính quy",
        "hinh_thuc_thi": hinh_thuc_str,
        "thoi_gian_thi": thoi_gian_str,
        "tong_cau_nhcht": actual_data["actual_approved_total"],
        "clos": clos_ctx,
        "giang_vien": council_ctx["giang_vien"],
        "so_quyet_dinh": council_ctx["so_quyet_dinh"],
        "ngay_quyet_dinh": council_ctx["ngay_quyet_dinh"],
        "hoi_dong_members": council_ctx["hoi_dong_members"],
        "show_sample_note": False,  # Tuyệt đối không hiển thị ghi chú dữ liệu mẫu
        "rows": exam_rows,
        "exam_tot": exam_tot,
        "bank_rows": bank_rows,
        "bank_tot": bank_tot,
        "chu_tich_ho_ten": council_ctx["chu_tich_ho_ten"],
        "giang_vien_ky_ten": council_ctx["giang_vien_ky_ten"],
        "ngay_ky": ngay_ky,
        "thang_ky": thang_ky,
        "nam_ky": nam_ky,
    }

    if not output_path:
        out_dir = Path(settings.DATA_DIR) / "banks" / course.ma_hoc_phan
        out_dir.mkdir(parents=True, exist_ok=True)
        output_path = str(out_dir / f"BM-NHCHT-01_{course.ma_hoc_phan}.docx")

    tpl = DocxTemplate(str(template_path))
    tpl.render(context)
    tpl.save(output_path)
    apply_docx_metadata(output_path)

    logger.info("Đã xuất file Word BM-NHCHT-01 bằng docxtpl thành công: %s", output_path)
    return output_path
