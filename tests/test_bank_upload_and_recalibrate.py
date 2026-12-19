"""Test cases for uploading existing question banks and recalibrating matrices."""

import io
import json
import docx
import openpyxl
import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.models.course import CourseModel, SyllabusModel
from app.models.matrix import ModuleModel, ExamConfigModel, MatrixModel
from app.models.question import QuestionModel
from app.services.matrix.service import generate_matrices_for_course


def _setup_course_for_upload(db: Session, ma: str = "UP_TEST") -> int:
    """Khởi tạo học phần test với 2 module M1, M2."""
    course = CourseModel(ma_hoc_phan=ma, ten_hoc_phan="Hệ quản trị CSDL", so_tin_chi=2)
    db.add(course)
    db.flush()

    m1 = ModuleModel(course_id=course.id, module_code="M1", ten="Mô hình quan hệ", so_tiet=15, clo_ids=["CLO1"], ma_kien_thuc="C1", noi_dung="Khóa chính, khóa ngoại, quan hệ 1-n")
    m2 = ModuleModel(course_id=course.id, module_code="M2", ten="Ngôn ngữ SQL", so_tiet=15, clo_ids=["CLO2"], ma_kien_thuc="C2", noi_dung="SELECT, JOIN, GROUP BY, HAVING")
    db.add_all([m1, m2])

    syllabus = SyllabusModel(
        course_id=course.id,
        clos=[
            {"id": "CLO1", "noi_dung": "Thiết kế mô hình quan hệ chuẩn hóa"},
            {"id": "CLO2", "noi_dung": "Viết truy vấn SQL phức tạp"},
        ],
        is_confirmed=1,
    )
    db.add(syllabus)

    config = ExamConfigModel(
        course_id=course.id,
        hinh_thuc="trac_nghiem",
        quy_mo_ngan_hang={"trac_nghiem": 100},
        trac_nghiem={"so_cau_moi_de": 10},
        is_confirmed=1,
    )
    db.add(config)
    db.commit()

    generate_matrices_for_course(course.id, db)
    return course.id


def test_upload_excel_bank_and_recalibrate(client: TestClient, db_session: Session):
    """Kiểm tra upload file Excel .xlsx và tự động hiệu chỉnh ma trận."""
    course_id = _setup_course_for_upload(db_session, "EXCEL_UP")

    # Tạo workbook in-memory
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.append(["STT", "Nội dung câu hỏi", "Phương án A", "Phương án B", "Phương án C", "Phương án D", "Đáp án đúng", "Mức Bloom", "Chương / Module", "Giải thích"])

    # Thêm 4 câu hỏi mẫu cho M1 và M2 ở các mức Bloom khác nhau
    ws.append(["1", "Khóa chính của bảng có đặc tính gì?", "Duy nhất và không NULL", "Cho phép trùng lặp", "Chỉ chứa kiểu chuỗi", "Bắt buộc có giá trị âm", "A", "Nhớ", "M1", "Khóa chính định danh duy nhất mỗi bản ghi."])
    ws.append(["2", "Mục đích căn bản của việc chuẩn hóa quan hệ là gì?", "Giảm thiểu dư thừa dữ liệu", "Tăng dung lượng lưu trữ", "Giảm tốc độ truy vấn", "Tạo thêm bảng phụ không cần thiết", "A", "Hiểu", "M1", "Chuẩn hóa tránh bất thường khi cập nhật."])
    ws.append(["3", "Cú pháp kết nối hai bảng trong SQL sử dụng mệnh đề nào?", "JOIN", "WHERE ONLY", "SORT", "CONNECT BY", "A", "Vận dụng", "M2", "Mệnh đề JOIN dùng ghép nối bảng theo điều kiện."])
    ws.append(["4", "Để lọc điều kiện sau khi gom nhóm dữ liệu ta dùng mệnh đề nào?", "HAVING", "WHERE", "ORDER BY", "DISTINCT", "A", "Phân tích", "M2", "HAVING lọc trên tập kết quả sau GROUP BY."])

    excel_bytes = io.BytesIO()
    wb.save(excel_bytes)
    excel_bytes.seek(0)

    # Gửi request upload
    response = client.post(
        f"/api/v1/courses/{course_id}/questions/upload",
        files={"file": ("questions.xlsx", excel_bytes.getvalue(), "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
        data={"replace_existing": "true"},
    )

    assert response.status_code == 200
    data = response.json()
    assert data["success"] is True
    assert data["imported_count"] == 4
    assert data["recalibration"]["bank_total"] == 4

    # Kiểm tra CSDL câu hỏi
    questions = db_session.query(QuestionModel).filter_by(course_id=course_id).all()
    assert len(questions) == 4
    # Kiểm tra các mã câu hỏi C[m]-[bloom]-[seq]
    for q in questions:
        assert q.ma.startswith("C")
        assert q.status == "approved"
        assert q.is_locked is True

    # Kiểm tra Ma trận Ngân hàng (bank_matrix) đã được hiệu chỉnh khớp đúng 4 câu
    bank_mat = db_session.query(MatrixModel).filter_by(course_id=course_id, matrix_type="bank_matrix").first()
    assert bank_mat is not None
    assert bank_mat.tong_cau == 4

    # Kiểm tra Ma trận Đề thi (exam_matrix) được hiệu chỉnh <= bank_matrix
    exam_mat = db_session.query(MatrixModel).filter_by(course_id=course_id, matrix_type="exam_matrix").first()
    assert exam_mat is not None
    assert exam_mat.tong_cau <= 4
    for row in exam_mat.rows:
        for b, count in row["bloom"].items():
            assert count >= 0


def test_upload_docx_bank_and_recalibrate(client: TestClient, db_session: Session):
    """Kiểm tra upload file Word .docx chứa câu hỏi và hiệu chỉnh ma trận."""
    course_id = _setup_course_for_upload(db_session, "DOCX_UP")

    # Tạo file Word bằng python-docx
    doc = docx.Document()
    doc.add_heading("NGÂN HÀNG CÂU HỎI THI", level=1)
    
    # Câu 1
    doc.add_paragraph("Câu 1: Câu lệnh SQL nào dùng để xóa dữ liệu mà không làm thay đổi cấu trúc bảng?")
    doc.add_paragraph("A. DELETE")
    doc.add_paragraph("B. DROP")
    doc.add_paragraph("C. ALTER")
    doc.add_paragraph("D. TRUNCATE ONLY")
    doc.add_paragraph("Đáp án: A")
    doc.add_paragraph("Mức độ: Thông hiểu")
    doc.add_paragraph("Module: M2")

    # Câu 2
    doc.add_paragraph("Câu 2: Khóa ngoại tham chiếu đến thuộc tính nào của bảng cha?")
    doc.add_paragraph("A. Khóa chính hoặc Unique")
    doc.add_paragraph("B. Bất kỳ cột nào")
    doc.add_paragraph("C. Cột chứa giá trị NULL")
    doc.add_paragraph("D. Cột kiểu số nguyên ngẫu nhiên")
    doc.add_paragraph("Đáp án: A")
    doc.add_paragraph("Mức độ: Nhớ")
    doc.add_paragraph("Module: M1")

    docx_bytes = io.BytesIO()
    doc.save(docx_bytes)
    docx_bytes.seek(0)

    # Gửi upload
    response = client.post(
        f"/api/v1/courses/{course_id}/questions/upload",
        files={"file": ("de_thi.docx", docx_bytes.getvalue(), "application/vnd.openxmlformats-officedocument.wordprocessingml.document")},
        data={"replace_existing": "true"},
    )

    assert response.status_code == 200
    data = response.json()
    assert data["success"] is True
    assert data["imported_count"] == 2
    assert data["recalibration"]["bank_total"] == 2

    # Kiểm tra CSDL
    questions = db_session.query(QuestionModel).filter_by(course_id=course_id).all()
    assert len(questions) == 2


def test_upload_json_and_recalibrate_api(client: TestClient, db_session: Session):
    """Kiểm tra upload file JSON và gọi API recalibrate trực tiếp."""
    course_id = _setup_course_for_upload(db_session, "JSON_UP")

    json_data = [
        {
            "noi_dung": "Khái niệm ACID trong giao dịch CSDL bao gồm những thuộc tính nào?",
            "phuong_an": [
                {"key": "A", "text": "Atomicity, Consistency, Isolation, Durability"},
                {"key": "B", "text": "Accuracy, Completeness, Integrity, Durability"},
                {"key": "C", "text": "Access, Control, Identification, Delegation"},
                {"key": "D", "text": "Authentication, Confidentiality, Integrity, Defense"}
            ],
            "dap_an_dung": "A",
            "bloom": "nho",
            "module_id": "M1",
            "giai_thich": "ACID là 4 thuộc tính đảm bảo giao dịch an toàn."
        },
        {
            "noi_dung": "Chỉ mục (Index) dạng B-Tree giúp tăng tốc độ của các phép toán nào?",
            "phuong_an": [
                {"key": "A", "text": "Tìm kiếm theo dải giá trị và tìm kiếm chính xác"},
                {"key": "B", "text": "Ghi đĩa liên tục không đồng bộ"},
                {"key": "C", "text": "Xóa toàn bộ CSDL tức thì"},
                {"key": "D", "text": "Biên dịch câu lệnh SQL sang mã máy"}
            ],
            "dap_an_dung": "A",
            "bloom": "hieu",
            "module_id": "M2",
            "giai_thich": "B-Tree tối ưu cho tìm kiếm dải và so sánh bằng."
        }
    ]

    json_bytes = json.dumps(json_data, ensure_ascii=False).encode("utf-8")

    res = client.post(
        f"/api/v1/courses/{course_id}/questions/upload",
        files={"file": ("questions.json", json_bytes, "application/json")},
        data={"replace_existing": "true"},
    )
    assert res.status_code == 200
    assert res.json()["imported_count"] == 2

    # Gọi trực tiếp endpoint recalibrate-matrices
    recal_res = client.post(f"/api/v1/courses/{course_id}/questions/recalibrate-matrices")
    assert recal_res.status_code == 200
    recal_data = recal_res.json()
    assert recal_data["bank_total"] == 2
    assert recal_data["exam_total"] == 2


def test_upload_essay_template_docx_and_recalibrate(client: TestClient, db_session: Session):
    """Kiểm tra upload trực tiếp file Word mẫu Mau_TuLuan_VanDap.docx:
    mỗi câu có dòng đầu là đề bài, các dòng sau cùng mã câu là đáp án.
    """
    from pathlib import Path
    course = CourseModel(ma_hoc_phan="NET_TL", ten_hoc_phan="Mạng máy tính", so_tin_chi=2)
    db_session.add(course)
    db_session.flush()

    m1 = ModuleModel(course_id=course.id, module_code="M1", ten="Chia địa chỉ IP", so_tiet=10, clo_ids=["CLO1"], ma_kien_thuc="C1")
    m2 = ModuleModel(course_id=course.id, module_code="M2", ten="Subnetting nâng cao", so_tiet=10, clo_ids=["CLO1"], ma_kien_thuc="C2")
    m3 = ModuleModel(course_id=course.id, module_code="M3", ten="Định tuyến IP", so_tiet=10, clo_ids=["CLO2"], ma_kien_thuc="C3")
    db_session.add_all([m1, m2, m3])
    db_session.add(SyllabusModel(course_id=course.id, clos=[{"id": "CLO1", "noi_dung": "IP"}, {"id": "CLO2", "noi_dung": "Route"}], is_confirmed=1))
    db_session.add(ExamConfigModel(
        course_id=course.id,
        hinh_thuc="tu_luan",
        thoi_gian_lam_bai_phut=90,
        quy_mo_ngan_hang={"tu_luan": 30},
        tu_luan={"so_cau_moi_de": 5, "diem_moi_cau": 2.0},
        is_confirmed=1,
    ))
    db_session.commit()
    generate_matrices_for_course(course.id, db_session)

    tpl_bytes = Path("templates/Mau_TuLuan_VanDap.docx").read_bytes()
    res = client.post(
        f"/api/v1/courses/{course.id}/questions/upload",
        files={"file": ("Mau_TuLuan_VanDap.docx", tpl_bytes, "application/vnd.openxmlformats-officedocument.wordprocessingml.document")},
        data={"replace_existing": "true"},
    )
    assert res.status_code == 200
    data = res.json()
    # Mẫu Mau_TuLuan_VanDap.docx có 3 câu hỏi (trải trên 7 dòng dữ liệu bảng), không được tách nhầm thành 7 câu!
    assert data["imported_count"] == 3
    assert data["recalibration"]["bank_total"] == 3

    questions = db_session.query(QuestionModel).filter_by(course_id=course.id).order_by(QuestionModel.id.asc()).all()
    assert len(questions) == 3

    # Kiểm tra câu 1 (C1-1-001): dòng đầu đề bài, 2 dòng sau là 2 ý hướng dẫn chấm mỗi ý 1 điểm
    q1 = questions[0]
    assert q1.loai == "tu_luan"
    assert q1.module_id == "M1"
    assert "210.245.14.0/24" in q1.noi_dung
    assert "HUONG DẪN CHẤM" not in q1.noi_dung
    assert q1.diem == 2.0
    assert q1.huong_dan_cham is not None and len(q1.huong_dan_cham) == 2
    assert q1.huong_dan_cham[0]["diem"] == 1.0
    assert q1.huong_dan_cham[1]["diem"] == 1.0

    # Kiểm tra câu 2 (C2-1-002) & câu 3 (C3-1-003)
    assert questions[1].module_id == "M2"
    assert questions[1].diem == 2.0
    assert len(questions[1].huong_dan_cham) == 1
    assert "23 – 2" in questions[1].huong_dan_cham[0]["noi_dung"] or "Subnet ID" in questions[1].huong_dan_cham[0]["noi_dung"]
    assert questions[2].module_id == "M3"


def test_upload_oral_text_lines_and_recalibrate(client: TestClient, db_session: Session):
    """Kiểm tra upload văn bản tự luận/vấn đáp: dòng đầu là đề bài, các dòng sau là đáp án."""
    course = CourseModel(ma_hoc_phan="ORAL_TXT", ten_hoc_phan="Hệ điều hành", so_tin_chi=2)
    db_session.add(course)
    db_session.flush()
    db_session.add_all([
        ModuleModel(course_id=course.id, module_code="M1", ten="Tiến trình", so_tiet=15, clo_ids=["CLO1"], ma_kien_thuc="C1"),
        ModuleModel(course_id=course.id, module_code="M2", ten="Bộ nhớ ảo", so_tiet=15, clo_ids=["CLO2"], ma_kien_thuc="C2"),
    ])
    db_session.add(SyllabusModel(course_id=course.id, clos=[{"id": "CLO1", "noi_dung": "OS"}, {"id": "CLO2", "noi_dung": "Mem"}], is_confirmed=1))
    db_session.add(ExamConfigModel(
        course_id=course.id,
        hinh_thuc="van_dap",
        thoi_gian_lam_bai_phut=25,
        quy_mo_ngan_hang={"van_dap": 20},
        van_dap={"chuan_bi_phut": 15, "tra_loi_phut": 10, "so_cau_moi_phieu": 2},
        is_confirmed=1,
    ))
    db_session.commit()
    generate_matrices_for_course(course.id, db_session)

    # Trường hợp 1: File TXT không đánh số, ngăn cách bởi dòng trống: mỗi câu dòng đầu là câu hỏi, các dòng sau là đáp án
    txt_content = (
        "Trình bày khái niệm tiến trình và các trạng thái cơ bản của tiến trình?\n"
        "Tiến trình là một chương trình đang thực thi trong bộ nhớ.\n"
        "Gồm 5 trạng thái: New, Ready, Running, Waiting, Terminated.\n"
        "\n"
        "Phân biệt phân trang (Paging) và phân đoạn (Segmentation) trong quản lý bộ nhớ ảo?\n"
        "Phân trang chia bộ nhớ vật lý và logic thành các khung/trang kích thước cố định.\n"
        "Phân đoạn chia theo đơn vị logic tự nhiên của chương trình có kích thước thay đổi.\n"
    ).encode("utf-8")

    res = client.post(
        f"/api/v1/courses/{course.id}/questions/upload",
        files={"file": ("cau_hoi_van_dap.txt", txt_content, "text/plain")},
        data={"replace_existing": "true"},
    )
    assert res.status_code == 200
    data = res.json()
    assert data["imported_count"] == 2
    assert data["recalibration"]["bank_total"] == 2

    questions = db_session.query(QuestionModel).filter_by(course_id=course.id).order_by(QuestionModel.id.asc()).all()
    assert len(questions) == 2
    assert questions[0].loai == "van_dap"
    assert questions[0].noi_dung == "Trình bày khái niệm tiến trình và các trạng thái cơ bản của tiến trình?"
    assert questions[0].diem == 5.0  # 10 / 2 câu mỗi phiếu
    assert len(questions[0].huong_dan_cham) == 2
    assert questions[0].huong_dan_cham[0]["noi_dung"] == "Tiến trình là một chương trình đang thực thi trong bộ nhớ."
    assert questions[0].huong_dan_cham[1]["noi_dung"] == "Gồm 5 trạng thái: New, Ready, Running, Waiting, Terminated."
    assert round(sum(r["diem"] for r in questions[0].huong_dan_cham), 2) == 5.0

    assert questions[1].loai == "van_dap"
    assert questions[1].noi_dung.startswith("Phân biệt phân trang")
    assert len(questions[1].huong_dan_cham) == 2


def test_upload_essay_docx_paragraphs_and_roundtrip_export(client: TestClient, db_session: Session):
    """Kiểm tra upload file Word (.docx) dạng đoạn văn tự luận (dòng đầu đề bài, các dòng sau đáp án),
    rồi xuất ngược ra Word theo mẫu Mau_TuLuan_VanDap.docx đảm bảo khớp chuẩn cấu trúc.
    """
    course = CourseModel(ma_hoc_phan="ROUNDTRIP", ten_hoc_phan="Kỹ thuật lập trình", so_tin_chi=2)
    db_session.add(course)
    db_session.flush()
    db_session.add(ModuleModel(course_id=course.id, module_code="M1", ten="Con trỏ và Hàm", so_tiet=30, clo_ids=["CLO1"], ma_kien_thuc="C1"))
    db_session.add(SyllabusModel(course_id=course.id, clos=[{"id": "CLO1", "noi_dung": "C++"}], is_confirmed=1))
    db_session.add(ExamConfigModel(
        course_id=course.id,
        hinh_thuc="tu_luan",
        thoi_gian_lam_bai_phut=60,
        quy_mo_ngan_hang={"tu_luan": 24},
        tu_luan={"so_cau_moi_de": 4, "diem_moi_cau": 2.5},
        is_confirmed=1,
    ))
    db_session.commit()
    generate_matrices_for_course(course.id, db_session)

    # Tạo file .docx viết theo đúng mô tả: Câu 1 ở dòng đầu, các dòng sau là đáp án
    doc = docx.Document()
    doc.add_paragraph("Câu 1: Giải thích khái niệm con trỏ (pointer) trong ngôn ngữ C/C++.")
    doc.add_paragraph("Con trỏ là biến đặc biệt dùng để lưu địa chỉ bộ nhớ của một biến khác. (1,5 điểm)")
    doc.add_paragraph("Toán tử & lấy địa chỉ và toán tử * dùng để giải tham chiếu. (1,0 điểm)")
    doc.add_paragraph("Câu 2: Phân tích sự khác biệt giữa truyền tham trị và truyền tham chiếu.")
    doc.add_paragraph("Truyền tham trị sao chép giá trị biến, không làm thay đổi biến gốc.")
    doc.add_paragraph("Truyền tham chiếu truyền trực tiếp địa chỉ/bí danh, thay đổi trực tiếp biến gốc.")

    buf = io.BytesIO()
    doc.save(buf)
    buf.seek(0)

    res = client.post(
        f"/api/v1/courses/{course.id}/questions/upload",
        files={"file": ("tu_luan_paragraphs.docx", buf.getvalue(), "application/vnd.openxmlformats-officedocument.wordprocessingml.document")},
        data={"replace_existing": "true"},
    )
    assert res.status_code == 200
    assert res.json()["imported_count"] == 2

    questions = db_session.query(QuestionModel).filter_by(course_id=course.id).order_by(QuestionModel.id.asc()).all()
    assert questions[0].loai == "tu_luan"
    assert questions[0].noi_dung == "Giải thích khái niệm con trỏ (pointer) trong ngôn ngữ C/C++."
    assert questions[0].diem == 2.5
    assert [r["diem"] for r in questions[0].huong_dan_cham] == [1.5, 1.0]

    assert questions[1].diem == 2.5  # Theo ExamConfig 4 câu x 2.5đ
    assert [r["diem"] for r in questions[1].huong_dan_cham] == [1.25, 1.25]

    # Xuất ngược lại ra Word từ API /export/questions -> phải đúng chuẩn nhiều dòng của Mau_TuLuan_VanDap.docx
    exp_res = client.get(f"/api/v1/courses/{course.id}/export/questions?only_approved=true")
    assert exp_res.status_code == 200
    exp_doc = docx.Document(io.BytesIO(exp_res.content))
    tbl = exp_doc.tables[0]
    # 1 header + 2 câu * (1 dòng đề bài + 2 dòng đáp án) = 7 dòng
    assert len(tbl.rows) == 7
    assert tbl.rows[1].cells[1].text.strip() == questions[0].ma
    assert "Giải thích khái niệm con trỏ" in tbl.rows[1].cells[2].text
    assert "2,5 điểm" in tbl.rows[1].cells[3].text
    assert tbl.rows[2].cells[1].text.strip() == ""
    assert "HƯỚNG DẪN CHẤM\n1. Con trỏ là biến đặc biệt" in tbl.rows[2].cells[2].text
    assert "1,5 điểm" in tbl.rows[2].cells[3].text
    assert tbl.rows[3].cells[1].text.strip() == ""
    assert "2. Toán tử & lấy địa chỉ" in tbl.rows[3].cells[2].text
    assert "1,0 điểm" in tbl.rows[3].cells[3].text


def test_upload_oral_docx_two_tables_no_repeat_header_and_preserve_codes(client: TestClient, db_session: Session):
    """Hồi quy theo mẫu mau_cau_vandap.docx:
    - Bảng 1 có header + C1-1-001 (dòng đầu đề bài 4,0 điểm; 8 dòng đáp án gộp mã, bắt đầu 'HƯỚNG DẪN CHẤM\\n1. ...' .. '8. ...', mỗi ý 0,5 điểm).
    - Bảng 2 nối tiếp KHÔNG lặp header, bắt đầu ngay bằng C3-1-003 (4,0 điểm; 8 dòng đáp án 0,5 điểm).
    Phải trích xuất đúng 2 câu hỏi (không tách nhầm ý 2..8), giữ đúng mã C1-1-001 & C3-1-003, map đúng M1 & M3.
    """
    course = CourseModel(ma_hoc_phan="SEC101", ten_hoc_phan="An toàn thông tin", so_tin_chi=3)
    db_session.add(course)
    db_session.flush()
    db_session.add_all([
        ModuleModel(course_id=course.id, module_code="M1", ten="Tổng quan ATTT (CIA)", so_tiet=15, clo_ids=["CLO1"], ma_kien_thuc="C1"),
        ModuleModel(course_id=course.id, module_code="M2", ten="Mật mã học cơ bản", so_tiet=15, clo_ids=["CLO2"], ma_kien_thuc="C2"),
        ModuleModel(course_id=course.id, module_code="M3", ten="Thu thập thông tin & Footprinting", so_tiet=15, clo_ids=["CLO3"], ma_kien_thuc="C3"),
    ])
    db_session.add(SyllabusModel(
        course_id=course.id,
        clos=[
            {"id": "CLO1", "noi_dung": "Hiểu thuộc tính CIA"},
            {"id": "CLO2", "noi_dung": "Hiểu mật mã"},
            {"id": "CLO3", "noi_dung": "Thực hiện Footprinting"},
        ],
        is_confirmed=1,
    ))
    db_session.add(ExamConfigModel(
        course_id=course.id,
        hinh_thuc="van_dap",
        thoi_gian_lam_bai_phut=15,
        quy_mo_ngan_hang={"van_dap": 20},
        van_dap={"so_phieu": 10, "so_cau_moi_phieu": 2},
        is_confirmed=1,
    ))
    db_session.commit()
    generate_matrices_for_course(course.id, db_session)

    doc = docx.Document()
    # Bảng 1: Có header + câu C1-1-001 (mô phỏng ô Mã merge dọc trong Word)
    t0 = doc.add_table(rows=1, cols=5)
    t0.rows[0].cells[1].text = "Mã câu hỏi"
    t0.rows[0].cells[2].text = "Nội dung"
    t0.rows[0].cells[3].text = "Điểm"

    q1_stem = "Giải thích tính bí mật, toàn vẹn, sẵn sàng và mối quan hệ giữa ba thuộc tính này."
    q1_rubric = [
        "HƯỚNG DẪN CHẤM\n1. Bí mật là bảo đảm thông tin chỉ được tiếp cận bởi chủ thể có quyền.",
        "2. Giải thích quyền đọc phải được kiểm soát theo đối tượng.",
        "3. Toàn vẹn là bảo đảm thông tin không bị sửa đổi trái phép.",
        "4. Giải thích dữ liệu phải duy trì đúng nội dung được phép.",
        "5. Sẵn sàng là bảo đảm người dùng hợp lệ sử dụng được dịch vụ khi cần.",
        "6. Giải thích hệ thống phải đáp ứng trong điều kiện phục vụ đã xác định.",
        "7. Ba thuộc tính cùng góp phần bảo vệ thông tin.",
        "8. Giải thích bằng quan hệ cụ thể giữa ba thuộc tính.",
    ]
    r_q1 = t0.add_row().cells
    r_q1[1].text = "C1-1-001"
    r_q1[2].text = q1_stem
    r_q1[3].text = "4,0 điểm"
    for ans_line in q1_rubric:
        r_a = t0.add_row().cells
        r_a[1].text = "C1-1-001"
        r_a[2].text = ans_line
        r_a[3].text = "0,5 điểm"

    # Bảng 2: KHÔNG có dòng tiêu đề, bắt đầu ngay dòng 0 bằng C3-1-003
    t1 = doc.add_table(rows=1, cols=5)
    r_q2 = t1.rows[0].cells
    r_q2[1].text = "C3-1-003"
    r_q2[2].text = "Phân biệt Footprinting thụ động và chủ động theo cách thu thập thông tin; nêu một ví dụ cho mỗi loại."
    r_q2[3].text = "4,0 điểm"
    q2_rubric = [
        "HƯỚNG DẪN CHẤM\n1. Footprinting thụ động thu thập thông tin qua nguồn công khai sẵn có.",
        "2. Không trực tiếp thăm dò hạ tầng đích.",
        "3. Ví dụ thụ động: đọc bản lưu công khai hoặc thông tin tuyển dụng.",
        "4. Thông tin tuyển dụng cho biết công nghệ đơn vị đang sử dụng.",
        "5. Footprinting chủ động gửi yêu cầu trực tiếp đến hạ tầng đích.",
        "6. Hệ thống đích tham gia trả lời nên hoạt động có thể bị ghi nhật ký.",
        "7. Ví dụ chủ động: truy vấn một dịch vụ trong phạm vi khảo sát cho phép.",
        "8. Phản hồi trực tiếp cho biết đặc điểm cấu hình; phải tuân thủ ủy quyền.",
    ]
    for ans_line in q2_rubric:
        r_a = t1.add_row().cells
        r_a[1].text = "C3-1-003"
        r_a[2].text = ans_line
        r_a[3].text = "0,5 điểm"

    buf = io.BytesIO()
    doc.save(buf)
    buf.seek(0)

    res = client.post(
        f"/api/v1/courses/{course.id}/questions/upload",
        files={"file": ("mau_cau_vandap.docx", buf.getvalue(), "application/vnd.openxmlformats-officedocument.wordprocessingml.document")},
        data={"replace_existing": "true"},
    )
    assert res.status_code == 200
    data = res.json()
    assert data["imported_count"] == 2
    assert data["recalibration"]["bank_total"] == 2

    questions = db_session.query(QuestionModel).filter_by(course_id=course.id).order_by(QuestionModel.id.asc()).all()
    assert len(questions) == 2

    assert questions[0].ma == "C1-1-001"
    assert questions[0].module_id == "M1"
    assert questions[0].bloom == "nho"
    assert questions[0].loai == "van_dap"
    assert questions[0].diem == 4.0
    assert questions[0].noi_dung == q1_stem
    assert len(questions[0].huong_dan_cham) == 8
    assert questions[0].huong_dan_cham[0]["noi_dung"] == "Bí mật là bảo đảm thông tin chỉ được tiếp cận bởi chủ thể có quyền."
    assert questions[0].huong_dan_cham[1]["noi_dung"] == "Giải thích quyền đọc phải được kiểm soát theo đối tượng."
    assert all(r["diem"] == 0.5 for r in questions[0].huong_dan_cham)

    assert questions[1].ma == "C3-1-003"
    assert questions[1].module_id == "M3"
    assert questions[1].bloom == "nho"
    assert questions[1].loai == "van_dap"
    assert questions[1].diem == 4.0
    assert "Footprinting thụ động và chủ động" in questions[1].noi_dung
    assert len(questions[1].huong_dan_cham) == 8
    assert questions[1].huong_dan_cham[0]["noi_dung"] == "Footprinting thụ động thu thập thông tin qua nguồn công khai sẵn có."
    assert all(r["diem"] == 0.5 for r in questions[1].huong_dan_cham)

    # Xuất ngược ra Word và hậu kiểm bằng verifier độc lập
    from app.services.export.verifier import verify_essay_docx
    exp_res = client.get(f"/api/v1/courses/{course.id}/export/questions?only_approved=true")
    assert exp_res.status_code == 200
    tmp_out = io.BytesIO(exp_res.content)
    exp_doc = docx.Document(tmp_out)
    assert len(exp_doc.tables[0].rows) == 1 + 2 * 9  # 1 header + 2 câu * (1 đề + 8 ý đáp án)
    # Kiểm tra trực tiếp cấu trúc verify_essay_docx trên file tạm
    import tempfile
    with tempfile.NamedTemporaryFile(suffix=".docx", delete=False) as tf:
        tf.write(exp_res.content)
        tf_path = tf.name
    v_res = verify_essay_docx(tf_path, expected_count=2)
    assert v_res["is_valid"] is True
    assert v_res["actual_count"] == 2


def test_upload_oral_docx_blank_code_on_answer_rows_and_glued_heading(client: TestClient, db_session: Session):
    """Hồi quy trường hợp 1 bảng duy nhất mà các dòng đáp án ĐỂ TRỐNG cột Mã câu hỏi
    và ý 1 viết dính liền 'HƯỚNG DẪN CHẤM1. ...', ý 2..8 viết '2. ...' .. '8. ...'.
    Không được tách các ý 2..8 thành câu hỏi mới; bảo toàn mã C1-1-001 & C3-1-003 và tránh trùng mã khi append.
    """
    course = CourseModel(ma_hoc_phan="SEC102", ten_hoc_phan="An ninh mạng", so_tin_chi=3)
    db_session.add(course)
    db_session.flush()
    db_session.add_all([
        ModuleModel(course_id=course.id, module_code="M1", ten="Tổng quan CIA", so_tiet=15, clo_ids=["CLO1"], ma_kien_thuc="C1"),
        ModuleModel(course_id=course.id, module_code="M3", ten="Thu thập thông tin", so_tiet=15, clo_ids=["CLO3"], ma_kien_thuc="C3"),
    ])
    db_session.add(SyllabusModel(course_id=course.id, clos=[{"id": "CLO1", "noi_dung": "CIA"}, {"id": "CLO3", "noi_dung": "Recon"}], is_confirmed=1))
    db_session.add(ExamConfigModel(
        course_id=course.id,
        hinh_thuc="van_dap",
        thoi_gian_lam_bai_phut=15,
        quy_mo_ngan_hang={"van_dap": 20},
        van_dap={"so_phieu": 10, "so_cau_moi_phieu": 2},
        is_confirmed=1,
    ))
    db_session.commit()
    generate_matrices_for_course(course.id, db_session)

    doc = docx.Document()
    tbl = doc.add_table(rows=1, cols=5)
    tbl.rows[0].cells[1].text = "Mã câu hỏi"
    tbl.rows[0].cells[2].text = "Nội dung"
    tbl.rows[0].cells[3].text = "Điểm"

    rows_data = [
        ("C1-1-001", "Giải thích tính bí mật, toàn vẹn, sẵn sàng và mối quan hệ giữa ba thuộc tính này.", "4,0 điểm"),
        ("", "HƯỚNG DẪN CHẤM1. Bí mật là bảo đảm thông tin chỉ được tiếp cận bởi chủ thể có quyền.", "0,5 điểm"),
        ("", "2. Giải thích quyền đọc phải được kiểm soát.", "0,5 điểm"),
        ("", "3. Toàn vẹn là bảo đảm thông tin không bị sửa đổi trái phép.", "0,5 điểm"),
        ("", "4. Giải thích dữ liệu phải duy trì đúng nội dung.", "0,5 điểm"),
        ("", "5. Sẵn sàng là bảo đảm người dùng hợp lệ truy cập khi cần.", "0,5 điểm"),
        ("", "6. Hệ thống đáp ứng đúng điều kiện phục vụ.", "0,5 điểm"),
        ("", "7. Ba thuộc tính bổ trợ lẫn nhau.", "0,5 điểm"),
        ("", "8. Ví dụ mối quan hệ giữa bí mật và toàn vẹn.", "0,5 điểm"),
        ("C3-1-003", "Phân biệt Footprinting thụ động và chủ động theo cách thu thập thông tin.", "4,0 điểm"),
        ("", "HƯỚNG DẪN CHẤM1. Thụ động thu thập qua nguồn công khai.", "0,5 điểm"),
        ("", "2. Không chạm trực tiếp hạ tầng đích.", "0,5 điểm"),
        ("", "3. Ví dụ đọc tin tuyển dụng.", "0,5 điểm"),
        ("", "4. Phân tích công nghệ đang dùng.", "0,5 điểm"),
        ("", "5. Chủ động gửi gói tin trực tiếp tới mục tiêu.", "0,5 điểm"),
        ("", "6. Có thể bị ghi nhận trong nhật ký.", "0,5 điểm"),
        ("", "7. Ví dụ truy vấn dịch vụ được ủy quyền.", "0,5 điểm"),
        ("", "8. Tuân thủ phạm vi kiểm thử.", "0,5 điểm"),
    ]
    for code, content, score in rows_data:
        rc = tbl.add_row().cells
        rc[1].text = code
        rc[2].text = content
        rc[3].text = score

    buf = io.BytesIO()
    doc.save(buf)
    buf.seek(0)

    res = client.post(
        f"/api/v1/courses/{course.id}/questions/upload",
        files={"file": ("blank_code_answers.docx", buf.getvalue(), "application/vnd.openxmlformats-officedocument.wordprocessingml.document")},
        data={"replace_existing": "true"},
    )
    assert res.status_code == 200
    assert res.json()["imported_count"] == 2

    questions = db_session.query(QuestionModel).filter_by(course_id=course.id).order_by(QuestionModel.id.asc()).all()
    assert len(questions) == 2
    assert [q.ma for q in questions] == ["C1-1-001", "C3-1-003"]
    assert questions[0].huong_dan_cham[0]["noi_dung"] == "Bí mật là bảo đảm thông tin chỉ được tiếp cận bởi chủ thể có quyền."
    assert questions[1].huong_dan_cham[0]["noi_dung"] == "Thụ động thu thập qua nguồn công khai."
    assert len(questions[0].huong_dan_cham) == 8
    assert len(questions[1].huong_dan_cham) == 8



