"""Unit and integration tests for Dashboard live monitoring and stats."""

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.models.course import CourseModel, SyllabusModel
from app.models.matrix import ModuleModel, ExamConfigModel, MatrixModel
from app.models.question import QuestionModel
from app.services.matrix.service import generate_matrices_for_course


def test_dashboard_stats_empty(client: TestClient):
    """Kiểm tra dashboard hoạt động bình thường khi chưa có hoặc đã có dữ liệu."""
    res = client.get("/api/v1/dashboard/stats")
    assert res.status_code == 200
    data = res.json()
    assert data["status"] == "success"
    assert "summary" in data
    assert "courses" in data
    assert isinstance(data["summary"]["total_courses"], int)


def test_dashboard_stats_with_course(client: TestClient, db_session: Session):
    """Kiểm tra số liệu thống kê phản ánh chính xác trạng thái của khóa học."""
    # Tạo course
    course = CourseModel(ma_hoc_phan="DASH_101", ten_hoc_phan="Nhập môn Dashboard", so_tin_chi=2)
    db_session.add(course)
    db_session.flush()

    m1 = ModuleModel(course_id=course.id, module_code="M1", ten="Chương 1", so_tiet=15, clo_ids=["CLO1"], ma_kien_thuc="C1")
    db_session.add(m1)

    syl = SyllabusModel(
        course_id=course.id,
        clos=[{"id": "CLO1", "noi_dung": "CLO 1"}],
        is_confirmed=1,
    )
    db_session.add(syl)

    cfg = ExamConfigModel(
        course_id=course.id,
        hinh_thuc="trac_nghiem",
        quy_mo_ngan_hang={"trac_nghiem": 100},
        trac_nghiem={"so_cau_moi_de": 30},
        is_confirmed=1,
    )
    db_session.add(cfg)
    db_session.commit()

    # Sinh ma trận
    generate_matrices_for_course(course.id, db_session)

    # Thêm câu hỏi
    q1 = QuestionModel(
        ma="C1-1-001",
        course_id=course.id,
        module_id="M1",
        clo_ids=["CLO1"],
        bloom="nho",
        loai="trac_nghiem",
        noi_dung="Câu hỏi 1",
        dap_an_dung="A",
        status="approved",
    )
    db_session.add(q1)
    db_session.commit()

    # Gọi API Dashboard Stats
    res = client.get("/api/v1/dashboard/stats")
    assert res.status_code == 200
    data = res.json()
    assert data["summary"]["total_courses"] >= 1
    assert data["summary"]["total_questions"] >= 1
    assert data["summary"]["total_approved_questions"] >= 1

    # Kiểm tra chi tiết course trong danh sách
    course_item = next((c for c in data["courses"] if c["id"] == course.id), None)
    assert course_item is not None
    assert course_item["ma_hoc_phan"] == "DASH_101"
    assert course_item["so_tin_chi"] == 2
    assert course_item["hinh_thuc_thi"] == "Trắc nghiệm"
    assert course_item["so_cau_moi_de"] == 30
    assert course_item["quy_mo_ngan_hang"] == 100
    assert course_item["so_cau_thuc_te"] == 1
    assert course_item["so_cau_approved"] == 1
    assert course_item["has_matrices"] is True
    assert "Đang biên tập" in course_item["tien_do_label"]

    # Gọi API get course full state
    res_state = client.get(f"/api/v1/dashboard/courses/{course.id}/state")
    assert res_state.status_code == 200
    state_data = res_state.json()
    assert state_data["status"] == "success"
    assert state_data["course"]["ma_hoc_phan"] == "DASH_101"
    assert state_data["syllabus"] is not None
    assert state_data["exam_policy"] is not None
    assert state_data["matrices"]["bank_matrix"] is not None
    assert state_data["questions_stats"]["approved"] == 1


def test_dashboard_delete_course(client: TestClient, db_session: Session):
    """Kiểm tra chức năng xóa học phần yêu cầu confirm_code khớp mã học phần."""
    course = CourseModel(ma_hoc_phan="DEL_101", ten_hoc_phan="Khóa học sẽ bị xóa", so_tin_chi=1)
    db_session.add(course)
    db_session.commit()
    db_session.refresh(course)

    # Thiếu confirm_code -> 422
    missing_res = client.delete(f"/api/v1/dashboard/courses/{course.id}")
    assert missing_res.status_code == 422

    # Sai confirm_code -> 400 CONFIRM_CODE_MISMATCH
    bad_res = client.delete(f"/api/v1/dashboard/courses/{course.id}?confirm_code=WRONG")
    assert bad_res.status_code == 400
    assert bad_res.json()["error"]["code"] == "CONFIRM_CODE_MISMATCH"

    # Đúng confirm_code -> 200 và xóa sạch
    del_res = client.delete(f"/api/v1/dashboard/courses/{course.id}?confirm_code=DEL_101")
    assert del_res.status_code == 200
    assert del_res.json()["status"] == "success"

    c_check = db_session.query(CourseModel).filter_by(id=course.id).first()
    assert c_check is None


