"""Shared DOCX metadata and template formatting helpers (Q-008, ADR-008)."""

from datetime import datetime
import json
from pathlib import Path
import re
from typing import Any, Dict, List, Optional, Tuple
import docx

AUTHOR_NAME = "Phan Trung Kiên"

_HINH_THUC_MAP = {
    "trac_nghiem": "Trắc nghiệm",
    "tu_luan": "Tự luận",
    "tn_ket_hop_tl": "Trắc nghiệm kết hợp tự luận",
    "van_dap": "Vấn đáp",
}


def get_bank_export_dir(data_dir: str | Path, course_id: int, course_code: Optional[str]) -> Path:
    """Trả về thư mục xuất tệp cô lập theo mã học phần và ID ngân hàng câu hỏi."""
    raw = (course_code or f"HP_{course_id}").strip()
    safe_code = re.sub(r'[\\/*?:"<>|\s]+', "_", raw) or f"HP_{course_id}"
    out_dir = Path(data_dir) / "banks" / f"{safe_code}_NH{course_id}"
    out_dir.mkdir(parents=True, exist_ok=True)
    return out_dir


def resolve_template_path(filename: str) -> Path:
    """Tìm đường dẫn template ưu tiên thư mục làm việc hiện tại, fallback sang gốc dự án."""
    rel = Path("templates") / filename
    if rel.exists():
        return rel
    abs_path = Path(__file__).resolve().parents[3] / "templates" / filename
    return abs_path


def apply_docx_metadata(docx_path: str | Path) -> None:
    """Đặt Author và Last Modified By là 'Phan Trung Kiên' cho mọi file .docx xuất ra."""
    p = Path(docx_path)
    doc = docx.Document(str(p))
    doc.core_properties.author = AUTHOR_NAME
    doc.core_properties.last_modified_by = AUTHOR_NAME
    doc.save(str(p))


def normalize_so_quyet_dinh(raw: Optional[str]) -> str:
    """Chuẩn hóa số quyết định bằng cách loại bỏ hậu tố /QĐ-... để tránh lặp '/QĐ-ĐHTB/QĐ-ĐHTB'."""
    if not raw:
        return "......"
    cleaned = str(raw).strip()
    if not cleaned:
        return "......"
    stripped = re.sub(r"/\s*QĐ[-–]?.*$", "", cleaned, flags=re.IGNORECASE).strip()
    return stripped or "......"


def parse_person_dict(raw: Any) -> Optional[Dict[str, str]]:
    """Chuẩn hóa thông tin cá nhân từ dict, JSON string hoặc plain string."""
    if raw is None:
        return None
    if isinstance(raw, str):
        s = raw.strip()
        if not s:
            return None
        if s.startswith("{"):
            try:
                parsed = json.loads(s)
                if isinstance(parsed, dict):
                    raw = parsed
                else:
                    return {"ho_ten": s, "hoc_ham_hoc_vi": "", "don_vi": ""}
            except Exception:
                return {"ho_ten": s, "hoc_ham_hoc_vi": "", "don_vi": ""}
        else:
            return {"ho_ten": s, "hoc_ham_hoc_vi": "", "don_vi": ""}
    if isinstance(raw, dict):
        ho_ten = str(raw.get("ho_ten") or "").strip()
        if not ho_ten:
            return None
        hh = str(raw.get("hoc_ham_hoc_vi") or "").strip()
        dv = str(raw.get("don_vi") or "").strip()
        return {"ho_ten": ho_ten, "hoc_ham_hoc_vi": hh, "don_vi": dv}
    ho_ten = str(getattr(raw, "ho_ten", "") or "").strip()
    if not ho_ten:
        return None
    hh = str(getattr(raw, "hoc_ham_hoc_vi", "") or "").strip()
    dv = str(getattr(raw, "don_vi", "") or "").strip()
    return {"ho_ten": ho_ten, "hoc_ham_hoc_vi": hh, "don_vi": dv}


def format_person_display_name(person: Optional[Dict[str, str]]) -> str:
    if not person:
        return ""
    hh = (person.get("hoc_ham_hoc_vi") or "").strip()
    ht = (person.get("ho_ten") or "").strip()
    if hh and not ht.lower().startswith(hh.lower()):
        return f"{hh} {ht}".strip()
    return ht


def parse_vn_date_parts(date_str: Optional[str]) -> Tuple[str, str, str]:
    """Tách chuỗi ngày (DD/MM/YYYY hoặc YYYY-MM-DD) thành (ngay, thang, nam)."""
    if date_str:
        s = str(date_str).strip()
        m_dmy = re.match(r"^(\d{1,2})[/\-](\d{1,2})[/\-](\d{4})$", s)
        if m_dmy:
            return m_dmy.group(1).zfill(2), m_dmy.group(2).zfill(2), m_dmy.group(3)
        m_ymd = re.match(r"^(\d{4})[/\-](\d{1,2})[/\-](\d{1,2})", s)
        if m_ymd:
            return m_ymd.group(3).zfill(2), m_ymd.group(2).zfill(2), m_ymd.group(1)
    now = datetime.now()
    return f"{now.day:02d}", f"{now.month:02d}", f"{now.year:04d}"


def format_exam_format_and_duration(config: Any) -> Tuple[str, str]:
    """Trả về (hinh_thuc_str, thoi_gian_so_cho_template_co_chu_phut)."""
    if not config:
        return "Trắc nghiệm", "60"
    hinh_thuc = getattr(config, "hinh_thuc", "trac_nghiem") or "trac_nghiem"
    hinh_thuc_str = _HINH_THUC_MAP.get(hinh_thuc, hinh_thuc)
    if hinh_thuc == "van_dap" and isinstance(getattr(config, "van_dap", None), dict):
        vd = config.van_dap
        cb = vd.get("chuan_bi_phut", 15)
        tl = vd.get("tra_loi_phut", 10)
        return hinh_thuc_str, f"{cb} phút chuẩn bị, {tl}"
    mins = getattr(config, "thoi_gian_lam_bai_phut", None) or 60
    return hinh_thuc_str, str(mins)


def build_council_context(council: Any) -> Dict[str, Any]:
    """Xây dựng context giảng viên & hội đồng dùng chung cho BM-01, BM-03, BM-04."""
    giang_vien: List[Dict[str, str]] = []
    hoi_dong_members: List[Dict[str, str]] = []
    chu_tich_ho_ten = ""
    thu_ky_ho_ten = ""
    gv_chu_tri = ""
    gv_chu_tri_don_vi = ""

    if council:
        for raw_gv in council.giang_vien_bien_soan or []:
            p = parse_person_dict(raw_gv)
            if p:
                disp = format_person_display_name(p)
                giang_vien.append({"ho_ten": disp, "don_vi": p["don_vi"]})
                if not gv_chu_tri:
                    gv_chu_tri = disp
                    gv_chu_tri_don_vi = p["don_vi"]

        ct = parse_person_dict(council.chu_tich)
        if ct:
            chu_tich_ho_ten = format_person_display_name(ct)
            hoi_dong_members.append({"vai_tro": "Chủ tịch", "ho_ten": chu_tich_ho_ten, "don_vi": ct["don_vi"]})

        for raw_pb in council.uy_vien_phan_bien or []:
            p = parse_person_dict(raw_pb)
            if p:
                hoi_dong_members.append({
                    "vai_tro": "Ủy viên phản biện",
                    "ho_ten": format_person_display_name(p),
                    "don_vi": p["don_vi"],
                })

        for raw_uv in council.uy_vien or []:
            p = parse_person_dict(raw_uv)
            if p:
                hoi_dong_members.append({
                    "vai_tro": "Ủy viên",
                    "ho_ten": format_person_display_name(p),
                    "don_vi": p["don_vi"],
                })

        tk = parse_person_dict(council.thu_ky)
        if tk:
            thu_ky_ho_ten = format_person_display_name(tk)
            hoi_dong_members.append({"vai_tro": "Thư ký", "ho_ten": thu_ky_ho_ten, "don_vi": tk["don_vi"]})

    giang_vien_ky_ten = ", ".join(g["ho_ten"] for g in giang_vien) if giang_vien else ""
    ngay_qd = (council.ngay_quyet_dinh if council and council.ngay_quyet_dinh else None) or ".../.../20.."
    so_qd = normalize_so_quyet_dinh(council.so_quyet_dinh if council else None)

    return {
        "giang_vien": giang_vien,
        "hoi_dong_members": hoi_dong_members,
        "chu_tich_ho_ten": chu_tich_ho_ten,
        "thu_ky_ho_ten": thu_ky_ho_ten,
        "giang_vien_ky_ten": giang_vien_ky_ten,
        "gv_chu_tri": gv_chu_tri,
        "gv_chu_tri_don_vi": gv_chu_tri_don_vi,
        "so_quyet_dinh": so_qd,
        "ngay_quyet_dinh": ngay_qd,
    }
