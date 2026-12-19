"""Unit tests for Pydantic v2 schemas validation."""

import pytest
from pydantic import ValidationError
from app.schemas import (
    BloomLevel,
    ProvenanceSource,
    Syllabus,
    CLO,
    ModuleSource,
    ExamConfig,
    ExamFormat,
    MCQExamConfig,
    BankScaleConfig,
    Matrix,
    MatrixRow,
    MatrixType,
    Question,
    QuestionType,
    QuestionStatus,
    Option,
    RubricItem,
    CriticReport,
    SubCriterionResult,
    DuplicateEvaluation,
    BloomEvaluation,
    EditProposal,
    ProposalScope,
    ProposalStatus,
    ToolAction,
)


def test_syllabus_schema_valid():
    """Kiểm tra schema Syllabus hợp lệ."""
    syllabus = Syllabus(
        ten_hoc_phan="Nguyên lý Hệ điều hành",
        ma_hoc_phan="NLHDH101",
        so_tin_chi=3,
        doi_tuong="Đại học chính quy",
        hinh_thuc_thi="Trắc nghiệm",
        thoi_gian_thi_phut=60,
        clos=[
            CLO(id="CLO1", noi_dung="Hiểu cơ chế quản lý tiến trình"),
            CLO(id="CLO2", noi_dung="Vận dụng thuật toán định thời CPU"),
        ],
        modules=[
            ModuleSource(
                id="M1",
                ten="Tổng quan hệ điều hành",
                so_tiet=10,
                clo_ids=["CLO1"],
                ma_kien_thuc="C1",
                nguon_chuong=["Chương 1"],
            )
        ],
        warnings=[]
    )
    assert syllabus.ma_hoc_phan == "NLHDH101"
    assert len(syllabus.clos) == 2
    assert syllabus.modules[0].ma_kien_thuc == "C1"


def test_syllabus_schema_invalid():
    """Kiểm tra từ chối số tín chỉ hoặc số tiết không hợp lệ."""
    with pytest.raises(ValidationError):
        Syllabus(
            ten_hoc_phan="Toán rời rạc",
            ma_hoc_phan="TRR01",
            so_tin_chi=0,  # Không hợp lệ: ge=1
        )


def test_question_id_validation():
    """Kiểm tra validator mã câu hỏi theo đúng định dạng C[m]-[bloom]-[seq] (SPEC N14)."""
    # Hợp lệ
    q_valid = Question(
        id="C1-1-001",
        module_id="M1",
        clo_ids=["CLO1"],
        bloom=BloomLevel.NHO,
        loai=QuestionType.TRAC_NGHIEM,
        noi_dung="Hệ điều hành là gì?",
        phuong_an=[
            Option(key="A", text="Phần mềm hệ thống"),
            Option(key="B", text="Phần cứng"),
            Option(key="C", text="Trình biên dịch"),
            Option(key="D", text="Ứng dụng văn phòng"),
        ],
        dap_an_dung="A",
        source_refs=["de_cuong"],
        status=QuestionStatus.APPROVED,
    )
    assert q_valid.id == "C1-1-001"

    # Không hợp lệ: sai tiền tố
    with pytest.raises(ValidationError):
        Question(
            id="Q-001",  # Không theo định dạng C[m]-[bloom]-[seq]
            module_id="M1",
            bloom=BloomLevel.NHO,
            loai=QuestionType.TRAC_NGHIEM,
            noi_dung="Câu hỏi mẫu",
        )


def test_critic_report_is_all_passed():
    """Kiểm tra logic thẩm định đạt toàn bộ của CriticReport."""
    # Trường hợp 1: Đạt cả 4 tiêu chuẩn
    report_pass = CriticReport(
        dap_an_hop_ly=SubCriterionResult(pass_=True, ly_do="Đáp án chính xác"),
        khong_trung=DuplicateEvaluation(pass_=True, do_tuong_dong=0.2, ly_do="Độc lập"),
        dung_bloom=BloomEvaluation(pass_=True, bloom_du_doan="nho", ly_do="Chuẩn nhận thức"),
        cau_truc=SubCriterionResult(pass_=True, ly_do="4 phương án hợp lệ"),
        so_vong_sua=0,
    )
    assert report_pass.is_all_passed is True

    # Trường hợp 2: Bị trùng lặp
    report_fail = CriticReport(
        dap_an_hop_ly=SubCriterionResult(pass_=True, ly_do="Đáp án chính xác"),
        khong_trung=DuplicateEvaluation(pass_=False, cau_gan_nhat="C1-1-002", do_tuong_dong=0.92, ly_do="Trùng 92%"),
        dung_bloom=BloomEvaluation(pass_=True, bloom_du_doan="nho", ly_do="Chuẩn nhận thức"),
        cau_truc=SubCriterionResult(pass_=True, ly_do="Hợp lệ"),
        so_vong_sua=1,
    )
    assert report_fail.is_all_passed is False


def test_edit_proposal_schema():
    """Kiểm tra khởi tạo EditProposal cho AI Agent."""
    proposal = EditProposal(
        id="prop-001",
        lenh_goc="Chuyển 3 câu mức Nhớ sang Vận dụng của Module 1",
        pham_vi=ProposalScope.MA_TRAN,
        thao_tac=[
            ToolAction(tool="move_between_cells", args={"module_id": "M1", "from_bloom": "nho", "to_bloom": "van_dung", "count": 3})
        ],
        canh_bao=["Ma trận sẽ trở về trạng thái chưa duyệt"],
        trang_thai=ProposalStatus.PENDING,
        nguoi_dung="giang_vien_1",
    )
    assert proposal.pham_vi == ProposalScope.MA_TRAN
    assert proposal.trang_thai == ProposalStatus.PENDING
    assert len(proposal.thao_tac) == 1

