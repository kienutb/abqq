"""Unit and integration tests for Module management operations (SPEC N17)."""

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.core.errors import AQBBException
from app.models.course import CourseModel, SyllabusModel
from app.models.matrix import ModuleModel, MatrixModel
from app.schemas.module import (
    ModuleItem,
    ModuleRenameOp,
    ModuleAddOp,
    ModuleRemoveOp,
    ModuleSplitOp,
    ModuleMergeOp,
)
from app.services.module_ops.operations import (
    rename_module,
    add_module,
    remove_module,
    split_module,
    merge_modules,
    validate_modules,
)


def _sample_modules() -> list[ModuleItem]:
    return [
        ModuleItem(id="M1", ten="Chương 1: Khái niệm cơ bản", so_tiet=10, clo_ids=["CLO1"], ma_kien_thuc="C1"),
        ModuleItem(id="M2", ten="Chương 2: Cấu trúc điều khiển", so_tiet=15, clo_ids=["CLO2"], ma_kien_thuc="C2"),
        ModuleItem(id="M3", ten="Chương 3: Hàm và Mảng", so_tiet=20, clo_ids=["CLO3"], ma_kien_thuc="C3"),
    ]


def test_rename_module_preserves_knowledge_code():
    """Đổi tên module: chỉ đổi tên hiển thị, mã kiến thức C1 giữ nguyên (SPEC N17)."""
    mods = _sample_modules()
    updated = rename_module(mods, ModuleRenameOp(module_id="M1", new_name="Tổng quan Lập trình"))
    assert updated[0].ten == "Tổng quan Lập trình"
    assert updated[0].ma_kien_thuc == "C1"  # Bất biến


def test_add_module_allocates_next_code():
    """Thêm module mới: tự động cấp mã M4 và C4."""
    mods = _sample_modules()
    updated = add_module(mods, ModuleAddOp(ten="Chương 4: Con trỏ", so_tiet=15, clo_ids=["CLO3"]))
    assert len(updated) == 4
    assert updated[-1].id == "M4"
    assert updated[-1].ma_kien_thuc == "C4"


def test_remove_module_and_reallocation():
    """Bớt module và phân bổ lại số tiết theo tỉ lệ số tiết hiện có (SPEC N17)."""
    mods = _sample_modules()
    # Bớt M1 (10 tiết), chia tỉ lệ theo 15:20 cho M2 (+4) và M3 (+6)
    updated = remove_module(mods, ModuleRemoveOp(module_id="M1"), approved_questions_count=0)
    assert len(updated) == 2
    assert updated[0].id == "M2"
    assert updated[0].so_tiet == 19  # 15 + 4
    assert updated[1].id == "M3"
    assert updated[1].so_tiet == 26  # 20 + 6
    assert sum(m.so_tiet for m in updated) == 45

    # Hỗ trợ chế độ manual khi người dùng tự chỉ định phân bổ
    manual_updated = remove_module(
        mods,
        ModuleRemoveOp(
            module_id="M1",
            reallocate_hours_mode="manual",
            manual_hours={"M2": 3, "M3": 7},
        ),
        approved_questions_count=0,
    )
    assert manual_updated[0].so_tiet == 18
    assert manual_updated[1].so_tiet == 27

    # Không cho phép bớt nếu đã có câu hỏi approved
    with pytest.raises(AQBBException):
        remove_module(mods, ModuleRemoveOp(module_id="M1"), approved_questions_count=5)


def test_split_module():
    """Tách module: phần 1 giữ mã cũ, phần 2 nhận mã mới."""
    mods = _sample_modules()
    op = ModuleSplitOp(
        source_module_id="M3",
        part1_name="Chương 3A: Hàm",
        part1_hours=10,
        part1_clos=["CLO3"],
        part1_content="Hàm trong C",
        part2_name="Chương 3B: Mảng",
        part2_hours=10,
        part2_clos=["CLO3"],
        part2_content="Mảng 1 chiều và 2 chiều",
    )
    updated = split_module(mods, op)
    assert len(updated) == 4
    # M3 giữ mã kiến thức C3
    m3a = next(m for m in updated if m.id == "M3")
    assert m3a.ten == "Chương 3A: Hàm"
    assert m3a.ma_kien_thuc == "C3"

    # Mảng nhận mã mới M4 và C4
    m3b = next(m for m in updated if m.id == "M4")
    assert m3b.ten == "Chương 3B: Mảng"
    assert m3b.ma_kien_thuc == "C4"


def test_merge_modules():
    """Gộp module: cộng số tiết, hợp CLO, giữ mã của module đầu."""
    mods = _sample_modules()
    op = ModuleMergeOp(module_ids=["M1", "M2"], merged_name="Chương 1+2: Cơ bản và Điều khiển")
    updated = merge_modules(mods, op)
    assert len(updated) == 2
    merged = updated[0]
    assert merged.id == "M1"
    assert merged.ma_kien_thuc == "C1"
    assert merged.so_tiet == 25  # 10 + 15
    assert set(merged.clo_ids) == {"CLO1", "CLO2"}


def test_validate_modules_clo_coverage():
    """Kiểm tra báo lỗi khi có CLO bị bỏ sót không được module nào phủ."""
    mods = _sample_modules()
    all_clos = ["CLO1", "CLO2", "CLO3", "CLO4"]  # CLO4 bị sót
    is_valid, errors = validate_modules(mods, all_clos)
    assert is_valid is False
    assert any("CLO4" in err for err in errors)


def test_module_api_and_matrix_invalidation(client: TestClient, db_session: Session):
    """Kiểm tra API sửa module làm ma trận quay về trạng thái chưa duyệt (draft) (SPEC N17)."""
    # 1. Tạo Course, Syllabus và Matrix đã duyệt (approved)
    course = CourseModel(ma_hoc_phan="CS202", ten_hoc_phan="Cấu trúc dữ liệu", so_tin_chi=3)
    db_session.add(course)
    db_session.flush()

    syllabus = SyllabusModel(
        course_id=course.id,
        clos=[{"id": "CLO1", "noi_dung": "Danh sách liên kết"}, {"id": "CLO2", "noi_dung": "Cây nhị phân"}],
        is_confirmed=1,
    )
    db_session.add(syllabus)

    mod1 = ModuleModel(course_id=course.id, module_code="M1", ten="DSLK", so_tiet=15, clo_ids=["CLO1"], ma_kien_thuc="C1")
    mod2 = ModuleModel(course_id=course.id, module_code="M2", ten="Cây", so_tiet=30, clo_ids=["CLO2"], ma_kien_thuc="C2")
    db_session.add_all([mod1, mod2])

    matrix = MatrixModel(course_id=course.id, matrix_type="exam_matrix", tong_cau=40, status="approved")
    db_session.add(matrix)
    db_session.commit()

    # Xác nhận ban đầu ma trận là approved
    assert matrix.status == "approved"

    # 2. Gọi API đổi tên module
    res = client.post(
        f"/api/v1/courses/{course.id}/modules/rename",
        json={"module_id": "M1", "new_name": "Danh sách liên kết đơn và kép"},
    )
    assert res.status_code == 200

    # 3. Kiểm tra ma trận đã tự động quay về 'draft' (SPEC N17)
    db_session.refresh(matrix)
    assert matrix.status == "draft"


def test_merge_and_split_modules_api_regenerates_matrices(client: TestClient, db_session: Session):
    """Kiểm tra API Gộp và Tách module tự động tái tạo ma trận (SPEC N17)."""
    from app.models.matrix import ExamConfigModel

    # 1. Tạo Course, Syllabus, ExamConfig và 3 Modules
    course = CourseModel(ma_hoc_phan="CS303", ten_hoc_phan="Hệ điều hành", so_tin_chi=3)
    db_session.add(course)
    db_session.flush()

    syllabus = SyllabusModel(
        course_id=course.id,
        clos=[
            {"id": "CLO1", "noi_dung": "Tổng quan HĐH"},
            {"id": "CLO2", "noi_dung": "Quản lý tiến trình"},
            {"id": "CLO3", "noi_dung": "Quản lý bộ nhớ"},
        ],
        is_confirmed=1,
    )
    db_session.add(syllabus)

    cfg = ExamConfigModel(
        course_id=course.id,
        hinh_thuc="trac_nghiem",
        thoi_gian_lam_bai_phut=60,
        thang_diem=10.0,
        trac_nghiem={"so_cau": 40},
        quy_mo_ngan_hang={"tong_cau": 160, "he_so": 4.0},
        is_confirmed=1,
    )
    db_session.add(cfg)

    mod1 = ModuleModel(course_id=course.id, module_code="M1", ten="Chương 1", so_tiet=10, clo_ids=["CLO1"], ma_kien_thuc="C1")
    mod2 = ModuleModel(course_id=course.id, module_code="M2", ten="Chương 2", so_tiet=15, clo_ids=["CLO2"], ma_kien_thuc="C2")
    mod3 = ModuleModel(course_id=course.id, module_code="M3", ten="Chương 3", so_tiet=20, clo_ids=["CLO3"], ma_kien_thuc="C3")
    db_session.add_all([mod1, mod2, mod3])
    db_session.commit()

    # 2. Gộp M1 và M2
    res_merge = client.post(
        f"/api/v1/courses/{course.id}/modules/merge",
        json={"module_ids": ["M1", "M2"], "merged_name": "Chương 1+2: Tổng quan và Tiến trình"},
    )
    assert res_merge.status_code == 200
    merged_data = res_merge.json()
    assert len(merged_data) == 2
    assert merged_data[0]["so_tiet"] == 25

    # Kiểm tra ma trận tự động sinh lại với 2 dòng
    mat_res = client.get(f"/api/v1/courses/{course.id}/matrix")
    assert mat_res.status_code == 200
    mat_data = mat_res.json()
    assert len(mat_data["exam_matrix"]["rows"]) == 2

    # 3. Tách M3 thành 2 phần M3 và M4
    res_split = client.post(
        f"/api/v1/courses/{course.id}/modules/split",
        json={
            "source_module_id": "M3",
            "part1_name": "Chương 3A: Bộ nhớ trong",
            "part1_hours": 10,
            "part1_clos": ["CLO3"],
            "part1_content": "Phân đoạn, phân trang",
            "part2_name": "Chương 3B: Bộ nhớ ảo",
            "part2_hours": 10,
            "part2_clos": ["CLO3"],
            "part2_content": "Virtual Memory",
        },
    )
    assert res_split.status_code == 200
    split_data = res_split.json()
    assert len(split_data) == 3

    # Kiểm tra ma trận tự động sinh lại với 3 dòng
    mat_res_after_split = client.get(f"/api/v1/courses/{course.id}/matrix")
    assert mat_res_after_split.status_code == 200
    mat_data_after_split = mat_res_after_split.json()
    assert len(mat_data_after_split["exam_matrix"]["rows"]) == 3


def test_add_and_remove_module_preserve_existing_matrix_cells(client: TestClient, db_session: Session):
    """Thêm/xóa module với preserve_existing_matrix=True cập nhật cả 2 ma trận,
    giữ nguyên số câu các module cũ, hỗ trợ transfer_clos_to và đưa trạng thái về draft.
    """
    from app.models.matrix import ExamConfigModel

    course = CourseModel(ma_hoc_phan="MOD_MAT_01", ten_hoc_phan="Mạng máy tính", so_tin_chi=3)
    db_session.add(course)
    db_session.flush()

    db_session.add(SyllabusModel(
        course_id=course.id,
        clos=[{"id": "CLO1", "noi_dung": "Mô hình OSI"}, {"id": "CLO2", "noi_dung": "Định tuyến TCP/IP"}],
        is_confirmed=1,
    ))
    db_session.add(ExamConfigModel(
        course_id=course.id,
        hinh_thuc="trac_nghiem",
        thoi_gian_lam_bai_phut=60,
        thang_diem=10.0,
        trac_nghiem={"so_cau_moi_de": 20},
        quy_mo_ngan_hang={"tong_cau": 80, "he_so": 4.0},
        is_confirmed=1,
    ))
    db_session.add_all([
        ModuleModel(course_id=course.id, module_code="M1", ten="Chương 1: OSI", so_tiet=15, clo_ids=["CLO1"], ma_kien_thuc="C1"),
        ModuleModel(course_id=course.id, module_code="M2", ten="Chương 2: TCP/IP", so_tiet=15, clo_ids=["CLO2"], ma_kien_thuc="C2"),
    ])
    db_session.add_all([
        MatrixModel(
            course_id=course.id,
            matrix_type="exam_matrix",
            tong_cau=20,
            ti_le_tong=100.0,
            rows=[
                {"module_id": "M1", "clo_ids": ["CLO1"], "bloom": {"nho": 7, "hieu": 3, "van_dung": 0, "phan_tich": 0, "danh_gia": 0, "sang_tao": 0}, "tong": 10, "ti_le": 50.0},
                {"module_id": "M2", "clo_ids": ["CLO2"], "bloom": {"nho": 5, "hieu": 5, "van_dung": 0, "phan_tich": 0, "danh_gia": 0, "sang_tao": 0}, "tong": 10, "ti_le": 50.0},
            ],
            tong_cot={"nho": 12, "hieu": 8, "van_dung": 0, "phan_tich": 0, "danh_gia": 0, "sang_tao": 0, "tong": 20},
            status="approved",
        ),
        MatrixModel(
            course_id=course.id,
            matrix_type="bank_matrix",
            tong_cau=80,
            ti_le_tong=100.0,
            rows=[
                {"module_id": "M1", "clo_ids": ["CLO1"], "bloom": {"nho": 28, "hieu": 12, "van_dung": 0, "phan_tich": 0, "danh_gia": 0, "sang_tao": 0}, "tong": 40, "ti_le": 50.0},
                {"module_id": "M2", "clo_ids": ["CLO2"], "bloom": {"nho": 20, "hieu": 20, "van_dung": 0, "phan_tich": 0, "danh_gia": 0, "sang_tao": 0}, "tong": 40, "ti_le": 50.0},
            ],
            tong_cot={"nho": 48, "hieu": 32, "van_dung": 0, "phan_tich": 0, "danh_gia": 0, "sang_tao": 0, "tong": 80},
            status="approved",
        ),
    ])
    db_session.commit()

    # 1. Thêm module M3 với preserve_existing_matrix=True
    res_add = client.post(
        f"/api/v1/courses/{course.id}/modules/add",
        json={
            "ten": "Chương 3: An ninh mạng",
            "so_tiet": 10,
            "clo_ids": ["CLO2"],
            "noi_dung": "Firewall, VPN",
            "preserve_existing_matrix": True,
        },
    )
    assert res_add.status_code == 200, res_add.text
    assert [m["id"] for m in res_add.json()] == ["M1", "M2", "M3"]

    mat_after_add = client.get(f"/api/v1/courses/{course.id}/matrix").json()
    assert mat_after_add["exam_matrix"]["status"] == "draft"
    assert mat_after_add["bank_matrix"]["status"] == "draft"
    assert len(mat_after_add["exam_matrix"]["rows"]) == 3
    assert len(mat_after_add["bank_matrix"]["rows"]) == 3
    # Giữ nguyên số liệu M1 và M2; M3 khởi tạo 0 câu
    assert mat_after_add["exam_matrix"]["rows"][0]["bloom"]["nho"] == 7
    assert mat_after_add["bank_matrix"]["rows"][0]["bloom"]["nho"] == 28
    assert mat_after_add["exam_matrix"]["rows"][2]["tong"] == 0
    assert mat_after_add["exam_matrix"]["ti_le_tong"] == 100.0

    # 2. Xóa M2, chuyển CLO2 sang M1, giữ nguyên số liệu M1 & M3
    res_rem = client.post(
        f"/api/v1/courses/{course.id}/modules/remove",
        json={
            "module_id": "M2",
            "reallocate_hours_to": ["M1"],
            "transfer_clos_to": "M1",
            "preserve_existing_matrix": True,
        },
    )
    assert res_rem.status_code == 200, res_rem.text
    rem_mods = res_rem.json()
    assert [m["id"] for m in rem_mods] == ["M1", "M3"]
    assert "CLO2" in rem_mods[0]["clo_ids"]
    assert rem_mods[0]["so_tiet"] == 30  # 15 + 15

    mat_after_rem = client.get(f"/api/v1/courses/{course.id}/matrix").json()
    assert [r["module_id"] for r in mat_after_rem["exam_matrix"]["rows"]] == ["M1", "M3"]
    assert [r["module_id"] for r in mat_after_rem["bank_matrix"]["rows"]] == ["M1", "M3"]
    assert mat_after_rem["exam_matrix"]["tong_cau"] == 10
    assert mat_after_rem["bank_matrix"]["tong_cau"] == 40
    assert mat_after_rem["exam_matrix"]["rows"][0]["ti_le"] == 100.0


def test_remove_module_blocked_when_locked_questions_exist(client: TestClient, db_session: Session):
    """Không cho phép xóa module khi đang có câu hỏi bị khóa (SPEC N21)."""
    from app.models.question import QuestionModel

    course = CourseModel(ma_hoc_phan="MOD_LOCK_01", ten_hoc_phan="Bảo mật", so_tin_chi=2)
    db_session.add(course)
    db_session.flush()
    db_session.add_all([
        ModuleModel(course_id=course.id, module_code="M1", ten="Chương 1", so_tiet=10, clo_ids=["CLO1"], ma_kien_thuc="C1"),
        ModuleModel(course_id=course.id, module_code="M2", ten="Chương 2", so_tiet=10, clo_ids=["CLO1"], ma_kien_thuc="C2"),
    ])
    db_session.add(QuestionModel(
        ma="C2-1-001",
        course_id=course.id,
        module_id="M2",
        clo_ids=["CLO1"],
        bloom="nho",
        loai="trac_nghiem",
        noi_dung="Câu hỏi khóa ở M2?",
        dap_an_dung="A",
        status="draft",
        is_locked=True,
    ))
    db_session.commit()

    res = client.post(
        f"/api/v1/courses/{course.id}/modules/remove",
        json={"module_id": "M2", "preserve_existing_matrix": True},
    )
    assert res.status_code == 400
    err = res.json().get("error", res.json())
    assert err.get("code") == "CANNOT_REMOVE_MODULE_WITH_LOCKED_QUESTIONS"

    # Nếu chọn archive nhưng CHƯA tích confirm_unlock_questions -> vẫn chặn
    res_no_unlock = client.post(
        f"/api/v1/courses/{course.id}/modules/remove",
        json={
            "module_id": "M2",
            "preserve_existing_matrix": True,
            "question_action": "archive",
            "confirm_unlock_questions": False,
        },
    )
    assert res_no_unlock.status_code == 400
    assert (res_no_unlock.json().get("error") or {}).get("code") == "UNLOCK_CONFIRMATION_REQUIRED"

    # Nếu chọn move sang M1 và xác nhận mở khóa -> chuyển câu hỏi sang M1 (không xóa vật lý) và xóa M2 thành công
    res_move = client.post(
        f"/api/v1/courses/{course.id}/modules/remove",
        json={
            "module_id": "M2",
            "preserve_existing_matrix": True,
            "question_action": "move",
            "move_questions_to": "M1",
            "confirm_unlock_questions": True,
        },
    )
    assert res_move.status_code == 200, res_move.text
    assert [m["id"] for m in res_move.json()] == ["M1"]
    moved_q = db_session.query(QuestionModel).filter_by(course_id=course.id, ma="C2-1-001").first()
    assert moved_q is not None
    assert moved_q.module_id == "M1"
    assert moved_q.is_locked is False


def test_remove_module_archive_questions_soft_delete(client: TestClient, db_session: Session):
    """Chọn question_action='archive' khi xóa module sẽ lưu trữ mềm (status='archived'), không xóa vật lý."""
    from app.models.question import QuestionModel

    course = CourseModel(ma_hoc_phan="MOD_ARC_01", ten_hoc_phan="An toàn thông tin", so_tin_chi=2)
    db_session.add(course)
    db_session.flush()
    db_session.add_all([
        ModuleModel(course_id=course.id, module_code="M1", ten="Chương 1", so_tiet=10, clo_ids=["CLO1"], ma_kien_thuc="C1"),
        ModuleModel(course_id=course.id, module_code="M2", ten="Chương 2", so_tiet=10, clo_ids=["CLO1"], ma_kien_thuc="C2"),
    ])
    db_session.add(QuestionModel(
        ma="C2-1-002",
        course_id=course.id,
        module_id="M2",
        clo_ids=["CLO1"],
        bloom="nho",
        loai="trac_nghiem",
        noi_dung="Câu hỏi approved ở M2?",
        dap_an_dung="A",
        status="approved",
        is_locked=True,
    ))
    db_session.commit()

    res = client.post(
        f"/api/v1/courses/{course.id}/modules/remove",
        json={
            "module_id": "M2",
            "preserve_existing_matrix": True,
            "question_action": "archive",
            "confirm_unlock_questions": True,
        },
    )
    assert res.status_code == 200, res.text
    assert [m["id"] for m in res.json()] == ["M1"]
    q_arc = db_session.query(QuestionModel).filter_by(course_id=course.id, ma="C2-1-002").first()
    assert q_arc is not None
    assert q_arc.status == "archived"
    assert q_arc.is_locked is False


def test_rename_module_preserves_matrix_cells_and_rejects_duplicate_name(client: TestClient, db_session: Session):
    """Đổi tên module qua API bảo toàn số liệu ô Bloom trên cả 2 ma trận, giữ mã kiến thức và chặn trùng tên."""
    course = CourseModel(ma_hoc_phan="MOD_REN_01", ten_hoc_phan="Cơ sở dữ liệu", so_tin_chi=3)
    db_session.add(course)
    db_session.flush()

    db_session.add(SyllabusModel(
        course_id=course.id,
        clos=[{"id": "CLO1", "noi_dung": "Mô hình ER"}, {"id": "CLO2", "noi_dung": "SQL"}],
        is_confirmed=1,
    ))
    db_session.add_all([
        ModuleModel(course_id=course.id, module_code="M1", ten="Chương 1: ER", so_tiet=15, clo_ids=["CLO1"], ma_kien_thuc="C1"),
        ModuleModel(course_id=course.id, module_code="M2", ten="Chương 2: SQL", so_tiet=15, clo_ids=["CLO2"], ma_kien_thuc="C2"),
    ])
    db_session.add_all([
        MatrixModel(
            course_id=course.id,
            matrix_type="exam_matrix",
            tong_cau=10,
            ti_le_tong=100.0,
            rows=[
                {"module_id": "M1", "clo_ids": ["CLO1"], "bloom": {"nho": 4, "hieu": 1, "van_dung": 0, "phan_tich": 0, "danh_gia": 0, "sang_tao": 0}, "tong": 5, "ti_le": 50.0},
                {"module_id": "M2", "clo_ids": ["CLO2"], "bloom": {"nho": 3, "hieu": 2, "van_dung": 0, "phan_tich": 0, "danh_gia": 0, "sang_tao": 0}, "tong": 5, "ti_le": 50.0},
            ],
            tong_cot={"nho": 7, "hieu": 3, "van_dung": 0, "phan_tich": 0, "danh_gia": 0, "sang_tao": 0, "tong": 10},
            status="approved",
        ),
        MatrixModel(
            course_id=course.id,
            matrix_type="bank_matrix",
            tong_cau=40,
            ti_le_tong=100.0,
            rows=[
                {"module_id": "M1", "clo_ids": ["CLO1"], "bloom": {"nho": 16, "hieu": 4, "van_dung": 0, "phan_tich": 0, "danh_gia": 0, "sang_tao": 0}, "tong": 20, "ti_le": 50.0},
                {"module_id": "M2", "clo_ids": ["CLO2"], "bloom": {"nho": 12, "hieu": 8, "van_dung": 0, "phan_tich": 0, "danh_gia": 0, "sang_tao": 0}, "tong": 20, "ti_le": 50.0},
            ],
            tong_cot={"nho": 28, "hieu": 12, "van_dung": 0, "phan_tich": 0, "danh_gia": 0, "sang_tao": 0, "tong": 40},
            status="approved",
        ),
    ])
    db_session.commit()

    # 1. Đổi tên hợp lệ
    res_ok = client.post(
        f"/api/v1/courses/{course.id}/modules/rename",
        json={"module_id": "M1", "new_name": "Chương 1: Mô hình thực thể liên kết ER"},
    )
    assert res_ok.status_code == 200, res_ok.text
    mods = res_ok.json()
    assert mods[0]["ten"] == "Chương 1: Mô hình thực thể liên kết ER"
    assert mods[0]["ma_kien_thuc"] == "C1"

    mat = client.get(f"/api/v1/courses/{course.id}/matrix").json()
    assert mat["exam_matrix"]["status"] == "draft"
    assert mat["exam_matrix"]["rows"][0]["bloom"]["nho"] == 4
    assert mat["bank_matrix"]["rows"][0]["bloom"]["nho"] == 16

    # 2. Chặn trùng tên với M2
    res_dup = client.post(
        f"/api/v1/courses/{course.id}/modules/rename",
        json={"module_id": "M1", "new_name": "Chương 2: SQL"},
    )
    assert res_dup.status_code == 400
    assert (res_dup.json().get("error") or {}).get("code") == "MODULES_INVALID"


def test_spa_ui_serves_frontend_dist_and_excludes_api_routes(client: TestClient):
    """Kiểm tra Wave 4: '/' và SPA fallback phục vụ frontend/dist, không còn static/index.html, và /api/* trả 404 JSON."""
    from pathlib import Path

    assert not Path("static/index.html").exists(), "static/index.html phải được gỡ bỏ ở Wave 4"

    res = client.get("/")
    deep = client.get("/courses/1/policy")
    if Path("frontend/dist/index.html").is_file():
        assert res.status_code == 200
        assert '<div id="root">' in res.text
        assert deep.status_code == 200
        assert '<div id="root">' in deep.text
    else:
        assert res.status_code == 503
        assert res.json()["error"]["code"] == "FRONTEND_NOT_BUILT"
        assert deep.status_code == 503

    api_404 = client.get("/api/v1/does-not-exist-wave4")
    assert api_404.status_code == 404
    body = api_404.json()
    assert "error" in body and body["error"]["code"] == "NOT_FOUND"




