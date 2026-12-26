"""Unit and integration tests for Quality Critic and Auto-Repair Pipeline (Prompt 08, SPEC lines 112-119)."""

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.models.course import CourseModel, SyllabusModel
from app.models.matrix import ModuleModel, ExamConfigModel
from app.models.question import QuestionModel, CriticReportModel
from app.schemas.critic import SubCriterionResult, CriticReport
from app.schemas.question import Question, QuestionType, QuestionStatus, Option, RubricItem
from app.services.critic.bloom_evaluator import BloomEvaluator
from app.services.critic.duplicate import DuplicateDetector, calculate_cosine_similarity
from app.services.critic.pipeline import CriticPipeline, save_critic_result_to_db
from app.services.critic.repairer import AutoRepairer
from app.services.critic.solver import IndependentSolver
from app.services.critic.structural import validate_question_structure


def _make_dummy_question(
    qid: str = "C1-1-001",
    loai: QuestionType = QuestionType.TRAC_NGHIEM,
    noi_dung: str = "Định nghĩa về biến số trong ngôn ngữ lập trình C là gì?",
    bloom: str = "nho",
    dap_an: str = "A",
    module_id: str = "M1",
    clos: list = None,
) -> Question:
    clos = clos or ["CLO1"]
    options = None
    if loai == QuestionType.TRAC_NGHIEM:
        options = [
            Option(key="A", text="Biến là một vùng nhớ được đặt tên để lưu trữ giá trị."),
            Option(key="B", text="Biến là một hàm thực thi trong chương trình."),
            Option(key="C", text="Biến là từ khóa cố định không thể thay đổi."),
            Option(key="D", text="Biến là tệp tin lưu trên ổ cứng."),
        ]

    return Question(
        id=qid,
        module_id=module_id,
        clo_ids=clos,
        bloom=bloom,
        loai=loai,
        noi_dung=noi_dung,
        phuong_an=options,
        dap_an_dung=dap_an,
        giai_thich="A là định nghĩa chuẩn của biến.",
        source_refs=["de_cuong"],
        status=QuestionStatus.DRAFT,
    )


@pytest.mark.anyio
async def test_independent_solver(monkeypatch):
    """Kiểm tra Lớp 1: Independent Solver fail-closed khi thiếu API key và đối chiếu đáp án khi có LLM."""
    import json
    from types import SimpleNamespace

    monkeypatch.setenv("GEMINI_API_KEY", "")
    solver_offline = IndependentSolver()
    q_good = _make_dummy_question(dap_an="A")

    # 1. Fail-closed khi thiếu GEMINI_API_KEY (không tự pass giả)
    res_fail_closed = await solver_offline.solve_and_verify(q_good)
    assert res_fail_closed.pass_ is False
    assert "fail-closed" in res_fail_closed.ly_do.lower()

    # 2. Khi có LLM client giải khớp đáp án gốc -> pass=True
    mock_ok_client = SimpleNamespace(
        models=SimpleNamespace(
            generate_content=lambda **kw: SimpleNamespace(
                text=json.dumps({"dap_an_giai_duoc": "A", "ly_giai": "Định nghĩa chính xác"})
            )
        )
    )
    solver_ok = IndependentSolver(client=mock_ok_client)
    res = await solver_ok.solve_and_verify(q_good)
    assert res.pass_ is True

    # 3. Khi LLM client giải khác đáp án gốc -> pass=False
    mock_mismatch_client = SimpleNamespace(
        models=SimpleNamespace(
            generate_content=lambda **kw: SimpleNamespace(
                text=json.dumps({"dap_an_giai_duoc": "B", "ly_giai": "Khác đáp án gốc"})
            )
        )
    )
    res_mismatch = await IndependentSolver(client=mock_mismatch_client).solve_and_verify(q_good)
    assert res_mismatch.pass_ is False

    # 4. Khi không có đáp án gốc -> pass=False
    q_no_ans = q_good.model_copy()
    q_no_ans.dap_an_dung = None
    res_no_ans = await solver_ok.solve_and_verify(q_no_ans)
    assert res_no_ans.pass_ is False


def test_duplicate_detector():
    """Kiểm tra Lớp 2: Duplicate Detector phát hiện câu trùng lặp."""
    detector = DuplicateDetector(threshold=0.85)

    q1 = _make_dummy_question(qid="C1-1-001", noi_dung="Định nghĩa biến số trong ngôn ngữ lập trình C và bộ nhớ RAM?")
    # q2 nội dung gần như y hệt q1
    q2 = _make_dummy_question(qid="C1-1-002", noi_dung="Định nghĩa biến số trong ngôn ngữ lập trình C và bộ nhớ RAM?")
    # q3 nội dung hoàn toàn khác
    q3 = _make_dummy_question(qid="C1-1-003", noi_dung="Cấu trúc rẽ nhánh switch case hoạt động như thế nào?")

    bank = [q1, q3]

    # q2 so với bank (chứa q1) -> phát hiện trùng lặp
    dup_res = detector.evaluate(q2, bank)
    assert dup_res.pass_ is False
    assert dup_res.cau_gan_nhat == "C1-1-001"
    assert dup_res.do_tuong_dong >= 0.85

    # q3 so với bank (chỉ có q1) -> không trùng
    unique_res = detector.evaluate(q3, [q1])
    assert unique_res.pass_ is True
    assert unique_res.do_tuong_dong < 0.85


@pytest.mark.anyio
async def test_bloom_evaluator():
    """Kiểm tra Lớp 3: Bloom Evaluator thẩm định yêu cầu nhận thức thực tế."""
    evaluator = BloomEvaluator()

    # Câu hỏi định nghĩa đơn thuần nhưng gắn nhãn Sáng tạo -> phải bị từ chối
    q_mismatch = _make_dummy_question(
        noi_dung="Hãy nêu định nghĩa và phát biểu khái niệm biến số?",
        bloom="sang_tao",  # Nhãn sai
    )
    res_fail = await evaluator.evaluate(q_mismatch)
    assert res_fail.pass_ is False
    assert res_fail.bloom_du_doan == "nho"

    # Câu hỏi khớp nhãn Nhớ
    q_match = _make_dummy_question(
        noi_dung="Hãy nêu định nghĩa và phát biểu khái niệm biến số?",
        bloom="nho",
    )
    res_pass = await evaluator.evaluate(q_match)
    assert res_pass.pass_ is True


def test_structural_validator():
    """Kiểm tra Lớp 4: Structural Validator bằng code thuần."""
    # 1. Trắc nghiệm hợp lệ
    q_ok = _make_dummy_question()
    res_ok = validate_question_structure(q_ok, module_clos=["CLO1", "CLO2"])
    assert res_ok.pass_ is True

    # 2. Thiếu phương án (chỉ có 3 phương án)
    q_few_opts = q_ok.model_copy()
    q_few_opts.phuong_an = q_few_opts.phuong_an[:3]
    res_few = validate_question_structure(q_few_opts, ["CLO1"])
    assert res_few.pass_ is False
    assert "4 phương án" in res_few.ly_do

    # 3. Phương án "Cả 3 đáp án..." nhưng không ở D
    q_bad_opt = _make_dummy_question()
    q_bad_opt.phuong_an[1].text = "Cả 3 đáp án trên đều đúng"  # Ở vị trí B
    res_bad_opt = validate_question_structure(q_bad_opt, ["CLO1"])
    assert res_bad_opt.pass_ is False
    assert "vị trí D" in res_bad_opt.ly_do

    # 4. Tự luận lệch tổng điểm rubric
    q_essay = Question(
        id="C1-3-001",
        module_id="M1",
        clo_ids=["CLO1"],
        bloom="van_dung",
        loai=QuestionType.TU_LUAN,
        noi_dung="Hãy viết chương trình tính chu vi và diện tích hình chữ nhật.",
        diem=2.0,
        huong_dan_cham=[
            RubricItem(y=1, noi_dung="Khai báo đúng", diem=0.5),
            RubricItem(y=2, noi_dung="Tính đúng công thức", diem=1.0),  # Tổng 1.5, lệch so với 2.0
        ],
        source_refs=["de_cuong"],
    )
    res_essay = validate_question_structure(q_essay, ["CLO1"])
    assert res_essay.pass_ is False
    assert "không khớp với điểm của câu" in res_essay.ly_do


@pytest.mark.anyio
async def test_auto_repair_pipeline_success():
    """Kiểm tra quy trình Auto-Repair:
    Câu hỏi tự luận ban đầu bị lệch điểm rubric -> AutoRepairer tự sửa 0-token -> chạy lại Critic đạt -> APPROVED!
    """
    import json
    from types import SimpleNamespace

    mock_solver_client = SimpleNamespace(
        models=SimpleNamespace(
            generate_content=lambda **kw: SimpleNamespace(
                text=json.dumps({"dat_yeu_cau": True, "ly_giai": "Đề bài rõ ràng, rubric hợp lý"})
            )
        )
    )
    mock_bloom_client = SimpleNamespace(
        models=SimpleNamespace(
            generate_content=lambda **kw: SimpleNamespace(
                text=json.dumps({"bloom_du_doan": "van_dung", "ly_do": "Khớp mức vận dụng"})
            )
        )
    )
    pipeline = CriticPipeline(
        solver=IndependentSolver(client=mock_solver_client),
        bloom_evaluator=BloomEvaluator(client=mock_bloom_client),
        max_loops=2,
    )

    # Câu tự luận bị lệch điểm
    q_faulty = Question(
        id="C1-3-001",
        module_id="M1",
        clo_ids=["CLO1"],
        bloom="van_dung",
        loai=QuestionType.TU_LUAN,
        noi_dung="Hãy áp dụng thuật toán tìm kiếm tuần tự trên mảng số nguyên.",
        diem=2.0,
        huong_dan_cham=[
            RubricItem(y=1, noi_dung="Ý 1", diem=0.5),
            RubricItem(y=2, noi_dung="Ý 2", diem=1.0),  # Tổng 1.5 != 2.0
        ],
        source_refs=["de_cuong"],
        status=QuestionStatus.DRAFT,
    )

    final_q, report, is_approved = await pipeline.run_critic_and_repair(
        question=q_faulty,
        bank_questions=[],
        module_clos=["CLO1"],
    )

    assert is_approved is True
    assert final_q.status == QuestionStatus.APPROVED
    assert report.is_all_passed is True
    assert report.so_vong_sua >= 1
    # Điểm rubric sau khi sửa phải bằng đúng 2.0
    total_rubric = sum(r.diem for r in final_q.huong_dan_cham)
    assert total_rubric == 2.0


@pytest.mark.anyio
async def test_auto_repair_max_loops_flagged():
    """Kiểm tra giới hạn số vòng sửa (max_loops):
    Nếu sau 3 vòng vẫn không đạt, hệ thống bắt buộc chuyển sang FLAGGED, không bao giờ tự ý APPROVED.
    """
    # Tạo một AutoRepairer giả lập không sửa được lỗi
    class StubbornRepairer(AutoRepairer):
        async def repair_question(self, question, report):
            # Không sửa gì cả, giữ nguyên lỗi
            return question

    pipeline = CriticPipeline(repairer=StubbornRepairer(), max_loops=3)

    # Câu trắc nghiệm thiếu phương án
    q_bad = _make_dummy_question()
    q_bad.phuong_an = q_bad.phuong_an[:2]  # Chỉ có 2 phương án

    final_q, report, is_approved = await pipeline.run_critic_and_repair(
        question=q_bad,
        bank_questions=[],
        module_clos=["CLO1"],
    )

    assert is_approved is False
    assert final_q.status == QuestionStatus.FLAGGED
    assert report.is_all_passed is False
    assert report.so_vong_sua == 3


def test_critic_api_batch_and_manual_edit(client: TestClient, db_session: Session, monkeypatch):
    """Kiểm tra API chạy Critic hàng loạt, xem tổng hợp (alias 'pass') và giảng viên sửa tay câu hỏi bị flagged."""
    async def fake_solve(self, question: Question) -> SubCriterionResult:
        return SubCriterionResult(pass_=True, ly_do="Mock solver OK")

    async def fake_bloom(self, question: Question):
        from app.schemas.critic import BloomEvaluation
        return BloomEvaluation(pass_=True, bloom_du_doan=question.bloom.lower(), ly_do="Mock bloom OK")

    monkeypatch.setattr(IndependentSolver, "solve_and_verify", fake_solve)
    monkeypatch.setattr(BloomEvaluator, "evaluate", fake_bloom)

    # 1. Setup course và 2 câu hỏi (1 câu tốt, 1 câu lỗi)
    course = CourseModel(ma_hoc_phan="CRITIC_TEST", ten_hoc_phan="Kiểm thử Critic", so_tin_chi=2)
    db_session.add(course)
    db_session.flush()

    mod = ModuleModel(course_id=course.id, module_code="M1", ten="Module 1", so_tiet=10, clo_ids=["CLO1"], ma_kien_thuc="C1")
    db_session.add(mod)

    q1 = QuestionModel(
        ma="C1-1-001",
        course_id=course.id,
        module_id="M1",
        clo_ids=["CLO1"],
        bloom="nho",
        loai="trac_nghiem",
        noi_dung="Định nghĩa biến trong lập trình C?",
        phuong_an=[
            {"key": "A", "text": "Vùng nhớ đặt tên"},
            {"key": "B", "text": "Lệnh nhảy"},
            {"key": "C", "text": "Hằng số"},
            {"key": "D", "text": "Tập tin"},
        ],
        dap_an_dung="A",
        source_refs=["de_cuong"],
        status="draft",
    )

    # q2 bị lỗi: chỉ có 2 phương án
    q2 = QuestionModel(
        ma="C1-1-002",
        course_id=course.id,
        module_id="M1",
        clo_ids=["CLO1"],
        bloom="nho",
        loai="trac_nghiem",
        noi_dung="Lệnh nào sau đây dùng để in ra màn hình?",
        phuong_an=[
            {"key": "A", "text": "printf"},
            {"key": "B", "text": "scanf"},
        ],
        dap_an_dung="A",
        source_refs=["de_cuong"],
        status="draft",
    )
    db_session.add_all([q1, q2])
    db_session.commit()

    # 2. Gọi POST /critic/run
    run_res = client.post(f"/api/v1/courses/{course.id}/critic/run")
    assert run_res.status_code == 200
    data = run_res.json()
    assert data["total_processed"] == 2
    assert data["approved_count"] >= 1

    # 3. Gọi GET /critic/summary
    sum_res = client.get(f"/api/v1/courses/{course.id}/critic/summary")
    assert sum_res.status_code == 200
    sum_data = sum_res.json()
    assert sum_data["total_questions"] == 2
    assert "criteria_failures" in sum_data

    # 4. Giảng viên sửa tay câu C1-1-002 bổ sung đủ 4 phương án
    edit_res = client.post(
        f"/api/v1/courses/{course.id}/critic/questions/C1-1-002/manual-edit",
        json={
            "phuong_an": [
                {"key": "A", "text": "printf"},
                {"key": "B", "text": "scanf"},
                {"key": "C", "text": "cin"},
                {"key": "D", "text": "cout"},
            ],
            "dap_an_dung": "A",
        },
    )
    assert edit_res.status_code == 200
    edited = edit_res.json()
    assert edited["status"] == "approved"

