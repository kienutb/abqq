"""Unit and integration tests for Question Bank Management & Review (Prompt 09, SPEC N6, N7, N14, N21)."""

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.models.course import CourseModel, SyllabusModel
from app.models.matrix import ModuleModel, ExamConfigModel, MatrixModel
from app.models.question import QuestionModel
from app.services.matrix.service import generate_matrices_for_course


def _setup_course_with_questions(db: Session) -> int:
    """Helper setup Course, Syllabus, Modules, ExamConfig, Matrices, and Questions."""
    course = CourseModel(ma_hoc_phan="BANK_MGT_101", ten_hoc_phan="Quản lý Ngân hàng", so_tin_chi=2)
    db.add(course)
    db.flush()

    m1 = ModuleModel(course_id=course.id, module_code="M1", ten="Chương 1", so_tiet=15, clo_ids=["CLO1"], ma_kien_thuc="C1")
    m2 = ModuleModel(course_id=course.id, module_code="M2", ten="Chương 2", so_tiet=15, clo_ids=["CLO2"], ma_kien_thuc="C2")
    db.add_all([m1, m2])

    syllabus = SyllabusModel(
        course_id=course.id,
        clos=[{"id": "CLO1", "noi_dung": "CLO 1"}, {"id": "CLO2", "noi_dung": "CLO 2"}],
        is_confirmed=1,
    )
    db.add(syllabus)

    config = ExamConfigModel(
        course_id=course.id,
        hinh_thuc="trac_nghiem",
        quy_mo_ngan_hang={"trac_nghiem": 100},
        trac_nghiem={"so_cau_moi_de": 30},
        is_confirmed=1,
    )
    db.add(config)
    db.commit()

    generate_matrices_for_course(course.id, db)

    # Thêm 4 câu hỏi mẫu
    q1 = QuestionModel(
        ma="C1-1-001",
        course_id=course.id,
        module_id="M1",
        clo_ids=["CLO1"],
        bloom="nho",
        loai="trac_nghiem",
        noi_dung="Biến là gì?",
        dap_an_dung="A",
        phuong_an=[{"key": "A", "text": "Vùng nhớ"}, {"key": "B", "text": "Lệnh"}, {"key": "C", "text": "Hàm"}, {"key": "D", "text": "File"}],
        status="approved",
        is_locked=False,
    )
    q2 = QuestionModel(
        ma="C1-1-002",
        course_id=course.id,
        module_id="M1",
        clo_ids=["CLO1"],
        bloom="nho",
        loai="trac_nghiem",
        noi_dung="Kiểu số nguyên trong C là gì?",
        dap_an_dung="B",
        phuong_an=[{"key": "A", "text": "float"}, {"key": "B", "text": "int"}, {"key": "C", "text": "char"}, {"key": "D", "text": "double"}],
        status="approved",
        is_locked=False,
    )
    q3 = QuestionModel(
        ma="C1-2-003",
        course_id=course.id,
        module_id="M1",
        clo_ids=["CLO1"],
        bloom="hieu",
        loai="trac_nghiem",
        noi_dung="Tại sao cần khai báo kiểu dữ liệu?",
        dap_an_dung="C",
        status="draft",
        is_locked=False,
    )
    q4 = QuestionModel(
        ma="C2-1-004",
        course_id=course.id,
        module_id="M2",
        clo_ids=["CLO2"],
        bloom="nho",
        loai="trac_nghiem",
        noi_dung="Cú pháp switch case?",
        dap_an_dung="D",
        status="flagged",
        is_locked=False,
    )
    db.add_all([q1, q2, q3, q4])
    db.commit()

    return course.id


def test_bank_question_update_and_lock_protection(client: TestClient, db_session: Session):
    """Kiểm tra quy tắc SPEC N21:
    Câu hỏi bị khóa (is_locked = True) tuyệt đối không thể bị sửa đổi hoặc xóa lưu trữ.
    """
    course_id = _setup_course_with_questions(db_session)

    # 1. Cập nhật bình thường khi chưa khóa
    res_update = client.put(
        f"/api/v1/courses/{course_id}/bank/questions/C1-1-001",
        json={"noi_dung": "Định nghĩa chính xác về biến số trong bộ nhớ RAM?"},
    )
    assert res_update.status_code == 200
    assert "chính xác về biến" in res_update.json()["noi_dung"]

    # 2. Khóa câu hỏi
    res_lock = client.post(f"/api/v1/courses/{course_id}/bank/questions/C1-1-001/lock")
    assert res_lock.status_code == 200
    assert res_lock.json()["is_locked"] is True

    # 3. Cố tình sửa đổi khi đang khóa -> Phải bị từ chối
    res_fail = client.put(
        f"/api/v1/courses/{course_id}/bank/questions/C1-1-001",
        json={"noi_dung": "Cố tình sửa câu đã khóa"},
    )
    assert res_fail.status_code in {400, 403}

    # 4. Cố tình archive khi đang khóa -> Phải bị từ chối
    res_arc_fail = client.post(f"/api/v1/courses/{course_id}/bank/questions/C1-1-001/archive")
    assert res_arc_fail.status_code in {400, 403}

    # 5. Mở khóa và sửa thành công
    client.post(f"/api/v1/courses/{course_id}/bank/questions/C1-1-001/unlock")
    res_ok = client.put(
        f"/api/v1/courses/{course_id}/bank/questions/C1-1-001",
        json={"noi_dung": "Đã mở khóa và sửa thành công"},
    )
    assert res_ok.status_code == 200


def test_bank_soft_delete_and_restore(client: TestClient, db_session: Session):
    """Kiểm tra quy tắc AGENTS.md Điều 6:
    Không xóa vật lý câu hỏi; soft-delete qua archived và khôi phục về draft, mã bất biến.
    """
    course_id = _setup_course_with_questions(db_session)

    # 1. Lưu trữ mềm (Archive) câu C1-2-003
    arc_res = client.post(f"/api/v1/courses/{course_id}/bank/questions/C1-2-003/archive")
    assert arc_res.status_code == 200
    assert arc_res.json()["status"] == "archived"

    # Kiểm tra trong DB: bản ghi vẫn tồn tại, không bị mất (No hard delete)
    q_in_db = db_session.query(QuestionModel).filter_by(course_id=course_id, ma="C1-2-003").first()
    assert q_in_db is not None
    assert q_in_db.status == "archived"

    # 2. Khôi phục (Restore)
    res_restore = client.post(f"/api/v1/courses/{course_id}/bank/questions/C1-2-003/restore")
    assert res_restore.status_code == 200
    assert res_restore.json()["status"] == "draft"


def test_bank_actual_matrix_counts_only_approved(client: TestClient, db_session: Session):
    """Kiểm tra quy tắc SPEC N7:
    Mục 6 của biểu mẫu BM-01 (Ma trận thực tế) CHỈ ĐẾM các câu hỏi có status = 'approved'.
    """
    course_id = _setup_course_with_questions(db_session)

    res = client.get(f"/api/v1/courses/{course_id}/bank/actual-matrix")
    assert res.status_code == 200
    data = res.json()

    # Trong 4 câu đã tạo: chỉ có q1 và q2 có status = 'approved' (đều thuộc M1, bloom 'nho')
    assert data["actual_approved_total"] == 2
    row_m1 = next(r for r in data["rows"] if r["module_id"] == "M1")
    assert row_m1["bloom"]["nho"] == 2
    assert row_m1["bloom"]["hieu"] == 0  # Câu q3 là draft nên không được tính vào Mục 6
    assert row_m1["tong"] == 2


def test_bank_manual_approve_and_reject(client: TestClient, db_session: Session):
    """Kiểm tra duyệt và từ chối thủ công bởi giảng viên."""
    course_id = _setup_course_with_questions(db_session)

    # 1. Giảng viên duyệt câu C1-2-003 (đang draft)
    app_res = client.post(f"/api/v1/courses/{course_id}/bank/questions/C1-2-003/approve")
    assert app_res.status_code == 200
    assert app_res.json()["status"] == "approved"

    # 2. Giảng viên từ chối câu C1-1-002
    rej_res = client.post(
        f"/api/v1/courses/{course_id}/bank/questions/C1-1-002/reject",
        json={"reason": "Cần thêm phương án nhiễu khó hơn"},
    )
    assert rej_res.status_code == 200
    assert rej_res.json()["status"] == "flagged"


def test_bank_search_and_pagination(client: TestClient, db_session: Session):
    """Kiểm tra tìm kiếm từ khóa và phân trang."""
    course_id = _setup_course_with_questions(db_session)

    # Tìm kiếm theo từ khóa "switch case"
    search_res = client.get(f"/api/v1/courses/{course_id}/bank/questions?query=switch")
    assert search_res.status_code == 200
    s_data = search_res.json()
    assert s_data["total"] == 1
    assert s_data["items"][0]["id"] == "C2-1-004"

    # Phân trang: trang 1, 2 câu/trang
    page_res = client.get(f"/api/v1/courses/{course_id}/bank/questions?page=1&page_size=2")
    assert page_res.status_code == 200
    p_data = page_res.json()
    assert p_data["total"] == 4
    assert len(p_data["items"]) == 2


@pytest.mark.anyio
async def test_bank_replenish_endpoint(client: TestClient, db_session: Session):
    """Kiểm tra tính năng tự động sinh bù các câu còn thiếu so với bank_matrix."""
    course_id = _setup_course_with_questions(db_session)

    res = client.post(f"/api/v1/courses/{course_id}/bank/replenish")
    assert res.status_code == 200
    data = res.json()
    assert data["cells_processed"] > 0
    assert data["total_approved_replenished"] >= 0

