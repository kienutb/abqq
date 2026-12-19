"""Unit and integration tests for Exam Policy engine (QĐ-1059)."""

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.models.course import CourseModel, SyllabusModel
from app.schemas.common import ProvenanceSource
from app.schemas.exam_policy import ExamConfig, ExamFormat, BankScaleConfig
from app.schemas.syllabus import Syllabus, CLO, ModuleSource
from app.services.policy.engine import (
    detect_exam_format,
    calculate_minimum_bank_scale,
    propose_exam_policy,
    validate_exam_policy,
)


def test_detect_exam_format_supported():
    """Kiểm tra nhận diện các hình thức thi hợp lệ và cảnh báo hình thức chưa hỗ trợ."""
    fmt, src, warns = detect_exam_format("Thi trắc nghiệm trên máy tính 60 phút")
    assert fmt == ExamFormat.TRAC_NGHIEM
    assert src == ProvenanceSource.QD1059
    assert len(warns) == 0

    fmt2, src2, warns2 = detect_exam_format("Tự luận viết trên giấy")
    assert fmt2 == ExamFormat.TU_LUAN

    fmt3, src3, warns3 = detect_exam_format("Trắc nghiệm kết hợp tự luận")
    assert fmt3 == ExamFormat.TN_KET_HOP_TL

    fmt4, src4, warns4 = detect_exam_format("Thi vấn đáp trực tiếp")
    assert fmt4 == ExamFormat.VAN_DAP

    # Hình thức chưa hỗ trợ
    fmt5, _, warns5 = detect_exam_format("Thực hành trong phòng máy")
    assert any("chưa ban hành mẫu" in w for w in warns5)


def test_calculate_minimum_bank_scale():
    """Kiểm tra tính quy mô ngân hàng tối thiểu chuẩn xác theo Điều 25 QĐ-1059."""
    # 1. Trắc nghiệm: 3 tín chỉ x 50 = 150 câu
    scale_mcq = calculate_minimum_bank_scale(ExamFormat.TRAC_NGHIEM, 3, {})
    assert scale_mcq.trac_nghiem == 150

    # 2. Tự luận: 3 tín chỉ x 3 đề x 5 câu/đề = 45 câu
    scale_essay = calculate_minimum_bank_scale(ExamFormat.TU_LUAN, 3, {"tu_luan": {"so_cau_moi_de": 5}})
    assert scale_essay.tu_luan == 45

    # 3. Vấn đáp: 1 tín chỉ -> max(10, 20) = 20 câu (vì tối thiểu 10 đề x 2 câu/phiếu)
    scale_oral_1tc = calculate_minimum_bank_scale(ExamFormat.VAN_DAP, 1, {"van_dap": {"so_cau_moi_phieu": 2}})
    assert scale_oral_1tc.van_dap == 20

    # 4. Vấn đáp: 3 tín chỉ -> max(30, 20) = 30 câu
    scale_oral_3tc = calculate_minimum_bank_scale(ExamFormat.VAN_DAP, 3, {"van_dap": {"so_cau_moi_phieu": 2}})
    assert scale_oral_3tc.van_dap == 30


def test_propose_exam_policy():
    """Kiểm tra hàm đề xuất chính sách đề thi từ Syllabus."""
    syllabus = Syllabus(
        ten_hoc_phan="Hệ quản trị CSDL",
        ma_hoc_phan="CSDL01",
        so_tin_chi=3,
        hinh_thuc_thi="Trắc nghiệm",
        clos=[CLO(id="CLO1", noi_dung="Thiết kế CSDL")],
        modules=[
            ModuleSource(id="M1", ten="Mô hình ER", so_tiet=15, ma_kien_thuc="C1"),
            ModuleSource(id="M2", ten="Đại số quan hệ", so_tiet=15, ma_kien_thuc="C2"),
            ModuleSource(id="M3", ten="SQL", so_tiet=15, ma_kien_thuc="C3"),
        ],
    )

    policy, warnings = propose_exam_policy(syllabus)
    assert policy.hinh_thuc == ExamFormat.TRAC_NGHIEM
    assert policy.thoi_gian_lam_bai_phut == 60
    assert policy.quy_mo_ngan_hang.trac_nghiem == 150
    assert policy.trac_nghiem is not None
    assert policy.trac_nghiem.so_cau_moi_de == 40
    # Nguồn provenance
    assert policy.nguon["hinh_thuc"] == ProvenanceSource.QD1059
    assert policy.nguon["quy_mo_ngan_hang"] == ProvenanceSource.QD1059


def test_validate_exam_policy_exception_requirement():
    """Kiểm tra bắt buộc có lý do ngoại lệ nếu quy mô dưới mức tối thiểu (Điều 25.5 QĐ-1059)."""
    # Cấu hình dưới mức tối thiểu (3 tín chỉ trắc nghiệm tối thiểu 150, ở đây đặt 100)
    config = ExamConfig(
        hinh_thuc=ExamFormat.TRAC_NGHIEM,
        thoi_gian_lam_bai_phut=60,
        quy_mo_ngan_hang=BankScaleConfig(trac_nghiem=100),
        ly_do_ngoai_le=None,
    )
    is_valid, errors = validate_exam_policy(config, so_tin_chi=3)
    assert is_valid is False
    assert any("Lý do ngoại lệ" in err for err in errors)

    # Khi có lý do ngoại lệ
    config.ly_do_ngoai_le = "Học phần đặc thù đã được Hội đồng Khoa duyệt theo văn bản 123/TB-ĐHT"
    is_valid2, errors2 = validate_exam_policy(config, so_tin_chi=3)
    assert is_valid2 is True
    assert len(errors2) == 0


def test_exam_policy_api_flow(client: TestClient, db_session: Session):
    """Kiểm tra API đề xuất, cập nhật và xác nhận chính sách thi."""
    # 1. Tạo trước Course và Syllabus
    course = CourseModel(ma_hoc_phan="KT101", ten_hoc_phan="Kinh tế lượng", so_tin_chi=2)
    db_session.add(course)
    db_session.flush()

    syllabus = SyllabusModel(
        course_id=course.id,
        clos=[{"id": "CLO1", "noi_dung": "Mô hình hồi quy"}],
        is_confirmed=1,
    )
    db_session.add(syllabus)
    db_session.commit()

    # 2. Gọi API propose
    propose_res = client.get(f"/api/v1/courses/{course.id}/exam-policy/propose")
    assert propose_res.status_code == 200
    prop_data = propose_res.json()
    assert prop_data["config"]["quy_mo_ngan_hang"]["trac_nghiem"] == 100

    # 3. Giảng viên cập nhật chính sách tăng lên 120 câu
    policy_update = prop_data["config"]
    policy_update["quy_mo_ngan_hang"]["trac_nghiem"] = 120
    put_res = client.put(f"/api/v1/courses/{course.id}/exam-policy", json=policy_update)
    assert put_res.status_code == 200
    assert put_res.json()["quy_mo_ngan_hang"]["trac_nghiem"] == 120

    # 4. Xác nhận chính sách thi
    confirm_res = client.post(f"/api/v1/courses/{course.id}/exam-policy/confirm")
    assert confirm_res.status_code == 200
    assert confirm_res.json()["status"] == "confirmed"


def test_propose_policy_override_format_syncs_all_params(client: TestClient, db_session: Session):
    """Kiểm tra GET /exam-policy/propose?hinh_thuc=... đồng bộ đầy đủ mọi tham số theo QĐ-1059."""
    # Học phần 2 tín chỉ (<= 3 TC)
    c2 = CourseModel(ma_hoc_phan="SYNC_2TC", ten_hoc_phan="Cấu trúc dữ liệu", so_tin_chi=2)
    # Học phần 4 tín chỉ (> 3 TC)
    c4 = CourseModel(ma_hoc_phan="SYNC_4TC", ten_hoc_phan="Đồ án chuyên ngành", so_tin_chi=4)
    db_session.add_all([c2, c4])
    db_session.flush()

    db_session.add_all([
        SyllabusModel(course_id=c2.id, clos=[{"id": "CLO1", "noi_dung": "CLO1"}], is_confirmed=1),
        SyllabusModel(course_id=c4.id, clos=[{"id": "CLO1", "noi_dung": "CLO1"}], is_confirmed=1),
    ])
    db_session.commit()

    # 1. Trắc nghiệm (2 TC -> 60p, 40 câu, NH 100 câu)
    r_mcq = client.get(f"/api/v1/courses/{c2.id}/exam-policy/propose?hinh_thuc=trac_nghiem")
    assert r_mcq.status_code == 200
    cfg_mcq = r_mcq.json()["config"]
    assert cfg_mcq["hinh_thuc"] == "trac_nghiem"
    assert cfg_mcq["thoi_gian_lam_bai_phut"] == 60
    assert cfg_mcq["trac_nghiem"]["so_cau_moi_de"] == 40
    assert cfg_mcq["tu_luan"] is None
    assert cfg_mcq["van_dap"] is None
    assert cfg_mcq["quy_mo_ngan_hang"] == {"trac_nghiem": 100, "tu_luan": 0, "van_dap": 0}

    # 2. Tự luận mặc định 2 TC (90p, 5 câu x 2.0đ, NH 2*3*5=30)
    r_essay = client.get(f"/api/v1/courses/{c2.id}/exam-policy/propose?hinh_thuc=tu_luan")
    assert r_essay.status_code == 200
    cfg_essay = r_essay.json()["config"]
    assert cfg_essay["hinh_thuc"] == "tu_luan"
    assert cfg_essay["thoi_gian_lam_bai_phut"] == 90
    assert cfg_essay["tu_luan"]["so_cau_moi_de"] == 5
    assert cfg_essay["tu_luan"]["diem_moi_cau"] == 2.0
    assert cfg_essay["trac_nghiem"] is None
    assert cfg_essay["quy_mo_ngan_hang"] == {"trac_nghiem": 0, "tu_luan": 30, "van_dap": 0}

    # 2b. Tự luận 60p (4 câu x 2.5đ, NH 2*3*4=24)
    r_essay60 = client.get(f"/api/v1/courses/{c2.id}/exam-policy/propose?hinh_thuc=tu_luan&thoi_gian_lam_bai_phut=60")
    assert r_essay60.status_code == 200
    cfg_e60 = r_essay60.json()["config"]
    assert cfg_e60["thoi_gian_lam_bai_phut"] == 60
    assert cfg_e60["tu_luan"]["so_cau_moi_de"] == 4
    assert cfg_e60["tu_luan"]["diem_moi_cau"] == 2.5
    assert cfg_e60["quy_mo_ngan_hang"]["tu_luan"] == 24

    # 2c. Tự luận > 3 TC (4 TC -> 120p, 5 câu, NH 4*3*5=60)
    r_essay4 = client.get(f"/api/v1/courses/{c4.id}/exam-policy/propose?hinh_thuc=tu_luan")
    assert r_essay4.status_code == 200
    cfg_e4 = r_essay4.json()["config"]
    assert cfg_e4["thoi_gian_lam_bai_phut"] == 120
    assert cfg_e4["quy_mo_ngan_hang"]["tu_luan"] == 60

    # 3. Kết hợp TN + TL (2 TC -> 90p, 20 TN + 3 TL, NH 120 TN + 18 TL)
    r_comb = client.get(f"/api/v1/courses/{c2.id}/exam-policy/propose?hinh_thuc=tn_ket_hop_tl")
    assert r_comb.status_code == 200
    cfg_comb = r_comb.json()["config"]
    assert cfg_comb["hinh_thuc"] == "tn_ket_hop_tl"
    assert cfg_comb["thoi_gian_lam_bai_phut"] == 90
    assert cfg_comb["trac_nghiem"]["so_cau_moi_de"] == 20
    assert cfg_comb["tu_luan"]["so_cau_moi_de"] == 3
    assert cfg_comb["van_dap"] is None
    assert cfg_comb["quy_mo_ngan_hang"] == {"trac_nghiem": 120, "tu_luan": 18, "van_dap": 0}

    # 4. Vấn đáp (2 TC -> 25p, 2 câu/phiếu, NH max(20, 20)=20)
    r_oral = client.get(f"/api/v1/courses/{c2.id}/exam-policy/propose?hinh_thuc=van_dap")
    assert r_oral.status_code == 200
    cfg_oral = r_oral.json()["config"]
    assert cfg_oral["hinh_thuc"] == "van_dap"
    assert cfg_oral["thoi_gian_lam_bai_phut"] == 25
    assert cfg_oral["van_dap"]["chuan_bi_phut"] == 15
    assert cfg_oral["van_dap"]["tra_loi_phut"] == 10
    assert cfg_oral["van_dap"]["so_cau_moi_phieu"] == 2
    assert cfg_oral["trac_nghiem"] is None
    assert cfg_oral["tu_luan"] is None
    assert cfg_oral["quy_mo_ngan_hang"] == {"trac_nghiem": 0, "tu_luan": 0, "van_dap": 20}


def test_switch_exam_format_cleans_stale_fields_and_syncs_matrix_and_dashboard(client: TestClient, db_session: Session):
    """Kiểm tra chuyển đổi qua lại cả 4 hình thức dọn sạch trường thừa, đồng bộ ma trận và Dashboard."""
    from app.models.matrix import ModuleModel, MatrixModel

    course = CourseModel(ma_hoc_phan="SWITCH_ALL", ten_hoc_phan="Lập trình Web", so_tin_chi=2)
    db_session.add(course)
    db_session.flush()

    db_session.add(SyllabusModel(course_id=course.id, clos=[{"id": "CLO1", "noi_dung": "CLO1"}], is_confirmed=1))
    db_session.add_all([
        ModuleModel(course_id=course.id, module_code="M1", ten="HTML/CSS", so_tiet=15, clo_ids=["CLO1"], ma_kien_thuc="C1"),
        ModuleModel(course_id=course.id, module_code="M2", ten="Backend API", so_tiet=15, clo_ids=["CLO1"], ma_kien_thuc="C2"),
    ])
    db_session.commit()

    def _switch_and_verify(fmt: str, expected_label: str, expected_time: int, expected_exam_q: int, expected_bank_q: int):
        prop = client.get(f"/api/v1/courses/{course.id}/exam-policy/propose?hinh_thuc={fmt}").json()["config"]
        put_res = client.put(f"/api/v1/courses/{course.id}/exam-policy", json=prop)
        assert put_res.status_code == 200
        saved = put_res.json()

        # Kiểm tra dọn sạch trường thừa của các hình thức khác
        if fmt == "trac_nghiem":
            assert saved["tu_luan"] is None and saved["van_dap"] is None
            assert saved["quy_mo_ngan_hang"]["tu_luan"] == 0 and saved["quy_mo_ngan_hang"]["van_dap"] == 0
        elif fmt == "tu_luan":
            assert saved["trac_nghiem"] is None and saved["van_dap"] is None
            assert saved["quy_mo_ngan_hang"]["trac_nghiem"] == 0 and saved["quy_mo_ngan_hang"]["van_dap"] == 0
        elif fmt == "tn_ket_hop_tl":
            assert saved["van_dap"] is None
            assert saved["quy_mo_ngan_hang"]["van_dap"] == 0
        elif fmt == "van_dap":
            assert saved["trac_nghiem"] is None and saved["tu_luan"] is None
            assert saved["quy_mo_ngan_hang"]["trac_nghiem"] == 0 and saved["quy_mo_ngan_hang"]["tu_luan"] == 0

        conf_res = client.post(f"/api/v1/courses/{course.id}/exam-policy/confirm")
        assert conf_res.status_code == 200

        # Kiểm tra Ma trận được đồng bộ
        db_session.expire_all()
        exam_m = db_session.query(MatrixModel).filter_by(course_id=course.id, matrix_type="exam_matrix").first()
        bank_m = db_session.query(MatrixModel).filter_by(course_id=course.id, matrix_type="bank_matrix").first()
        assert exam_m is not None and bank_m is not None
        assert exam_m.tong_cau == expected_exam_q
        assert bank_m.tong_cau == expected_bank_q

        # Kiểm tra Dashboard Stats phản ánh đúng
        dash = client.get("/api/v1/dashboard/stats").json()
        item = next(c for c in dash["courses"] if c["id"] == course.id)
        assert item["hinh_thuc_thi"] == expected_label
        assert item["thoi_gian_phut"] == expected_time
        assert item["so_cau_moi_de"] == expected_exam_q
        assert item["quy_mo_ngan_hang"] == expected_bank_q

    _switch_and_verify("trac_nghiem", "Trắc nghiệm", 60, 40, 100)
    _switch_and_verify("tu_luan", "Tự luận", 90, 5, 30)
    _switch_and_verify("tn_ket_hop_tl", "TN kết hợp TL", 90, 23, 138)
    _switch_and_verify("van_dap", "Vấn đáp", 25, 2, 20)


