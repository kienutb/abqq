"""Tests for non-persisting BM-01..BM-04 form importers and AI form assistant."""

import io
from pathlib import Path
from types import SimpleNamespace

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.core.security import create_access_token
from app.models.acceptance import (
    CouncilMinutesBM03Model,
    CouncilReviewBM02Model,
    RevisionReportBM04Model,
)
from app.models.course import CourseModel, SyllabusModel
from app.models.council import CouncilModel
from app.models.matrix import ExamConfigModel, MatrixModel, ModuleModel
from app.models.user import CourseMemberModel, UserModel
from app.services.auth.service import ensure_initial_users
from app.services.export.acceptance_exporter import (
    generate_bm02_docx,
    generate_bm03_docx,
    generate_bm04_docx,
)
from app.services.export.bm01_exporter import generate_bm01_docx


def _setup_course_for_import(db: Session, ma: str = "IMP101") -> int:
    course = CourseModel(
        ma_hoc_phan=ma,
        ten_hoc_phan="Lập trình Web Nâng cao",
        so_tin_chi=3,
        doi_tuong="Đại học chính quy",
    )
    db.add(course)
    db.flush()

    db.add_all(
        [
            ModuleModel(
                course_id=course.id,
                module_code="M1",
                ten="HTML, CSS và JavaScript",
                so_tiet=15,
                clo_ids=["CLO1"],
                ma_kien_thuc="C1",
                noi_dung="Nền tảng web",
            ),
            ModuleModel(
                course_id=course.id,
                module_code="M2",
                ten="Backend API và Cơ sở dữ liệu",
                so_tiet=30,
                clo_ids=["CLO2"],
                ma_kien_thuc="C2",
                noi_dung="FastAPI và SQL",
            ),
        ]
    )
    db.add(
        SyllabusModel(
            course_id=course.id,
            hinh_thuc_thi="Trắc nghiệm",
            thoi_gian_thi_phut=60,
            clos=[
                {"id": "CLO1", "noi_dung": "Xây dựng giao diện web chuẩn"},
                {"id": "CLO2", "noi_dung": "Thiết kế API và cơ sở dữ liệu"},
            ],
            is_confirmed=1,
        )
    )
    db.add(
        ExamConfigModel(
            course_id=course.id,
            hinh_thuc="trac_nghiem",
            thoi_gian_lam_bai_phut=60,
            thang_diem=10.0,
            trac_nghiem={"so_cau_moi_de": 40, "diem_tong": 10.0},
            quy_mo_ngan_hang={"trac_nghiem": 120, "tu_luan": 0, "van_dap": 0},
            tai_lieu_duoc_su_dung="Không được sử dụng tài liệu",
            is_confirmed=1,
        )
    )
    db.add(
        CouncilModel(
            course_id=course.id,
            giang_vien_bien_soan=[{"ho_ten": "TS. Nguyễn Văn A", "don_vi": "Khoa CNTT"}],
            chu_tich="PGS.TS. Trần Thị B",
            uy_vien_phan_bien=[{"ho_ten": "TS. Lê Văn C", "don_vi": "Khoa Toán - Tin"}],
            thu_ky="ThS. Phạm Văn D",
            so_quyet_dinh="123",
            ngay_quyet_dinh="2026-12-01",
            ngay_nghiem_thu="2026-12-20",
            dia_diem="Phòng họp A1",
        )
    )
    db.commit()
    return course.id


def _auth_header(db: Session, role: str, course_id: int | None = None, course_role: str | None = None):
    user = UserModel(
        username=f"user_{role}_{course_role or 'sys'}_{course_id or 0}",
        password_hash="hashed",
        full_name=f"User {role}",
        role=role,
        is_active=True,
    )
    db.add(user)
    db.flush()
    if course_id is not None and course_role:
        db.add(CourseMemberModel(course_id=course_id, user_id=user.id, course_role=course_role))
    db.commit()
    token = create_access_token(user)
    return {"Authorization": f"Bearer {token}"}


def test_bm01_parse_preview_does_not_persist_and_save_creates_matrices(client: TestClient, db_session: Session, tmp_path: Path):
    src_cid = _setup_course_for_import(db_session, ma="IMP_BM01_SRC")
    assert client.post(f"/api/v1/courses/{src_cid}/matrix/generate").status_code == 201
    bm01_path = generate_bm01_docx(src_cid, db_session, output_path=str(tmp_path / "bm01.docx"))
    bm01_bytes = Path(bm01_path).read_bytes()

    dst_cid = _setup_course_for_import(db_session, ma="IMP_BM01_DST")
    assert db_session.query(MatrixModel).filter_by(course_id=dst_cid).count() == 0

    res = client.post(
        f"/api/v1/courses/{dst_cid}/matrix/parse-bm01",
        files={"file": ("bm01.docx", bm01_bytes, "application/vnd.openxmlformats-officedocument.wordprocessingml.document")},
        data={"sync_bank_if_empty": "true", "use_ai": "false"},
    )
    assert res.status_code == 200
    body = res.json()
    assert body["imported_exam_total"] == 40
    assert body["imported_bank_total"] == 120
    assert body["extraction_mode"] == "deterministic_docx"
    # KHÔNG ghi vào DB trước khi người dùng bấm Lưu
    assert db_session.query(MatrixModel).filter_by(course_id=dst_cid).count() == 0

    # Bây giờ lưu tường minh vào học phần chưa từng có ma trận
    save_res = client.put(
        f"/api/v1/courses/{dst_cid}/matrix/save",
        json={
            "exam_rows": body["exam_matrix"]["rows"],
            "bank_rows": body["bank_matrix"]["rows"],
            "approve": False,
        },
    )
    assert save_res.status_code == 200
    assert db_session.query(MatrixModel).filter_by(course_id=dst_cid).count() == 2


def test_bm02_bm03_bm04_parse_file_roundtrip_without_persisting(client: TestClient, db_session: Session, tmp_path: Path):
    src_cid = _setup_course_for_import(db_session, ma="IMP_ACC_SRC")
    dst_cid = _setup_course_for_import(db_session, ma="IMP_ACC_DST")

    # Seed BM-02, BM-03, BM-04 trên src_cid để xuất file Word chuẩn
    rev = CouncilReviewBM02Model(
        course_id=src_cid,
        reviewer_name="TS. Lê Văn C",
        reviewer_unit="Khoa Toán - Tin",
        reviewer_role_label="Phản biện",
        nhan_xet_2_1="Phù hợp tốt với CLO1 và CLO2.",
        nhan_xet_2_2="Kiến thức chính xác, thuật ngữ rõ ràng.",
        nhan_xet_2_3="Ma trận bao phủ đủ các module.",
        nhan_xet_2_4="Mức Bloom cân đối.",
        nhan_xet_2_5="Đủ dữ liệu sinh đề tương đương.",
        diem_tc1=27.0,
        diem_tc2=26.0,
        diem_tc3=18.0,
        diem_tc4=9.0,
        diem_tc5=8.0,
        tong_diem=88.0,
        noi_dung_chinh_sua="Rà soát câu C1-1-001 để rõ nghĩa hơn.",
        danh_gia_chung="dat_can_chinh_sua",
        ngay_ky="2026-12-20",
        trang_thai="submitted",
    )
    db_session.add(rev)
    db_session.flush()

    mins = CouncilMinutesBM03Model(
        course_id=src_cid,
        thoi_gian_hop="08:30 ngày 20/12/2026",
        dia_diem="Phòng họp A1",
        nhan_xet_6_1="Hội đồng thống nhất cao về mức độ phù hợp CLO.",
        nhan_xet_6_2="Nội dung câu hỏi đảm bảo khoa học.",
        nhan_xet_6_3="Bao phủ đầy đủ ma trận.",
        nhan_xet_6_4="Độ khó phù hợp sinh viên năm 3.",
        nhan_xet_6_5="Có thể sinh nhiều mã đề.",
        diem_tb_tc1=28.0,
        diem_tb_tc2=27.0,
        diem_tb_tc3=17.5,
        diem_tb_tc4=8.5,
        diem_tb_tc5=9.0,
        tong_diem_tb=90.0,
        noi_dung_chinh_sua="Bổ sung giải thích đáp án câu C1-1-001.",
        ket_luan="nghiem_thu_sau_chinh_sua",
        ngay_ky="2026-12-21",
        trang_thai="finalized",
    )
    db_session.add(mins)

    rep = RevisionReportBM04Model(
        course_id=src_cid,
        items=[
            {
                "tt": 1,
                "y_kien_hoi_dong": "Chỉnh sửa diễn đạt câu C1-1-001.",
                "y_kien_giai_trinh": "Đã rà soát và chỉnh sửa rõ nghĩa.",
                "ghi_chu": "BM-02 #1",
            },
            {
                "tt": 2,
                "y_kien_hoi_dong": "Kiểm tra lại điểm câu C2-2-003.",
                "y_kien_giai_trinh": "",
                "ghi_chu": "BM-03",
            },
        ],
        ngay_ky="2026-12-22",
        trang_thai_duyet="draft",
    )
    db_session.add(rep)
    db_session.commit()

    bm02_bytes = Path(generate_bm02_docx(src_cid, rev.id, db_session, str(tmp_path / "bm02.docx"))).read_bytes()
    bm03_bytes = Path(generate_bm03_docx(src_cid, db_session, str(tmp_path / "bm03.docx"))).read_bytes()
    bm04_bytes = Path(generate_bm04_docx(src_cid, db_session, str(tmp_path / "bm04.docx"))).read_bytes()

    mime = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"

    r2 = client.post(
        f"/api/v1/courses/{dst_cid}/acceptance/reviews/parse-file",
        files={"file": ("bm02.docx", bm02_bytes, mime)},
        data={"use_ai": "false"},
    )
    assert r2.status_code == 200
    d2 = r2.json()["data"]
    assert d2["reviewer_name"] == "TS. Lê Văn C"
    assert d2["reviewer_role_label"] == "Phản biện"
    assert d2["diem_tc1"] == 27.0
    assert d2["tong_diem"] == 88.0
    assert d2["danh_gia_chung"] == "dat_can_chinh_sua"
    assert d2["ngay_ky"] == "2026-12-20"
    assert "C1-1-001" in d2["noi_dung_chinh_sua"]
    assert db_session.query(CouncilReviewBM02Model).filter_by(course_id=dst_cid).count() == 0

    r3 = client.post(
        f"/api/v1/courses/{dst_cid}/acceptance/minutes/parse-file",
        files={"file": ("bm03.docx", bm03_bytes, mime)},
        data={"use_ai": "false"},
    )
    assert r3.status_code == 200
    d3 = r3.json()["data"]
    assert d3["dia_diem"] == "Phòng họp A1"
    assert d3["diem_tb_tc3"] == 17.5
    assert d3["tong_diem_tb"] == 90.0
    assert d3["is_manual_override"] is True
    assert d3["ket_luan"] == "nghiem_thu_sau_chinh_sua"
    assert d3["ngay_ky"] == "2026-12-21"
    assert db_session.query(CouncilMinutesBM03Model).filter_by(course_id=dst_cid).count() == 0

    r4 = client.post(
        f"/api/v1/courses/{dst_cid}/acceptance/revision-report/parse-file",
        files={"file": ("bm04.docx", bm04_bytes, mime)},
        data={"use_ai": "false"},
    )
    assert r4.status_code == 200
    d4 = r4.json()["data"]
    assert len(d4["items"]) == 2
    assert d4["items"][0]["related_question_mas"] == ["C1-1-001"]
    assert d4["items"][0]["status"] == "resolved"
    assert d4["items"][1]["status"] == "open"
    assert d4["ngay_ky"] == "2026-12-22"
    assert db_session.query(RevisionReportBM04Model).filter_by(course_id=dst_cid).count() == 0


def test_parse_file_rejects_empty_and_invalid_types(client: TestClient, db_session: Session):
    cid = _setup_course_for_import(db_session, ma="IMP_BAD")
    bad_ext = client.post(
        f"/api/v1/courses/{cid}/acceptance/reviews/parse-file",
        files={"file": ("note.txt", b"hello", "text/plain")},
        data={"use_ai": "false"},
    )
    assert bad_ext.status_code == 400

    empty_doc = client.post(
        f"/api/v1/courses/{cid}/matrix/parse-bm01",
        files={"file": ("empty.docx", b"", "application/vnd.openxmlformats-officedocument.wordprocessingml.document")},
        data={"use_ai": "false"},
    )
    assert empty_doc.status_code == 400


def test_ai_assist_clamps_scores_does_not_persist_and_enforces_rbac(
    client: TestClient, db_session: Session, monkeypatch
):
    cid = _setup_course_for_import(db_session, ma="IMP_AI")
    monkeypatch.setattr("app.services.acceptance.form_importer.resolve_api_key", lambda: "fake-key")

    def fake_gen_json(role, prompt, config):
        return (
            {
                "data": {
                    "reviewer_name": "TS. Lê Văn C",
                    "nhan_xet_2_1": "Nhận xét đã được AI chuẩn hóa văn phong.",
                    "diem_tc1": 99.0,  # vượt biên 30 -> backend phải kẹp về 30
                    "diem_tc2": 25.0,
                    "diem_tc3": 15.0,
                    "diem_tc4": 8.0,
                    "diem_tc5": 7.0,
                },
                "notes": ["Đã chuẩn hóa văn phong mục 2.1"],
            },
            "gemini-helium",
        )

    monkeypatch.setattr("app.services.acceptance.form_importer.generate_json_with_fallback", fake_gen_json)

    res = client.post(
        f"/api/v1/courses/{cid}/acceptance/ai-assist",
        json={
            "form_type": "bm02",
            "current_data": {"reviewer_name": "TS. Lê Văn C"},
            "instruction": "Chuẩn hóa văn phong mục 2.1",
        },
    )
    assert res.status_code == 200
    body = res.json()
    assert body["ai_used"] is True
    assert body["data"]["diem_tc1"] == 30.0
    assert body["data"]["tong_diem"] == 85.0
    assert db_session.query(CouncilReviewBM02Model).filter_by(course_id=cid).count() == 0

    # Kiểm tra RBAC: giảng viên được phép trích xuất BM-02/BM-03, nhưng hội đồng không được gọi ai-assist cho bm04
    gv_headers = _auth_header(db_session, role="giang_vien", course_id=cid, course_role="chu_tri")
    hd_headers = _auth_header(db_session, role="hoi_dong", course_id=cid, course_role="phan_bien")
    orig_overrides = dict(client.app.dependency_overrides)
    from app.core.security import get_current_user

    client.app.dependency_overrides.pop(get_current_user, None)
    try:
        bm02_gv = client.post(
            f"/api/v1/courses/{cid}/acceptance/ai-assist",
            headers=gv_headers,
            json={"form_type": "bm02", "current_data": {}, "instruction": "Chuẩn hóa giúp"},
        )
        assert bm02_gv.status_code == 200

        forbid = client.post(
            f"/api/v1/courses/{cid}/acceptance/ai-assist",
            headers=hd_headers,
            json={"form_type": "bm04", "current_data": {}, "instruction": "Sửa giúp"},
        )
        assert forbid.status_code == 403
    finally:
        client.app.dependency_overrides.clear()
        client.app.dependency_overrides.update(orig_overrides)


def test_get_exam_policy_clamps_legacy_tu_luan_over_20(client: TestClient, db_session: Session):
    """Dữ liệu cũ có tu_luan.so_cau_moi_de = 50 không được gây 500 trên GET /exam-policy."""
    course = CourseModel(
        ma_hoc_phan="LEG_TL_50",
        ten_hoc_phan="Học phần Legacy Tự luận 50",
        so_tin_chi=3,
        doi_tuong="Đại học chính quy",
    )
    db_session.add(course)
    db_session.flush()
    db_session.add(
        ExamConfigModel(
            course_id=course.id,
            hinh_thuc="tu_luan",
            thoi_gian_lam_bai_phut=60,
            thang_diem=10.0,
            tu_luan={"so_cau_moi_de": 50, "diem_moi_cau": 2.0},
            quy_mo_ngan_hang={"trac_nghiem": 0, "tu_luan": 150, "van_dap": 0},
            is_confirmed=0,
        )
    )
    db_session.commit()

    res = client.get(f"/api/v1/courses/{course.id}/exam-policy")
    assert res.status_code == 200
    body = res.json()
    assert body["tu_luan"]["so_cau_moi_de"] == 20
    assert any("50" in w for w in body["warnings"])


def test_sync_exam_config_switches_tu_luan_to_trac_nghiem_when_exam_total_over_20(
    client: TestClient, db_session: Session
):
    """Khi nhập BM-01 có 50 câu/đề lên học phần mặc định tu_luan, phải tự chuyển sang trac_nghiem."""
    from app.schemas.matrix import Matrix, MatrixType
    from app.services.matrix.bm01_importer import _sync_exam_config_from_matrices

    course = CourseModel(
        ma_hoc_phan="SYNC_TL_50",
        ten_hoc_phan="Học phần Sync 50",
        so_tin_chi=3,
        doi_tuong="Đại học chính quy",
    )
    db_session.add(course)
    db_session.flush()
    db_session.add(
        ExamConfigModel(
            course_id=course.id,
            hinh_thuc="tu_luan",
            thoi_gian_lam_bai_phut=60,
            thang_diem=10.0,
            tu_luan={"so_cau_moi_de": 5, "diem_moi_cau": 2.0},
            quy_mo_ngan_hang={"trac_nghiem": 0, "tu_luan": 30, "van_dap": 0},
            is_confirmed=0,
        )
    )
    db_session.commit()

    _sync_exam_config_from_matrices(
        course_id=course.id,
        exam_matrix=Matrix(matrix_type=MatrixType.EXAM_MATRIX, tong_cau=50, rows=[]),
        bank_matrix=Matrix(matrix_type=MatrixType.BANK_MATRIX, tong_cau=150, rows=[]),
        db=db_session,
    )
    db_session.commit()

    res = client.get(f"/api/v1/courses/{course.id}/exam-policy")
    assert res.status_code == 200
    body = res.json()
    assert body["hinh_thuc"] == "trac_nghiem"
    assert body["trac_nghiem"]["so_cau_moi_de"] == 50
    assert body["tu_luan"] is None
    assert body["quy_mo_ngan_hang"]["trac_nghiem"] == 150
