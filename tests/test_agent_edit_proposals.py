"""Comprehensive tests for Edit Agent Tools & EditProposal Engine (Prompt 11, SPEC N18, N19, N20, N21, N22, N23)."""

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.core.errors import AQBBException
from app.models.course import CourseModel, SyllabusModel
from app.models.matrix import ModuleModel, ExamConfigModel, MatrixModel
from app.models.proposal import AuditLogModel, EditProposalModel
from app.models.question import QuestionModel
from app.services.matrix.service import generate_matrices_for_course
from app.services.agent.tools import (
    TOOL_REGISTRY,
    tool_get_matrix,
    tool_get_modules,
    tool_bank_stats,
    tool_search_questions,
    tool_get_question,
    tool_find_duplicates,
    tool_find_issues,
    tool_update_question,
    tool_archive_question,
    tool_restore_question,
    tool_lock_question,
    tool_unlock_question,
)
from app.services.agent.sandbox import DryRunSandbox
from app.services.agent.proposal_engine import (
    create_proposal,
    apply_proposal,
    reject_proposal,
    undo_proposal,
)


def _setup_agent_test_course(db: Session) -> int:
    """Setup environment for Agent Tools testing."""
    course = CourseModel(ma_hoc_phan="AGENT_CS101", ten_hoc_phan="Cấu trúc dữ liệu và Giải thuật", so_tin_chi=3)
    db.add(course)
    db.flush()

    m1 = ModuleModel(course_id=course.id, module_code="M1", ten="Mảng và Danh sách liên kết", so_tiet=15, clo_ids=["CLO1"], ma_kien_thuc="C1")
    m2 = ModuleModel(course_id=course.id, module_code="M2", ten="Ngăn xếp và Hàng đợi", so_tiet=15, clo_ids=["CLO2"], ma_kien_thuc="C2")
    db.add_all([m1, m2])

    syllabus = SyllabusModel(
        course_id=course.id,
        clos=[
            {"id": "CLO1", "noi_dung": "Hiểu cấu trúc mảng"},
            {"id": "CLO2", "noi_dung": "Vận dụng stack and queue"},
        ],
        is_confirmed=1,
    )
    db.add(syllabus)

    config = ExamConfigModel(
        course_id=course.id,
        hinh_thuc="trac_nghiem",
        quy_mo_ngan_hang={"trac_nghiem": 100},
        trac_nghiem={"so_cau_moi_de": 20},
        is_confirmed=1,
    )
    db.add(config)
    db.commit()

    generate_matrices_for_course(course.id, db)

    # Thêm câu hỏi
    q1 = QuestionModel(
        ma="C1-1-001",
        course_id=course.id,
        module_id="M1",
        clo_ids=["CLO1"],
        bloom="nho",
        loai="trac_nghiem",
        noi_dung="Mảng là cấu trúc dữ liệu tuyến tính có kích thước cố định.",
        dap_an_dung="A",
        phuong_an=[{"key": "A", "text": "Đúng"}, {"key": "B", "text": "Sai"}, {"key": "C", "text": "Tùy ngôn ngữ"}, {"key": "D", "text": "Không xác định"}],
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
        noi_dung="Mảng là cấu trúc dữ liệu có kích thước cố định sau khi khởi tạo.",
        dap_an_dung="A",
        phuong_an=[{"key": "A", "text": "Đúng"}, {"key": "B", "text": "Sai"}, {"key": "C", "text": "Không chắc"}, {"key": "D", "text": "Tùy hệ điều hành"}],
        status="approved",
        is_locked=False,
    )
    q_locked = QuestionModel(
        ma="C2-2-001",
        course_id=course.id,
        module_id="M2",
        clo_ids=["CLO2"],
        bloom="hieu",
        loai="trac_nghiem",
        noi_dung="Ngăn xếp (Stack) hoạt động theo nguyên lý nào?",
        dap_an_dung="B",
        phuong_an=[{"key": "A", "text": "FIFO"}, {"key": "B", "text": "LIFO"}, {"key": "C", "text": "LILO"}, {"key": "D", "text": "Random"}],
        status="approved",
        is_locked=True,  # Khóa câu hỏi
    )
    db.add_all([q1, q2, q_locked])
    db.commit()

    return course.id


def test_read_tools_execution(db_session: Session):
    """Kiểm thử tất cả các Read tools hoạt động ổn định và trả về đúng schema."""
    course_id = _setup_agent_test_course(db_session)

    # 1. get_matrix
    mat = tool_get_matrix(course_id, db_session, matrix_type="exam_matrix")
    assert mat["matrix_type"] == "exam_matrix"
    assert mat["tong_cau"] == 20
    assert len(mat["rows"]) == 2

    # 2. get_modules
    mods = tool_get_modules(course_id, db_session)
    assert len(mods) == 2
    assert mods[0]["module_code"] == "M1"

    # 3. bank_stats
    stats = tool_bank_stats(course_id, db_session)
    assert stats["total_all"] == 3
    assert stats["locked_count"] == 1
    assert stats["status_counts"]["approved"] == 3

    # 4. search_questions
    search_res = tool_search_questions(course_id, db_session, query="tuyến tính")
    assert search_res["total"] == 1
    assert search_res["items"][0]["ma"] == "C1-1-001"

    # 5. get_question
    q_detail = tool_get_question(course_id, db_session, "C2-2-001")
    assert q_detail["ma"] == "C2-2-001"
    assert q_detail["is_locked"] is True

    # 6. find_duplicates
    dups = tool_find_duplicates(course_id, db_session, threshold=0.7)
    assert len(dups) >= 1  # C1-1-001 và C1-1-002 nội dung rất giống nhau

    # 7. find_issues
    issues = tool_find_issues(course_id, db_session)
    assert isinstance(issues, list)


def test_dry_run_does_not_modify_database(db_session: Session):
    """Kiểm thử chứng minh Dry-run 100% KHÔNG ghi bất kỳ dữ liệu nào vào CSDL thật (SPEC N18, N19)."""
    course_id = _setup_agent_test_course(db_session)

    # Lấy nội dung gốc của C1-1-001
    q_original = db_session.query(QuestionModel).filter_by(course_id=course_id, ma="C1-1-001").first()
    orig_text = q_original.noi_dung
    orig_answer = q_original.dap_an_dung
    orig_status = q_original.status

    # Khởi tạo sandbox
    sandbox = DryRunSandbox(course_id=course_id, db=db_session)

    # Chạy lệnh sửa câu hỏi trong dry-run
    tool_actions = [
        {
            "tool": "update_question",
            "args": {
                "question_ma": "C1-1-001",
                "noi_dung": "NỘI DUNG ĐÃ BỊ SỬA TRONG DRY RUN",
                "dap_an_dung": "B",
            },
        },
        {
            "tool": "set_cell",
            "args": {
                "matrix_type": "exam_matrix",
                "module_id": "M1",
                "bloom_level": "nho",
                "count": 99,
            },
        },
    ]

    proposal, _snapshot = sandbox.execute_dry_run(
        lenh_goc="Sửa câu C1-1-001 và tăng ô M1-nho lên 99",
        tool_actions=tool_actions,
    )

    # 1. Kiểm tra proposal sinh ra ghi nhận đúng diff
    assert proposal.trang_thai == "pending"
    assert len(proposal.diff.cau_hoi) == 1
    assert proposal.diff.cau_hoi[0].ma == "C1-1-001"
    assert proposal.diff.cau_hoi[0].sau["noi_dung"] == "NỘI DUNG ĐÃ BỊ SỬA TRONG DRY RUN"
    assert len(proposal.diff.ma_tran) > 0

    # 2. KIỂM TRA CSDL THẬT: Tuyệt đối không có thay đổi nào được commit!
    db_session.expire_all()
    q_in_db = db_session.query(QuestionModel).filter_by(course_id=course_id, ma="C1-1-001").first()
    assert q_in_db.noi_dung == orig_text  # Vẫn giữ nguyên text cũ
    assert q_in_db.dap_an_dung == orig_answer  # Vẫn giữ đáp án cũ
    assert q_in_db.status == orig_status  # Vẫn giữ status cũ

    mat_in_db = db_session.query(MatrixModel).filter_by(course_id=course_id, matrix_type="exam_matrix").first()
    m1_row = next(r for r in mat_in_db.rows if r.get("module_code") == "M1" or r.get("module_id") == "M1")
    assert m1_row["bloom"]["nho"] != 99  # Không bị sửa thành 99!


def test_locked_question_protection_in_dry_run_and_apply(db_session: Session):
    """Kiểm thử bảo vệ câu hỏi bị khóa (is_locked=True): Chặn mọi sửa đổi tự động (SPEC N21)."""
    course_id = _setup_agent_test_course(db_session)

    # Câu C2-2-001 đang bị khóa
    sandbox = DryRunSandbox(course_id=course_id, db=db_session)

    with pytest.raises(AQBBException) as exc_info:
        sandbox.execute_dry_run(
            lenh_goc="Sửa câu đã khóa C2-2-001",
            tool_actions=[
                {
                    "tool": "update_question",
                    "args": {"question_ma": "C2-2-001", "noi_dung": "Thử sửa câu locked"},
                }
            ],
        )

    assert exc_info.value.code == "QUESTION_LOCKED"
    assert "đã bị khóa" in exc_info.value.message


def test_archive_question_soft_delete_preserves_id(db_session: Session):
    """Kiểm thử xóa câu hỏi luôn là lưu trữ (soft-delete sang archived), mã không bị mất (SPEC N21)."""
    course_id = _setup_agent_test_course(db_session)

    # Gọi tool_archive_question
    res = tool_archive_question(course_id, db_session, "C1-1-001", reason="Nội dung đã cũ")
    assert res["status"] == "archived"
    assert res["action"] == "soft_deleted"

    # Kiểm tra trong DB: câu hỏi vẫn tồn tại, không bị DELETE
    q = db_session.query(QuestionModel).filter_by(course_id=course_id, ma="C1-1-001").first()
    assert q is not None
    assert q.status == "archived"
    assert "Nội dung đã cũ" in q.giai_thich

    # Thử khôi phục (restore)
    res_restore = tool_restore_question(course_id, db_session, "C1-1-001")
    assert res_restore["status"] == "draft"
    assert q.status == "draft"


def test_matrix_impact_warnings_when_bank_has_questions(db_session: Session):
    """Kiểm thử phân tích tác động ma trận: cảnh báo thừa/thiếu câu từng ô (SPEC N22)."""
    course_id = _setup_agent_test_course(db_session)

    sandbox = DryRunSandbox(course_id=course_id, db=db_session)
    # Tăng số lượng câu ô (M1, nho) lên 10 trong khi hiện tại ngân hàng chỉ có 2 câu approved ở ô này
    proposal, _snap = sandbox.execute_dry_run(
        lenh_goc="Tăng ô M1-nho lên 10 câu",
        tool_actions=[
            {
                "tool": "set_cell",
                "args": {"matrix_type": "exam_matrix", "module_id": "M1", "bloom_level": "nho", "count": 10},
            }
        ],
    )

    # Kiểm tra cảnh báo tác động
    warnings_text = "\n".join(proposal.canh_bao)
    assert "Ma trận đã thay đổi" in warnings_text
    assert "Ô (M1, nho): Thiếu 8 câu so với ma trận mới" in warnings_text
    assert "Đề xuất: sinh bù câu hỏi" in warnings_text


def test_apply_and_undo_proposal_lifo_lifecycle(db_session: Session, monkeypatch):
    """Kiểm thử toàn bộ vòng đời Proposal: create -> apply (Critic pass) -> verify commit -> undo LIFO (SPEC N19, N23)."""
    from app.schemas.critic import BloomEvaluation, SubCriterionResult
    from app.services.critic.bloom_evaluator import BloomEvaluator
    from app.services.critic.solver import IndependentSolver

    async def fake_solve(self, question):
        return SubCriterionResult(pass_=True, ly_do="Mock solver OK")

    async def fake_eval(self, question):
        return BloomEvaluation(pass_=True, bloom_du_doan=question.bloom.lower(), ly_do="Mock bloom OK")

    monkeypatch.setattr(IndependentSolver, "solve_and_verify", fake_solve)
    monkeypatch.setattr(BloomEvaluator, "evaluate", fake_eval)

    course_id = _setup_agent_test_course(db_session)
    course = db_session.query(CourseModel).filter_by(id=course_id).first()
    init_version = course.bank_version or 1

    # 1. Tạo proposal sửa câu C1-1-001
    prop = create_proposal(
        course_id=course_id,
        lenh_goc="Sửa câu C1-1-001 đáp án thành B",
        tool_actions=[
            {
                "tool": "update_question",
                "args": {
                    "question_ma": "C1-1-001",
                    "noi_dung": "Nội dung câu hỏi C1-1-001 phiên bản v2",
                    "dap_an_dung": "B",
                },
            }
        ],
        db=db_session,
    )
    assert prop.trang_thai == "pending"

    # 2. Áp dụng proposal (Apply)
    applied_prop = apply_proposal(prop.id, db_session, user_id="giang_vien")
    assert applied_prop.trang_thai == "applied"

    # Kiểm tra CSDL đã được cập nhật
    db_session.expire_all()
    q = db_session.query(QuestionModel).filter_by(course_id=course_id, ma="C1-1-001").first()
    assert q.noi_dung == "Nội dung câu hỏi C1-1-001 phiên bản v2"
    assert q.dap_an_dung == "B"
    assert q.status == "approved"  # run_critic tự động thẩm định lại câu sửa và pass (SPEC N20)

    # Kiểm tra bank_version tăng lên
    assert course.bank_version == init_version + 1

    # Kiểm tra AuditLog được ghi nhận
    audit = db_session.query(AuditLogModel).filter_by(entity_id=prop.id, action="apply_proposal").first()
    assert audit is not None

    # 3. Hoàn tác (Undo) theo thứ tự LIFO
    undo_res = undo_proposal(course_id, prop.id, db_session, user_id="giang_vien")
    assert undo_res["status"] == "undone"

    # Kiểm tra CSDL đã được khôi phục 100% về phiên bản cũ ban đầu
    db_session.expire_all()
    q_undone = db_session.query(QuestionModel).filter_by(course_id=course_id, ma="C1-1-001").first()
    assert q_undone.noi_dung == "Mảng là cấu trúc dữ liệu tuyến tính có kích thước cố định."
    assert q_undone.dap_an_dung == "A"


def test_api_agent_proposals_full_flow(client: TestClient, db_session: Session):
    """Kiểm thử toàn bộ các endpoints API của EditProposal & Agent Tools."""
    course_id = _setup_agent_test_course(db_session)

    # 1. GET /tools/metadata
    resp_tools = client.get(f"/api/v1/courses/{course_id}/proposals/tools/metadata")
    assert resp_tools.status_code == 200
    tools_data = resp_tools.json()
    assert len(tools_data) >= 15
    tool_names = [t["name"] for t in tools_data]
    assert "get_matrix" in tool_names
    assert "update_question" in tool_names
    assert "undo" in tool_names

    # 2. POST /dry-run
    dry_req = {
        "lenh_goc": "Chuyển câu C1-1-001 sang module M2",
        "tool_actions": [
            {
                "tool": "reassign_module",
                "args": {"question_ma": "C1-1-001", "new_module_id": "M2"},
            }
        ],
    }
    resp_dry = client.post(f"/api/v1/courses/{course_id}/proposals/dry-run", json=dry_req)
    assert resp_dry.status_code == 201
    prop_data = resp_dry.json()
    prop_id = prop_data["id"]
    assert prop_data["trang_thai"] == "pending"

    # 3. GET /proposals
    resp_list = client.get(f"/api/v1/courses/{course_id}/proposals")
    assert resp_list.status_code == 200
    assert len(resp_list.json()) >= 1

    # 4. GET /proposals/{id}
    resp_get = client.get(f"/api/v1/courses/{course_id}/proposals/{prop_id}")
    assert resp_get.status_code == 200
    assert resp_get.json()["id"] == prop_id

    # 5. POST /proposals/{id}/apply
    resp_apply = client.post(f"/api/v1/courses/{course_id}/proposals/{prop_id}/apply")
    assert resp_apply.status_code == 200
    assert resp_apply.json()["trang_thai"] == "applied"

    # Kiểm tra C1-1-001 đã chuyển sang M2
    db_session.expire_all()
    q = db_session.query(QuestionModel).filter_by(course_id=course_id, ma="C1-1-001").first()
    assert q.module_id == "M2"

    # 6. POST /proposals/{id}/undo
    resp_undo = client.post(f"/api/v1/courses/{course_id}/proposals/{prop_id}/undo")
    assert resp_undo.status_code == 200
    assert resp_undo.json()["status"] == "undone"

    # Kiểm tra C1-1-001 đã quay lại M1
    db_session.expire_all()
    q_undone = db_session.query(QuestionModel).filter_by(course_id=course_id, ma="C1-1-001").first()
    assert q_undone.module_id == "M1"

