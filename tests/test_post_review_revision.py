"""Tests for closed-loop post-review revision workflow: BM-02/BM-03 -> BM-04 <-> EditProposal & Undo."""

import io
import pytest
from types import SimpleNamespace
import docx
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.models.course import CourseModel, SyllabusModel
from app.models.matrix import ExamConfigModel, ModuleModel
from app.models.question import QuestionModel
from app.models.user import UserModel
from app.schemas.critic import BloomEvaluation, SubCriterionResult
from app.services.critic.bloom_evaluator import BloomEvaluator
from app.services.critic.solver import IndependentSolver


def _mock_passing_critic(monkeypatch) -> None:
    async def fake_solve(self, question):
        return SubCriterionResult(pass_=True, ly_do="Mock solver OK")

    async def fake_eval(self, question):
        return BloomEvaluation(pass_=True, bloom_du_doan=question.bloom.lower(), ly_do="Mock bloom OK")

    async def fake_eval_batch(self, questions, batch_size=8):
        return {
            q.id: BloomEvaluation(pass_=True, bloom_du_doan=q.bloom.lower(), ly_do="Mock bloom OK")
            for q in questions
        }

    monkeypatch.setattr(IndependentSolver, "solve_and_verify", fake_solve)
    monkeypatch.setattr(BloomEvaluator, "evaluate", fake_eval)
    monkeypatch.setattr(BloomEvaluator, "evaluate_batch", fake_eval_batch)


def _seed_course_with_question(db: Session, ma: str = "REV_401") -> int:
    course = CourseModel(ma_hoc_phan=ma, ten_hoc_phan="Kiểm thử Quy trình Nghiệm thu", so_tin_chi=3)
    db.add(course)
    db.flush()
    db.add(ModuleModel(course_id=course.id, module_code="M1", ten="Chương 1", so_tiet=15, clo_ids=["CLO1"], ma_kien_thuc="C1"))
    db.add(
        SyllabusModel(
            course_id=course.id,
            hinh_thuc_thi="Trắc nghiệm",
            thoi_gian_thi_phut=60,
            clos=[{"id": "CLO1", "noi_dung": "Hiểu nguyên lý hệ thống"}],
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
            quy_mo_ngan_hang={"trac_nghiem": 150, "tu_luan": 0, "van_dap": 0},
            is_confirmed=1,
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
            noi_dung="Khái niệm ban đầu của tiến trình là gì?",
            phuong_an=[
                {"key": "A", "text": "Chương trình đang thực thi"},
                {"key": "B", "text": "Tệp thực thi trên đĩa"},
                {"key": "C", "text": "Bộ nhớ ảo"},
                {"key": "D", "text": "Thanh ghi CPU"},
            ],
            dap_an_dung="A",
            giai_thich="Giải thích cũ",
            status="approved",
            is_locked=False,
        )
    )
    db.commit()
    return course.id


def test_bm04_non_destructive_merge_extracts_codes_and_preserves_explanations(
    admin_client: TestClient,
    gv_client: TestClient,
    hd_client: TestClient,
    gv_user: UserModel,
    hd_user: UserModel,
    assign_course_role,
    db_session: Session,
):
    """Khởi tạo lại BM-04 tự trích mã câu hỏi và KHÔNG ghi đè mất giải trình giảng viên đã nhập."""
    cid = _seed_course_with_question(db_session, ma="REV_MERGE")
    assign_course_role(cid, gv_user, "chu_tri")
    assign_course_role(cid, hd_user, "phan_bien")

    # 1. Hội đồng nộp BM-02 có nhắc rõ mã câu hỏi C1-1-001
    r1 = hd_client.post(
        f"/api/v1/courses/{cid}/acceptance/reviews",
        json={
            "reviewer_name": "PGS.TS. Phản Biện",
            "reviewer_role_label": "Phản biện",
            "diem_tc1": 27, "diem_tc2": 27, "diem_tc3": 18, "diem_tc4": 9, "diem_tc5": 9,
            "noi_dung_chinh_sua": "Làm rõ thân câu và giải thích của câu C1-1-001",
            "danh_gia_chung": "dat_can_chinh_sua",
        },
    )
    assert r1.status_code == 201
    assert hd_client.post(f"/api/v1/courses/{cid}/acceptance/reviews/{r1.json()['id']}/submit").status_code == 200

    # 2. Khởi tạo BM-04 lần 1 -> tự trích C1-1-001
    init1 = gv_client.post(f"/api/v1/courses/{cid}/acceptance/revision-report/init-from-reviews")
    assert init1.status_code == 200
    items1 = init1.json()["items"]
    assert len(items1) == 1
    assert items1[0]["related_question_mas"] == ["C1-1-001"]
    assert items1[0]["status"] == "open"

    # 3. Giảng viên nhập giải trình cho dòng 1 và thêm 1 dòng thủ công
    upd = gv_client.put(
        f"/api/v1/courses/{cid}/acceptance/revision-report",
        json={
            "items": [
                {
                    "tt": 1,
                    "y_kien_hoi_dong": items1[0]["y_kien_hoi_dong"],
                    "y_kien_giai_trinh": "Đã chỉnh sửa câu C1-1-001 rõ nghĩa hơn.",
                    "ghi_chu": "Đã xong vòng 1",
                },
                {
                    "tt": 2,
                    "y_kien_hoi_dong": "Rà soát chính tả mục lục tài liệu",
                    "y_kien_giai_trinh": "Đã chuẩn hóa font Times New Roman",
                    "ghi_chu": "Bổ sung thủ công",
                },
            ]
        },
    )
    assert upd.status_code == 200
    assert upd.json()["items"][0]["status"] == "resolved"

    # 4. Hội đồng thêm 1 phiếu BM-02 thứ 2 và nộp -> bấm khởi tạo lại BM-04 lần 2
    r2 = admin_client.post(
        f"/api/v1/courses/{cid}/acceptance/reviews",
        json={
            "reviewer_name": "TS. Ủy Viên",
            "reviewer_role_label": "Ủy viên",
            "diem_tc1": 28, "diem_tc2": 28, "diem_tc3": 18, "diem_tc4": 9, "diem_tc5": 9,
            "noi_dung_chinh_sua": "Bổ sung ví dụ minh họa ở Chương 1",
            "danh_gia_chung": "dat_can_chinh_sua",
        },
    )
    assert admin_client.post(f"/api/v1/courses/{cid}/acceptance/reviews/{r2.json()['id']}/submit").status_code == 200

    init2 = gv_client.post(f"/api/v1/courses/{cid}/acceptance/revision-report/init-from-reviews")
    assert init2.status_code == 200
    items2 = init2.json()["items"]
    assert len(items2) == 3
    by_text = {it["y_kien_hoi_dong"]: it for it in items2}
    # Giải trình cũ và dòng thủ công phải được bảo toàn 100%!
    assert by_text[items1[0]["y_kien_hoi_dong"]]["y_kien_giai_trinh"] == "Đã chỉnh sửa câu C1-1-001 rõ nghĩa hơn."
    assert by_text[items1[0]["y_kien_hoi_dong"]]["status"] == "resolved"
    assert by_text["Rà soát chính tả mục lục tài liệu"]["y_kien_giai_trinh"] == "Đã chuẩn hóa font Times New Roman"
    assert by_text["[Ủy viên - TS. Ủy Viên] Bổ sung ví dụ minh họa ở Chương 1"]["status"] == "open"


@pytest.mark.parametrize("via_chat", [False, True], ids=["dry-run", "langgraph"])
def test_apply_and_undo_proposal_auto_updates_bm04_and_enforces_rbac_idor(
    via_chat,
    tmp_path,
    admin_client: TestClient,
    gv_client: TestClient,
    hd_client: TestClient,
    gv_user: UserModel,
    hd_user: UserModel,
    assign_course_role,
    db_session: Session,
    monkeypatch,
):
    """Áp dụng proposal kèm revision_item_tt tự điền giải trình BM-04; undo tự mở lại; chặn IDOR & RBAC."""
    _mock_passing_critic(monkeypatch)
    cid_a = _seed_course_with_question(db_session, ma="REV_LINK_A")
    cid_b = _seed_course_with_question(db_session, ma="REV_LINK_B")
    assign_course_role(cid_a, gv_user, "chu_tri")
    assign_course_role(cid_a, hd_user, "chu_tich")
    assign_course_role(cid_b, gv_user, "chu_tri")

    # Tạo góp ý BM-02 -> khởi tạo BM-04 trên cid_a
    r1 = hd_client.post(
        f"/api/v1/courses/{cid_a}/acceptance/reviews",
        json={
            "reviewer_name": "PGS.TS. Chủ Tịch",
            "reviewer_role_label": "Chủ tịch",
            "diem_tc1": 27, "diem_tc2": 28, "diem_tc3": 18, "diem_tc4": 9, "diem_tc5": 9,
            "noi_dung_chinh_sua": "Bổ sung giải thích chi tiết cho câu C1-1-001\nKiểm tra cách diễn đạt của mục tiêu",
            "danh_gia_chung": "dat_can_chinh_sua",
        },
    )
    assert hd_client.post(f"/api/v1/courses/{cid_a}/acceptance/reviews/{r1.json()['id']}/submit").status_code == 200
    assert gv_client.post(f"/api/v1/courses/{cid_a}/acceptance/revision-report/init-from-reviews").status_code == 200

    report_url = f"/api/v1/courses/{cid_a}/acceptance/revision-report"
    before = gv_client.get(report_url).json()["items"]
    assert [(it["tt"], it["status"]) for it in before] == [(1, "open"), (2, "open")]

    args = {"question_ma": "C1-1-001", "giai_thich": "Giải thích chi tiết chuẩn giáo trình."}
    message = "Sửa giải thích câu C1-1-001 theo góp ý Hội đồng"
    if via_chat:
        monkeypatch.setenv("DATA_DIR", str(tmp_path))
        monkeypatch.setenv("GEMINI_API_KEY", "mock")
        calls = [SimpleNamespace(name="update_question", args=args)]

        async def fake_gen(**kwargs):
            response = SimpleNamespace(function_calls=calls.copy(), candidates=None, text="Đã lập đề xuất.")
            calls.clear()
            return response, "mock"

        monkeypatch.setattr("app.services.agent.llm_helper.generate_content_with_fallback_async", fake_gen)
        chat = gv_client.post(f"/api/v1/courses/{cid_a}/agent/bank/chat", json={"message": message})
        assert chat.status_code == 200 and chat.json()["type"] == "proposal"
        prop_id = chat.json()["proposal"]["id"]
    else:
        dry = gv_client.post(
            f"/api/v1/courses/{cid_a}/proposals/dry-run",
            json={"lenh_goc": message, "thao_tac": [{"tool": "update_question", "args": args}]},
        )
        assert dry.status_code == 201
        prop_id = dry.json()["id"]

    # A stale BM-04 item must not leave a partially applied edit.
    from app.models.proposal import AuditLogModel, EditProposalModel

    def saved_state():
        db_session.expire_all()
        return (
            db_session.get(CourseModel, cid_a).bank_version,
            db_session.query(QuestionModel).filter_by(course_id=cid_a, ma="C1-1-001").one().giai_thich,
            db_session.get(EditProposalModel, prop_id).trang_thai,
            db_session.query(AuditLogModel).filter_by(course_id=cid_a, action="apply_proposal").count(),
            gv_client.get(report_url).json()["items"],
        )

    original = saved_state()
    for _ in range(2):
        stale = gv_client.post(
            f"/api/v1/courses/{cid_a}/proposals/{prop_id}/apply",
            json={"revision_item_tt": 999},
        )
        assert stale.status_code == 404
        assert saved_state() == original

    app_res = gv_client.post(
        f"/api/v1/courses/{cid_a}/proposals/{prop_id}/apply",
        json={"confirm_large_batch": False, "revision_item_tt": 1},
    )
    assert app_res.status_code == 200 and app_res.json()["trang_thai"] == "applied"

    applied = saved_state()
    assert applied[0] == original[0] + 1
    assert applied[1] == args["giai_thich"]
    assert applied[3] == original[3] + 1

    # Kiểm tra BM-04 tự động chuyển resolved, gắn linked_proposal_ids và điền giải trình
    for _ in range(2):
        db_session.expire_all()
        items = gv_client.get(report_url).json()["items"]
        assert len(items) == 2 and items[1] == before[1]
        item1 = items[0]
        assert item1["tt"] == 1 and item1["status"] == "resolved"
        assert item1["linked_proposal_ids"] == [prop_id]
    assert prop_id in item1["y_kien_giai_trinh"]
    assert "C1-1-001" in item1["related_question_mas"]

    # Xuất Word BM-NHCHT-04 phải sạch metadata & chứa nội dung giải trình tự điền
    docx_res = gv_client.get(f"/api/v1/courses/{cid_a}/export/bm04")
    assert docx_res.status_code == 200
    doc = docx.Document(io.BytesIO(docx_res.content))
    assert doc.core_properties.author == "Phan Trung Kiên"
    assert doc.core_properties.last_modified_by == "Phan Trung Kiên"
    all_txt = "\n".join([p.text for p in doc.paragraphs] + [c.text for t in doc.tables for row in t.rows for c in row.cells])
    assert "{{" not in all_txt and "{%" not in all_txt
    assert prop_id in all_txt

    # RBAC & chống IDOR trên link-proposal
    # 1) Hội đồng không có quyền gắn proposal vào BM-04 -> 403
    assert (
        hd_client.post(
            f"/api/v1/courses/{cid_a}/acceptance/revision-report/link-proposal",
            json={"item_tt": 1, "proposal_id": prop_id},
        ).status_code
        == 403
    )
    # 2) Không cho gắn proposal của cid_a vào BM-04 của cid_b -> 404
    assert gv_client.put(
        f"/api/v1/courses/{cid_b}/acceptance/revision-report",
        json={"items": [{"tt": 1, "y_kien_hoi_dong": "Góp ý B", "y_kien_giai_trinh": "", "ghi_chu": ""}]},
    ).status_code == 200
    assert (
        gv_client.post(
            f"/api/v1/courses/{cid_b}/acceptance/revision-report/link-proposal",
            json={"item_tt": 1, "proposal_id": prop_id},
        ).status_code
        == 404
    )

    # Hoàn tác LIFO proposal -> BM-04 tự đánh dấu hoàn tác & mở lại trạng thái open
    from app.core.errors import AQBBException

    def fail_undo(*args, **kwargs):
        raise AQBBException("TEST_REVISION", "Lỗi mô phỏng khi mở lại góp ý.", 409)

    with monkeypatch.context() as patch:
        patch.setattr("app.services.acceptance.service.mark_proposal_undone_in_revision_report", fail_undo)
        assert gv_client.post(f"/api/v1/courses/{cid_a}/proposals/{prop_id}/undo").status_code == 409
        assert saved_state() == applied

    expected_text = original[4][0]["y_kien_giai_trinh"]
    if via_chat:
        expected_text = "Giảng viên đã viết lại nội dung này.\nCần đối chiếu thêm."
        manual_items = gv_client.get(report_url).json()["items"]
        manual_items[0]["y_kien_giai_trinh"] = expected_text
        assert gv_client.put(report_url, json={"items": manual_items}).status_code == 200

    undo_res = gv_client.post(f"/api/v1/courses/{cid_a}/proposals/{prop_id}/undo")
    assert undo_res.status_code == 200
    bm04_after_undo = gv_client.get(f"/api/v1/courses/{cid_a}/acceptance/revision-report").json()
    assert bm04_after_undo["items"][1] == before[1]
    assert bm04_after_undo["items"][0]["status"] == "open"
    assert "hoàn tác" in bm04_after_undo["items"][0]["ghi_chu"].lower()

    undone = saved_state()
    assert undone[:2] == original[:2]
    assert undone[2] == "undone"
    repeated = gv_client.post(
        f"/api/v1/courses/{cid_a}/proposals/{prop_id}/apply", json={"revision_item_tt": 1},
    )
    assert 400 <= repeated.status_code < 500
    assert repeated.json()["error"]["code"] == "INVALID_PROPOSAL_STATUS"
    assert saved_state() == undone

    # Saving a different row must not close the reopened feedback.
    rows = bm04_after_undo["items"]
    rows[1]["ghi_chu"] = "Giảng viên cập nhật ghi chú riêng"
    saved = gv_client.put(report_url, json={"items": rows})
    assert saved.status_code == 200
    assert saved.json()["items"][0]["status"] == "open"
    refreshed = gv_client.post(report_url + "/init-from-reviews")
    assert refreshed.status_code == 200
    current = refreshed.json()["items"]
    assert current[0]["status"] == "open"
    assert current[0]["y_kien_giai_trinh"] == expected_text
    assert current[1]["ghi_chu"] == rows[1]["ghi_chu"]
    assert current[0]["linked_proposal_ids"] == [prop_id]


    # An intentional change to the explanation can still resolve the item.
    current[0]["y_kien_giai_trinh"] = "Đã kiểm tra lại và hoàn thiện theo góp ý."
    updated = gv_client.put(report_url, json={"items": current})
    assert updated.status_code == 200
    assert updated.json()["items"][0]["status"] == "resolved"
    assert updated.json()["items"][1]["status"] == "open"


def test_bm04_multiple_proposals_sync_and_lifo(admin_client, db_session, monkeypatch):
    """Hai đề xuất cùng góp ý thủ công, đồng bộ rồi hoàn tác từng bước."""
    _mock_passing_critic(monkeypatch)
    cid = _seed_course_with_question(db_session, ma="REV_MULTI")
    base = f"/api/v1/courses/{cid}"
    report = base + "/acceptance/revision-report"
    original = "Ghi nhận riêng của giảng viên"
    item = {"tt": 1, "y_kien_hoi_dong": "Sửa câu C1-1-001", "y_kien_giai_trinh": original}
    assert admin_client.put(report, json={"items": [item]}).status_code == 200

    def apply(text):
        dry = admin_client.post(base + "/proposals/dry-run", json={
            "lenh_goc": text,
            "thao_tac": [{"tool": "update_question", "args": {
                "question_ma": "C1-1-001", "giai_thich": text,
            }}],
        })
        assert dry.status_code == 201
        pid = dry.json()["id"]
        result = admin_client.post(f"{base}/proposals/{pid}/apply", json={"revision_item_tt": 1})
        assert result.status_code == 200
        return pid

    def sync():
        response = admin_client.post(report + "/init-from-reviews")
        assert response.status_code == 200
        items = response.json()["items"]
        assert len(items) == 1
        return items[0]

    first = apply("Sửa lần một")
    second = apply("Sửa lần hai")
    both = sync()
    assert both["linked_proposal_ids"] == [first, second]
    assert both["status"] == "resolved"
    assert admin_client.post(f"{base}/proposals/{first}/undo").status_code == 409
    assert sync() == both
    assert admin_client.post(f"{base}/proposals/{second}/undo").status_code == 200
    one = sync()
    assert one["status"] == "resolved"
    assert first in one["y_kien_giai_trinh"] and second not in one["y_kien_giai_trinh"]
    assert admin_client.post(f"{base}/proposals/{first}/undo").status_code == 200
    restored = sync()
    assert restored["status"] == "open"
    assert restored["y_kien_giai_trinh"] == original
    assert restored["linked_proposal_ids"] == [first, second]



def test_proposal_does_not_overwrite_newer_explanation(admin_client, db_session, monkeypatch):
    _mock_passing_critic(monkeypatch)
    cid = _seed_course_with_question(db_session, ma="REV_TABS")
    base = f"/api/v1/courses/{cid}/proposals"

    def preview(explanation):
        result = admin_client.post(base + "/dry-run", json={
            "lenh_goc": explanation,
            "thao_tac": [{"tool": "update_question", "args": {
                "question_ma": "C1-1-001", "giai_thich": explanation,
            }}],
        })
        assert result.status_code == 201
        return result.json()["id"]

    first, stale = preview("Nội dung tab A"), preview("Nội dung tab B")
    assert admin_client.post(f"{base}/{first}/apply").status_code == 200
    version = db_session.get(CourseModel, cid).bank_version
    conflict = admin_client.post(f"{base}/{stale}/apply")
    assert conflict.status_code == 409
    assert conflict.json()["error"]["code"] == "STALE_PROPOSAL"
    db_session.expire_all()
    assert db_session.get(CourseModel, cid).bank_version == version
    assert db_session.query(QuestionModel).filter_by(course_id=cid).one().giai_thich == "Nội dung tab A"
    assert admin_client.get(f"{base}/{stale}").json()["trang_thai"] == "pending"
    assert admin_client.post(f"{base}/{stale}/reject").status_code == 200


@pytest.fixture
def concurrent_proposals(tmp_path, monkeypatch):
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker
    from app.core.database import Base
    from app.services.agent.proposal_engine import create_proposal

    _mock_passing_critic(monkeypatch)
    engine = create_engine(f"sqlite:///{tmp_path / 'parallel.db'}", connect_args={"check_same_thread": False})
    try:
        with engine.connect() as con:
            con.exec_driver_sql("PRAGMA journal_mode=WAL")
        Base.metadata.create_all(engine)
        sessions = sessionmaker(bind=engine, autoflush=False)
        with sessions() as db:
            cid = _seed_course_with_question(db, ma="QA_PARALLEL")
            ids = [
                create_proposal(cid, text, [{"tool": "update_question", "args": {
                    "question_ma": "C1-1-001", "giai_thich": text,
                }}], db).id for text in ("Bản A", "Bản B")
            ]
        yield sessions, cid, ids
    finally:
        engine.dispose()


@pytest.mark.parametrize("same", [True, False], ids=["same", "different"])
def test_concurrent_confirmations(concurrent_proposals, monkeypatch, same):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Barrier
    from app.core.errors import AQBBException
    from app.models.proposal import AuditLogModel, EditProposalModel
    from app.services.agent import proposal_engine as engine

    sessions, cid, ids = concurrent_proposals
    barrier = Barrier(2, timeout=10)
    capture = engine.capture_course_snapshot

    def simultaneous_preview(*args):
        snapshot = capture(*args)
        barrier.wait()
        return snapshot

    monkeypatch.setattr(engine, "capture_course_snapshot", simultaneous_preview)

    def confirm(i):
        with sessions() as db:
            try:
                engine.apply_proposal(ids[0 if same else i], db, user_id=f"gv{i}", course_id=cid)
                return 200
            except AQBBException as exc:
                return exc.status_code

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(confirm, (0, 1)))
    assert sorted(results) == [200, 409]
    winner = results.index(200)
    pid = ids[0 if same else winner]
    with sessions() as db:
        assert db.get(CourseModel, cid).bank_version == 2
        record = db.query(AuditLogModel).filter_by(action="apply_proposal").one()
        assert record.entity_id == pid and record.user_id == f"gv{winner}"
        assert db.query(QuestionModel).one().giai_thich == db.get(EditProposalModel, pid).lenh_goc
        for candidate in ids:
            expected = "applied" if candidate == pid else "pending"
            assert db.get(EditProposalModel, candidate).trang_thai == expected


def test_busy_writer_allows_clean_retry(concurrent_proposals):
    from app.core.errors import AQBBException
    from app.services.agent.proposal_engine import apply_proposal
    from app.models.proposal import AuditLogModel, EditProposalModel

    sessions, cid, ids = concurrent_proposals
    with sessions() as writer, sessions() as contender:
        writer.connection().exec_driver_sql("BEGIN IMMEDIATE")
        contender.connection().exec_driver_sql("PRAGMA busy_timeout=40")
        with pytest.raises(AQBBException) as error:
            apply_proposal(ids[0], contender, course_id=cid)
        assert error.value.status_code == 409
        writer.rollback()
        assert contender.get(EditProposalModel, ids[0]).trang_thai == "pending"
        assert contender.get(CourseModel, cid).bank_version == 1
        assert contender.query(AuditLogModel).filter_by(action="apply_proposal").count() == 0
        apply_proposal(ids[0], contender, course_id=cid)
        assert contender.get(CourseModel, cid).bank_version == 2
        assert contender.query(AuditLogModel).filter_by(action="apply_proposal").count() == 1


@pytest.mark.parametrize("decisions", [("apply", "reject"), ("undo", "undo")])
def test_racing_proposal_decisions(concurrent_proposals, monkeypatch, decisions):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Barrier
    from app.core.errors import AQBBException
    from app.models.proposal import AuditLogModel, EditProposalModel
    from app.services.agent import proposal_engine as engine

    sessions, cid, ids = concurrent_proposals
    pid = ids[0]
    if "undo" in decisions:
        with sessions() as db:
            engine.apply_proposal(pid, db, course_id=cid)
    gate = Barrier(2, timeout=10)
    execute = engine._execute_guarded_update

    def simultaneous_write(db, statement):
        gate.wait()
        execute(db, statement)

    monkeypatch.setattr(engine, "_execute_guarded_update", simultaneous_write)

    def decide(action):
        with sessions() as db:
            try:
                if action == "undo":
                    engine.undo_proposal(cid, pid, db)
                elif action == "reject":
                    engine.reject_proposal(pid, db, course_id=cid)
                else:
                    engine.apply_proposal(pid, db, course_id=cid)
                return 200
            except AQBBException as exc:
                return exc.status_code

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(decide, decisions))
    assert sorted(results) == [200, 409]
    winner = decisions[results.index(200)]
    with sessions() as db:
        expected = {"apply": "applied", "reject": "rejected", "undo": "undone"}[winner]
        assert db.get(EditProposalModel, pid).trang_thai == expected
        assert db.get(CourseModel, cid).bank_version == (2 if winner == "apply" else 1)
        actions = {action + "_proposal" for action in decisions}
        record = db.query(AuditLogModel).filter(AuditLogModel.action.in_(actions)).one()
        assert record.action == winner + "_proposal"
        assert db.query(QuestionModel).one().giai_thich == ("Bản A" if winner == "apply" else "Giải thích cũ")
