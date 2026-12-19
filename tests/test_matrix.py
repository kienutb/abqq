"""Unit and integration tests for pure Python deterministic Matrix Engine (SPEC N3, N4, N5, N6)."""

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.models.course import CourseModel, SyllabusModel
from app.models.matrix import ModuleModel, ExamConfigModel, MatrixModel
from app.schemas.common import BloomLevel
from app.schemas.matrix import Matrix, MatrixRow, MatrixType, MatrixStatus
from app.schemas.module import ModuleItem
from app.services.matrix.calculator import (
    MatrixCalculator,
    _largest_remainder_distribution,
    _normalize_percentages,
    BLOOM_ORDER,
)


def test_largest_remainder_distribution_properties():
    """Kiểm tra tính chất toán học của thuật toán Largest Remainder:
    Tổng các phần tử nguyên luôn khớp tuyệt đối với số lượng câu hỏi mục tiêu.
    """
    # 1. 40 câu chia theo số tiết [10, 15, 20]
    res1 = _largest_remainder_distribution(40, [10.0, 15.0, 20.0])
    assert sum(res1) == 40
    assert res1 == [9, 13, 18]  # 40 * (10/45) = 8.88 -> 9; 40 * (15/45) = 13.33 -> 13; 40 * (20/45) = 17.77 -> 18

    # 2. 150 câu chia theo các số nguyên tố số tiết [7, 11, 13, 17, 19]
    res2 = _largest_remainder_distribution(150, [7.0, 11.0, 13.0, 17.0, 19.0])
    assert sum(res2) == 150

    # 3. 1 câu chia cho 3 module: phải trao cho module có trọng số lớn nhất
    res3 = _largest_remainder_distribution(1, [5.0, 10.0, 20.0])
    assert sum(res3) == 1
    assert res3 == [0, 0, 1]

    # 4. 0 câu
    res4 = _largest_remainder_distribution(0, [10.0, 20.0])
    assert res4 == [0, 0]


def test_normalize_percentages_exact_100():
    """Kiểm tra tổng các tỷ lệ phần trăm sau khi chuẩn hóa luôn bằng đúng 100.0% (SPEC N4)."""
    # Trường hợp 3 module bị lẻ (33.33%, 33.33%, 33.33% -> tổng 99.99%)
    raw_pcts = [100.0 / 3.0, 100.0 / 3.0, 100.0 / 3.0]
    normalized = _normalize_percentages(raw_pcts)
    assert sum(normalized) == 100.0
    assert len(normalized) == 3

    # Trường hợp 7 module
    raw_pcts_7 = [100.0 / 7.0] * 7
    normalized_7 = _normalize_percentages(raw_pcts_7)
    assert round(sum(normalized_7), 2) == 100.0


def test_matrix_calculator_deterministic_output():
    """Kiểm tra tính toán ma trận hoàn chỉnh: tổng hàng, tổng cột và tỷ lệ chuẩn 100% (SPEC N5)."""
    calc = MatrixCalculator()
    modules = [
        ModuleItem(id="M1", ten="Chương 1", so_tiet=10, clo_ids=["CLO1"], ma_kien_thuc="C1"),
        ModuleItem(id="M2", ten="Chương 2", so_tiet=15, clo_ids=["CLO2"], ma_kien_thuc="C2"),
        ModuleItem(id="M3", ten="Chương 3", so_tiet=20, clo_ids=["CLO3"], ma_kien_thuc="C3"),
    ]

    exam_matrix = calc.calculate_matrix(
        matrix_type=MatrixType.EXAM_MATRIX,
        total_questions=40,
        modules=modules
    )

    # 1. Kiểm tra tổng số câu
    assert exam_matrix.tong_cau == 40
    # 2. Kiểm tra tổng hàng
    assert sum(r.tong for r in exam_matrix.rows) == 40
    # 3. Kiểm tra tổng cột
    assert exam_matrix.tong_cot["tong"] == 40
    assert sum(exam_matrix.tong_cot[b] for b in BLOOM_ORDER) == 40
    # 4. Kiểm tra tổng tỷ lệ đúng 100.0%
    assert round(sum(r.ti_le for r in exam_matrix.rows), 2) == 100.0
    assert exam_matrix.ti_le_tong == 100.0


def test_recalculate_matrix_after_cell_edit():
    """Kiểm tra tính toán lại ma trận khi người dùng sửa thủ công một ô."""
    calc = MatrixCalculator()
    modules = [
        ModuleItem(id="M1", ten="Chương 1", so_tiet=15, clo_ids=["CLO1"], ma_kien_thuc="C1"),
        ModuleItem(id="M2", ten="Chương 2", so_tiet=30, clo_ids=["CLO2"], ma_kien_thuc="C2"),
    ]

    mat = calc.calculate_matrix(MatrixType.EXAM_MATRIX, 40, modules)
    initial_total = mat.tong_cau

    # Tăng thêm 2 câu ở mức 'van_dung' của Module 1
    mat.rows[0].bloom["van_dung"] += 2
    recalculated = calc.recalculate_matrix(mat)

    # Tổng mới phải là 42 câu
    assert recalculated.tong_cau == initial_total + 2
    assert recalculated.rows[0].tong == sum(recalculated.rows[0].bloom.values())
    assert round(sum(r.ti_le for r in recalculated.rows), 2) == 100.0


def test_validate_matrix_constraints_exam_not_exceed_bank():
    """Kiểm tra ràng buộc exam_matrix không được vượt bank_matrix theo từng ô (SPEC N3)."""
    calc = MatrixCalculator()
    modules = [
        ModuleItem(id="M1", ten="Chương 1", so_tiet=20, clo_ids=["CLO1"], ma_kien_thuc="C1"),
        ModuleItem(id="M2", ten="Chương 2", so_tiet=25, clo_ids=["CLO2"], ma_kien_thuc="C2"),
    ]

    bank_m = calc.calculate_matrix(MatrixType.BANK_MATRIX, 150, modules)
    exam_m = calc.calculate_matrix(MatrixType.EXAM_MATRIX, 40, modules)

    # Bình thường: exam_matrix luôn <= bank_matrix
    is_valid, errors = MatrixCalculator.validate_matrix_constraints(bank_m, exam_m)
    assert is_valid is True
    assert len(errors) == 0

    # Giả lập vi phạm: tăng ô Sáng tạo của exam_matrix lên vượt quá bank_matrix
    exam_m.rows[0].bloom["sang_tao"] = bank_m.rows[0].bloom["sang_tao"] + 5
    is_valid_fail, errors_fail = MatrixCalculator.validate_matrix_constraints(bank_m, exam_m)
    assert is_valid_fail is False
    assert any("sang_tao" in err for err in errors_fail)


def test_matrix_api_full_flow(client: TestClient, db_session: Session):
    """Kiểm tra API tạo, cập nhật ô và phê duyệt ma trận."""
    # 1. Setup Course, Syllabus, Modules, ExamConfig
    course = CourseModel(ma_hoc_phan="MAT101", ten_hoc_phan="Giải tích 1", so_tin_chi=3)
    db_session.add(course)
    db_session.flush()

    mod1 = ModuleModel(course_id=course.id, module_code="M1", ten="Giới hạn", so_tiet=15, clo_ids=["CLO1"], ma_kien_thuc="C1")
    mod2 = ModuleModel(course_id=course.id, module_code="M2", ten="Đạo hàm", so_tiet=15, clo_ids=["CLO2"], ma_kien_thuc="C2")
    mod3 = ModuleModel(course_id=course.id, module_code="M3", ten="Tích phân", so_tiet=15, clo_ids=["CLO3"], ma_kien_thuc="C3")
    db_session.add_all([mod1, mod2, mod3])

    config = ExamConfigModel(
        course_id=course.id,
        hinh_thuc="trac_nghiem",
        quy_mo_ngan_hang={"trac_nghiem": 150},
        trac_nghiem={"so_cau_moi_de": 40},
        is_confirmed=1,
    )
    db_session.add(config)
    db_session.commit()

    # 2. Gọi POST /generate
    gen_res = client.post(f"/api/v1/courses/{course.id}/matrix/generate")
    assert gen_res.status_code == 201
    gen_data = gen_res.json()
    assert gen_data["bank_matrix"]["tong_cau"] == 150
    assert gen_data["exam_matrix"]["tong_cau"] == 40
    assert gen_data["exam_matrix"]["ti_le_tong"] == 100.0

    # 3. Gọi PUT /cell để sửa 1 ô
    cell_res = client.put(
        f"/api/v1/courses/{course.id}/matrix/cell",
        json={
            "matrix_type": "exam_matrix",
            "module_id": "M1",
            "bloom_level": "nho",
            "new_value": 6,
        }
    )
    assert cell_res.status_code == 200
    cell_data = cell_res.json()
    assert cell_data["matrix"]["ti_le_tong"] == 100.0

    # 4. Phê duyệt ma trận
    approve_res = client.post(f"/api/v1/courses/{course.id}/matrix/approve")
    assert approve_res.status_code == 200
    assert approve_res.json()["status"] == "approved"


def test_sync_bank_matrix_from_exam_exact_ratios():
    """Kiểm tra ma trận ngân hàng đồng bộ từ ma trận đề thi có tỉ lệ tương ứng 100%."""
    calc = MatrixCalculator()
    modules = [
        ModuleItem(id="M1", ten="Chương 1", so_tiet=10, clo_ids=["CLO1"], ma_kien_thuc="C1"),
        ModuleItem(id="M2", ten="Chương 2", so_tiet=15, clo_ids=["CLO2"], ma_kien_thuc="C2"),
        ModuleItem(id="M3", ten="Chương 3", so_tiet=20, clo_ids=["CLO3"], ma_kien_thuc="C3"),
    ]

    exam_m = calc.calculate_matrix(MatrixType.EXAM_MATRIX, 40, modules)
    bank_m = MatrixCalculator.sync_bank_from_exam(exam_m, bank_total=160)

    # 1. Tổng số câu khớp
    assert bank_m.tong_cau == 160
    assert exam_m.tong_cau == 40

    # 2. Tỉ lệ % của từng module trong ngân hàng và đề thi phải tương ứng 100%
    for e_row, b_row in zip(exam_m.rows, bank_m.rows):
        assert e_row.module_id == b_row.module_id
        # Sai lệch tỷ lệ <= 0.01 do làm tròn
        assert abs(e_row.ti_le - b_row.ti_le) <= 0.01
        # Mỗi ô ngân hàng gấp 4 lần ô đề thi
        for b in BLOOM_ORDER:
            assert b_row.bloom[b] == e_row.bloom[b] * 4

    # 3. Ràng buộc exam_matrix <= bank_matrix được bảo đảm tuyệt đối
    is_valid, errors = MatrixCalculator.validate_matrix_constraints(bank_m, exam_m)
    assert is_valid is True
    assert len(errors) == 0


def test_sync_matrix_api_endpoint(client: TestClient, db_session: Session):
    """Kiểm tra API POST /courses/{id}/matrix/sync đồng bộ ma trận thành công."""
    course = CourseModel(ma_hoc_phan="CS404", ten_hoc_phan="Mạng máy tính", so_tin_chi=3)
    db_session.add(course)
    db_session.flush()

    mod1 = ModuleModel(course_id=course.id, module_code="M1", ten="Tầng ứng dụng", so_tiet=15, clo_ids=["CLO1"], ma_kien_thuc="C1")
    mod2 = ModuleModel(course_id=course.id, module_code="M2", ten="Tầng giao vận", so_tiet=30, clo_ids=["CLO2"], ma_kien_thuc="C2")
    db_session.add_all([mod1, mod2])

    config = ExamConfigModel(
        course_id=course.id,
        hinh_thuc="trac_nghiem",
        quy_mo_ngan_hang={"trac_nghiem": 160},
        trac_nghiem={"so_cau_moi_de": 40},
        is_confirmed=1,
    )
    db_session.add(config)
    db_session.commit()

    # Sinh ma trận ban đầu
    client.post(f"/api/v1/courses/{course.id}/matrix/generate")

    # Gọi API đồng bộ ngân hàng theo đề thi
    sync_res = client.post(
        f"/api/v1/courses/{course.id}/matrix/sync",
        json={"direction": "exam_to_bank"}
    )
    assert sync_res.status_code == 200
    data = sync_res.json()
    assert data["status"] == "success"
    assert data["bank_matrix"]["tong_cau"] == 160
    assert data["exam_matrix"]["tong_cau"] == 40

    # Kiểm tra tỉ lệ giữa 2 ma trận tương ứng
    for e_r, b_r in zip(data["exam_matrix"]["rows"], data["bank_matrix"]["rows"]):
        assert abs(e_r["ti_le"] - b_r["ti_le"]) <= 0.01


def test_save_and_approve_matrices_api_endpoints(client: TestClient, db_session: Session):
    """Kiểm tra API PUT /matrix/save và POST /matrix/approve lưu trọn gói và phê duyệt ma trận."""
    course = CourseModel(ma_hoc_phan="CS405", ten_hoc_phan="Hệ quản trị CSDL", so_tin_chi=3)
    db_session.add(course)
    db_session.flush()

    mod1 = ModuleModel(course_id=course.id, module_code="M1", ten="Mô hình ER", so_tiet=15, clo_ids=["CLO1"], ma_kien_thuc="C1")
    mod2 = ModuleModel(course_id=course.id, module_code="M2", ten="Đại số quan hệ", so_tiet=15, clo_ids=["CLO2"], ma_kien_thuc="C2")
    db_session.add_all([mod1, mod2])

    config = ExamConfigModel(
        course_id=course.id,
        hinh_thuc="trac_nghiem",
        quy_mo_ngan_hang={"trac_nghiem": 100},
        trac_nghiem={"so_cau_moi_de": 20},
        is_confirmed=1,
    )
    db_session.add(config)
    db_session.commit()

    # Sinh ma trận ban đầu
    client.post(f"/api/v1/courses/{course.id}/matrix/generate")

    # 1. Lưu ma trận sau khi sửa (approve=False) -> Trạng thái draft, tính lại tổng hàng/cột chuẩn xác
    exam_payload = [
        {"module_id": "M1", "clo_ids": ["CLO1"], "bloom": {"nho": 6, "hieu": 4, "van_dung": 0, "phan_tich": 0, "danh_gia": 0, "sang_tao": 0}},
        {"module_id": "M2", "clo_ids": ["CLO2"], "bloom": {"nho": 4, "hieu": 6, "van_dung": 0, "phan_tich": 0, "danh_gia": 0, "sang_tao": 0}},
    ]
    bank_payload = [
        {"module_id": "M1", "clo_ids": ["CLO1"], "bloom": {"nho": 30, "hieu": 20, "van_dung": 0, "phan_tich": 0, "danh_gia": 0, "sang_tao": 0}},
        {"module_id": "M2", "clo_ids": ["CLO2"], "bloom": {"nho": 20, "hieu": 30, "van_dung": 0, "phan_tich": 0, "danh_gia": 0, "sang_tao": 0}},
    ]

    save_res = client.put(
        f"/api/v1/courses/{course.id}/matrix/save",
        json={"exam_rows": exam_payload, "bank_rows": bank_payload, "approve": False}
    )
    assert save_res.status_code == 200
    save_data = save_res.json()
    assert save_data["status"] == "draft"
    assert save_data["exam_matrix"]["tong_cau"] == 20
    assert save_data["bank_matrix"]["tong_cau"] == 100
    assert save_data["exam_matrix"]["rows"][0]["tong"] == 10
    assert save_data["exam_matrix"]["rows"][0]["ti_le"] == 50.0

    # 2. Phê duyệt khi có vi phạm ràng buộc (exam > bank ở ô nào đó) -> Bị từ chối HTTP 422
    violating_exam = [
        {"module_id": "M1", "clo_ids": ["CLO1"], "bloom": {"nho": 50, "hieu": 4, "van_dung": 0, "phan_tich": 0, "danh_gia": 0, "sang_tao": 0}},
        {"module_id": "M2", "clo_ids": ["CLO2"], "bloom": {"nho": 4, "hieu": 6, "van_dung": 0, "phan_tich": 0, "danh_gia": 0, "sang_tao": 0}},
    ]
    bad_approve_res = client.put(
        f"/api/v1/courses/{course.id}/matrix/save",
        json={"exam_rows": violating_exam, "bank_rows": bank_payload, "approve": True}
    )
    assert bad_approve_res.status_code == 422
    err_body = bad_approve_res.json()["error"]
    assert "ràng buộc" in err_body["message"].lower()

    # 3. Phê duyệt hợp lệ (approve=True) -> Thành công và chuyển status = approved
    valid_approve_res = client.put(
        f"/api/v1/courses/{course.id}/matrix/save",
        json={"exam_rows": exam_payload, "bank_rows": bank_payload, "approve": True}
    )
    assert valid_approve_res.status_code == 200
    app_data = valid_approve_res.json()
    assert app_data["status"] == "approved"
    assert app_data["is_approved"] is True

    # 4. Kiểm tra trong Database
    db_matrices = client.get(f"/api/v1/courses/{course.id}/matrix").json()
    assert db_matrices["exam_matrix"]["status"] == "approved"
    assert db_matrices["bank_matrix"]["status"] == "approved"
    assert db_matrices["exam_matrix"]["rows"][0]["bloom"]["nho"] == 6
    assert db_matrices["bank_matrix"]["rows"][0]["bloom"]["nho"] == 30



