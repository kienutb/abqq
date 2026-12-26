"""Unit and API tests for uploading BM-NHCHT-01 (.docx) to update exam and bank matrices."""

import io
from pathlib import Path

import docx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.models.course import CourseModel
from app.models.matrix import ExamConfigModel, MatrixModel, ModuleModel
from app.models.proposal import AuditLogModel
from app.models.question import QuestionModel
from app.schemas.matrix import MatrixType
from app.services.export.bm01_exporter import generate_bm01_docx
from app.services.matrix.bm01_importer import parse_bm01_docx


def _create_course(db: Session, code: str = "ATBM101", with_config: bool = True) -> CourseModel:
    course = CourseModel(
        ma_hoc_phan=code,
        ten_hoc_phan="An toàn và Bảo mật thông tin",
        so_tin_chi=3,
        doi_tuong="Đại học chính quy",
    )
    db.add(course)
    db.flush()

    if with_config:
        cfg = ExamConfigModel(
            course_id=course.id,
            hinh_thuc="trac_nghiem",
            thoi_gian_lam_bai_phut=60,
            thang_diem=10.0,
            trac_nghiem={"so_cau_moi_de": 40, "so_lua_chon": 4},
            quy_mo_ngan_hang={"trac_nghiem": 200, "tong_cau": 200},
            nguon={},
            is_confirmed=1,
        )
        db.add(cfg)
    db.commit()
    db.refresh(course)
    return course


def _docx_to_bytes(doc: docx.document.Document) -> bytes:
    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()


def test_parse_bm01_template_exact_bloom_no_double_counting():
    """Parse file mẫu templates/BM-NHCHT-01_NHCHT.docx không nhân đôi ô đã merge."""
    tpl_path = Path("templates/BM-NHCHT-01_NHCHT.docx")
    assert tpl_path.exists(), "Thiếu file templates/BM-NHCHT-01_NHCHT.docx"

    parsed = parse_bm01_docx(tpl_path.read_bytes())
    assert parsed["tables_detected"] == 2

    exam = parsed["exam_table"]
    bank = parsed["bank_table"]
    assert exam is not None and bank is not None
    assert len(exam["rows"]) == 6
    assert len(bank["rows"]) == 6
    assert exam["total_questions"] == 40
    assert bank["total_questions"] == 400

    # Tổng theo cột Bloom Mục 5 trong template mẫu: Nhớ=14, Hiểu=13, VD=9, PT=2, ĐG=1, ST=1
    exam_bloom_totals = {
        k: sum(r["bloom"][k] for r in exam["rows"])
        for k in ("nho", "hieu", "van_dung", "phan_tich", "danh_gia", "sang_tao")
    }
    assert exam_bloom_totals == {
        "nho": 14,
        "hieu": 13,
        "van_dung": 9,
        "phan_tich": 2,
        "danh_gia": 1,
        "sang_tao": 1,
    }
    assert exam["rows"][0]["clo_ids"] == ["CLO1", "CLO2"]


def test_api_upload_bm01_updates_both_matrices_and_modules(client: TestClient, db_session: Session):
    """Upload templates/BM-NHCHT-01_NHCHT.docx qua API cập nhật đủ cả exam_matrix, bank_matrix và modules."""
    course = _create_course(db_session, code="CS401")
    # Tạo sẵn 3 module ít hơn file tải lên để kiểm tra cơ chế cập nhật + tạo thêm module
    for idx in range(1, 4):
        db_session.add(
            ModuleModel(
                course_id=course.id,
                module_code=f"M{idx}",
                ten=f"Chương {idx}: Tên gốc",
                so_tiet=10,
                clo_ids=["CLO1"],
                noi_dung="",
                ma_kien_thuc=f"C{idx}",
                nguon_chuong=[],
            )
        )
    db_session.commit()

    tpl_bytes = Path("templates/BM-NHCHT-01_NHCHT.docx").read_bytes()
    res = client.post(
        f"/api/v1/courses/{course.id}/matrix/upload-bm01",
        files={
            "file": (
                "BM-NHCHT-01_NHCHT.docx",
                tpl_bytes,
                "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
            )
        },
        data={"sync_bank_if_empty": "true"},
    )
    assert res.status_code == 200, res.text
    payload = res.json()

    assert payload["imported_exam_total"] == 40
    assert payload["imported_bank_total"] == 400
    assert payload["is_valid_constraints"] is True
    assert payload["sync_bank_applied"] is False

    exam_mat = payload["exam_matrix"]
    bank_mat = payload["bank_matrix"]
    assert exam_mat["tong_cau"] == 40
    assert bank_mat["tong_cau"] == 400
    assert pytest.approx(exam_mat["ti_le_tong"], abs=0.01) == 100.0
    assert pytest.approx(bank_mat["ti_le_tong"], abs=0.01) == 100.0
    assert exam_mat["status"] == "draft"
    assert bank_mat["status"] == "draft"
    assert len(exam_mat["rows"]) == 6
    assert len(bank_mat["rows"]) == 6

    # Kiểm tra tên module có nghĩa từ đề cương được giữ nguyên nếu BM-01 chỉ ghi "Module 1"
    mods = db_session.query(ModuleModel).filter_by(course_id=course.id).order_by(ModuleModel.id).all()
    assert len(mods) == 6
    assert mods[0].ten == "Chương 1: Tên gốc"
    assert mods[0].clo_ids == ["CLO1", "CLO2"]

    # Kiểm tra AuditLog và ExamConfig được đồng bộ
    db_session.refresh(course)
    assert course.exam_config.quy_mo_ngan_hang["tong_cau"] == 400
    audit = (
        db_session.query(AuditLogModel)
        .filter_by(course_id=course.id, action="import_bm01_matrices")
        .first()
    )
    assert audit is not None
    assert audit.after_state["exam_tong_cau"] == 40
    assert audit.after_state["bank_tong_cau"] == 400


def test_export_and_reupload_bm01_roundtrip(client: TestClient, db_session: Session, tmp_path: Path):
    """Xuất BM-NHCHT-01 có đủ 6 mức Bloom rồi tải ngược lại phải bảo toàn nguyên vẹn từng ô ma trận."""
    c_src = _create_course(db_session, code="SRC101")
    c_dst = _create_course(db_session, code="DST101")

    for c in (c_src, c_dst):
        db_session.add_all(
            [
                ModuleModel(
                    course_id=c.id,
                    module_code="M1",
                    ten="Chương 1: Cơ sở lý thuyết",
                    so_tiet=15,
                    clo_ids=["CLO1", "CLO2"],
                    noi_dung="",
                    ma_kien_thuc="C1",
                    nguon_chuong=[],
                ),
                ModuleModel(
                    course_id=c.id,
                    module_code="M2",
                    ten="Chương 2: Ứng dụng thực hành",
                    so_tiet=15,
                    clo_ids=["CLO2", "CLO3"],
                    noi_dung="",
                    ma_kien_thuc="C2",
                    nguon_chuong=[],
                ),
            ]
        )
    db_session.flush()

    exam_rows = [
        {
            "module_id": "M1",
            "clo_ids": ["CLO1", "CLO2"],
            "bloom": {"nho": 3, "hieu": 2, "van_dung": 1, "phan_tich": 1, "danh_gia": 1, "sang_tao": 0},
            "tong": 8,
            "ti_le": 40.0,
        },
        {
            "module_id": "M2",
            "clo_ids": ["CLO2", "CLO3"],
            "bloom": {"nho": 2, "hieu": 3, "van_dung": 3, "phan_tich": 1, "danh_gia": 1, "sang_tao": 2},
            "tong": 12,
            "ti_le": 60.0,
        },
    ]
    bank_rows = [
        {
            "module_id": "M1",
            "clo_ids": ["CLO1", "CLO2"],
            "bloom": {"nho": 4, "hieu": 3, "van_dung": 2, "phan_tich": 2, "danh_gia": 1, "sang_tao": 0},
            "tong": 12,
            "ti_le": 40.0,
        },
        {
            "module_id": "M2",
            "clo_ids": ["CLO2", "CLO3"],
            "bloom": {"nho": 3, "hieu": 4, "van_dung": 4, "phan_tich": 2, "danh_gia": 2, "sang_tao": 3},
            "tong": 18,
            "ti_le": 60.0,
        },
    ]

    db_session.add(
        MatrixModel(
            course_id=c_src.id,
            matrix_type=MatrixType.EXAM_MATRIX.value,
            tong_cau=20,
            ti_le_tong=100.0,
            rows=exam_rows,
            tong_cot={"nho": 5, "hieu": 5, "van_dung": 4, "phan_tich": 2, "danh_gia": 2, "sang_tao": 2, "tong": 20},
            status="approved",
        )
    )
    db_session.add(
        MatrixModel(
            course_id=c_src.id,
            matrix_type=MatrixType.BANK_MATRIX.value,
            tong_cau=30,
            ti_le_tong=100.0,
            rows=bank_rows,
            tong_cot={"nho": 7, "hieu": 7, "van_dung": 6, "phan_tich": 4, "danh_gia": 3, "sang_tao": 3, "tong": 30},
            status="approved",
        )
    )

    # BM-01 xuất Mục 6 dựa trên câu hỏi đã phê duyệt (approved) trong ngân hàng
    bloom_to_num = {"nho": 1, "hieu": 2, "van_dung": 3, "phan_tich": 4, "danh_gia": 5, "sang_tao": 6}
    seq = 1
    for r in bank_rows:
        m_num = r["module_id"][1:]
        for b_key, cnt in r["bloom"].items():
            for _ in range(cnt):
                db_session.add(
                    QuestionModel(
                        course_id=c_src.id,
                        ma=f"C{m_num}-{bloom_to_num[b_key]}-{seq:03d}",
                        module_id=r["module_id"],
                        clo_ids=r["clo_ids"],
                        bloom=b_key,
                        loai="trac_nghiem",
                        noi_dung=f"Câu hỏi mẫu {seq}?",
                        phuong_an=[{"key": "A", "text": "1"}, {"key": "B", "text": "2"}, {"key": "C", "text": "3"}, {"key": "D", "text": "4"}],
                        dap_an_dung="A",
                        source_refs=[],
                        status="approved",
                    )
                )
                seq += 1
    db_session.commit()

    exported_path = str(tmp_path / "exported_bm01.docx")
    generate_bm01_docx(c_src.id, db_session, output_path=exported_path)
    exported_bytes = Path(exported_path).read_bytes()

    # Tải ngược lại file vừa xuất sang học phần c_dst
    res = client.post(
        f"/api/v1/courses/{c_dst.id}/matrix/upload-bm01",
        files={
            "file": (
                "BM-NHCHT-01_SRC101.docx",
                exported_bytes,
                "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
            )
        },
    )
    assert res.status_code == 200, res.text
    out = res.json()

    assert out["imported_exam_total"] == 20
    assert out["imported_bank_total"] == 30
    assert out["exam_matrix"]["tong_cot"] == {
        "nho": 5,
        "hieu": 5,
        "van_dung": 4,
        "phan_tich": 2,
        "danh_gia": 2,
        "sang_tao": 2,
        "tong": 20,
    }
    assert out["bank_matrix"]["tong_cot"] == {
        "nho": 7,
        "hieu": 7,
        "van_dung": 6,
        "phan_tich": 4,
        "danh_gia": 3,
        "sang_tao": 3,
        "tong": 30,
    }
    assert out["exam_matrix"]["rows"][1]["bloom"]["sang_tao"] == 2
    assert out["bank_matrix"]["rows"][0]["bloom"]["nho"] == 4


def test_upload_bm01_single_table_with_split_tn_tl_auto_syncs_bank(client: TestClient, db_session: Session):
    """File chỉ có 1 bảng Mục 5 với cột TN/TL tách rời sẽ cộng dồn TN+TL và tự đồng bộ Mục 6."""
    course = _create_course(db_session, code="TNTL202")

    doc = docx.Document()
    doc.add_paragraph("5. Ma trận cấu trúc đề thi")
    # Tạo bảng 10 cột header với Nhớ tách thành 2 cột (TN + TL)
    tbl = doc.add_table(rows=5, cols=11)
    # Row 0: tiêu đề mức Bloom (Nhớ gộp 2 cột 2-3)
    tbl.rows[0].cells[0].text = "Nội dung"
    tbl.rows[0].cells[1].text = "Chuẩn đầu ra"
    tbl.rows[0].cells[2].merge(tbl.rows[0].cells[3])
    tbl.rows[0].cells[2].text = "Nhớ"
    tbl.rows[0].cells[4].text = "Hiểu"
    tbl.rows[0].cells[5].text = "Vận dụng"
    tbl.rows[0].cells[6].text = "Phân tích"
    tbl.rows[0].cells[7].text = "Đánh giá"
    tbl.rows[0].cells[8].text = "Sáng tạo"
    tbl.rows[0].cells[9].text = "Tổng"
    tbl.rows[0].cells[10].text = "Tỉ lệ (%)"

    # Row 1: hàng phụ TN / TL
    tbl.rows[1].cells[2].text = "TN"
    tbl.rows[1].cells[3].text = "TL"

    # Row 2 & 3: 2 module
    r2 = ["Chương 1: Nhập môn", "CLO1", "2", "3", "4", "1", "0", "0", "0", "10", "50%"]
    r3 = ["Chương 2: Nâng cao", "CLO2, CLO3", "1", "2", "3", "2", "1", "1", "0", "10", "50%"]
    for idx, val in enumerate(r2):
        tbl.rows[2].cells[idx].text = val
    for idx, val in enumerate(r3):
        tbl.rows[3].cells[idx].text = val

    # Row 4: Tổng cộng
    tbl.rows[4].cells[0].text = "Tổng cộng"
    tbl.rows[4].cells[9].text = "20"

    res = client.post(
        f"/api/v1/courses/{course.id}/matrix/upload-bm01",
        files={
            "file": (
                "single_table_bm01.docx",
                _docx_to_bytes(doc),
                "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
            )
        },
        data={"sync_bank_if_empty": "true"},
    )
    assert res.status_code == 200, res.text
    data = res.json()

    # Nhớ = (2+3) + (1+2) = 8; tổng = 10 + 10 = 20
    assert data["imported_exam_total"] == 20
    assert data["exam_matrix"]["rows"][0]["bloom"]["nho"] == 5
    assert data["exam_matrix"]["rows"][1]["bloom"]["nho"] == 3
    assert data["sync_bank_applied"] is True
    assert data["imported_bank_total"] == 200  # theo quy_mo_ngan_hang=200 trên ExamConfig
    assert data["bank_matrix"]["rows"][0]["bloom"]["nho"] == 50


def test_upload_bm01_constraint_warning_and_orphan_question_protection(client: TestClient, db_session: Session):
    """Phát hiện cảnh báo exam > bank và bảo vệ module cũ nếu đã có câu hỏi."""
    course = _create_course(db_session, code="WARN301")
    orphan_mod = ModuleModel(
        course_id=course.id,
        module_code="M9",
        ten="Module cũ có câu hỏi",
        so_tiet=8,
        clo_ids=["CLO1"],
        noi_dung="",
        ma_kien_thuc="C9",
        nguon_chuong=[],
    )
    db_session.add(orphan_mod)
    db_session.flush()
    db_session.add(
        QuestionModel(
            course_id=course.id,
            ma="C9-1-001",
            module_id="M9",
            clo_ids=["CLO1"],
            bloom="nho",
            loai="trac_nghiem",
            noi_dung="Câu hỏi gắn với M9?",
            phuong_an=[{"key": "A", "text": "1"}, {"key": "B", "text": "2"}, {"key": "C", "text": "3"}, {"key": "D", "text": "4"}],
            dap_an_dung="A",
            source_refs=[],
            status="draft",
        )
    )
    db_session.commit()

    doc = docx.Document()
    doc.add_paragraph("5. Ma trận cấu trúc đề thi")
    t_exam = doc.add_table(rows=2, cols=9)
    headers = ["Nội dung", "Chuẩn đầu ra", "Nhớ", "Hiểu", "Vận dụng", "Phân tích", "Đánh giá", "Sáng tạo", "Tổng"]
    for i, h in enumerate(headers):
        t_exam.rows[0].cells[i].text = h
    for i, v in enumerate(["Chương 1: Mới", "CLO1", "10", "5", "0", "0", "0", "0", "15"]):
        t_exam.rows[1].cells[i].text = v

    doc.add_paragraph("6. Ma trận ngân hàng câu hỏi")
    t_bank = doc.add_table(rows=2, cols=9)
    for i, h in enumerate(headers):
        t_bank.rows[0].cells[i].text = h
    # Ngân hàng ít hơn đề thi ở cột Nhớ (5 < 10)
    for i, v in enumerate(["Chương 1: Mới", "CLO1", "5", "10", "0", "0", "0", "0", "15"]):
        t_bank.rows[1].cells[i].text = v

    res = client.post(
        f"/api/v1/courses/{course.id}/matrix/upload-bm01",
        files={
            "file": (
                "warn_bm01.docx",
                _docx_to_bytes(doc),
                "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
            )
        },
        data={"sync_bank_if_empty": "false"},
    )
    assert res.status_code == 200, res.text
    data = res.json()
    assert data["is_valid_constraints"] is False
    joined_warnings = " | ".join(data["warnings"])
    assert "vượt quá bank_matrix" in joined_warnings
    assert "M9" in joined_warnings

    # M9 vẫn được giữ lại vì đang có câu hỏi
    assert db_session.query(ModuleModel).filter_by(course_id=course.id, module_code="M9").first() is not None


def test_upload_bm01_rejects_invalid_and_empty_files(client: TestClient, db_session: Session):
    """Từ chối file sai định dạng, file rỗng và file Word không chứa bảng ma trận Bloom."""
    course = _create_course(db_session, code="ERR400")

    # 1. Sai đuôi file
    res_bad_ext = client.post(
        f"/api/v1/courses/{course.id}/matrix/upload-bm01",
        files={"file": ("matrix.txt", b"hello", "text/plain")},
    )
    assert res_bad_ext.status_code == 400

    # 2. File rỗng
    res_empty = client.post(
        f"/api/v1/courses/{course.id}/matrix/upload-bm01",
        files={
            "file": (
                "empty.docx",
                b"",
                "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
            )
        },
    )
    assert res_empty.status_code == 400

    # 3. File docx không chứa bảng ma trận
    doc = docx.Document()
    doc.add_paragraph("Tài liệu không có bảng ma trận")
    res_no_tbl = client.post(
        f"/api/v1/courses/{course.id}/matrix/upload-bm01",
        files={
            "file": (
                "no_matrix.docx",
                _docx_to_bytes(doc),
                "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
            )
        },
    )
    assert res_no_tbl.status_code == 400


def test_upload_syllabus_with_bm01_and_question_bank_in_one_step(client: TestClient, db_session: Session):
    """Kiểm thử tải lên Đề cương chi tiết kèm đồng thời file BM-NHCHT-01 và Ngân hàng câu hỏi có sẵn ngay ở bước tạo học phần mới."""
    import json

    # 1. Tạo file đề cương Word mẫu
    syl_doc = docx.Document()
    syl_doc.add_paragraph("ĐỀ CƯƠNG CHI TIẾT HỌC PHẦN")
    syl_doc.add_paragraph("Tên học phần: Kỹ thuật Phần mềm Ứng dụng")
    syl_doc.add_paragraph("Mã học phần: SE_INIT_501")
    syl_doc.add_paragraph("Số tín chỉ: 2")
    syl_doc.add_paragraph("Chuẩn đầu ra học phần:")
    syl_doc.add_paragraph("CLO1: Trình bày được quy trình phát triển phần mềm.")
    syl_doc.add_paragraph("CLO2: Vận dụng được thiết kế kiến trúc và kiểm thử.")
    syl_doc.add_paragraph("Nội dung chi tiết học phần:")
    syl_doc.add_paragraph("Chương 1: Tổng quan quy trình phần mềm (15 tiết) - CLO1")
    syl_doc.add_paragraph("Chương 2: Thiết kế và Kiểm thử phần mềm (15 tiết) - CLO2")

    # 2. Tạo file BM-NHCHT-01 (.docx) có Mục 5 (10 câu) và Mục 6 (30 câu)
    bm01_doc = docx.Document()
    bm01_doc.add_paragraph("5. Ma trận cấu trúc đề thi")
    headers = ["Nội dung", "Chuẩn đầu ra", "Nhớ", "Hiểu", "Vận dụng", "Phân tích", "Đánh giá", "Sáng tạo", "Tổng"]
    t_exam = bm01_doc.add_table(rows=3, cols=9)
    for i, h in enumerate(headers):
        t_exam.rows[0].cells[i].text = h
    for i, v in enumerate(["Chương 1: Tổng quan quy trình phần mềm", "CLO1", "2", "2", "1", "0", "0", "0", "5"]):
        t_exam.rows[1].cells[i].text = v
    for i, v in enumerate(["Chương 2: Thiết kế và Kiểm thử phần mềm", "CLO2", "1", "2", "1", "1", "0", "0", "5"]):
        t_exam.rows[2].cells[i].text = v

    bm01_doc.add_paragraph("6. Ma trận ngân hàng câu hỏi")
    t_bank = bm01_doc.add_table(rows=3, cols=9)
    for i, h in enumerate(headers):
        t_bank.rows[0].cells[i].text = h
    for i, v in enumerate(["Chương 1: Tổng quan quy trình phần mềm", "CLO1", "6", "6", "3", "0", "0", "0", "15"]):
        t_bank.rows[1].cells[i].text = v
    for i, v in enumerate(["Chương 2: Thiết kế và Kiểm thử phần mềm", "CLO2", "3", "6", "3", "3", "0", "0", "15"]):
        t_bank.rows[2].cells[i].text = v

    # 3. Tạo file JSON ngân hàng câu hỏi có sẵn (4 câu)
    bank_payload = [
        {
            "noi_dung": "Mô hình thác nước gồm mấy giai đoạn chính?",
            "phuong_an": {"A": "5 giai đoạn", "B": "2 giai đoạn", "C": "1 giai đoạn", "D": "8 giai đoạn"},
            "dap_an_dung": "A",
            "bloom": "nho",
            "module_id": "M1",
        },
        {
            "noi_dung": "Tại sao Agile phù hợp với dự án thay đổi yêu cầu liên tục?",
            "phuong_an": {"A": "Vì lặp ngắn", "B": "Vì không cần code", "C": "Vì không test", "D": "Vì cố định"},
            "dap_an_dung": "A",
            "bloom": "hieu",
            "module_id": "M1",
        },
        {
            "noi_dung": "Kiểm thử hộp đen tập trung vào yếu tố nào?",
            "phuong_an": {"A": "Đầu vào và đầu ra", "B": "Cấu trúc mã nguồn", "C": "Biến cục bộ", "D": "Thanh ghi CPU"},
            "dap_an_dung": "A",
            "bloom": "nho",
            "module_id": "M2",
        },
        {
            "noi_dung": "Phân tích sự khác biệt giữa kiểm thử đơn vị và kiểm thử tích hợp?",
            "phuong_an": {"A": "Phạm vi module", "B": "Màu giao diện", "C": "Hệ điều hành", "D": "Ngôn ngữ"},
            "dap_an_dung": "A",
            "bloom": "phan_tich",
            "module_id": "M2",
        },
    ]
    bank_bytes = json.dumps(bank_payload, ensure_ascii=False).encode("utf-8")

    res = client.post(
        "/api/v1/syllabus/upload?force_fallback=true",
        files={
            "file": (
                "DeCuong_SE501.docx",
                _docx_to_bytes(syl_doc),
                "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
            ),
            "bm01_file": (
                "BM-NHCHT-01_SE501.docx",
                _docx_to_bytes(bm01_doc),
                "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
            ),
            "bank_file": (
                "NganHang_SE501.json",
                bank_bytes,
                "application/json",
            ),
        },
        data={
            "sync_bank_if_empty": "true",
            "replace_existing_bank": "true",
        },
    )
    assert res.status_code == 201, res.text
    out = res.json()
    course_id = out["course_id"]

    assert out["bm01_import"] is not None
    assert out["bm01_import"]["imported_exam_total"] == 10
    assert out["bm01_import"]["imported_bank_total"] == 30

    assert out["bank_import"] is not None
    assert out["bank_import"]["imported_count"] == 4
    # Khi tải kèm cả BM-01 và Ngân hàng câu hỏi, ma trận BM-01 phải được giữ nguyên (không bị ghi đè về 4 câu)
    assert out["bank_import"]["recalibration"]["bank_total"] == 30
    assert out["bank_import"]["recalibration"]["exam_total"] == 10

    mat_res = client.get(f"/api/v1/courses/{course_id}/matrix")
    assert mat_res.status_code == 200
    mat_data = mat_res.json()
    assert mat_data["exam_matrix"]["tong_cau"] == 10
    assert mat_data["bank_matrix"]["tong_cau"] == 30

    q_res = client.get(f"/api/v1/courses/{course_id}/questions")
    assert q_res.status_code == 200
    qs = q_res.json()
    assert len(qs) == 4
    assert all(q["status"] == "approved" and q["is_locked"] is True for q in qs)


def test_upload_syllabus_with_only_question_bank_recalibrates_matrices(client: TestClient, db_session: Session):
    """Kiểm thử tải lên Đề cương kèm Ngân hàng câu hỏi (không kèm BM-01) sẽ tự động dựng ma trận từ câu hỏi."""
    import json

    syl_doc = docx.Document()
    syl_doc.add_paragraph("ĐỀ CƯƠNG CHI TIẾT HỌC PHẦN")
    syl_doc.add_paragraph("Tên học phần: Cơ sở Dữ liệu")
    syl_doc.add_paragraph("Mã học phần: DB_INIT_502")
    syl_doc.add_paragraph("Số tín chỉ: 2")
    syl_doc.add_paragraph("CLO1: Hiểu mô hình quan hệ.")
    syl_doc.add_paragraph("Chương 1: Mô hình quan hệ (15 tiết) - CLO1")
    syl_doc.add_paragraph("Chương 2: Ngôn ngữ SQL (15 tiết) - CLO1")

    bank_payload = [
        {
            "noi_dung": f"Câu hỏi SQL số {i}?",
            "phuong_an": {"A": "Đúng", "B": "Sai 1", "C": "Sai 2", "D": "Sai 3"},
            "dap_an_dung": "A",
            "bloom": "nho" if i % 2 == 0 else "hieu",
            "module_id": "M1" if i < 3 else "M2",
        }
        for i in range(6)
    ]

    res = client.post(
        "/api/v1/syllabus/upload?force_fallback=true",
        files={
            "file": (
                "DeCuong_DB502.docx",
                _docx_to_bytes(syl_doc),
                "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
            ),
            "bank_file": (
                "NganHang_DB502.json",
                json.dumps(bank_payload, ensure_ascii=False).encode("utf-8"),
                "application/json",
            ),
        },
    )
    assert res.status_code == 201, res.text
    out = res.json()
    assert out["bm01_import"] is None
    assert out["bank_import"] is not None
    assert out["bank_import"]["imported_count"] == 6
    assert out["bank_import"]["recalibration"]["bank_total"] == 6

    from pathlib import Path

    ui_res = client.get("/")
    if Path("frontend/dist/index.html").is_file():
        assert ui_res.status_code == 200
        assert '<div id="root">' in ui_res.text
    else:
        assert ui_res.status_code == 503
        assert ui_res.json()["error"]["code"] == "FRONTEND_NOT_BUILT"
