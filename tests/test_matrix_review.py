"""Tests for Matrix Review workflow and Council Information (Prompt 05)."""

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.models.course import CourseModel
from app.models.matrix import ModuleModel, ExamConfigModel, MatrixModel
from app.schemas.council import CouncilInfo, LecturerInfo


def _setup_course_for_review(db: Session, client: TestClient) -> int:
    """Helper setup a course with valid modules, config and generated matrices."""
    course = CourseModel(ma_hoc_phan="TEST501", ten_hoc_phan="Kiểm thử Quy trình duyệt ma trận", so_tin_chi=3)
    db.add(course)
    db.flush()

    m1 = ModuleModel(course_id=course.id, module_code="M1", ten="Chương 1", so_tiet=15.0, clo_ids=["CLO1"], ma_kien_thuc="C1")
    m2 = ModuleModel(course_id=course.id, module_code="M2", ten="Chương 2", so_tiet=30.0, clo_ids=["CLO2"], ma_kien_thuc="C2")
    db.add_all([m1, m2])

    config = ExamConfigModel(
        course_id=course.id,
        hinh_thuc="trac_nghiem",
        quy_mo_ngan_hang={"trac_nghiem": 150},
        trac_nghiem={"so_cau_moi_de": 40},
        is_confirmed=1,
    )
    db.add(config)
    db.commit()

    # Sinh ma trận qua API
    gen_res = client.post(f"/api/v1/courses/{course.id}/matrix/generate")
    assert gen_res.status_code == 201

    return course.id


def test_council_info_crud_and_preservation(client: TestClient, db_session: Session):
    """Kiểm tra đọc, cập nhật và bảo toàn thông tin Biên soạn & Hội đồng nghiệm thu (BM-01)."""
    course = CourseModel(ma_hoc_phan="TEST_COUNCIL", ten_hoc_phan="Học phần Hội đồng", so_tin_chi=3)
    db_session.add(course)
    db_session.commit()
    db_session.refresh(course)

    # 1. GET ban đầu: SPEC N8 cấm AI tự bịa thông tin hội đồng -> trả rỗng khi chưa nhập
    res = client.get(f"/api/v1/courses/{course.id}/council")
    assert res.status_code == 200
    data = res.json()
    assert data["giang_vien_bien_soan"] == []
    assert data["chu_tich"] is None
    assert data["thu_ky"] is None
    assert data["uy_vien_phan_bien"] == []
    assert data["uy_vien"] == []

    # 2. PUT thông tin hội đồng chính thức (CouncilPerson objects)
    payload = {
        "giang_vien_bien_soan": [
            {"ho_ten": "TS. Nguyễn Văn A", "hoc_ham_hoc_vi": "Tiến sĩ", "don_vi": "Khoa CNTT"},
            {"ho_ten": "ThS. Trần Thị B", "hoc_ham_hoc_vi": "Thạc sĩ", "don_vi": "Bộ môn CNPM"},
        ],
        "chu_tich": {"ho_ten": "GS. TS. Lê Văn Chủ Tịch", "hoc_ham_hoc_vi": "GS. TS.", "don_vi": "Khoa CNTT"},
        "thu_ky": {"ho_ten": "TS. Phạm Thư Ký", "hoc_ham_hoc_vi": "TS.", "don_vi": "Phòng ĐT"},
        "uy_vien_phan_bien": [
            {"ho_ten": "PGS. TS. Phản Biện 1", "hoc_ham_hoc_vi": "PGS. TS.", "don_vi": "Bộ môn KHMT"},
            {"ho_ten": "TS. Phản Biện 2", "hoc_ham_hoc_vi": "TS.", "don_vi": "Khoa Toán - Tin"},
        ],
        "uy_vien": [
            {"ho_ten": "TS. Ủy Viên 1", "hoc_ham_hoc_vi": "TS.", "don_vi": "Khoa CNTT"},
            {"ho_ten": "TS. Ủy Viên 2", "hoc_ham_hoc_vi": "TS.", "don_vi": "Phòng KT"},
        ],
        "so_quyet_dinh": "1234/QĐ-ĐHT-ĐT",
        "ngay_quyet_dinh": "15/10/2026",
        "ngay_nghiem_thu": "01/11/2026",
        "dia_diem": "Phòng Họp 201, Tòa nhà A1",
    }
    put_res = client.put(f"/api/v1/courses/{course.id}/council", json=payload)
    assert put_res.status_code == 200
    saved = put_res.json()
    assert saved["chu_tich"]["ho_ten"] == "GS. TS. Lê Văn Chủ Tịch"
    assert saved["so_quyet_dinh"] == "1234/QĐ-ĐHT-ĐT"
    assert len(saved["giang_vien_bien_soan"]) == 2

    # 3. GET lại để đảm bảo dữ liệu được lưu vĩnh viễn trong CSDL
    get_res = client.get(f"/api/v1/courses/{course.id}/council")
    assert get_res.status_code == 200
    fetched = get_res.json()
    assert fetched["chu_tich"]["ho_ten"] == "GS. TS. Lê Văn Chủ Tịch"
    assert fetched["thu_ky"]["ho_ten"] == "TS. Phạm Thư Ký"
    assert [p["ho_ten"] for p in fetched["uy_vien_phan_bien"]] == ["PGS. TS. Phản Biện 1", "TS. Phản Biện 2"]
    assert fetched["giang_vien_bien_soan"][0]["ho_ten"] == "TS. Nguyễn Văn A"


def test_matrix_review_workflow_3_steps(client: TestClient, db_session: Session):
    """Kiểm tra toàn bộ luồng chuyển trạng thái 3 bước:
    draft -> pending_review -> reject (draft) -> pending_review -> approved.
    """
    course_id = _setup_course_for_review(db_session, client)

    # 1. Ban đầu ma trận ở trạng thái 'draft'
    matrices_res = client.get(f"/api/v1/courses/{course_id}/matrix")
    assert matrices_res.status_code == 200
    assert matrices_res.json()["bank_matrix"]["status"] == "draft"
    assert matrices_res.json()["exam_matrix"]["status"] == "draft"

    # 2. Gửi thẩm định: draft -> pending_review
    sub_res = client.post(f"/api/v1/courses/{course_id}/matrix/submit-review")
    assert sub_res.status_code == 200
    assert sub_res.json()["status"] == "pending_review"

    # Xác nhận trong DB
    matrices_res = client.get(f"/api/v1/courses/{course_id}/matrix")
    assert matrices_res.json()["bank_matrix"]["status"] == "pending_review"

    # 3. Hội đồng từ chối: pending_review -> draft (kèm lý do)
    reject_res = client.post(
        f"/api/v1/courses/{course_id}/matrix/reject?reason=Cần%20tăng%20mức%20Bloom%20cho%20Chương%202"
    )
    assert reject_res.status_code == 200
    assert reject_res.json()["status"] == "draft"

    matrices_res = client.get(f"/api/v1/courses/{course_id}/matrix")
    assert matrices_res.json()["bank_matrix"]["status"] == "draft"

    # 4. Gửi thẩm định lại: draft -> pending_review
    sub_res2 = client.post(f"/api/v1/courses/{course_id}/matrix/submit-review")
    assert sub_res2.status_code == 200
    assert sub_res2.json()["status"] == "pending_review"

    # 5. Phê duyệt: pending_review -> approved
    app_res = client.post(f"/api/v1/courses/{course_id}/matrix/approve")
    assert app_res.status_code == 200
    assert app_res.json()["status"] == "approved"

    # Kiểm tra trạng thái cuối cùng
    matrices_res = client.get(f"/api/v1/courses/{course_id}/matrix")
    assert matrices_res.json()["bank_matrix"]["status"] == "approved"
    assert matrices_res.json()["exam_matrix"]["status"] == "approved"


def test_matrix_approval_blocked_on_constraint_violation(client: TestClient, db_session: Session):
    """Kiểm tra cơ chế chặn duyệt (Gatekeeper):
    Không cho phép submit-review hoặc approve nếu vi phạm exam_matrix > bank_matrix (SPEC N6).
    """
    course_id = _setup_course_for_review(db_session, client)

    # Cố tình sửa ô của exam_matrix thành giá trị lớn vượt trội hơn bank_matrix
    # Ví dụ ô (M1, nho) của exam_matrix sửa thành 100 trong khi bank_matrix chỉ có ~15
    edit_res = client.put(
        f"/api/v1/courses/{course_id}/matrix/cell",
        json={
            "matrix_type": "exam_matrix",
            "module_id": "M1",
            "bloom_level": "nho",
            "new_value": 100,
        },
    )
    assert edit_res.status_code == 200

    # 1. Thử gửi thẩm định submit-review -> Phải bị chặn và trả về lỗi 422
    sub_res = client.post(f"/api/v1/courses/{course_id}/matrix/submit-review")
    assert sub_res.status_code == 422
    err_body = sub_res.json()["error"]
    assert "ràng buộc" in err_body["message"].lower() or any("vượt" in d.lower() for d in err_body.get("details", []))

    # 2. Thử approve trực tiếp -> Phải bị chặn
    app_res = client.post(f"/api/v1/courses/{course_id}/matrix/approve")
    assert app_res.status_code == 422


def test_matrix_invalidated_when_module_structure_changes(client: TestClient, db_session: Session):
    """Kiểm tra quy tắc SPEC N17:
    Khi ma trận đã duyệt (approved), nếu người dùng sửa cấu trúc module (thêm/bớt/đổi tên),
    ma trận phải tự động quay về trạng thái chưa duyệt (draft).
    """
    course_id = _setup_course_for_review(db_session, client)

    # 1. Cho ma trận sang approved
    client.post(f"/api/v1/courses/{course_id}/matrix/submit-review")
    client.post(f"/api/v1/courses/{course_id}/matrix/approve")

    m_check = client.get(f"/api/v1/courses/{course_id}/matrix").json()
    assert m_check["bank_matrix"]["status"] == "approved"

    # 2. Người dùng đổi tên module M1
    post_res = client.post(
        f"/api/v1/courses/{course_id}/modules/rename",
        json={"module_id": "M1", "new_name": "Chương 1 - Tên mới hoàn toàn"},
    )
    assert post_res.status_code == 200

    # 3. Ma trận phải tự động quay về draft
    m_after = client.get(f"/api/v1/courses/{course_id}/matrix").json()
    assert m_after["bank_matrix"]["status"] == "draft"
    assert m_after["exam_matrix"]["status"] == "draft"
