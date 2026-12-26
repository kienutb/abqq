"""Exporters for Acceptance Word documents BM-NHCHT-02, BM-NHCHT-03, BM-NHCHT-04 using docxtpl."""

from pathlib import Path
from typing import Any, Dict, List, Optional
from docxtpl import DocxTemplate
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.errors import AQBBException, EntityNotFoundException
from app.core.logging import get_logger
from app.models.acceptance import (
    CouncilMinutesBM03Model,
    CouncilReviewBM02Model,
    RevisionReportBM04Model,
)
from app.models.course import CourseModel, SyllabusModel
from app.models.council import CouncilModel
from app.models.matrix import ExamConfigModel
from app.models.question import QuestionModel
from app.services.export.metadata import (
    apply_docx_metadata,
    build_council_context,
    format_exam_format_and_duration,
    parse_vn_date_parts,
    resolve_template_path,
)

logger = get_logger(__name__)
settings = get_settings()


def _format_score(val: float) -> str:
    rounded = round(float(val), 2)
    if abs(rounded - round(rounded)) < 1e-6:
        return str(int(round(rounded)))
    return f"{rounded:.2f}".rstrip("0").rstrip(".")


def generate_bm02_docx(
    course_id: int,
    review_id: int,
    db: Session,
    output_path: Optional[str] = None,
) -> str:
    """Xuất Phiếu nhận xét, đánh giá NHCHT (BM-NHCHT-02) bằng docxtpl."""
    course = db.query(CourseModel).filter_by(id=course_id).first()
    if not course:
        raise EntityNotFoundException("Học phần", str(course_id))

    review = db.query(CouncilReviewBM02Model).filter_by(id=review_id, course_id=course_id).first()
    if not review:
        raise EntityNotFoundException("Phiếu nhận xét BM-02", str(review_id))

    template_path = resolve_template_path("BM-02.template.docx")
    if not template_path.exists():
        raise AQBBException(code="TEMPLATE_NOT_FOUND", message=f"Không tìm thấy mẫu BM-02 tại {template_path}")

    config = db.query(ExamConfigModel).filter_by(course_id=course_id).first()
    council = db.query(CouncilModel).filter_by(course_id=course_id).first()

    hinh_thuc_str, _ = format_exam_format_and_duration(config)
    council_ctx = build_council_context(council)
    ngay_ky, thang_ky, nam_ky = parse_vn_date_parts(review.ngay_ky or (council.ngay_nghiem_thu if council else None))

    tong_diem = round(
        float(review.diem_tc1)
        + float(review.diem_tc2)
        + float(review.diem_tc3)
        + float(review.diem_tc4)
        + float(review.diem_tc5),
        2,
    )
    verdict = review.danh_gia_chung or "dat"

    context = {
        "ten_hoc_phan": course.ten_hoc_phan,
        "ma_hoc_phan": course.ma_hoc_phan,
        "so_tin_chi": course.so_tin_chi,
        "doi_tuong": course.doi_tuong or "Sinh viên đại học chính quy",
        "hinh_thuc_thi": hinh_thuc_str,
        "gv_chu_tri": council_ctx["gv_chu_tri"],
        "gv_chu_tri_don_vi": council_ctx["gv_chu_tri_don_vi"],
        "reviewer_name": review.reviewer_name,
        "reviewer_role_label": review.reviewer_role_label or "Phản biện",
        "reviewer_unit": review.reviewer_unit or "",
        "nhan_xet_2_1": review.nhan_xet_2_1 or "",
        "nhan_xet_2_2": review.nhan_xet_2_2 or "",
        "nhan_xet_2_3": review.nhan_xet_2_3 or "",
        "nhan_xet_2_4": review.nhan_xet_2_4 or "",
        "nhan_xet_2_5": review.nhan_xet_2_5 or "",
        "diem_tc1": _format_score(review.diem_tc1),
        "diem_tc2": _format_score(review.diem_tc2),
        "diem_tc3": _format_score(review.diem_tc3),
        "diem_tc4": _format_score(review.diem_tc4),
        "diem_tc5": _format_score(review.diem_tc5),
        "tong_diem": _format_score(tong_diem),
        "noi_dung_chinh_sua": review.noi_dung_chinh_sua or "",
        "box_dat": "☒" if verdict == "dat" else "☐",
        "box_dat_can_chinh_sua": "☒" if verdict == "dat_can_chinh_sua" else "☐",
        "box_khong_dat": "☒" if verdict == "khong_dat" else "☐",
        "chu_tich_ho_ten": council_ctx["chu_tich_ho_ten"],
        "ngay_ky": ngay_ky,
        "thang_ky": thang_ky,
        "nam_ky": nam_ky,
    }

    if not output_path:
        out_dir = Path(settings.DATA_DIR) / "banks" / course.ma_hoc_phan
        out_dir.mkdir(parents=True, exist_ok=True)
        output_path = str(out_dir / f"BM-NHCHT-02_{course.ma_hoc_phan}_R{review.id}.docx")

    tpl = DocxTemplate(str(template_path))
    tpl.render(context)
    tpl.save(output_path)
    apply_docx_metadata(output_path)
    logger.info("Đã xuất file Word BM-NHCHT-02 thành công: %s", output_path)
    return output_path


def generate_bm03_docx(
    course_id: int,
    db: Session,
    output_path: Optional[str] = None,
) -> str:
    """Xuất Biên bản họp Hội đồng nghiệm thu (BM-NHCHT-03) bằng docxtpl."""
    course = db.query(CourseModel).filter_by(id=course_id).first()
    if not course:
        raise EntityNotFoundException("Học phần", str(course_id))

    minutes = db.query(CouncilMinutesBM03Model).filter_by(course_id=course_id).first()
    if not minutes:
        raise EntityNotFoundException("Biên bản họp hội đồng BM-03", str(course_id))

    template_path = resolve_template_path("BM-03.template.docx")
    if not template_path.exists():
        raise AQBBException(code="TEMPLATE_NOT_FOUND", message=f"Không tìm thấy mẫu BM-03 tại {template_path}")

    syllabus = db.query(SyllabusModel).filter_by(course_id=course_id).first()
    config = db.query(ExamConfigModel).filter_by(course_id=course_id).first()
    council = db.query(CouncilModel).filter_by(course_id=course_id).first()
    approved_count = db.query(QuestionModel).filter_by(course_id=course_id, status="approved").count()

    clos_ctx: List[Dict[str, str]] = []
    if syllabus and syllabus.clos:
        for c in syllabus.clos:
            clos_ctx.append({
                "id": str(c.get("id") or c.get("code") or "CLO").strip(),
                "noi_dung": str(c.get("noi_dung") or c.get("description") or "").strip(),
            })

    hinh_thuc_str, thoi_gian_str = format_exam_format_and_duration(config)
    council_ctx = build_council_context(council)
    ngay_ky, thang_ky, nam_ky = parse_vn_date_parts(minutes.ngay_ky or (council.ngay_nghiem_thu if council else None))

    tong_tb = round(
        float(minutes.diem_tb_tc1)
        + float(minutes.diem_tb_tc2)
        + float(minutes.diem_tb_tc3)
        + float(minutes.diem_tb_tc4)
        + float(minutes.diem_tb_tc5),
        2,
    )
    ket_luan = minutes.ket_luan or "nghiem_thu"

    context = {
        "ten_hoc_phan": course.ten_hoc_phan,
        "ma_hoc_phan": course.ma_hoc_phan,
        "so_tin_chi": course.so_tin_chi,
        "doi_tuong": course.doi_tuong or "Sinh viên đại học chính quy",
        "hinh_thuc_thi": hinh_thuc_str,
        "thoi_gian_thi": thoi_gian_str,
        "tong_cau_nhcht": approved_count,
        "clos": clos_ctx,
        "giang_vien": council_ctx["giang_vien"],
        "so_quyet_dinh": council_ctx["so_quyet_dinh"],
        "ngay_quyet_dinh": council_ctx["ngay_quyet_dinh"],
        "hoi_dong_members": council_ctx["hoi_dong_members"],
        "thoi_gian_hop": minutes.thoi_gian_hop or (council.ngay_nghiem_thu if council else "") or "",
        "dia_diem": minutes.dia_diem or (council.dia_diem if council else "") or "",
        "nhan_xet_6_1": minutes.nhan_xet_6_1 or "",
        "nhan_xet_6_2": minutes.nhan_xet_6_2 or "",
        "nhan_xet_6_3": minutes.nhan_xet_6_3 or "",
        "nhan_xet_6_4": minutes.nhan_xet_6_4 or "",
        "nhan_xet_6_5": minutes.nhan_xet_6_5 or "",
        "diem_tb_tc1": _format_score(minutes.diem_tb_tc1),
        "diem_tb_tc2": _format_score(minutes.diem_tb_tc2),
        "diem_tb_tc3": _format_score(minutes.diem_tb_tc3),
        "diem_tb_tc4": _format_score(minutes.diem_tb_tc4),
        "diem_tb_tc5": _format_score(minutes.diem_tb_tc5),
        "tong_diem_tb": _format_score(tong_tb),
        "noi_dung_chinh_sua": minutes.noi_dung_chinh_sua or "",
        "box_nghiem_thu": "☒" if ket_luan == "nghiem_thu" else "☐",
        "box_nghiem_thu_sau_chinh_sua": "☒" if ket_luan == "nghiem_thu_sau_chinh_sua" else "☐",
        "box_huy_bo": "☒" if ket_luan == "huy_bo" else "☐",
        "chu_tich_ho_ten": council_ctx["chu_tich_ho_ten"],
        "thu_ky_ho_ten": council_ctx["thu_ky_ho_ten"],
        "ngay_ky": ngay_ky,
        "thang_ky": thang_ky,
        "nam_ky": nam_ky,
    }

    if not output_path:
        out_dir = Path(settings.DATA_DIR) / "banks" / course.ma_hoc_phan
        out_dir.mkdir(parents=True, exist_ok=True)
        output_path = str(out_dir / f"BM-NHCHT-03_{course.ma_hoc_phan}.docx")

    tpl = DocxTemplate(str(template_path))
    tpl.render(context)
    tpl.save(output_path)
    apply_docx_metadata(output_path)
    logger.info("Đã xuất file Word BM-NHCHT-03 thành công: %s", output_path)
    return output_path


def generate_bm04_docx(
    course_id: int,
    db: Session,
    output_path: Optional[str] = None,
) -> str:
    """Xuất Báo cáo chỉnh sửa sau nghiệm thu (BM-NHCHT-04) bằng docxtpl."""
    course = db.query(CourseModel).filter_by(id=course_id).first()
    if not course:
        raise EntityNotFoundException("Học phần", str(course_id))

    report = db.query(RevisionReportBM04Model).filter_by(course_id=course_id).first()
    if not report:
        raise EntityNotFoundException("Báo cáo chỉnh sửa BM-04", str(course_id))

    template_path = resolve_template_path("BM-04.template.docx")
    if not template_path.exists():
        raise AQBBException(code="TEMPLATE_NOT_FOUND", message=f"Không tìm thấy mẫu BM-04 tại {template_path}")

    config = db.query(ExamConfigModel).filter_by(course_id=course_id).first()
    council = db.query(CouncilModel).filter_by(course_id=course_id).first()
    approved_count = db.query(QuestionModel).filter_by(course_id=course_id, status="approved").count()

    hinh_thuc_str, thoi_gian_str = format_exam_format_and_duration(config)
    council_ctx = build_council_context(council)
    ngay_ky, thang_ky, nam_ky = parse_vn_date_parts(report.ngay_ky or (council.ngay_nghiem_thu if council else None))

    items_ctx: List[Dict[str, Any]] = []
    for idx, it in enumerate(report.items or [], 1):
        items_ctx.append({
            "tt": it.get("tt", idx),
            "y_kien_hoi_dong": it.get("y_kien_hoi_dong", ""),
            "y_kien_giai_trinh": it.get("y_kien_giai_trinh", ""),
            "ghi_chu": it.get("ghi_chu", ""),
        })

    context = {
        "ten_hoc_phan": course.ten_hoc_phan,
        "ma_hoc_phan": course.ma_hoc_phan,
        "so_tin_chi": course.so_tin_chi,
        "doi_tuong": course.doi_tuong or "Sinh viên đại học chính quy",
        "hinh_thuc_thi": hinh_thuc_str,
        "thoi_gian_thi": thoi_gian_str,
        "tong_cau_nhcht": approved_count,
        "giang_vien": council_ctx["giang_vien"],
        "so_quyet_dinh": council_ctx["so_quyet_dinh"],
        "ngay_quyet_dinh": council_ctx["ngay_quyet_dinh"],
        "hoi_dong_members": council_ctx["hoi_dong_members"],
        "items": items_ctx,
        "chu_tich_ho_ten": council_ctx["chu_tich_ho_ten"],
        "giang_vien_ky_ten": council_ctx["giang_vien_ky_ten"],
        "ngay_ky": ngay_ky,
        "thang_ky": thang_ky,
        "nam_ky": nam_ky,
    }

    if not output_path:
        out_dir = Path(settings.DATA_DIR) / "banks" / course.ma_hoc_phan
        out_dir.mkdir(parents=True, exist_ok=True)
        output_path = str(out_dir / f"BM-NHCHT-04_{course.ma_hoc_phan}.docx")

    tpl = DocxTemplate(str(template_path))
    tpl.render(context)
    tpl.save(output_path)
    apply_docx_metadata(output_path)
    logger.info("Đã xuất file Word BM-NHCHT-04 thành công: %s", output_path)
    return output_path
