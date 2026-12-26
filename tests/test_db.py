"""Unit tests for SQLAlchemy models, persistence, and cascade relationships."""

from sqlalchemy.orm import Session
from app.models import (
    CourseModel,
    SyllabusModel,
    ExamConfigModel,
    ModuleModel,
    MatrixModel,
    QuestionModel,
    CriticReportModel,
    EditProposalModel,
    AuditLogModel,
)


def test_course_crud_and_relationships(db_session: Session):
    """Kiểm tra tạo học phần, đề cương, module và quan hệ cascade."""
    # 1. Tạo Course
    course = CourseModel(
        ma_hoc_phan="CS101",
        ten_hoc_phan="Nhập môn Lập trình",
        so_tin_chi=3,
        doi_tuong="Chính quy",
    )
    db_session.add(course)
    db_session.commit()
    db_session.refresh(course)
    assert course.id is not None

    # 2. Tạo Syllabus liên kết
    syllabus = SyllabusModel(
        course_id=course.id,
        file_hash="hash123456",
        clos=[{"id": "CLO1", "noi_dung": "Viết được chương trình C cơ bản"}],
        warnings=[],
        is_confirmed=1,
    )
    db_session.add(syllabus)

    # 3. Tạo Module
    module = ModuleModel(
        course_id=course.id,
        module_code="M1",
        ten="Biến và Kiểu dữ liệu",
        so_tiet=8,
        clo_ids=["CLO1"],
        ma_kien_thuc="C1",
        nguon_chuong=["Chương 1"],
    )
    db_session.add(module)

    # 4. Tạo Question và CriticReport
    question = QuestionModel(
        ma="C1-1-001",
        course_id=course.id,
        module_id="M1",
        clo_ids=["CLO1"],
        bloom="nho",
        loai="trac_nghiem",
        noi_dung="Kiểu int trong C chiếm bao nhiêu byte thông dụng?",
        phuong_an=[
            {"key": "A", "text": "4 bytes"},
            {"key": "B", "text": "1 byte"},
            {"key": "C", "text": "8 bytes"},
            {"key": "D", "text": "16 bytes"},
        ],
        dap_an_dung="A",
        status="approved",
        is_locked=True,
    )
    db_session.add(question)
    db_session.commit()
    db_session.refresh(question)

    critic = CriticReportModel(
        question_id=question.id,
        dap_an_hop_ly={"pass": True, "ly_do": "Chính xác"},
        khong_trung={"pass": True, "do_tuong_dong": 0.1},
        dung_bloom={"pass": True, "bloom_du_doan": "nho"},
        cau_truc={"pass": True},
        is_overall_pass=True,
    )
    db_session.add(critic)
    db_session.commit()

    # Truy vấn lại kiểm tra tính nguyên vẹn
    saved_course = db_session.query(CourseModel).filter_by(ma_hoc_phan="CS101").first()
    assert saved_course is not None
    assert len(saved_course.modules) == 1
    assert len(saved_course.questions) == 1
    assert saved_course.questions[0].is_locked is True
    assert saved_course.questions[0].critic_report.is_overall_pass is True


def test_edit_proposal_and_audit_log(db_session: Session):
    """Kiểm tra lưu trữ EditProposal và AuditLog."""
    course = CourseModel(
        ma_hoc_phan="DB_PROP_101",
        ten_hoc_phan="Học phần kiểm thử Proposal",
        so_tin_chi=2,
    )
    db_session.add(course)
    db_session.commit()
    db_session.refresh(course)

    proposal = EditProposalModel(
        id="prop-uuid-001",
        course_id=course.id,
        lenh_goc="Tách Module 1 thành 2 phần",
        pham_vi="ma_tran",
        thao_tac=[{"tool": "split_module", "args": {}}],
        diff={"ma_tran": []},
        canh_bao=["Cần tính lại ma trận"],
        critic={"dat": 0, "khong_dat": 0},
        trang_thai="pending",
        nguoi_dung="giang_vien_A",
    )
    db_session.add(proposal)

    audit = AuditLogModel(
        course_id=course.id,
        entity_type="module",
        entity_id="M1",
        action="split",
        before_state={"so_tiet": 10},
        after_state={"part1": 5, "part2": 5},
        user_id="giang_vien_A",
    )
    db_session.add(audit)
    db_session.commit()

    saved_proposal = db_session.query(EditProposalModel).filter_by(id="prop-uuid-001").first()
    assert saved_proposal is not None
    assert saved_proposal.trang_thai == "pending"

    saved_audit = db_session.query(AuditLogModel).filter_by(entity_id="M1").first()
    assert saved_audit is not None
    assert saved_audit.action == "split"

