"""Unit and integration tests for Question Authoring and Bank Generation (Prompt 07, SPEC N10, N11, N14, N15, N16)."""

import asyncio
import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.models.course import CourseModel, SyllabusModel
from app.models.material import MaterialModel, MaterialChunkModel
from app.models.matrix import ModuleModel, ExamConfigModel, MatrixModel
from app.models.question import QuestionModel
from app.schemas.question import QuestionType, BloomLevel
from app.services.authoring.generator import QuestionGeneratorEngine
from app.services.authoring.id_generator import QuestionIdAllocator, BLOOM_NAME_TO_INT
from app.services.matrix.service import generate_matrices_for_course


def _setup_test_course(db: Session, ma: str = "CS101", hinh_thuc: str = "trac_nghiem") -> int:
    """Helper setup Course, Syllabus, Modules, ExamConfig, Matrices."""
    course = CourseModel(ma_hoc_phan=ma, ten_hoc_phan="Nhập môn Lập trình", so_tin_chi=2)
    db.add(course)
    db.flush()

    m1 = ModuleModel(course_id=course.id, module_code="M1", ten="Biến và Kiểu dữ liệu", so_tiet=10, clo_ids=["CLO1"], ma_kien_thuc="C1", noi_dung="Biến, kiểu số, chuỗi, boolean")
    m2 = ModuleModel(course_id=course.id, module_code="M2", ten="Cấu trúc rẽ nhánh và Vòng lặp", so_tiet=20, clo_ids=["CLO2"], ma_kien_thuc="C2", noi_dung="if-else, switch, while, for")
    db.add_all([m1, m2])

    syllabus = SyllabusModel(
        course_id=course.id,
        clos=[
            {"id": "CLO1", "noi_dung": "Hiểu và khai báo các kiểu dữ liệu cơ bản"},
            {"id": "CLO2", "noi_dung": "Vận dụng vòng lặp và câu lệnh điều kiện"},
        ],
        is_confirmed=1,
    )
    db.add(syllabus)

    config = ExamConfigModel(
        course_id=course.id,
        hinh_thuc=hinh_thuc,
        quy_mo_ngan_hang={"trac_nghiem": 100, "tu_luan": 20},
        trac_nghiem={"so_cau_moi_de": 30},
        tu_luan={"so_cau_moi_de": 4},
        is_confirmed=1,
    )
    db.add(config)
    db.commit()

    generate_matrices_for_course(course.id, db)
    return course.id


@pytest.mark.anyio
async def test_question_id_allocator_format_and_sequence(db_session: Session):
    """Kiểm tra quy tắc SPEC N14:
    Mã câu hỏi có định dạng C[m]-[bloom]-[seq:03d], tăng dần liên tục trong toàn ngân hàng.
    """
    course = CourseModel(ma_hoc_phan="ID_TEST", ten_hoc_phan="Test ID", so_tin_chi=1)
    db_session.add(course)
    db_session.commit()
    db_session.refresh(course)

    # Đợt 1: Cấp 3 mã cho C1, Bloom "nho" (1)
    ids_1 = await QuestionIdAllocator.allocate_ids(course.id, "C1", "nho", 3, db_session)
    assert ids_1 == ["C1-1-001", "C1-1-002", "C1-1-003"]

    # Giả lập đã lưu vào DB
    for ma in ids_1:
        q = QuestionModel(
            ma=ma,
            course_id=course.id,
            module_id="M1",
            clo_ids=["CLO1"],
            bloom="nho",
            loai="trac_nghiem",
            noi_dung="Test content",
            status="draft",
        )
        db_session.add(q)
    db_session.commit()

    # Đợt 2: Cấp tiếp 2 mã cho C2, Bloom "van_dung" (3) -> Thứ tự tiếp nối từ 004
    ids_2 = await QuestionIdAllocator.allocate_ids(course.id, "C2", "van_dung", 2, db_session)
    assert ids_2 == ["C2-3-004", "C2-3-005"]


@pytest.mark.anyio
async def test_question_id_allocator_thread_safety_concurrency(db_session: Session):
    """Kiểm tra an toàn luồng (Concurrency & Race Condition):
    Khi nhiều tác vụ đồng thời yêu cầu cấp mã, các mã không bao giờ bị trùng lặp.
    """
    course = CourseModel(ma_hoc_phan="CONCURRENCY_TEST", ten_hoc_phan="Test Race Condition", so_tin_chi=1)
    db_session.add(course)
    db_session.commit()
    db_session.refresh(course)

    # Chạy 10 coroutines đồng thời cấp mã
    async def alloc_task(task_idx: int):
        # Lưu vào DB để mô phỏng transaction
        sub_ids = await QuestionIdAllocator.allocate_ids(course.id, f"C{task_idx}", "hieu", 3, db_session)
        for ma in sub_ids:
            q = QuestionModel(
                ma=ma,
                course_id=course.id,
                module_id="M1",
                bloom="hieu",
                loai="trac_nghiem",
                noi_dung=f"Concurrency test {ma}",
                status="draft",
            )
            db_session.add(q)
        db_session.commit()
        return sub_ids

    tasks = [alloc_task(i) for i in range(1, 11)]
    results = await asyncio.gather(*tasks)

    all_allocated = [item for sublist in results for item in sublist]
    assert len(all_allocated) == 30
    # Tất cả các mã phải là duy nhất
    assert len(set(all_allocated)) == 30


def test_post_validation_mcq_and_essay_rules():
    """Kiểm tra bộ lọc hậu kiểm (Post-validation) của QuestionGeneratorEngine:
    - Trắc nghiệm: đủ 4 phương án, đúng 1 đáp án A/B/C/D.
    - Tự luận: tổng điểm các ý rubric = điểm câu (SPEC N16).
    """
    engine = QuestionGeneratorEngine()

    # 1. Trắc nghiệm hợp lệ
    raw_mcq_valid = [{
        "noi_dung": "Thân câu hỏi trắc nghiệm chuẩn?",
        "phuong_an": [
            {"key": "A", "text": "A"},
            {"key": "B", "text": "B"},
            {"key": "C", "text": "C"},
            {"key": "D", "text": "D"},
        ],
        "dap_an_dung": "B",
        "clo_id": "CLO1",
    }]
    res_mcq = engine._validate_and_filter_questions(raw_mcq_valid, QuestionType.TRAC_NGHIEM, 1.0, ["CLO1"])
    assert len(res_mcq) == 1
    assert res_mcq[0]["dap_an_dung"] == "B"

    # 2. Trắc nghiệm thiếu phương án (chỉ có 3 phương án) -> bị loại bỏ
    raw_mcq_invalid = [{
        "noi_dung": "Câu hỏi thiếu phương án",
        "phuong_an": [{"key": "A", "text": "A"}, {"key": "B", "text": "B"}, {"key": "C", "text": "C"}],
        "dap_an_dung": "A",
    }]
    res_invalid = engine._validate_and_filter_questions(raw_mcq_invalid, QuestionType.TRAC_NGHIEM, 1.0, ["CLO1"])
    assert len(res_invalid) == 0

    # 3. Tự luận: tổng điểm các ý được tự cân chỉnh bằng điểm câu
    raw_essay = [{
        "noi_dung": "Câu tự luận tổng điểm 3.0",
        "diem": 3.0,
        "huong_dan_cham": [
            {"y": 1, "noi_dung": "Ý 1", "diem": 1.0},
            {"y": 2, "noi_dung": "Ý 2", "diem": 1.5},  # Tổng hiện tại 2.5, thiếu 0.5
        ],
        "clo_id": "CLO1",
    }]
    res_essay = engine._validate_and_filter_questions(raw_essay, QuestionType.TU_LUAN, 3.0, ["CLO1"])
    assert len(res_essay) == 1
    total_rubric = sum(r["diem"] for r in res_essay[0]["huong_dan_cham"])
    assert total_rubric == 3.0


@pytest.mark.anyio
async def test_generate_cell_questions_flow(db_session: Session):
    """Kiểm tra hàm cốt lõi sinh câu hỏi cho một ô ma trận (Module × Bloom)."""
    course_id = _setup_test_course(db_session, "GEN_CELL_1")
    mod = db_session.query(ModuleModel).filter_by(course_id=course_id, module_code="M1").first()

    engine = QuestionGeneratorEngine()
    questions = await engine.generate_cell_questions(
        course_id=course_id,
        module=mod,
        bloom_level="nho",
        target_count=3,
        question_type=QuestionType.TRAC_NGHIEM,
        score_per_question=1.0,
        db=db_session,
    )

    assert len(questions) == 3
    assert questions[0].ma == "C1-1-001"
    assert questions[1].ma == "C1-1-002"
    assert questions[2].ma == "C1-1-003"
    assert questions[0].status == "draft"
    assert questions[0].source_refs == ["de_cuong"]
    assert questions[0].loai == "trac_nghiem"
    assert len(questions[0].phuong_an) == 4


@pytest.mark.anyio
async def test_generate_cell_with_rag_material(db_session: Session):
    """Kiểm tra nguồn trích xuất source_refs khi học phần CÓ tài liệu tham khảo (SPEC N9)."""
    course_id = _setup_test_course(db_session, "RAG_GEN_2")
    mod = db_session.query(ModuleModel).filter_by(course_id=course_id, module_code="M1").first()

    # Thêm tài liệu và chunk
    mat = MaterialModel(
        course_id=course_id,
        file_name="GiaoTrinhC.pdf",
        file_path="/tmp/c.pdf",
        file_type="pdf",
        file_hash="hash_c",
        total_chunks=1,
    )
    db_session.add(mat)
    db_session.flush()

    chunk = MaterialChunkModel(
        course_id=course_id,
        material_id=mat.id,
        chunk_id="chunk_01",
        file_name="GiaoTrinhC.pdf",
        page_or_slide="Trang 45",
        text="Các kiểu dữ liệu nguyên thủy int, float, double và biểu diễn nhị phân.",
        module_id="M1",
        clo_ids=["CLO1"],
        chunk_hash="chkhash1",
    )
    db_session.add(chunk)
    db_session.commit()

    engine = QuestionGeneratorEngine()
    questions = await engine.generate_cell_questions(
        course_id=course_id,
        module=mod,
        bloom_level="hieu",
        target_count=2,
        question_type=QuestionType.TRAC_NGHIEM,
        score_per_question=1.0,
        db=db_session,
    )

    assert len(questions) == 2
    # Nguồn tham chiếu phải chỉ rõ tên file và vị trí trang (SPEC N9)
    assert any("GiaoTrinhC.pdf (Trang 45)" in ref for ref in questions[0].source_refs)


def test_api_generate_cell_and_list_questions(client: TestClient, db_session: Session):
    """Kiểm tra endpoint API sinh câu hỏi theo ô và lọc câu hỏi."""
    course_id = _setup_test_course(db_session, "API_GEN_3")

    # 1. Gọi POST /generate-cell
    post_res = client.post(
        f"/api/v1/courses/{course_id}/questions/generate-cell",
        json={
            "module_id": "M1",
            "bloom_level": "nho",
            "count": 4,
            "question_type": "trac_nghiem",
        },
    )
    assert post_res.status_code == 201
    created_list = post_res.json()
    assert len(created_list) == 4
    assert created_list[0]["id"] == "C1-1-001"

    # 2. Gọi GET /questions (không lọc)
    list_res = client.get(f"/api/v1/courses/{course_id}/questions")
    assert list_res.status_code == 200
    assert len(list_res.json()) == 4

    # 3. Gọi GET /questions (có lọc)
    filter_res = client.get(f"/api/v1/courses/{course_id}/questions?bloom=nho&module_id=M1")
    assert filter_res.status_code == 200
    assert len(filter_res.json()) == 4

    filter_empty = client.get(f"/api/v1/courses/{course_id}/questions?bloom=sang_tao")
    assert filter_empty.status_code == 200
    assert len(filter_empty.json()) == 0


def test_api_matrix_progress(client: TestClient, db_session: Session):
    """Kiểm tra endpoint GET /progress hiển thị tiến độ hoàn thành ngân hàng."""
    course_id = _setup_test_course(db_session, "PROGRESS_4")

    # Sinh 3 câu cho ô M1, nho
    client.post(
        f"/api/v1/courses/{course_id}/questions/generate-cell",
        json={"module_id": "M1", "bloom_level": "nho", "count": 3},
    )

    prog_res = client.get(f"/api/v1/courses/{course_id}/questions/progress")
    assert prog_res.status_code == 200
    p_data = prog_res.json()
    assert p_data["total_actual"] == 3
    assert p_data["total_planned"] == 100
    assert p_data["completion_rate"] == 3.0
    assert len(p_data["rows"]) == 2  # 2 modules


def test_api_generate_entire_bank(client: TestClient, db_session: Session):
    """Kiểm tra endpoint POST /generate-bank sinh tự động cho toàn bộ các ô trong ma trận."""
    course_id = _setup_test_course(db_session, "GEN_ALL_5")

    # Gọi sinh toàn bộ ngân hàng
    res = client.post(f"/api/v1/courses/{course_id}/questions/generate-bank")
    assert res.status_code == 200
    resp_data = res.json()
    assert resp_data["total_requested"] == 100
    assert resp_data["total_generated"] == 100
    assert resp_data["cells_processed"] > 0
    assert len(resp_data["errors"]) == 0

    # Kiểm tra trong DB: tổng số câu hỏi đúng 100 câu
    q_count = db_session.query(QuestionModel).filter_by(course_id=course_id).count()
    assert q_count == 100

    # Kiểm tra mã câu hỏi tăng dần từ C...-001 đến C...-100
    first_q = db_session.query(QuestionModel).filter_by(course_id=course_id, ma="C1-1-001").first()
    assert first_q is not None

    # Kiểm tra số câu hỏi thực tế trong DB khớp chính xác 100% với từng ô của bank_matrix
    from app.services.matrix.service import get_matrices_for_course
    matrices = get_matrices_for_course(course_id, db_session)
    bank_mat = matrices["bank_matrix"]
    assert bank_mat is not None
    for row in bank_mat.rows:
        for bloom_name, planned_count in row.bloom.items():
            actual_count = db_session.query(QuestionModel).filter_by(
                course_id=course_id,
                module_id=row.module_id,
                bloom=bloom_name,
                status="approved",
            ).count()
            assert actual_count == planned_count, (
                f"Lệch ma trận tại Module {row.module_id}, Bloom {bloom_name}: "
                f"Thực tế {actual_count} != Kế hoạch {planned_count}"
            )


def test_generate_bank_with_materials_only_no_materials_fails(client: TestClient, db_session: Session):
    """Kiểm tra khi chọn source_mode='materials_only' mà chưa tải tài liệu nào thì hệ thống từ chối sinh và báo lỗi rõ ràng."""
    course_id = _setup_test_course(db_session, "MAT_FAIL_TEST")

    res = client.post(
        f"/api/v1/courses/{course_id}/questions/generate-bank",
        json={"source_mode": "materials_only"}
    )
    assert res.status_code == 400
    err_data = res.json()
    err_obj = err_data.get("error", err_data)
    assert err_obj.get("code") == "NO_REFERENCE_MATERIAL"
    assert "chưa có tài liệu" in err_obj.get("message", "").lower()


def test_generate_bank_with_materials_only_with_materials_succeeds(client: TestClient, db_session: Session):
    """Kiểm tra khi có tài liệu tham khảo và chọn source_mode='materials_only', câu hỏi được sinh từ tài liệu tham khảo."""
    course_id = _setup_test_course(db_session, "MAT_OK_TEST")

    # Thêm tài liệu tham khảo vào CSDL
    mat = MaterialModel(
        course_id=course_id,
        file_name="Giao_Trinh_Lap_Trinh.pdf",
        file_path="courses/1/materials/Giao_Trinh_Lap_Trinh.pdf",
        file_type="pdf",
        file_size_bytes=10240,
        file_hash="dummyhash123",
        total_chunks=2,
    )
    db_session.add(mat)
    db_session.flush()

    c1 = MaterialChunkModel(
        material_id=mat.id,
        course_id=course_id,
        chunk_id="chunk_001",
        file_name="Giao_Trinh_Lap_Trinh.pdf",
        page_or_slide=1,
        text="Biến là một vùng nhớ dùng để lưu trữ giá trị trong chương trình. Khai báo biến cần chỉ định kiểu dữ liệu.",
        module_id="M1",
        clo_ids=["CLO1"],
        needs_review=False,
        chunk_hash="chash1",
    )
    c2 = MaterialChunkModel(
        material_id=mat.id,
        course_id=course_id,
        chunk_id="chunk_002",
        file_name="Giao_Trinh_Lap_Trinh.pdf",
        page_or_slide=2,
        text="Vòng lặp for và while dùng để lặp lại một khối lệnh với số lần xác định hoặc theo điều kiện dừng.",
        module_id="M2",
        clo_ids=["CLO2"],
        needs_review=False,
        chunk_hash="chash2",
    )
    db_session.add_all([c1, c2])
    db_session.commit()

    res = client.post(
        f"/api/v1/courses/{course_id}/questions/generate-bank",
        json={"source_mode": "materials_only"}
    )
    assert res.status_code == 200
    data = res.json()
    assert data["total_generated"] == 100

    # Kiểm tra source_refs của câu hỏi đã trích xuất tài liệu
    sample_q = db_session.query(QuestionModel).filter_by(course_id=course_id).first()
    assert sample_q is not None
    assert any("Giao_Trinh_Lap_Trinh.pdf" in ref for ref in sample_q.source_refs)


def test_strict_bank_matrix_compliance_no_extra_or_missing(client: TestClient, db_session: Session):
    """Kiểm tra tuân thủ tuyệt đối ma trận: không sinh thừa thiếu, chính xác từng ô module × bloom, dọn sạch rác cũ."""
    course_id = _setup_test_course(db_session, "STRICT_MAT")

    # Giả lập trước đó có câu hỏi rác của Module M99 và câu thừa chưa khóa
    junk_q1 = QuestionModel(
        ma="C99-1-001",
        course_id=course_id,
        module_id="M99",
        bloom="nho",
        loai="trac_nghiem",
        noi_dung="Câu hỏi rác của module M99 không còn trong ma trận",
        status="approved",
        is_locked=False,
    )
    junk_q2 = QuestionModel(
        ma="C1-1-999",
        course_id=course_id,
        module_id="M1",
        bloom="nho",
        loai="trac_nghiem",
        noi_dung="Câu hỏi thừa cũ của M1",
        status="approved",
        is_locked=False,
    )
    db_session.add_all([junk_q1, junk_q2])
    db_session.commit()

    # Gọi sinh toàn bộ ngân hàng
    res = client.post(f"/api/v1/courses/{course_id}/questions/generate-bank")
    assert res.status_code == 200
    data = res.json()
    assert data["total_requested"] == 100
    assert data["total_generated"] == 100

    # 1. Kiểm tra câu hỏi của M99 đã bị dọn sạch
    orphan_count = db_session.query(QuestionModel).filter_by(course_id=course_id, module_id="M99").count()
    assert orphan_count == 0

    # 2. Kiểm tra tổng số câu trong CSDL đúng bằng 100
    total_db = db_session.query(QuestionModel).filter_by(course_id=course_id).count()
    assert total_db == 100

    # 3. Kiểm tra từng ô (Module × Bloom) khớp chính xác 100% với bank_matrix
    from app.services.matrix.service import get_matrices_for_course
    matrices = get_matrices_for_course(course_id, db_session)
    bank_mat = matrices["bank_matrix"]
    assert bank_mat is not None
    for row in bank_mat.rows:
        for bloom_name, planned_count in row.bloom.items():
            actual_count = db_session.query(QuestionModel).filter_by(
                course_id=course_id,
                module_id=row.module_id,
                bloom=bloom_name,
            ).count()
            assert actual_count == planned_count, (
                f"Lệch ô: Module {row.module_id}, Bloom {bloom_name}: "
                f"Thực tế {actual_count} != Kế hoạch {planned_count}"
            )


def test_strict_no_duplicates_in_generated_bank(client: TestClient, db_session: Session):
    """Kiểm tra nghiêm ngặt khi sinh tránh trùng lặp câu hỏi (0% duplicate pairs >= 0.80)."""
    course_id = _setup_test_course(db_session, "NO_DUP_TEST")

    res = client.post(f"/api/v1/courses/{course_id}/questions/generate-bank")
    assert res.status_code == 200

    questions = db_session.query(QuestionModel).filter_by(course_id=course_id).all()
    assert len(questions) == 100

    from app.services.critic.duplicate import DuplicateDetector
    detector = DuplicateDetector(threshold=0.80)
    dup_pairs = detector.find_duplicate_pairs(questions)
    assert len(dup_pairs) == 0, f"Phát hiện {len(dup_pairs)} cặp câu hỏi trùng lặp >= 0.80: {dup_pairs}"


def test_get_and_update_question_direct(client: TestClient, db_session: Session):
    """Kiểm tra chức năng sửa trực tiếp câu hỏi (thân câu, phương án, đáp án, bloom, khóa câu hỏi)."""
    from app.models.proposal import AuditLogModel
    course_id = _setup_test_course(db_session, "EDIT_TEST")

    # Tạo một câu hỏi ban đầu trong CSDL
    q_initial = QuestionModel(
        ma="C1-1-001",
        course_id=course_id,
        module_id="M1",
        clo_ids=["CLO1"],
        bloom="nho",
        loai="trac_nghiem",
        noi_dung="Trong kiến trúc bộ nhớ, vùng nhớ đệm có đặc tính gì?",
        phuong_an=[
            {"key": "A", "text": "Tốc độ cao nhưng dung lượng nhỏ"},
            {"key": "B", "text": "Tốc độ chậm nhưng dung lượng lớn"},
            {"key": "C", "text": "Không thể bị ghi đè"},
            {"key": "D", "text": "Chỉ lưu trữ mã nhị phân tĩnh"},
        ],
        dap_an_dung="A",
        giai_thich="Bộ đệm cache giúp rút ngắn thời gian truy cập.",
        status="draft",
        is_locked=False,
    )
    db_session.add(q_initial)
    db_session.commit()

    # 1. Test GET chi tiết câu hỏi theo mã
    get_res = client.get(f"/api/v1/courses/{course_id}/questions/C1-1-001")
    assert get_res.status_code == 200
    q_data = get_res.json()
    assert q_data["id"] == "C1-1-001"
    assert q_data["dap_an_dung"] == "A"
    assert q_data["bloom"] == "nho"

    # 2. Test PUT sửa trực tiếp câu hỏi
    update_payload = {
        "noi_dung": "Thân câu hỏi đã được giảng viên hiệu chỉnh trực tiếp trên giao diện",
        "phuong_an": [
            {"key": "A", "text": "Phương án A hiệu chỉnh"},
            {"key": "B", "text": "Phương án B hiệu chỉnh"},
            {"key": "C", "text": "Phương án C hiệu chỉnh - Đáp án đúng"},
            {"key": "D", "text": "Phương án D hiệu chỉnh"},
        ],
        "dap_an_dung": "C",
        "giai_thich": "Giải thích chi tiết sau khi giảng viên hiệu chỉnh trực tiếp.",
        "bloom": "van_dung",
        "is_locked": True,
    }

    put_res = client.put(f"/api/v1/courses/{course_id}/questions/C1-1-001", json=update_payload)
    assert put_res.status_code == 200
    updated_json = put_res.json()
    assert updated_json["noi_dung"] == "Thân câu hỏi đã được giảng viên hiệu chỉnh trực tiếp trên giao diện"
    assert updated_json["dap_an_dung"] == "C"
    assert updated_json["bloom"] == "van_dung"
    assert updated_json["is_locked"] is True
    assert updated_json["phuong_an"][2]["text"] == "Phương án C hiệu chỉnh - Đáp án đúng"

    # 3. Kiểm tra CSDL thực tế đã được cập nhật
    db_session.expire_all()
    q_in_db = db_session.query(QuestionModel).filter_by(course_id=course_id, ma="C1-1-001").first()
    assert q_in_db is not None
    assert q_in_db.noi_dung == "Thân câu hỏi đã được giảng viên hiệu chỉnh trực tiếp trên giao diện"
    assert q_in_db.dap_an_dung == "C"
    assert q_in_db.bloom == "van_dung"
    assert q_in_db.is_locked is True

    # 4. Kiểm tra AuditLog được ghi lại theo SPEC N21 và nguyên tắc dữ liệu
    audit = (
        db_session.query(AuditLogModel)
        .filter_by(course_id=course_id, entity_type="question", action="update_question")
        .first()
    )
    assert audit is not None
    assert audit.before_state["dap_an_dung"] == "A"
    assert audit.after_state["dap_an_dung"] == "C"
    assert audit.after_state["bloom"] == "van_dung"

    # 5. Test gọi câu hỏi không tồn tại -> 404
    not_found_res = client.put(f"/api/v1/courses/{course_id}/questions/KHONG_TON_TAI", json=update_payload)
    assert not_found_res.status_code == 404





