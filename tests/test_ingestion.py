"""Unit and integration tests for Syllabus ingestion, text extraction, parser, and confirmation API."""

from io import BytesIO
from pathlib import Path
import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.core.errors import AQBBException
from app.models.course import CourseModel, SyllabusModel
from app.models.proposal import AuditLogModel
from app.schemas.syllabus import Syllabus, CLO, ModuleSource
from app.services.ingestion.file_manager import sanitize_filename
from app.services.ingestion.extractors import extract_document_text, extract_text_from_docx, extract_text_from_pdf
from app.services.ingestion.parser import SyllabusParser, _rule_based_fallback_parser

SAMPLES_DIR = Path(__file__).resolve().parent.parent / "samples"


def test_sanitize_filename():
    """Kiểm tra làm sạch tên file, chống path traversal (AGENTS.md N8)."""
    assert sanitize_filename("../../../etc/passwd.pdf") == "passwd.pdf"
    assert sanitize_filename("..\\..\\de_cuong.docx") == "de_cuong.docx"
    assert sanitize_filename("Đề Cương (1) - 2026.docx") == "Đề Cương (1) - 2026.docx"
    assert sanitize_filename("evil\x00file.pdf") == "evilfile.pdf"


def test_extract_sample_docx_files():
    """Kiểm tra trích xuất text từ các file DOCX mẫu thật trong samples/."""
    sample_1tc = SAMPLES_DIR / "Test_1TC.docx"
    assert sample_1tc.exists()

    text, warnings, is_scanned = extract_document_text(sample_1tc, ".docx")
    assert len(text) > 100
    assert "Nhập môn Công nghệ phần mềm" in text
    assert "SE101" in text
    assert is_scanned is False

    # Test file NLHDH có nhiều bảng
    sample_nlhdh = SAMPLES_DIR / "ĐỀ CƯƠNG CHI TIẾT HỌC PHẦN - NLHDH.docx"
    assert sample_nlhdh.exists()

    text_nlhdh, warns_nlhdh, _ = extract_document_text(sample_nlhdh, ".docx")
    assert len(text_nlhdh) > 1000
    assert "--- [BẢNG" in text_nlhdh  # Xác nhận đã trích xuất bảng biểu thành công


def test_extract_sample_pdf_file():
    """Kiểm tra trích xuất text từ file PDF mẫu trong samples/."""
    sample_pdf = SAMPLES_DIR / "DE CUONG CHI TIET HOC PHAN - KTDT-DTS.pdf"
    assert sample_pdf.exists()

    text, warnings, is_scanned = extract_document_text(sample_pdf, ".pdf")
    assert len(text) > 500
    assert "ĐỀ CƯƠNG" in text.upper()


def test_fallback_parser_with_sample_text():
    """Kiểm tra parser fallback ngoại tuyến trên nội dung file Test_1TC."""
    sample_file = SAMPLES_DIR / "Test_1TC.docx"
    text, _, is_scanned = extract_document_text(sample_file, ".docx")

    syllabus = _rule_based_fallback_parser(text, is_scanned=is_scanned)
    assert syllabus.so_tin_chi == 1
    assert "Công nghệ phần mềm" in syllabus.ten_hoc_phan
    assert syllabus.ma_hoc_phan == "SE101"
    assert len(syllabus.clos) >= 1
    assert len(syllabus.modules) >= 1
    # Kiểm tra mã kiến thức dạng C1, C2... (SPEC N14, N17)
    assert syllabus.modules[0].ma_kien_thuc.startswith("C")


def test_syllabus_upload_validation_errors(client: TestClient):
    """Kiểm tra từ chối các định dạng tệp không hợp lệ."""
    # 1. Định dạng không được phép (.txt)
    response = client.post(
        "/api/v1/syllabus/upload",
        files={"file": ("malicious.txt", b"plain text content", "text/plain")},
    )
    assert response.status_code == 400
    assert response.json()["error"]["code"] == "INVALID_FILE_EXTENSION"

    # 2. MIME type không hợp lệ
    response2 = client.post(
        "/api/v1/syllabus/upload",
        files={"file": ("fake.pdf", b"fake content", "application/x-executable")},
    )
    assert response2.status_code == 400
    assert response2.json()["error"]["code"] == "INVALID_MIME_TYPE"


def test_full_upload_edit_confirm_flow(client: TestClient, db_session: Session):
    """Kiểm tra trọn vẹn luồng E2E: Tải lên -> Xem trích xuất -> Chỉnh sửa -> Xác nhận."""
    sample_docx = SAMPLES_DIR / "Test_1TC.docx"
    with open(sample_docx, "rb") as f:
        file_bytes = f.read()

    # 1. Tải lên tệp đề cương mẫu
    upload_res = client.post(
        "/api/v1/syllabus/upload?force_fallback=true",
        files={"file": ("Test_1TC.docx", file_bytes, "application/vnd.openxmlformats-officedocument.wordprocessingml.document")},
    )
    assert upload_res.status_code == 201
    upload_data = upload_res.json()
    assert upload_data["status"] == "success"
    course_id = upload_data["course_id"]
    assert course_id is not None
    assert upload_data["ma_hoc_phan"] == "SE101"

    # 2. Lấy dữ liệu đề cương đã lưu
    get_res = client.get(f"/api/v1/syllabus/{course_id}")
    assert get_res.status_code == 200
    current_syllabus = get_res.json()
    assert current_syllabus["so_tin_chi"] == 1

    # 3. Giảng viên chỉnh sửa số tín chỉ và tên học phần
    current_syllabus["so_tin_chi"] = 2
    current_syllabus["ten_hoc_phan"] = "Nhập môn Công nghệ phần mềm (Chỉnh sửa)"
    put_res = client.put(f"/api/v1/syllabus/{course_id}", json=current_syllabus)
    assert put_res.status_code == 200
    updated_data = put_res.json()
    assert updated_data["so_tin_chi"] == 2
    assert updated_data["ten_hoc_phan"] == "Nhập môn Công nghệ phần mềm (Chỉnh sửa)"

    # 4. Giảng viên bấm xác nhận đề cương
    confirm_res = client.post(f"/api/v1/syllabus/{course_id}/confirm")
    assert confirm_res.status_code == 200
    assert confirm_res.json()["status"] == "confirmed"

    # 5. Kiểm tra trạng thái trong Database
    db_syllabus = db_session.query(SyllabusModel).filter_by(course_id=course_id).first()
    assert db_syllabus is not None
    assert db_syllabus.is_confirmed == 1

    # Kiểm tra AuditLog được ghi nhận
    audit = db_session.query(AuditLogModel).filter_by(entity_id=str(course_id), action="confirm_syllabus").first()
    assert audit is not None

