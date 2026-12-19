"""Exam Policy proposal engine based on QĐ-1059 and school templates."""

import re
from typing import Dict, List, Optional, Tuple
from app.core.config import get_app_config
from app.core.errors import AQBBException
from app.schemas.common import ProvenanceSource
from app.schemas.exam_policy import (
    ExamConfig,
    ExamFormat,
    MCQExamConfig,
    EssayExamConfig,
    OralExamConfig,
    BankScaleConfig,
)
from app.schemas.syllabus import Syllabus

app_config = get_app_config()

UNSUPPORTED_FORMATS = [
    "thực hành", "tiểu luận", "bài tập lớn", "đồ án", "đồ án tốt nghiệp", "khóa luận"
]


def detect_exam_format(hinh_thuc_thi_text: Optional[str]) -> Tuple[ExamFormat, ProvenanceSource, List[str]]:
    """Nhận diện hình thức thi từ văn bản đề cương chi tiết (SPEC Điều 9 QĐ-1059)."""
    warnings: List[str] = []
    if not hinh_thuc_thi_text:
        warnings.append("Đề cương không ghi rõ hình thức thi; tạm đề xuất 'Trắc nghiệm' với nhãn giả định cần xác nhận.")
        return ExamFormat.TRAC_NGHIEM, ProvenanceSource.GIA_DINH, warnings

    text = hinh_thuc_thi_text.lower()

    # Kiểm tra các hình thức chưa hỗ trợ trong MVP
    for unsup in UNSUPPORTED_FORMATS:
        if unsup in text:
            warnings.append(
                f"Đề cương có đề cập hình thức '{unsup}' nhưng Nhà trường chưa ban hành mẫu Word tương ứng. "
                "Hệ thống tạm chọn hình thức gần nhất hoặc cần giảng viên chọn lại."
            )

    # Nhận diện các hình thức được hỗ trợ
    has_mcq = "trắc nghiệm" in text
    has_essay = "tự luận" in text
    has_oral = "vấn đáp" in text

    if has_mcq and has_essay:
        return ExamFormat.TN_KET_HOP_TL, ProvenanceSource.QD1059, warnings
    elif has_mcq:
        return ExamFormat.TRAC_NGHIEM, ProvenanceSource.QD1059, warnings
    elif has_essay:
        return ExamFormat.TU_LUAN, ProvenanceSource.QD1059, warnings
    elif has_oral:
        return ExamFormat.VAN_DAP, ProvenanceSource.QD1059, warnings

    warnings.append(f"Không thể tự động phân loại hình thức thi '{hinh_thuc_thi_text}'; tạm đề xuất Trắc nghiệm.")
    return ExamFormat.TRAC_NGHIEM, ProvenanceSource.GIA_DINH, warnings


def calculate_minimum_bank_scale(hinh_thuc: ExamFormat, so_tin_chi: int, exam_specs: Dict) -> BankScaleConfig:
    """Tính quy mô ngân hàng tối thiểu theo Điều 25 QĐ-1059.
    - Trắc nghiệm: 50 câu / tín chỉ.
    - Tự luận: 3 đề / tín chỉ x số câu mỗi đề (các đề không dùng chung câu).
    - Kết hợp: tính riêng cho phần TN và phần TL.
    - Vấn đáp: 10 câu / tín chỉ và không ít hơn 10 x số câu mỗi phiếu (Điều 12.3).
    """
    scale = BankScaleConfig()

    if hinh_thuc == ExamFormat.TRAC_NGHIEM:
        scale.trac_nghiem = so_tin_chi * 50
    elif hinh_thuc == ExamFormat.TU_LUAN:
        so_cau_de = exam_specs.get("tu_luan", {}).get("so_cau_moi_de", 5)
        scale.tu_luan = so_tin_chi * 3 * so_cau_de
    elif hinh_thuc == ExamFormat.TN_KET_HOP_TL:
        # 3 đề / tín chỉ
        so_cau_tn = exam_specs.get("trac_nghiem", {}).get("so_cau", 20)
        so_cau_tl = exam_specs.get("tu_luan", {}).get("so_cau", 3)
        scale.trac_nghiem = so_tin_chi * 3 * so_cau_tn
        scale.tu_luan = so_tin_chi * 3 * so_cau_tl
    elif hinh_thuc == ExamFormat.VAN_DAP:
        so_cau_phieu = exam_specs.get("van_dap", {}).get("so_cau_moi_phieu", 2)
        min_theo_tc = so_tin_chi * 10
        min_theo_phieu = 10 * so_cau_phieu
        scale.van_dap = max(min_theo_tc, min_theo_phieu)

    return scale


def propose_exam_policy(
    syllabus: Syllabus,
    override_format: Optional[ExamFormat] = None,
    override_time: Optional[int] = None,
) -> Tuple[ExamConfig, List[str]]:
    """Đề xuất chính sách thi hoàn chỉnh kèm nhãn provenance cho học phần."""
    all_warnings: List[str] = []
    if override_format is not None:
        hinh_thuc = override_format
        format_source = ProvenanceSource.NGUOI_DUNG
    else:
        hinh_thuc, format_source, format_warns = detect_exam_format(syllabus.hinh_thuc_thi)
        all_warnings.extend(format_warns)

    qd_cfg = app_config.qd1059
    default_specs = qd_cfg.get("default_exam_specs", {})
    provenance: Dict[str, ProvenanceSource] = {"hinh_thuc": format_source}

    so_tc = syllabus.so_tin_chi
    thoi_gian_phut = 60
    mcq_cfg: Optional[MCQExamConfig] = None
    essay_cfg: Optional[EssayExamConfig] = None
    oral_cfg: Optional[OralExamConfig] = None

    if hinh_thuc == ExamFormat.TRAC_NGHIEM:
        thoi_gian_phut = override_time if override_time else 60
        provenance["thoi_gian_lam_bai_phut"] = ProvenanceSource.NGUOI_DUNG if override_time else ProvenanceSource.QD1059
        spec = default_specs.get("trac_nghiem", {})
        mcq_cfg = MCQExamConfig(
            so_cau_moi_de=spec.get("so_cau_moi_de", 40),
            diem_tong=spec.get("thang_diem", 10.0),
        )
        provenance["trac_nghiem.so_cau_moi_de"] = ProvenanceSource.MAU_TRUONG

    elif hinh_thuc == ExamFormat.TU_LUAN:
        # Điều 10: 60 hoặc 90 phút (<= 3 tín chỉ), 120 phút (> 3 tín chỉ)
        if override_time:
            thoi_gian_phut = override_time
            provenance["thoi_gian_lam_bai_phut"] = ProvenanceSource.NGUOI_DUNG
        elif syllabus.thoi_gian_thi_phut in (60, 90, 120) and (so_tc <= 3 or syllabus.thoi_gian_thi_phut == 120):
            thoi_gian_phut = int(syllabus.thoi_gian_thi_phut)
            provenance["thoi_gian_lam_bai_phut"] = ProvenanceSource.QD1059
        else:
            thoi_gian_phut = 90 if so_tc <= 3 else 120
            provenance["thoi_gian_lam_bai_phut"] = ProvenanceSource.QD1059

        if thoi_gian_phut <= 60:
            spec = default_specs.get("tu_luan_60p", {})
            default_so_cau, default_diem = 4, 2.5
        else:
            spec = default_specs.get("tu_luan_90p_120p", {})
            default_so_cau, default_diem = 5, 2.0

        essay_cfg = EssayExamConfig(
            so_cau_moi_de=spec.get("so_cau_moi_de", default_so_cau),
            diem_moi_cau=spec.get("diem_moi_cau", default_diem),
        )
        provenance["tu_luan.so_cau_moi_de"] = ProvenanceSource.MAU_TRUONG

    elif hinh_thuc == ExamFormat.TN_KET_HOP_TL:
        thoi_gian_phut = override_time if override_time else (90 if so_tc <= 3 else 120)
        provenance["thoi_gian_lam_bai_phut"] = ProvenanceSource.NGUOI_DUNG if override_time else ProvenanceSource.QD1059
        comb_spec = default_specs.get("tn_ket_hop_tl", {})
        tn_part = comb_spec.get("trac_nghiem", {})
        tl_part = comb_spec.get("tu_luan", {})

        tl_count = tl_part.get("so_cau", 3)
        mcq_cfg = MCQExamConfig(so_cau_moi_de=tn_part.get("so_cau", 20), diem_tong=tn_part.get("diem_tong", 4.0))
        essay_cfg = EssayExamConfig(
            so_cau_moi_de=tl_count,
            diem_moi_cau=round(tl_part.get("diem_tong", 6.0) / max(1, tl_count), 2)
        )
        provenance["trac_nghiem.so_cau_moi_de"] = ProvenanceSource.MAU_TRUONG
        provenance["tu_luan.so_cau_moi_de"] = ProvenanceSource.MAU_TRUONG

    elif hinh_thuc == ExamFormat.VAN_DAP:
        spec = default_specs.get("van_dap", {})
        oral_cfg = OralExamConfig(
            chuan_bi_phut=15,
            tra_loi_phut=10,
            so_cau_moi_phieu=spec.get("so_cau_moi_phieu", 2),
        )
        thoi_gian_phut = override_time if override_time else (oral_cfg.chuan_bi_phut + oral_cfg.tra_loi_phut)
        provenance["thoi_gian_lam_bai_phut"] = ProvenanceSource.NGUOI_DUNG if override_time else ProvenanceSource.QD1059
        provenance["van_dap.so_cau_moi_phieu"] = ProvenanceSource.MAU_TRUONG

    # Tính quy mô ngân hàng
    exam_specs_dict = {
        "trac_nghiem": {"so_cau": mcq_cfg.so_cau_moi_de if mcq_cfg else 0},
        "tu_luan": {"so_cau_moi_de": essay_cfg.so_cau_moi_de if essay_cfg else 0, "so_cau": essay_cfg.so_cau_moi_de if essay_cfg else 0},
        "van_dap": {"so_cau_moi_phieu": oral_cfg.so_cau_moi_phieu if oral_cfg else 2},
    }
    bank_scale = calculate_minimum_bank_scale(hinh_thuc, so_tc, exam_specs_dict)
    provenance["quy_mo_ngan_hang"] = ProvenanceSource.QD1059

    config = ExamConfig(
        hinh_thuc=hinh_thuc,
        thoi_gian_lam_bai_phut=thoi_gian_phut,
        thang_diem=10.0,
        trac_nghiem=mcq_cfg,
        tu_luan=essay_cfg,
        van_dap=oral_cfg,
        quy_mo_ngan_hang=bank_scale,
        tai_lieu_duoc_su_dung="Không được sử dụng tài liệu",
        nguon=provenance,
        ly_do_ngoai_le=None,
        is_confirmed=False,
    )

    return config, all_warnings


def sanitize_exam_config_by_format(config: ExamConfig) -> ExamConfig:
    """Dọn sạch các tham số thuộc hình thức thi khác để tránh dữ liệu cũ tồn đọng khi đổi hình thức."""
    cleaned = config.model_copy(deep=True)

    if cleaned.hinh_thuc == ExamFormat.TRAC_NGHIEM:
        cleaned.tu_luan = None
        cleaned.van_dap = None
        cleaned.quy_mo_ngan_hang.tu_luan = 0
        cleaned.quy_mo_ngan_hang.van_dap = 0
    elif cleaned.hinh_thuc == ExamFormat.TU_LUAN:
        cleaned.trac_nghiem = None
        cleaned.van_dap = None
        cleaned.quy_mo_ngan_hang.trac_nghiem = 0
        cleaned.quy_mo_ngan_hang.van_dap = 0
    elif cleaned.hinh_thuc == ExamFormat.TN_KET_HOP_TL:
        cleaned.van_dap = None
        cleaned.quy_mo_ngan_hang.van_dap = 0
    elif cleaned.hinh_thuc == ExamFormat.VAN_DAP:
        cleaned.trac_nghiem = None
        cleaned.tu_luan = None
        cleaned.quy_mo_ngan_hang.trac_nghiem = 0
        cleaned.quy_mo_ngan_hang.tu_luan = 0
        if cleaned.van_dap:
            cleaned.thoi_gian_lam_bai_phut = cleaned.van_dap.chuan_bi_phut + cleaned.van_dap.tra_loi_phut

    return cleaned


def validate_exam_policy(config: ExamConfig, so_tin_chi: int) -> Tuple[bool, List[str]]:
    """Kiểm tra tính hợp lệ của chính sách thi trước khi xác nhận.
    Nếu quy mô ngân hàng dưới mức tối thiểu theo Điều 25 QĐ-1059, bắt buộc phải có lý do ngoại lệ (Điều 25.5).
    """
    errors: List[str] = []
    
    exam_specs_dict = {
        "trac_nghiem": {"so_cau": config.trac_nghiem.so_cau_moi_de if config.trac_nghiem else 0},
        "tu_luan": {"so_cau_moi_de": config.tu_luan.so_cau_moi_de if config.tu_luan else 0, "so_cau": config.tu_luan.so_cau_moi_de if config.tu_luan else 0},
        "van_dap": {"so_cau_moi_phieu": config.van_dap.so_cau_moi_phieu if config.van_dap else 2},
    }
    min_scale = calculate_minimum_bank_scale(config.hinh_thuc, so_tin_chi, exam_specs_dict)

    is_below_minimum = False
    if config.hinh_thuc == ExamFormat.TRAC_NGHIEM:
        if config.quy_mo_ngan_hang.trac_nghiem < min_scale.trac_nghiem:
            is_below_minimum = True
    elif config.hinh_thuc == ExamFormat.TU_LUAN:
        if config.quy_mo_ngan_hang.tu_luan < min_scale.tu_luan:
            is_below_minimum = True
    elif config.hinh_thuc == ExamFormat.TN_KET_HOP_TL:
        if (config.quy_mo_ngan_hang.trac_nghiem < min_scale.trac_nghiem or
            config.quy_mo_ngan_hang.tu_luan < min_scale.tu_luan):
            is_below_minimum = True
    elif config.hinh_thuc == ExamFormat.VAN_DAP:
        if config.quy_mo_ngan_hang.van_dap < min_scale.van_dap:
            is_below_minimum = True

    if is_below_minimum and not config.ly_do_ngoai_le:
        errors.append(
            f"Quy mô ngân hàng thiết lập đang thấp hơn mức tối thiểu quy định tại Điều 25 QĐ-1059. "
            "Bắt buộc phải điền Lý do ngoại lệ (Điều 25.5) để được phép xác nhận."
        )

    # Kiểm tra thang điểm
    if config.hinh_thuc == ExamFormat.TN_KET_HOP_TL:
        tn_diem = config.trac_nghiem.diem_tong if config.trac_nghiem else 0.0
        tl_diem = (config.tu_luan.so_cau_moi_de * config.tu_luan.diem_moi_cau) if config.tu_luan else 0.0
        if abs((tn_diem + tl_diem) - config.thang_diem) > 0.05:
            errors.append(f"Tổng điểm trắc nghiệm ({tn_diem}) và tự luận ({round(tl_diem, 2)}) phải bằng thang điểm ({config.thang_diem}).")
    elif config.hinh_thuc == ExamFormat.TU_LUAN and config.tu_luan:
        tl_total = config.tu_luan.so_cau_moi_de * config.tu_luan.diem_moi_cau
        if abs(tl_total - config.thang_diem) > 0.1:
            errors.append(f"Tổng điểm tự luận ({round(tl_total, 2)}) phải bằng thang điểm ({config.thang_diem}).")

    return len(errors) == 0, errors

