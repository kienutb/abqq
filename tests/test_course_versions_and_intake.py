"""Tests for multi-version question banks, intake attachment sync, and multi-file BM-02 import."""

import json
from pathlib import Path

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.models.acceptance import CouncilReviewBM02Model
from app.models.course import CourseModel
from app.models.matrix import ExamConfigModel, MatrixModel
from app.services.export.acceptance_exporter import generate_bm02_docx

SAMPLES_DIR = Path(__file__).resolve().parent.parent / "samples"


def test_create_multiple_versions_same_course_code_and_conflict_modes(client: TestClient, db_session: Session):
    sample_bytes = (SAMPLES_DIR / "Test_1TC.docx").read_bytes()
    mime = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"

    # 1. Tạo phiên bản 1
    r1 = client.post(
        "/api/v1/syllabus/upload?force_fallback=true",
        files={"file": ("Test_1TC.docx", sample_bytes, mime)},
        data={"create_new_version": "true", "version_label": "HK1 2026-2027"},
    )
    assert r1.status_code == 201
    c1 = r1.json()
    assert c1["bank_version"] == 1
    assert c1["version_label"] == "HK1 2026-2027"

    # 2. Tạo phiên bản 2 trùng mã học phần
    r2 = client.post(
        "/api/v1/syllabus/upload?force_fallback=true",
        files={"file": ("Test_1TC.docx", sample_bytes, mime)},
        data={"create_new_version": "true", "version_label": "HK2 2026-2027"},
    )
    assert r2.status_code == 201
    c2 = r2.json()
    assert c2["course_id"] != c1["course_id"]
    assert c2["ma_hoc_phan"] == c1["ma_hoc_phan"]
    assert c2["bank_version"] == 2
    assert c2["version_label"] == "HK2 2026-2027"

    # 3. Kiểm tra sibling_versions trên /dashboard/courses/{id}/state
    state = client.get(f"/api/v1/dashboard/courses/{c2['course_id']}/state")
    assert state.status_code == 200
    siblings = state.json()["sibling_versions"]
    assert [s["bank_version"] for s in siblings] == [2, 1]
    assert siblings[0]["version_label"] == "HK2 2026-2027"
    assert siblings[1]["version_label"] == "HK1 2026-2027"

    # 4. Tắt cả create_new_version & allow_overwrite -> 409 COURSE_CONFLICT
    r_conflict = client.post(
        "/api/v1/syllabus/upload?force_fallback=true",
        files={"file": ("Test_1TC.docx", sample_bytes, mime)},
        data={"create_new_version": "false", "allow_overwrite": "false"},
    )
    assert r_conflict.status_code == 409
    assert r_conflict.json()["error"]["code"] == "COURSE_CONFLICT"

    # 5. Bật allow_overwrite=true -> ghi đè phiên bản mới nhất (v2), giữ nguyên v1
    r_ov = client.post(
        "/api/v1/syllabus/upload?force_fallback=true",
        files={"file": ("Test_1TC.docx", sample_bytes, mime)},
        data={"create_new_version": "false", "allow_overwrite": "true", "version_label": "HK2 Cập nhật"},
    )
    assert r_ov.status_code == 201
    assert r_ov.json()["course_id"] == c2["course_id"]
    assert r_ov.json()["version_label"] == "HK2 Cập nhật"
    assert db_session.query(CourseModel).filter_by(ma_hoc_phan=c1["ma_hoc_phan"]).count() == 2


def test_intake_with_mcq_bank_file_updates_policy_and_matrices(client: TestClient, db_session: Session):
    sample_bytes = (SAMPLES_DIR / "Test_1TC.docx").read_bytes()
    mime = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"

    bank_payload = [
        {
            "module_id": "M1",
            "clo_ids": ["CLO1"],
            "bloom": "nho",
            "loai": "trac_nghiem",
            "noi_dung": f"Câu hỏi kiểm thử số {i}?",
            "phuong_an": [
                {"key": "A", "text": "Đáp án A"},
                {"key": "B", "text": "Đáp án B"},
                {"key": "C", "text": "Đáp án C"},
                {"key": "D", "text": "Đáp án D"},
            ],
            "dap_an_dung": "A",
            "diem": 0.5,
        }
        for i in range(1, 5)
    ]
    bank_bytes = json.dumps(bank_payload, ensure_ascii=False).encode("utf-8")

    res = client.post(
        "/api/v1/syllabus/upload?force_fallback=true",
        files={
            "file": ("Test_1TC.docx", sample_bytes, mime),
            "bank_file": ("bank.json", bank_bytes, "application/json"),
        },
        data={"create_new_version": "true", "version_label": "Bản có NH sẵn"},
    )
    assert res.status_code == 201
    cid = res.json()["course_id"]

    cfg = db_session.query(ExamConfigModel).filter_by(course_id=cid).first()
    assert cfg is not None
    assert cfg.hinh_thuc == "trac_nghiem"
    assert cfg.quy_mo_ngan_hang["trac_nghiem"] == 4
    assert cfg.quy_mo_ngan_hang["tong_cau"] == 4

    mats = db_session.query(MatrixModel).filter_by(course_id=cid).all()
    assert len(mats) == 2
    bank_m = next(m for m in mats if m.matrix_type == "bank_matrix")
    assert bank_m.tong_cau == 4


def test_parse_multiple_bm02_files_roundtrip_without_persisting(client: TestClient, db_session: Session, tmp_path: Path):
    sample_bytes = (SAMPLES_DIR / "Test_1TC.docx").read_bytes()
    mime = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"

    src_cid = client.post(
        "/api/v1/syllabus/upload?force_fallback=true",
        files={"file": ("Test_1TC.docx", sample_bytes, mime)},
        data={"create_new_version": "true"},
    ).json()["course_id"]
    dst_cid = client.post(
        "/api/v1/syllabus/upload?force_fallback=true",
        files={"file": ("Test_1TC.docx", sample_bytes, mime)},
        data={"create_new_version": "true"},
    ).json()["course_id"]

    r_a = CouncilReviewBM02Model(
        course_id=src_cid,
        reviewer_name="TS. Phản biện A",
        reviewer_role_label="Phản biện 1",
        diem_tc1=25.0,
        diem_tc2=25.0,
        diem_tc3=16.0,
        diem_tc4=8.0,
        diem_tc5=8.0,
        tong_diem=82.0,
        danh_gia_chung="dat",
        trang_thai="submitted",
    )
    r_b = CouncilReviewBM02Model(
        course_id=src_cid,
        reviewer_name="PGS.TS. Phản biện B",
        reviewer_role_label="Phản biện 2",
        diem_tc1=28.0,
        diem_tc2=27.0,
        diem_tc3=18.0,
        diem_tc4=9.0,
        diem_tc5=9.0,
        tong_diem=91.0,
        danh_gia_chung="dat_can_chinh_sua",
        trang_thai="submitted",
    )
    db_session.add_all([r_a, r_b])
    db_session.commit()

    bytes_a = Path(generate_bm02_docx(src_cid, r_a.id, db_session, str(tmp_path / "bm02_a.docx"))).read_bytes()
    bytes_b = Path(generate_bm02_docx(src_cid, r_b.id, db_session, str(tmp_path / "bm02_b.docx"))).read_bytes()

    p1 = client.post(
        f"/api/v1/courses/{dst_cid}/acceptance/reviews/parse-file",
        files={"file": ("bm02_a.docx", bytes_a, mime)},
        data={"use_ai": "false"},
    )
    p2 = client.post(
        f"/api/v1/courses/{dst_cid}/acceptance/reviews/parse-file",
        files={"file": ("bm02_b.docx", bytes_b, mime)},
        data={"use_ai": "false"},
    )
    assert p1.status_code == 200 and p2.status_code == 200
    assert p1.json()["data"]["reviewer_name"] == "TS. Phản biện A"
    assert p2.json()["data"]["reviewer_name"] == "PGS.TS. Phản biện B"
    assert db_session.query(CouncilReviewBM02Model).filter_by(course_id=dst_cid).count() == 0

    # Lưu tường minh cả 2 phiếu
    assert client.post(f"/api/v1/courses/{dst_cid}/acceptance/reviews", json=p1.json()["data"]).status_code == 201
    assert client.post(f"/api/v1/courses/{dst_cid}/acceptance/reviews", json=p2.json()["data"]).status_code == 201
    assert db_session.query(CouncilReviewBM02Model).filter_by(course_id=dst_cid).count() == 2


def test_export_directories_isolated_per_bank_version(tmp_path: Path):
    """Hai phiên bản ngân hàng cùng ma_hoc_phan phải xuất vào hai thư mục riêng biệt."""
    from app.services.export.metadata import get_bank_export_dir

    dir_v1 = get_bank_export_dir(tmp_path, 10, "ICT0093")
    dir_v2 = get_bank_export_dir(tmp_path, 11, "ICT0093")
    assert dir_v1 != dir_v2
    assert dir_v1.name == "ICT0093_NH10"
    assert dir_v2.name == "ICT0093_NH11"
    assert dir_v1.is_dir() and dir_v2.is_dir()
