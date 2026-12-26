"""Exam Policy proposal engine based on QĐ-1059 and school templates."""

from typing import Dict, List, Optional, Tuple
from app.core.config import get_app_config
from app.schemas.common import ProvenanceSource
from app.schemas.exam_policy import (
    BankScaleConfig,
    EssayExamConfig,
    ExamConfig,
    ExamFormat,
    MCQExamConfig,
    OralExamConfig,
)
from app.schemas.syllabus import Syllabus

UNSUPPORTED_FORMATS = [
    "thực hành",
    "tiểu luận",
    "bài tập lớn",
    "đồ án",
    "đồ án tốt nghiệp",
    "khóa luận",
]


def _get_qd1059() -> Dict:
    return get_app_config().qd1059 or {}


def detect_exam_format(hinh_thuc_thi_text: Optional[str]) -> Tuple[ExamFormat, ProvenanceSource, List[str]]:
    """Nhận diện hình thức thi từ văn bản đề cương chi tiết (SPEC Điều 9 & 9.2 QĐ-1059)."""
    warnings: List[str] = []
    if not hinh_thuc_thi_text:
        warnings.append("Đề cương không ghi rõ hình thức thi; tạm đề xuất 'Trắc nghiệm' với nhãn giả định cần xác nhận.")
        return ExamFormat.TRAC_NGHIEM, ProvenanceSource.GIA_DINH, warnings

    text = hinh_thuc_thi_text.lower()

    for unsup in UNSUPPORTED_FORMATS:
        if unsup in text:
            warnings.append(
                f"Đề cương có đề cập hình thức '{unsup}' nhưng Nhà trường chưa ban hành mẫu Word tương ứng. "
                "Hệ thống tạm chọn hình thức gần nhất hoặc cần giảng viên chọn lại."
            )

    has_mcq = "trắc nghiệm" in text
    has_essay = "tự luận" in text
    has_oral = "vấn đáp" in text
    has_combined_kw = "kết hợp" in text

    detected_list: List[ExamFormat] = []
    if has_mcq:
        detected_list.append(ExamFormat.TRAC_NGHIEM)
    if has_essay:
        detected_list.append(ExamFormat.TU_LUAN)
    if has_oral:
        detected_list.append(ExamFormat.VAN_DAP)

    # Trắc nghiệm kết hợp tự luận tường minh (không ghi thêm hình thức thứ 3 và không phải lựa chọn 'hoặc')
    if has_mcq and has_essay and not has_oral:
        if has_combined_kw or ("hoặc" not in text and "/" not in text):
            return ExamFormat.TN_KET_HOP_TL, ProvenanceSource.QD1059, warnings
        warnings.append(
            "Điều 9.2 QĐ-1059: Đề cương ghi nhiều hình thức thi ('trắc nghiệm', 'tự luận'). "
            "Giảng viên vui lòng chọn một hình thức chính thức."
        )
        return ExamFormat.TRAC_NGHIEM, ProvenanceSource.GIA_DINH, warnings

    if len(detected_list) >= 2:
        labels = ", ".join(f.value for f in detected_list)
        warnings.append(
            f"Điều 9.2 QĐ-1059: Đề cương ghi từ hai hình thức trở lên ({labels}). "
            "Giảng viên vui lòng chọn một hình thức thi chính thức."
        )
        return detected_list[0], ProvenanceSource.GIA_DINH, warnings

    if has_mcq:
        return ExamFormat.TRAC_NGHIEM, ProvenanceSource.QD1059, warnings
    if has_essay:
        return ExamFormat.TU_LUAN, ProvenanceSource.QD1059, warnings
    if has_oral:
        return ExamFormat.VAN_DAP, ProvenanceSource.QD1059, warnings

    warnings.append(f"Không thể tự động phân loại hình thức thi '{hinh_thuc_thi_text}'; tạm đề xuất Trắc nghiệm.")
    return ExamFormat.TRAC_NGHIEM, ProvenanceSource.GIA_DINH, warnings


def get_allowed_dieu10_times(hinh_thuc: ExamFormat, so_tin_chi: int) -> List[int]:
    """Lấy danh sách thời gian làm bài chuẩn theo Điều 10 QĐ-1059 từ config/qd1059.yaml."""
    qd_cfg = _get_qd1059()
    time_limits = qd_cfg.get("time_limits", {})
    if hinh_thuc == ExamFormat.TRAC_NGHIEM:
        opts = time_limits.get("trac_nghiem_options") or [time_limits.get("trac_nghiem", 60)]
        return [int(x) for x in opts]
    if hinh_thuc in (ExamFormat.TU_LUAN, ExamFormat.TN_KET_HOP_TL):
        if so_tin_chi <= 3:
            opts = time_limits.get("tu_luan_le_3tc_options") or [60, 90]
        else:
            opts = time_limits.get("tu_luan_gt_3tc_options") or [time_limits.get("tu_luan_gt_3tc", 120)]
        return [int(x) for x in opts]
    if hinh_thuc == ExamFormat.VAN_DAP:
        vd = time_limits.get("van_dap", {})
        min_total = int(vd.get("chuan_bi_min_phut", 10)) + int(vd.get("tra_loi_min_phut", 5))
        max_total = int(vd.get("chuan_bi_max_phut", 15)) + int(vd.get("tra_loi_max_phut", 10))
        return list(range(min_total, max_total + 1))
    return []


def collect_policy_warnings(config: ExamConfig, so_tin_chi: int) -> List[str]:
    """Thu thập cảnh báo quy chế (Điều 10 thời gian 'Khác', Điều 25 quy mô)."""
    warnings: List[str] = []
    qd_cfg = _get_qd1059()
    time_limits = qd_cfg.get("time_limits", {})

    if config.hinh_thuc == ExamFormat.VAN_DAP:
        vd_limits = time_limits.get("van_dap", {})
        prep_min = int(vd_limits.get("chuan_bi_min_phut", 10))
        prep_max = int(vd_limits.get("chuan_bi_max_phut", 15))
        ans_min = int(vd_limits.get("tra_loi_min_phut", 5))
        ans_max = int(vd_limits.get("tra_loi_max_phut", 10))
        if config.van_dap:
            if not (prep_min <= config.van_dap.chuan_bi_phut <= prep_max):
                warnings.append(
                    f"Cảnh báo 'Khác' (Điều 10 QĐ-1059): Thời gian chuẩn bị vấn đáp ({config.van_dap.chuan_bi_phut} phút) "
                    f"nằm ngoài khoảng quy định {prep_min}–{prep_max} phút."
                )
            if not (ans_min <= config.van_dap.tra_loi_phut <= ans_max):
                warnings.append(
                    f"Cảnh báo 'Khác' (Điều 10 QĐ-1059): Thời gian trả lời vấn đáp ({config.van_dap.tra_loi_phut} phút) "
                    f"nằm ngoài khoảng quy định {ans_min}–{ans_max} phút."
                )
    else:
        allowed_times = get_allowed_dieu10_times(config.hinh_thuc, so_tin_chi)
        if config.thoi_gian_lam_bai_phut is not None and allowed_times:
            if int(config.thoi_gian_lam_bai_phut) not in allowed_times:
                allowed_str = ", ".join(f"{t} phút" for t in allowed_times)
                warnings.append(
                    f"Cảnh báo 'Khác' (Điều 10 QĐ-1059): Thời gian làm bài {config.thoi_gian_lam_bai_phut} phút "
                    f"không nằm trong danh sách chuẩn ({allowed_str}) cho học phần {so_tin_chi} tín chỉ."
                )

    return warnings


def calculate_minimum_bank_scale(hinh_thuc: ExamFormat, so_tin_chi: int, exam_specs: Dict) -> BankScaleConfig:
    """Tính quy mô ngân hàng tối thiểu theo Điều 25 QĐ-1059 đọc từ config/qd1059.yaml (không hardcode)."""
    qd_cfg = _get_qd1059()
    rates = qd_cfg.get("questions_per_credit", {})
    default_specs = qd_cfg.get("default_exam_specs", {})

    mcq_rate = int(rates.get("trac_nghiem", 50))
    essay_exams_per_credit = int(rates.get("tu_luan_de", 3))
    combined_exams_per_credit = int(rates.get("ket_hop_de", 3))
    oral_rate = int(rates.get("van_dap_cau", 10))
    oral_min_exams = int(rates.get("van_dap_min_de", 10))

    scale = BankScaleConfig()

    if hinh_thuc == ExamFormat.TRAC_NGHIEM:
        scale.trac_nghiem = so_tin_chi * mcq_rate
    elif hinh_thuc == ExamFormat.TU_LUAN:
        default_essay_q = int(default_specs.get("tu_luan_90p_120p", {}).get("so_cau_moi_de", 5))
        so_cau_de = int(exam_specs.get("tu_luan", {}).get("so_cau_moi_de", default_essay_q))
        scale.tu_luan = so_tin_chi * essay_exams_per_credit * so_cau_de
    elif hinh_thuc == ExamFormat.TN_KET_HOP_TL:
        comb_def = default_specs.get("tn_ket_hop_tl", {})
        default_tn = int(comb_def.get("trac_nghiem", {}).get("so_cau", 20))
        default_tl = int(comb_def.get("tu_luan", {}).get("so_cau", 3))
        so_cau_tn = int(exam_specs.get("trac_nghiem", {}).get("so_cau", default_tn))
        so_cau_tl = int(exam_specs.get("tu_luan", {}).get("so_cau", default_tl))
        scale.trac_nghiem = so_tin_chi * combined_exams_per_credit * so_cau_tn
        scale.tu_luan = so_tin_chi * combined_exams_per_credit * so_cau_tl
    elif hinh_thuc == ExamFormat.VAN_DAP:
        default_oral_q = int(default_specs.get("van_dap", {}).get("so_cau_moi_phieu", 2))
        so_cau_phieu = int(exam_specs.get("van_dap", {}).get("so_cau_moi_phieu", default_oral_q))
        min_theo_tc = so_tin_chi * oral_rate
        min_theo_phieu = oral_min_exams * so_cau_phieu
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

    qd_cfg = _get_qd1059()
    default_specs = qd_cfg.get("default_exam_specs", {})
    time_limits = qd_cfg.get("time_limits", {})
    provenance: Dict[str, ProvenanceSource] = {"hinh_thuc": format_source}

    so_tc = syllabus.so_tin_chi
    thoi_gian_phut = int(time_limits.get("trac_nghiem", 60))
    mcq_cfg: Optional[MCQExamConfig] = None
    essay_cfg: Optional[EssayExamConfig] = None
    oral_cfg: Optional[OralExamConfig] = None

    if hinh_thuc == ExamFormat.TRAC_NGHIEM:
        default_mcq_time = int(time_limits.get("trac_nghiem", 60))
        thoi_gian_phut = int(override_time) if override_time else default_mcq_time
        provenance["thoi_gian_lam_bai_phut"] = ProvenanceSource.NGUOI_DUNG if override_time else ProvenanceSource.QD1059
        spec = default_specs.get("trac_nghiem", {})
        mcq_cfg = MCQExamConfig(
            so_cau_moi_de=int(spec.get("so_cau_moi_de", 40)),
            diem_tong=float(spec.get("thang_diem", 10.0)),
        )
        provenance["trac_nghiem.so_cau_moi_de"] = ProvenanceSource.MAU_TRUONG

    elif hinh_thuc == ExamFormat.TU_LUAN:
        allowed_essay_times = get_allowed_dieu10_times(ExamFormat.TU_LUAN, so_tc)
        if override_time:
            thoi_gian_phut = int(override_time)
            provenance["thoi_gian_lam_bai_phut"] = ProvenanceSource.NGUOI_DUNG
        elif syllabus.thoi_gian_thi_phut and int(syllabus.thoi_gian_thi_phut) in allowed_essay_times:
            thoi_gian_phut = int(syllabus.thoi_gian_thi_phut)
            provenance["thoi_gian_lam_bai_phut"] = ProvenanceSource.QD1059
        else:
            thoi_gian_phut = max(allowed_essay_times) if allowed_essay_times else (90 if so_tc <= 3 else 120)
            provenance["thoi_gian_lam_bai_phut"] = ProvenanceSource.QD1059

        if thoi_gian_phut <= 60:
            spec = default_specs.get("tu_luan_60p", {})
            default_so_cau, default_diem = 4, 2.5
        else:
            spec = default_specs.get("tu_luan_90p_120p", {})
            default_so_cau, default_diem = 5, 2.0

        essay_cfg = EssayExamConfig(
            so_cau_moi_de=int(spec.get("so_cau_moi_de", default_so_cau)),
            diem_moi_cau=float(spec.get("diem_moi_cau", default_diem)),
        )
        provenance["tu_luan.so_cau_moi_de"] = ProvenanceSource.MAU_TRUONG

    elif hinh_thuc == ExamFormat.TN_KET_HOP_TL:
        allowed_comb_times = get_allowed_dieu10_times(ExamFormat.TN_KET_HOP_TL, so_tc)
        default_comb_time = max(allowed_comb_times) if allowed_comb_times else (90 if so_tc <= 3 else 120)
        thoi_gian_phut = int(override_time) if override_time else default_comb_time
        provenance["thoi_gian_lam_bai_phut"] = ProvenanceSource.NGUOI_DUNG if override_time else ProvenanceSource.QD1059
        comb_spec = default_specs.get("tn_ket_hop_tl", {})
        tn_part = comb_spec.get("trac_nghiem", {})
        tl_part = comb_spec.get("tu_luan", {})

        tl_count = int(tl_part.get("so_cau", 3))
        mcq_cfg = MCQExamConfig(
            so_cau_moi_de=int(tn_part.get("so_cau", 20)),
            diem_tong=float(tn_part.get("diem_tong", 4.0)),
        )
        essay_cfg = EssayExamConfig(
            so_cau_moi_de=tl_count,
            diem_moi_cau=round(float(tl_part.get("diem_tong", 6.0)) / max(1, tl_count), 2),
        )
        provenance["trac_nghiem.so_cau_moi_de"] = ProvenanceSource.MAU_TRUONG
        provenance["tu_luan.so_cau_moi_de"] = ProvenanceSource.MAU_TRUONG

    elif hinh_thuc == ExamFormat.VAN_DAP:
        spec = default_specs.get("van_dap", {})
        vd_limits = time_limits.get("van_dap", {})
        prep_max = int(vd_limits.get("chuan_bi_max_phut", 15))
        ans_max = int(vd_limits.get("tra_loi_max_phut", 10))
        oral_cfg = OralExamConfig(
            chuan_bi_phut=prep_max,
            tra_loi_phut=ans_max,
            so_cau_moi_phieu=int(spec.get("so_cau_moi_phieu", 2)),
        )
        thoi_gian_phut = int(override_time) if override_time else (oral_cfg.chuan_bi_phut + oral_cfg.tra_loi_phut)
        provenance["thoi_gian_lam_bai_phut"] = ProvenanceSource.NGUOI_DUNG if override_time else ProvenanceSource.QD1059
        provenance["van_dap.so_cau_moi_phieu"] = ProvenanceSource.MAU_TRUONG

    exam_specs_dict = {
        "trac_nghiem": {"so_cau": mcq_cfg.so_cau_moi_de if mcq_cfg else 0},
        "tu_luan": {
            "so_cau_moi_de": essay_cfg.so_cau_moi_de if essay_cfg else 0,
            "so_cau": essay_cfg.so_cau_moi_de if essay_cfg else 0,
        },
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

    all_warnings.extend(collect_policy_warnings(config, so_tc))
    config.warnings = all_warnings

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
    """Kiểm tra tính hợp lệ của chính sách thi trước khi xác nhận (Điều 10, Điều 24.2 N13, Điều 25.5)."""
    errors: List[str] = []

    exam_specs_dict = {
        "trac_nghiem": {"so_cau": config.trac_nghiem.so_cau_moi_de if config.trac_nghiem else 0},
        "tu_luan": {
            "so_cau_moi_de": config.tu_luan.so_cau_moi_de if config.tu_luan else 0,
            "so_cau": config.tu_luan.so_cau_moi_de if config.tu_luan else 0,
        },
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
        if (
            config.quy_mo_ngan_hang.trac_nghiem < min_scale.trac_nghiem
            or config.quy_mo_ngan_hang.tu_luan < min_scale.tu_luan
        ):
            is_below_minimum = True
    elif config.hinh_thuc == ExamFormat.VAN_DAP:
        if config.quy_mo_ngan_hang.van_dap < min_scale.van_dap:
            is_below_minimum = True

    if is_below_minimum and not (config.ly_do_ngoai_le or "").strip():
        errors.append(
            "Quy mô ngân hàng thiết lập đang thấp hơn mức tối thiểu quy định tại Điều 25 QĐ-1059. "
            "Bắt buộc phải điền Lý do ngoại lệ (Điều 25.5) để được phép xác nhận."
        )

    # Điều 24.2 QĐ-1059 (N13): Bắt buộc ghi rõ quy định sử dụng tài liệu
    if not (config.tai_lieu_duoc_su_dung or "").strip():
        errors.append(
            "Điều 24.2 QĐ-1059 (N13): Phải ghi rõ thông tin tài liệu được hoặc không được sử dụng trong phòng thi."
        )

    # Kiểm tra thang điểm
    if config.hinh_thuc == ExamFormat.TN_KET_HOP_TL:
        tn_diem = config.trac_nghiem.diem_tong if config.trac_nghiem else 0.0
        tl_diem = (config.tu_luan.so_cau_moi_de * config.tu_luan.diem_moi_cau) if config.tu_luan else 0.0
        if abs((tn_diem + tl_diem) - config.thang_diem) > 0.05:
            errors.append(
                f"Tổng điểm trắc nghiệm ({tn_diem}) và tự luận ({round(tl_diem, 2)}) phải bằng thang điểm ({config.thang_diem})."
            )
    elif config.hinh_thuc == ExamFormat.TU_LUAN and config.tu_luan:
        tl_total = config.tu_luan.so_cau_moi_de * config.tu_luan.diem_moi_cau
        if abs(tl_total - config.thang_diem) > 0.1:
            errors.append(f"Tổng điểm tự luận ({round(tl_total, 2)}) phải bằng thang điểm ({config.thang_diem}).")

    return len(errors) == 0, errors
