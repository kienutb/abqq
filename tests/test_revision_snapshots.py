"""Tests for BM-02/BM-03 lecturer upload access and post-review revision snapshots."""

from pathlib import Path
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.core.security import create_access_token, get_current_user
from app.models.acceptance import CouncilMinutesBM03Model, CouncilReviewBM02Model, RevisionSnapshotModel
from app.models.course import CourseModel, SyllabusModel
from app.models.matrix import ExamConfigModel, MatrixModel, ModuleModel
from app.models.question import QuestionModel
from app.models.user import CourseMemberModel, UserModel
from app.services.acceptance.revision_snapshots import ensure_pre_revision_baseline
from app.services.export.acceptance_exporter import generate_bm02_docx, generate_bm03_docx


def _create_user_headers(db: Session, username: str, role: str, course_id: int, course_role: str) -> dict:
    user = db.query(UserModel).filter_by(username=username).first()
    if not user:
        user = UserModel(
            username=username,
            full_name=f"User {username}",
            email=f"{username}@example.com",
            password_hash="hashed",
            role=role,
            is_active=True,
        )
        db.add(user)
        db.flush()
    if not db.query(CourseMemberModel).filter_by(course_id=course_id, user_id=user.id).first():
        db.add(CourseMemberModel(course_id=course_id, user_id=user.id, course_role=course_role))
        db.flush()
    db.commit()
    token = create_access_token(user)
    return {"Authorization": f"Bearer {token}"}


def _seed_course_with_question(db: Session, ma: str = "REV_TEST_01") -> int:
    course = CourseModel(
        ma_hoc_phan=ma,
        ten_hoc_phan="Học phần kiểm thử chỉnh sửa sau nghiệm thu",
        so_tin_chi=3,
        doi_tuong="Đại học chính quy",
    )
    db.add(course)
    db.flush()
    db.add(
        SyllabusModel(
            course_id=course.id,
            clos=[{"id": "CLO1", "mo_ta": "Trình bày khái niệm cơ bản."}],
            is_confirmed=1,
        )
    )
    db.add(
        ModuleModel(
            course_id=course.id,
            module_code="M1",
            ten="Chương 1",
            so_tiet=15,
            clo_ids=["CLO1"],
            ma_kien_thuc="C1",
        )
    )
    db.add(
        ExamConfigModel(
            course_id=course.id,
            hinh_thuc="trac_nghiem",
            thoi_gian_lam_bai_phut=60,
            thang_diem=10,
            trac_nghiem={"so_cau_moi_de": 20, "diem_moi_cau": 0.5, "so_phuong_an": 4},
            quy_mo_ngan_hang={"tong_so_cau": 40, "trac_nghiem": 40, "tu_luan": 0, "van_dap": 0},
            is_confirmed=1,
        )
    )
    db.add(
        MatrixModel(
            course_id=course.id,
            matrix_type="exam_matrix",
            tong_cau=20,
            ti_le_tong=100.0,
            rows=[{"module_id": "M1", "bloom": {"nho": 10, "hieu": 10}}],
            tong_cot={"nho": 10, "hieu": 10, "tong": 20},
            status="approved",
        )
    )
    db.add(
        MatrixModel(
            course_id=course.id,
            matrix_type="bank_matrix",
            tong_cau=40,
            ti_le_tong=100.0,
            rows=[{"module_id": "M1", "bloom": {"nho": 20, "hieu": 20}}],
            tong_cot={"nho": 20, "hieu": 20, "tong": 40},
            status="approved",
        )
    )
    db.add(
        QuestionModel(
            course_id=course.id,
            ma="C1-1-001",
            module_id="M1",
            clo_ids=["CLO1"],
            bloom="nho",
            loai="trac_nghiem",
            noi_dung="Câu hỏi gốc trước chỉnh sửa?",
            phuong_an=["A. Gốc 1", "B. Gốc 2", "C. Gốc 3", "D. Gốc 4"],
            dap_an_dung="A",
            giai_thich="Giải thích gốc.",
            status="approved",
            is_locked=False,
        )
    )
    db.commit()
    return course.id


def test_lecturer_can_parse_and_draft_bm02_bm03_but_cannot_finalize_or_approve(
    client: TestClient, db_session: Session, tmp_path: Path
):
    src_cid = _seed_course_with_question(db_session, ma="REV_SRC")
    dst_cid = _seed_course_with_question(db_session, ma="REV_DST")

    # Tạo tệp BM-02 và BM-03 mẫu từ src_cid
    rev = CouncilReviewBM02Model(
        course_id=src_cid,
        reviewer_name="PGS.TS. Nguyễn Văn X",
        reviewer_role_label="Phản biện",
        diem_tc1=25.0,
        diem_tc2=24.0,
        diem_tc3=16.0,
        diem_tc4=8.0,
        diem_tc5=8.0,
        tong_diem=81.0,
        noi_dung_chinh_sua="Sửa câu C1-1-001 cho rõ nghĩa hơn.",
        danh_gia_chung="dat_can_chinh_sua",
        trang_thai="submitted",
    )
    db_session.add(rev)
    db_session.add(
        CouncilMinutesBM03Model(
            course_id=src_cid,
            dia_diem="Phòng A1",
            diem_tb_tc1=25.0,
            diem_tb_tc2=24.0,
            diem_tb_tc3=16.0,
            diem_tb_tc4=8.0,
            diem_tb_tc5=8.0,
            tong_diem_tb=81.0,
            source_review_count=1,
            ket_luan="nghiem_thu_sau_chinh_sua",
            trang_thai="draft",
        )
    )
    db_session.commit()

    bm02_bytes = Path(generate_bm02_docx(src_cid, rev.id, db_session, str(tmp_path / "bm02.docx"))).read_bytes()
    bm03_bytes = Path(generate_bm03_docx(src_cid, db_session, str(tmp_path / "bm03.docx"))).read_bytes()

    gv_headers = _create_user_headers(db_session, "gv_upload_test", "giang_vien", dst_cid, "chu_tri")
    orig_overrides = dict(client.app.dependency_overrides)
    client.app.dependency_overrides.pop(get_current_user, None)
    try:
        # 1. Giảng viên trích xuất BM-02 & lưu + nộp phiếu của chính mình
        p_bm02 = client.post(
            f"/api/v1/courses/{dst_cid}/acceptance/reviews/parse-file",
            headers=gv_headers,
            files={"file": ("bm02.docx", bm02_bytes, "application/vnd.openxmlformats-officedocument.wordprocessingml.document")},
            data={"use_ai": "false"},
        )
        assert p_bm02.status_code == 200

        c_bm02 = client.post(
            f"/api/v1/courses/{dst_cid}/acceptance/reviews",
            headers=gv_headers,
            json={
                "reviewer_name": "PGS.TS. Nguyễn Văn X",
                "reviewer_role_label": "Phản biện",
                "diem_tc1": 25,
                "diem_tc2": 24,
                "diem_tc3": 16,
                "diem_tc4": 8,
                "diem_tc5": 8,
                "noi_dung_chinh_sua": "Sửa câu C1-1-001 cho rõ nghĩa hơn.",
                "danh_gia_chung": "dat_can_chinh_sua",
            },
        )
        assert c_bm02.status_code == 201
        rid = c_bm02.json()["id"]
        assert client.post(f"/api/v1/courses/{dst_cid}/acceptance/reviews/{rid}/submit", headers=gv_headers).status_code == 200

        # 2. Giảng viên trích xuất BM-03 & lưu nháp
        p_bm03 = client.post(
            f"/api/v1/courses/{dst_cid}/acceptance/minutes/parse-file",
            headers=gv_headers,
            files={"file": ("bm03.docx", bm03_bytes, "application/vnd.openxmlformats-officedocument.wordprocessingml.document")},
            data={"use_ai": "false"},
        )
        assert p_bm03.status_code == 200

        u_bm03 = client.put(
            f"/api/v1/courses/{dst_cid}/acceptance/minutes",
            headers=gv_headers,
            json={
                "diem_tb_tc1": 25,
                "diem_tb_tc2": 24,
                "diem_tb_tc3": 16,
                "diem_tb_tc4": 8,
                "diem_tb_tc5": 8,
                "is_manual_override": True,
                "override_reason": "Nhập từ biên bản họp giấy",
                "noi_dung_chinh_sua": "Hoàn thiện câu C1-1-001.",
                "ket_luan": "nghiem_thu_sau_chinh_sua",
            },
        )
        assert u_bm03.status_code == 200

        # 3. Giảng viên KHÔNG được chốt BM-03 hay duyệt BM-04
        assert client.post(f"/api/v1/courses/{dst_cid}/acceptance/minutes/finalize", headers=gv_headers).status_code == 403
        assert client.post(f"/api/v1/courses/{dst_cid}/acceptance/revision-report/init-from-reviews", headers=gv_headers).status_code == 200
        assert client.post(f"/api/v1/courses/{dst_cid}/acceptance/revision-report/approve", headers=gv_headers).status_code == 403
    finally:
        client.app.dependency_overrides.clear()
        client.app.dependency_overrides.update(orig_overrides)


def test_revision_snapshots_preserve_baseline_track_diff_and_restore(
    client: TestClient, db_session: Session
):
    cid = _seed_course_with_question(db_session, ma="REV_SNAP")

    # 1. Tự động chốt baseline khi khởi tạo BM-04
    init_res = client.post(f"/api/v1/courses/{cid}/acceptance/revision-report/init-from-reviews")
    assert init_res.status_code == 200

    ov1 = client.get(f"/api/v1/courses/{cid}/acceptance/snapshots")
    assert ov1.status_code == 200
    pre = ov1.json()["pre_revision"]
    assert pre is not None
    assert pre["snapshot_type"] == "pre_revision"
    assert pre["counts"]["total_questions"] == 1
    assert ov1.json()["live_diff"]["has_changes"] is False

    # 2. Gọi lại ensure_pre_revision_baseline không ghi đè bản gốc sau khi đã chỉnh sửa dữ liệu
    q = db_session.query(QuestionModel).filter_by(course_id=cid, ma="C1-1-001").first()
    q.noi_dung = "Câu hỏi đã chỉnh sửa sau nghiệm thu?"
    q.dap_an_dung = "B"
    q.giai_thich = "Giải thích mới."
    mat = db_session.query(MatrixModel).filter_by(course_id=cid, matrix_type="exam_matrix").first()
    mat.rows = [{"module_id": "M1", "bloom": {"nho": 12, "hieu": 8}}]
    db_session.commit()

    same_baseline = ensure_pre_revision_baseline(cid, "tester", db_session)
    assert same_baseline.id == pre["id"]
    assert same_baseline.snapshot_data["questions"][0]["noi_dung"] == "Câu hỏi gốc trước chỉnh sửa?"

    # 3. Diff trực tiếp phát hiện chính xác câu hỏi và ô ma trận thay đổi
    ov2 = client.get(f"/api/v1/courses/{cid}/acceptance/snapshots")
    diff = ov2.json()["live_diff"]
    assert diff["has_changes"] is True
    assert diff["stats"]["modified_count"] == 1
    assert diff["stats"]["matrix_change_count"] == 2
    q_changes = {c["field"]: c for c in diff["questions_modified"][0]["changes"]}
    assert q_changes["noi_dung"]["before"] == "Câu hỏi gốc trước chỉnh sửa?"
    assert q_changes["noi_dung"]["after"] == "Câu hỏi đã chỉnh sửa sau nghiệm thu?"
    assert q_changes["dap_an_dung"]["before"] == "A"
    assert q_changes["dap_an_dung"]["after"] == "B"

    # 4. Lưu đợt chỉnh sửa #1
    cp_res = client.post(
        f"/api/v1/courses/{cid}/acceptance/snapshots/checkpoint",
        json={"label": "Đợt sửa 1", "summary": "Chỉnh câu C1-1-001 và ma trận đề"},
    )
    assert cp_res.status_code == 201
    cp = cp_res.json()
    assert cp["revision_number"] == 1
    assert cp["diff_summary"]["modified_count"] == 1

    # Kiểm tra thêm câu hỏi mới sau khi lưu đợt 1 rồi khôi phục về pre_revision
    db_session.add(
        QuestionModel(
            course_id=cid,
            ma="C1-2-001",
            module_id="M1",
            clo_ids=["CLO1"],
            bloom="hieu",
            loai="trac_nghiem",
            noi_dung="Câu hỏi mới thêm sau nghiệm thu",
            phuong_an=["A", "B", "C", "D"],
            dap_an_dung="C",
            status="draft",
        )
    )
    db_session.commit()

    # 5. Khôi phục về bản dữ liệu trước chỉnh sửa
    restore = client.post(f"/api/v1/courses/{cid}/acceptance/snapshots/{pre['id']}/restore")
    assert restore.status_code == 200
    rbody = restore.json()
    assert rbody["restored_snapshot_id"] == pre["id"]
    assert rbody["safety_snapshot_id"] is not None

    db_session.expire_all()
    restored_q = db_session.query(QuestionModel).filter_by(course_id=cid, ma="C1-1-001").first()
    assert restored_q.noi_dung == "Câu hỏi gốc trước chỉnh sửa?"
    assert restored_q.dap_an_dung == "A"
    added_q = db_session.query(QuestionModel).filter_by(course_id=cid, ma="C1-2-001").first()
    assert added_q.status == "archived"  # không xóa vật lý câu hỏi

    restored_mat = db_session.query(MatrixModel).filter_by(course_id=cid, matrix_type="exam_matrix").first()
    assert restored_mat.rows[0]["bloom"]["nho"] == 10

    # Bản lưu trước chỉnh sửa vẫn tồn tại cùng 2 checkpoint (đợt 1 + sao lưu tự động)
    snaps = db_session.query(RevisionSnapshotModel).filter_by(course_id=cid).all()
    assert len(snaps) == 3

    # Kiểm tra API tải chi tiết JSON của bản gốc
    detail = client.get(f"/api/v1/courses/{cid}/acceptance/snapshots/{pre['id']}")
    assert detail.status_code == 200
    assert detail.json()["snapshot_data"]["questions"][0]["noi_dung"] == "Câu hỏi gốc trước chỉnh sửa?"


def test_revision_questions_auto_manual_ai_suggest_and_edit_baseline(
    client: TestClient, db_session: Session, monkeypatch
):
    cid = _seed_course_with_question(db_session, ma="REV_QLIST")
    # Thêm 1 câu thứ 2 không được nhắc trong góp ý Hội đồng
    db_session.add(
        QuestionModel(
            course_id=cid,
            ma="C1-2-001",
            module_id="M1",
            clo_ids=["CLO1"],
            bloom="hieu",
            loai="trac_nghiem",
            noi_dung="Câu hỏi thứ 2 trong ngân hàng?",
            phuong_an=[
                {"key": "A", "text": "PA 1"},
                {"key": "B", "text": "PA 2"},
                {"key": "C", "text": "PA 3"},
                {"key": "D", "text": "PA 4"},
            ],
            dap_an_dung="B",
            status="approved",
            is_locked=False,
        )
    )
    # Góp ý BM-02 nhắc đích danh C1-1-001
    db_session.add(
        CouncilReviewBM02Model(
            course_id=cid,
            reviewer_name="TS. Trần Văn Y",
            reviewer_role_label="Phản biện",
            diem_tc1=25.0,
            diem_tc2=25.0,
            diem_tc3=15.0,
            diem_tc4=8.0,
            diem_tc5=8.0,
            tong_diem=81.0,
            noi_dung_chinh_sua="Cần diễn đạt lại câu C1-1-001 cho rõ ràng hơn.",
            danh_gia_chung="dat_can_chinh_sua",
            trang_thai="draft",
        )
    )
    db_session.commit()

    # 1. Tự động gom câu C1-1-001 từ BM-02
    r_list = client.get(f"/api/v1/courses/{cid}/acceptance/revision-questions")
    assert r_list.status_code == 200
    items = r_list.json()["items"]
    assert [it["ma"] for it in items] == ["C1-1-001"]
    assert any("BM-02" in s for s in items[0]["sources"])
    assert items[0]["has_changed_vs_baseline"] is False

    # 2. Thêm thủ công câu C1-2-001 với lý do
    r_add = client.post(
        f"/api/v1/courses/{cid}/acceptance/revision-questions",
        json={"question_mas": ["C1-2-001"], "reason": "Cần bổ sung giải thích đáp án"},
    )
    assert r_add.status_code == 201
    added_map = {it["ma"]: it for it in r_add.json()["items"]}
    assert set(added_map.keys()) == {"C1-1-001", "C1-2-001"}
    assert added_map["C1-2-001"]["is_manual"] is True
    assert added_map["C1-2-001"]["manual_reason"] == "Cần bổ sung giải thích đáp án"

    # 3. AI gợi ý chỉnh sửa C1-1-001 KHÔNG tự ghi CSDL
    monkeypatch.setattr("app.services.acceptance.revision_questions.resolve_api_key", lambda: "fake-key")

    def fake_gen_json(role, prompt, config):
        return (
            {
                "suggested": {
                    "noi_dung": "Câu hỏi C1-1-001 đã được AI viết lại rõ ràng?",
                    "phuong_an": [
                        {"key": "A", "text": "PA A mới"},
                        {"key": "B", "text": "PA B mới"},
                        {"key": "C", "text": "PA C mới"},
                        {"key": "D", "text": "PA D mới"},
                    ],
                    "dap_an_dung": "b",
                    "giai_thich": "Giải thích mới từ AI.",
                    "bloom": "nho",
                    "clo_ids": ["CLO1"],
                },
                "notes": ["Đã chuẩn hóa diễn đạt câu hỏi theo góp ý."],
            },
            "gemini-helium",
        )

    monkeypatch.setattr("app.services.acceptance.revision_questions.generate_json_with_fallback", fake_gen_json)
    r_ai = client.post(
        f"/api/v1/courses/{cid}/acceptance/revision-questions/C1-1-001/ai-suggest",
        json={
            "instruction": "Diễn đạt lại rõ nghĩa hơn",
            "council_comments": ["Cần diễn đạt lại câu C1-1-001"],
        },
    )
    assert r_ai.status_code == 200
    sug = r_ai.json()["suggested"]
    assert sug["dap_an_dung"] == "B"
    assert sug["noi_dung"] == "Câu hỏi C1-1-001 đã được AI viết lại rõ ràng?"
    # Chưa ghi vào CSDL
    db_q = db_session.query(QuestionModel).filter_by(course_id=cid, ma="C1-1-001").first()
    assert db_q.noi_dung == "Câu hỏi gốc trước chỉnh sửa?"

    # 4. Khi lưu chỉnh sửa câu C1-1-001 qua PUT /bank/questions -> tự chốt pre_revision và đánh dấu đã sửa
    r_put = client.put(
        f"/api/v1/courses/{cid}/bank/questions/C1-1-001",
        json={
            "noi_dung": sug["noi_dung"],
            "phuong_an": sug["phuong_an"],
            "dap_an_dung": sug["dap_an_dung"],
            "giai_thich": sug["giai_thich"],
        },
    )
    assert r_put.status_code == 200

    r_after = client.get(f"/api/v1/courses/{cid}/acceptance/revision-questions")
    after_map = {it["ma"]: it for it in r_after.json()["items"]}
    assert after_map["C1-1-001"]["has_changed_vs_baseline"] is True
    assert after_map["C1-1-001"]["noi_dung"] == "Câu hỏi C1-1-001 đã được AI viết lại rõ ràng?"
    assert after_map["C1-1-001"]["baseline_question"]["noi_dung"] == "Câu hỏi gốc trước chỉnh sửa?"
    assert r_after.json()["modified_count"] == 1

    # 5. Bỏ câu tự chọn C1-2-001 khỏi DS -> vẫn còn nguyên trong bảng questions
    r_del = client.delete(f"/api/v1/courses/{cid}/acceptance/revision-questions/C1-2-001")
    assert r_del.status_code == 200
    assert [it["ma"] for it in r_del.json()["items"]] == ["C1-1-001"]
    assert db_session.query(QuestionModel).filter_by(course_id=cid, ma="C1-2-001").first() is not None


def test_unlock_revision_question_rbac_and_baseline(client: TestClient, db_session: Session):
    cid_with_acc = _seed_course_with_question(db_session, ma="ULK_ACC")
    cid_no_acc = _seed_course_with_question(db_session, ma="ULK_NOACC")

    q1 = db_session.query(QuestionModel).filter_by(course_id=cid_with_acc, ma="C1-1-001").first()
    q1.is_locked = True
    q2 = db_session.query(QuestionModel).filter_by(course_id=cid_no_acc, ma="C1-1-001").first()
    q2.is_locked = True
    db_session.add(
        CouncilReviewBM02Model(
            course_id=cid_with_acc,
            reviewer_name="TS. Phản biện",
            reviewer_role_label="Phản biện",
            diem_tc1=25.0,
            diem_tc2=25.0,
            diem_tc3=15.0,
            diem_tc4=8.0,
            diem_tc5=8.0,
            tong_diem=81.0,
            noi_dung_chinh_sua="Chỉnh câu C1-1-001.",
            danh_gia_chung="dat_can_chinh_sua",
            trang_thai="draft",
        )
    )
    db_session.commit()

    gv_headers_acc = _create_user_headers(db_session, "gv_ulk_1", "giang_vien", cid_with_acc, "chu_tri")
    gv_headers_no = _create_user_headers(db_session, "gv_ulk_2", "giang_vien", cid_no_acc, "chu_tri")

    orig_overrides = dict(client.app.dependency_overrides)
    client.app.dependency_overrides.pop(get_current_user, None)
    try:
        # Chưa có hồ sơ nghiệm thu -> giảng viên không được mở khóa qua endpoint chỉnh sửa
        forbid = client.post(
            f"/api/v1/courses/{cid_no_acc}/acceptance/revision-questions/C1-1-001/unlock",
            headers=gv_headers_no,
            json={"reason": "Thử mở khóa khi chưa nghiệm thu"},
        )
        assert forbid.status_code == 403

        # Đã có góp ý BM-02 nhắc đúng câu -> giảng viên được mở khóa và tự động chốt baseline
        ok = client.post(
            f"/api/v1/courses/{cid_with_acc}/acceptance/revision-questions/C1-1-001/unlock",
            headers=gv_headers_acc,
            json={"reason": "Mở khóa để chỉnh sửa theo góp ý phản biện"},
        )
        assert ok.status_code == 200
        assert ok.json()["is_locked"] is False

        db_session.expire_all()
        assert db_session.query(QuestionModel).filter_by(course_id=cid_with_acc, ma="C1-1-001").first().is_locked is False
        assert db_session.query(RevisionSnapshotModel).filter_by(course_id=cid_with_acc, snapshot_type="pre_revision").first() is not None
    finally:
        client.app.dependency_overrides.clear()
        client.app.dependency_overrides.update(orig_overrides)
