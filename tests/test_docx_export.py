"""Unit and integration tests for Word Document Export (BM-01 and Questions) (Prompt 10, SPEC N1-N8, N10, N14, N15, N16)."""

import os
import zipfile
from pathlib import Path
import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session
import docx

from app.models.course import CourseModel, SyllabusModel
from app.models.council import CouncilModel
from app.models.matrix import ModuleModel, ExamConfigModel
from app.models.proposal import AuditLogModel
from app.models.question import QuestionModel
from app.services.matrix.service import generate_matrices_for_course
from app.services.export.bm01_exporter import generate_bm01_docx
from app.services.export.question_docx_exporter import (
    export_mcq_docx,
    export_essay_docx,
    export_module_bloom_docx,
    export_all_modules_bloom_zip,
)
from app.services.export.verifier import verify_bm01_docx, verify_mcq_docx, verify_essay_docx


def _setup_export_test_course(db: Session) -> int:
    """Setup a full course environment ready for export."""
    course = CourseModel(
        ma_hoc_phan="CS101",
        ten_hoc_phan="Nhập môn Lập trình",
        so_tin_chi=3,
        doi_tuong="Sinh viên Đại học K64",
    )
    db.add(course)
    db.flush()

    # Modules
    m1 = ModuleModel(course_id=course.id, module_code="M1", ten="Biến và Kiểu dữ liệu", so_tiet=15, clo_ids=["CLO1"], ma_kien_thuc="C1")
    m2 = ModuleModel(course_id=course.id, module_code="M2", ten="Cấu trúc rẽ nhánh", so_tiet=15, clo_ids=["CLO2"], ma_kien_thuc="C2")
    m3 = ModuleModel(course_id=course.id, module_code="M3", ten="Vòng lặp", so_tiet=15, clo_ids=["CLO1", "CLO2"], ma_kien_thuc="C3")
    db.add_all([m1, m2, m3])

    # Syllabus
    syllabus = SyllabusModel(
        course_id=course.id,
        clos=[
            {"id": "CLO1", "noi_dung": "Hiểu cú pháp cơ bản ngôn ngữ C++"},
            {"id": "CLO2", "noi_dung": "Vận dụng vòng lặp và rẽ nhánh giải bài toán"},
        ],
        is_confirmed=1,
    )
    db.add(syllabus)

    # Council
    council = CouncilModel(
        course_id=course.id,
        so_quyet_dinh="1234/QĐ-ĐHTB",
        ngay_quyet_dinh="15/10/2026",
        ngay_nghiem_thu="20/10/2026",
        dia_diem="Phòng họp 101",
        chu_tich="PGS.TS. Nguyễn Văn A",
        thu_ky="ThS. Trần Thị B",
        uy_vien_phan_bien=["TS. Lê Văn C"],
        uy_vien=["ThS. Phạm Văn D"],
        giang_vien_bien_soan=[
            {"ho_ten": "TS. Hoàng Minh E", "don_vi": "Khoa CNTT"},
            {"ho_ten": "ThS. Đỗ Văn F", "don_vi": "Khoa CNTT"},
        ],
    )
    db.add(council)

    # Exam Config
    config = ExamConfigModel(
        course_id=course.id,
        hinh_thuc="trac_nghiem",
        thoi_gian_lam_bai_phut=60,
        quy_mo_ngan_hang={"trac_nghiem": 100},
        trac_nghiem={"so_cau_moi_de": 30},
        is_confirmed=1,
    )
    db.add(config)
    db.commit()

    # Sinh ma trận chuẩn
    generate_matrices_for_course(course.id, db)

    # Thêm câu hỏi: 3 câu approved (2 M1, 1 M2), 1 câu draft
    q1 = QuestionModel(
        ma="C1-1-001",
        course_id=course.id,
        module_id="M1",
        clo_ids=["CLO1"],
        bloom="nho",
        loai="trac_nghiem",
        noi_dung="Từ khóa nào dùng để khai báo số nguyên trong C++?",
        dap_an_dung="A",
        phuong_an=[{"key": "A", "text": "int"}, {"key": "B", "text": "float"}, {"key": "C", "text": "string"}, {"key": "D", "text": "bool"}],
        status="approved",
        is_locked=False,
    )
    q2 = QuestionModel(
        ma="C1-2-001",
        course_id=course.id,
        module_id="M1",
        clo_ids=["CLO1"],
        bloom="hieu",
        loai="trac_nghiem",
        noi_dung="Kết quả của biểu thức 5 / 2 trong C++ là gì?",
        dap_an_dung="B",
        phuong_an=[{"key": "A", "text": "2.5"}, {"key": "B", "text": "2"}, {"key": "C", "text": "3"}, {"key": "D", "text": "Lỗi biên dịch"}],
        status="approved",
        is_locked=False,
    )
    q3 = QuestionModel(
        ma="C2-3-001",
        course_id=course.id,
        module_id="M2",
        clo_ids=["CLO2"],
        bloom="van_dung",
        loai="trac_nghiem",
        noi_dung="Cấu trúc if nào sau đây kiểm tra x chẵn?",
        dap_an_dung="C",
        phuong_an=[{"key": "A", "text": "if (x % 2 == 1)"}, {"key": "B", "text": "if (x / 2 == 0)"}, {"key": "C", "text": "if (x % 2 == 0)"}, {"key": "D", "text": "if (x == 2)"}],
        status="approved",
        is_locked=False,
    )
    q_draft = QuestionModel(
        ma="C3-1-001",
        course_id=course.id,
        module_id="M3",
        clo_ids=["CLO1"],
        bloom="nho",
        loai="trac_nghiem",
        noi_dung="Vòng lặp nào kiểm tra điều kiện sau khi thực hiện?",
        dap_an_dung="D",
        phuong_an=[{"key": "A", "text": "for"}, {"key": "B", "text": "while"}, {"key": "C", "text": "foreach"}, {"key": "D", "text": "do...while"}],
        status="draft",
        is_locked=False,
    )
    db.add_all([q1, q2, q3, q_draft])
    db.commit()

    return course.id


def test_generate_bm01_docx_and_verifier(db_session: Session, tmp_path: Path):
    """Kiểm thử sinh file Word BM-01 và hậu kiểm bằng verify_bm01_docx."""
    course_id = _setup_export_test_course(db_session)

    out_file = str(tmp_path / "BM-01_CS101.docx")
    result_path = generate_bm01_docx(course_id, db_session, output_path=out_file)

    assert os.path.exists(result_path)
    assert result_path == out_file

    # Hậu kiểm bằng độc lập parser
    check = verify_bm01_docx(result_path, expected_module_count=3, expected_total_questions=3)
    assert check["is_valid"] is True
    assert check["tables_count"] >= 2
    # Tổng thực tế approved là 3 (câu draft không được tính vào Mục 6)
    assert check["total_actual_str"] == "3"

    # Kiểm tra metadata và nội dung văn bản trong file docx (Q-008 / ADR-008)
    doc = docx.Document(result_path)
    assert doc.core_properties.author == "Phan Trung Kiên"
    assert doc.core_properties.last_modified_by == "Phan Trung Kiên"
    full_text = "\n".join(p.text for p in doc.paragraphs)
    assert "Nhập môn Lập trình" in full_text
    assert "CS101" in full_text
    assert "PGS.TS. Nguyễn Văn A" in full_text
    assert "TS. Hoàng Minh E" in full_text
    assert "CLO1: Hiểu cú pháp cơ bản ngôn ngữ C++" in full_text


def test_export_mcq_docx_and_verifier(db_session: Session, tmp_path: Path):
    """Kiểm thử xuất danh sách câu hỏi trắc nghiệm theo Mau_TracNghiem.docx và verifier."""
    course_id = _setup_export_test_course(db_session)
    questions = db_session.query(QuestionModel).filter_by(course_id=course_id, status="approved").all()
    assert len(questions) == 3

    out_file = str(tmp_path / "Mau_TracNghiem_CS101.docx")
    res_path = export_mcq_docx(course_id, questions, output_path=out_file)

    assert os.path.exists(res_path)

    # Hậu kiểm
    check = verify_mcq_docx(res_path, expected_count=3)
    assert check["is_valid"] is True
    assert check["actual_count"] == 3
    assert len(check["errors"]) == 0

    # Kiểm tra metadata, từng ô trong bảng Word và cột 'Loại câu' để trống mặc định (Q-001)
    doc = docx.Document(res_path)
    assert doc.core_properties.author == "Phan Trung Kiên"
    assert doc.core_properties.last_modified_by == "Phan Trung Kiên"
    tbl = doc.tables[0]
    # 1 header + 3 câu
    assert len(tbl.rows) == 4
    
    # Kiểm tra hàng đầu tiên của câu hỏi (index 1)
    cells = tbl.rows[1].cells
    assert cells[0].text == "1"
    assert cells[1].text == "C1-1-001"
    assert "Từ khóa nào dùng để khai báo số nguyên" in cells[2].text
    assert "A. int" in cells[2].text
    assert cells[3].text == "A"
    assert cells[4].text.strip() == ""


def test_export_essay_docx(db_session: Session, tmp_path: Path):
    """Kiểm thử xuất danh sách câu hỏi tự luận/vấn đáp đúng mẫu Mau_TuLuan_VanDap.docx:
    mỗi câu có dòng đầu là đề bài (câu hỏi) và các dòng sau cùng mã câu là đáp án/hướng dẫn chấm.
    """
    course = CourseModel(ma_hoc_phan="ESSAY202", ten_hoc_phan="Cấu trúc dữ liệu", so_tin_chi=3)
    db_session.add(course)
    db_session.commit()

    q_essay = QuestionModel(
        ma="C2-3-001",
        course_id=course.id,
        module_id="M2",
        clo_ids=["CLO2"],
        bloom="van_dung",
        loai="tu_luan",
        noi_dung="Trình bày thuật toán QuickSort và phân tích độ phức tạp thời gian.",
        diem=2.0,
        huong_dan_cham=[
            {"y": 1, "noi_dung": "Trình bày đúng ý tưởng phân hoạch (partition)", "diem": 1.0},
            {"y": 2, "noi_dung": "Phân tích trường hợp tốt nhất O(n log n) và xấu nhất O(n^2)", "diem": 1.0},
        ],
        status="approved",
    )
    db_session.add(q_essay)
    db_session.commit()

    out_file = str(tmp_path / "Mau_TuLuan_ESSAY202.docx")
    res_path = export_essay_docx(course.id, [q_essay], output_path=out_file)

    assert os.path.exists(res_path)

    doc = docx.Document(res_path)
    tbl = doc.tables[0]
    # 1 header + 1 dòng đề bài + 2 dòng đáp án (hướng dẫn chấm ý 1 & ý 2) = 4 dòng
    assert len(tbl.rows) == 4

    # Dòng đầu của câu hỏi: chỉ chứa đề bài và điểm tổng
    q_row_cells = tbl.rows[1].cells
    assert q_row_cells[1].text == "C2-3-001"
    assert "Trình bày thuật toán QuickSort" in q_row_cells[2].text
    assert "HƯỚNG DẪN CHẤM" not in q_row_cells[2].text
    assert "2,0 điểm" in q_row_cells[3].text

    # Các dòng sau (cột Mã để trống): chứa HƯỚNG DẪN CHẤM + từng ý đáp án và điểm thành phần
    ans1_cells = tbl.rows[2].cells
    assert ans1_cells[1].text == ""
    assert "HƯỚNG DẪN CHẤM\n1. Trình bày đúng ý tưởng phân hoạch (partition)" in ans1_cells[2].text
    assert "1,0 điểm" in ans1_cells[3].text

    ans2_cells = tbl.rows[3].cells
    assert ans2_cells[1].text == ""
    assert ans2_cells[2].text == "2. Phân tích trường hợp tốt nhất O(n log n) và xấu nhất O(n^2)"
    assert "1,0 điểm" in ans2_cells[3].text

    # Hậu kiểm bằng verifier
    v_res = verify_essay_docx(res_path, expected_count=1)
    assert v_res["is_valid"] is True
    assert v_res["actual_count"] == 1


def test_export_module_bloom_docx_essay_and_oral(db_session: Session, tmp_path: Path):
    """Kiểm thử xuất file Word theo Module & Bloom cho câu hỏi tự luận/vấn đáp đúng mẫu nhiều dòng."""
    course = CourseModel(ma_hoc_phan="ORAL301", ten_hoc_phan="Mạng máy tính", so_tin_chi=2)
    db_session.add(course)
    db_session.commit()

    q_oral = QuestionModel(
        ma="C1-2-001",
        course_id=course.id,
        module_id="M1",
        clo_ids=["CLO1"],
        bloom="hieu",
        loai="van_dap",
        noi_dung="Phân biệt giao thức TCP và UDP ở tầng giao vận.",
        diem=5.0,
        huong_dan_cham=[
            {"y": 1, "noi_dung": "TCP hướng kết nối, đảm bảo tin cậy; UDP phi kết nối, nhanh hơn.", "diem": 2.5},
            {"y": 2, "noi_dung": "Nêu ví dụ ứng dụng thực tế (HTTP/FTP vs DNS/Streaming).", "diem": 2.5},
        ],
        status="approved",
    )
    db_session.add(q_oral)
    db_session.commit()

    out_file = str(tmp_path / "ORAL301_M1_Muc2_hieu.docx")
    res_path = export_module_bloom_docx(
        course_id=course.id,
        module_id="M1",
        bloom_level="hieu",
        questions=[q_oral],
        output_path=out_file,
        module_name="Tầng giao vận",
        course_name=course.ten_hoc_phan,
        course_code=course.ma_hoc_phan,
    )

    v_res = verify_essay_docx(res_path, expected_count=1)
    assert v_res["is_valid"] is True
    doc = docx.Document(res_path)
    tbl = doc.tables[0]
    assert len(tbl.rows) == 4
    assert "Phân biệt giao thức TCP và UDP" in tbl.rows[1].cells[2].text
    assert "5,0 điểm" in tbl.rows[1].cells[3].text
    assert "TCP hướng kết nối" in tbl.rows[2].cells[2].text
    assert "2,5 điểm" in tbl.rows[2].cells[3].text


def test_api_export_bm01_and_audit_log(client: TestClient, db_session: Session):
    """Kiểm thử API xuất file BM-01 và ghi nhận audit log."""
    course_id = _setup_export_test_course(db_session)

    resp = client.get(f"/api/v1/courses/{course_id}/export/bm01")
    assert resp.status_code == 200
    assert "application/vnd.openxmlformats-officedocument.wordprocessingml.document" in resp.headers["content-type"]
    assert "BM-NHCHT-01_CS101.docx" in resp.headers.get("content-disposition", "")
    assert len(resp.content) > 1000

    # Kiểm tra audit log
    audit = db_session.query(AuditLogModel).filter_by(course_id=course_id, action="export_bm01").first()
    assert audit is not None
    assert audit.entity_type == "export"


def test_api_export_questions_mcq_and_combined_zip(client: TestClient, db_session: Session):
    """Kiểm thử API xuất câu hỏi: trắc nghiệm trả về docx, kết hợp trả về ZIP."""
    course_id = _setup_export_test_course(db_session)

    # 1. Chỉ có trắc nghiệm approved -> trả về file Word
    resp = client.get(f"/api/v1/courses/{course_id}/export/questions?only_approved=true")
    assert resp.status_code == 200
    assert "application/vnd.openxmlformats-officedocument.wordprocessingml.document" in resp.headers["content-type"]
    assert "Mau_TracNghiem_CS101.docx" in resp.headers.get("content-disposition", "")

    # 2. Thêm câu hỏi tự luận và chuyển hình thức thi thành tn_ket_hop_tl -> trả về file ZIP
    config = db_session.query(ExamConfigModel).filter_by(course_id=course_id).first()
    config.hinh_thuc = "tn_ket_hop_tl"

    q_essay = QuestionModel(
        ma="C3-4-001",
        course_id=course_id,
        module_id="M3",
        clo_ids=["CLO2"],
        bloom="phan_tich",
        loai="tu_luan",
        noi_dung="Viết hàm đệ quy tính số Fibonacci thứ n.",
        diem=2.0,
        huong_dan_cham=[{"y": 1, "noi_dung": "Đúng điều kiện dừng", "diem": 1.0}],
        status="approved",
    )
    db_session.add(q_essay)
    db_session.commit()

    resp_zip = client.get(f"/api/v1/courses/{course_id}/export/questions?only_approved=true")
    assert resp_zip.status_code == 200
    assert "application/zip" in resp_zip.headers["content-type"]
    assert "NganHangCauHoi_CS101.zip" in resp_zip.headers.get("content-disposition", "")
    assert len(resp_zip.content) > 1000


def test_api_verify_export_data_endpoint(client: TestClient, db_session: Session):
    """Kiểm thử endpoint hậu kiểm ExportVerifyResponse + N13 (API_CONTRACT §3.9)."""
    course_id = _setup_export_test_course(db_session)

    # 1. Khi chưa khai báo tai_lieu_duoc_su_dung -> N13_ALLOWED_MATERIALS fail -> is_ready_for_release=False
    resp_missing = client.post(f"/api/v1/courses/{course_id}/export/verify")
    assert resp_missing.status_code == 200
    d_miss = resp_missing.json()
    assert d_miss["is_ready_for_release"] is False
    assert d_miss["bm01_verification"]["is_valid"] is True
    assert d_miss["questions_verification"]["is_valid"] is True
    assert any(c["code"] == "N13_ALLOWED_MATERIALS" and c["passed"] is False for c in d_miss["n13_checks"])
    assert any("tai_lieu_duoc_su_dung" in m for m in d_miss["missing_items"])

    # 2. Bổ sung tai_lieu_duoc_su_dung -> tất cả N13 checks đạt -> is_ready_for_release=True
    cfg = db_session.query(ExamConfigModel).filter_by(course_id=course_id).first()
    cfg.tai_lieu_duoc_su_dung = "Không được sử dụng tài liệu"
    db_session.commit()

    resp = client.post(f"/api/v1/courses/{course_id}/export/verify")
    assert resp.status_code == 200
    data = resp.json()
    assert data["is_ready_for_release"] is True
    assert data["bm01_verification"]["is_valid"] is True
    assert data["questions_verification"]["is_valid"] is True
    assert len(data["n13_checks"]) >= 6
    assert all(c["passed"] is True for c in data["n13_checks"])
    assert data["missing_items"] == []


def test_export_module_bloom_docx(db_session: Session, tmp_path: Path):
    """Kiểm thử sinh file Word danh sách câu hỏi cho 1 Module và 1 mức Bloom."""
    course_id = _setup_export_test_course(db_session)
    course = db_session.query(CourseModel).filter_by(id=course_id).first()

    questions = db_session.query(QuestionModel).filter_by(
        course_id=course_id,
        module_id="M1",
        bloom="nho",
    ).all()
    assert len(questions) == 1

    out_file = str(tmp_path / "CS101_M1_Muc1_nho.docx")
    result_path = export_module_bloom_docx(
        course_id=course_id,
        module_id="M1",
        bloom_level="nho",
        questions=questions,
        output_path=out_file,
        module_name="Biến và Kiểu dữ liệu",
        course_name=course.ten_hoc_phan,
        course_code=course.ma_hoc_phan,
    )

    assert os.path.exists(result_path)
    doc = docx.Document(result_path)
    full_text = "\n".join(p.text for p in doc.paragraphs)
    assert "BỘ CÂU HỎI THI THEO MODULE VÀ MỨC ĐỘ BLOOM" in full_text
    assert "Nhập môn Lập trình" in full_text
    assert "M1 — Biến và Kiểu dữ liệu" in full_text
    assert "Mức 1 — Nhớ" in full_text
    assert "1 câu" in full_text

    # Kiểm tra bảng dữ liệu
    assert len(doc.tables) > 0
    table = doc.tables[0]
    # Dòng 0: Header, Dòng 1: Câu hỏi C1-1-001
    assert len(table.rows) == 2
    cells = table.rows[1].cells
    assert cells[0].text == "1"
    assert cells[1].text == "C1-1-001"
    assert "Từ khóa nào dùng để khai báo" in cells[2].text
    assert cells[3].text == "A"


def test_export_all_modules_bloom_zip(db_session: Session, tmp_path: Path):
    """Kiểm thử sinh trọn gói file ZIP chứa các file Word phân loại theo Module và Bloom."""
    course_id = _setup_export_test_course(db_session)

    out_zip = str(tmp_path / "NganHang_TungModule_Bloom_CS101.zip")
    result_zip = export_all_modules_bloom_zip(
        course_id=course_id,
        db=db_session,
        only_approved=True,
        output_path=out_zip,
    )

    assert os.path.exists(result_zip)
    assert zipfile.is_zipfile(result_zip)

    with zipfile.ZipFile(result_zip, "r") as zf:
        file_list = zf.namelist()
        # Trong _setup_export_test_course có 3 câu approved:
        # M1-nho, M1-hieu, M2-van_dung
        assert len(file_list) == 3
        # Kiểm tra đường dẫn thư mục có tiền tố Module_...
        assert any("Module_M1" in f and "CS101_M1_Muc1_nho.docx" in f for f in file_list)
        assert any("Module_M1" in f and "CS101_M1_Muc2_hieu.docx" in f for f in file_list)
        assert any("Module_M2" in f and "CS101_M2_Muc3_van_dung.docx" in f for f in file_list)


def test_api_modules_bloom_endpoints(client: TestClient, db_session: Session):
    """Kiểm thử các API routes: summary, download docx, download zip theo Module & Bloom."""
    course_id = _setup_export_test_course(db_session)

    # 1. Summary endpoint
    resp_sum = client.get(f"/api/v1/courses/{course_id}/export/modules-bloom-summary?only_approved=true")
    assert resp_sum.status_code == 200
    data = resp_sum.json()
    assert data["course_id"] == course_id
    assert data["course_code"] == "CS101"
    assert data["total_modules"] == 3
    assert data["total_cells_with_questions"] == 3
    assert data["total_questions"] == 3
    assert len(data["cells"]) == 3 * 6  # 3 module * 6 mức Bloom
    assert "zip_download_url" in data

    # 2. Download từng ô (M1 - nho)
    resp_docx = client.get(f"/api/v1/courses/{course_id}/export/module-bloom?module_id=M1&bloom_level=nho&only_approved=true")
    assert resp_docx.status_code == 200
    assert "application/vnd.openxmlformats-officedocument.wordprocessingml.document" in resp_docx.headers["content-type"]
    assert "CS101_M1_Muc1_nho.docx" in resp_docx.headers.get("content-disposition", "")
    assert len(resp_docx.content) > 1000

    # 3. Tải ô không có câu hỏi -> báo lỗi 400
    resp_empty = client.get(f"/api/v1/courses/{course_id}/export/module-bloom?module_id=M1&bloom_level=sang_tao&only_approved=true")
    assert resp_empty.status_code == 400
    data_err = resp_empty.json()
    assert "error" in data_err
    assert data_err["error"]["code"] == "NO_QUESTIONS_IN_CELL"
    assert "Không có câu hỏi nào" in data_err["error"]["message"]

    # 4. Download file ZIP trọn gói
    resp_zip = client.get(f"/api/v1/courses/{course_id}/export/modules-bloom-zip?only_approved=true")
    assert resp_zip.status_code == 200
    assert "application/zip" in resp_zip.headers["content-type"]
    assert "NganHang_TungModule_Bloom_CS101.zip" in resp_zip.headers.get("content-disposition", "")
    assert len(resp_zip.content) > 2000


def test_api_export_questions_include_draft_explanation_and_list_str_options(
    client: TestClient, db_session: Session
):
    """Xuất câu hỏi gồm bản nháp, kèm giải thích đáp án, chịu được phuong_an dạng list[str] và ghi audit."""
    import io
    course_id = _setup_export_test_course(db_session)
    draft_q = QuestionModel(
        ma="C1-1-999",
        course_id=course_id,
        module_id="M1",
        clo_ids=["CLO1"],
        bloom="nho",
        loai="trac_nghiem",
        noi_dung="Câu hỏi bản nháp có giải thích?",
        phuong_an=["A. Phương án 1", "B. Phương án 2", "C. Phương án 3", "D. Phương án 4"],
        dap_an_dung="B",
        giai_thich="Vì phương án B đúng theo giáo trình.",
        status="draft",
    )
    db_session.add(draft_q)
    db_session.commit()

    resp = client.get(
        f"/api/v1/courses/{course_id}/export/questions?only_approved=false&include_explanation=true"
    )
    assert resp.status_code == 200
    assert "Mau_TracNghiem_CS101.docx" in resp.headers.get("content-disposition", "")

    doc = docx.Document(io.BytesIO(resp.content))
    assert doc.core_properties.author == "Phan Trung Kiên"
    table_text = "\n".join(c.text for row in doc.tables[0].rows for c in row.cells)
    assert "C1-1-999" in table_text
    assert "A. Phương án 1" in table_text
    assert "Giải thích: Vì phương án B đúng theo giáo trình." in table_text

    audit = db_session.query(AuditLogModel).filter_by(course_id=course_id, action="export_questions").first()
    assert audit is not None
    assert audit.after_state["only_approved"] is False
    assert audit.after_state["include_explanation"] is True


