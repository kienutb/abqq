"""Tests for closed-loop post-review revision workflow: BM-02/BM-03 -> BM-04 <-> EditProposal & Undo."""

import io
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


def test_apply_and_undo_proposal_auto_updates_bm04_and_enforces_rbac_idor(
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
            "noi_dung_chinh_sua": "Bổ sung giải thích chi tiết cho câu C1-1-001",
            "danh_gia_chung": "dat_can_chinh_sua",
        },
    )
    assert hd_client.post(f"/api/v1/courses/{cid_a}/acceptance/reviews/{r1.json()['id']}/submit").status_code == 200
    assert gv_client.post(f"/api/v1/courses/{cid_a}/acceptance/revision-report/init-from-reviews").status_code == 200

    # Tạo proposal dry-run trên cid_a và apply kèm revision_item_tt=1
    dry = gv_client.post(
        f"/api/v1/courses/{cid_a}/proposals/dry-run",
        json={
            "lenh_goc": "Cập nhật giải thích câu C1-1-001 theo góp ý Hội đồng",
            "thao_tac": [
                {"tool": "update_question", "args": {"question_ma": "C1-1-001", "giai_thich": "Giải thích chi tiết chuẩn giáo trình."}}
            ],
        },
    )
    assert dry.status_code == 201
    prop_id = dry.json()["id"]

    app_res = gv_client.post(
        f"/api/v1/courses/{cid_a}/proposals/{prop_id}/apply",
        json={"confirm_large_batch": False, "revision_item_tt": 1},
    )
    assert app_res.status_code == 200 and app_res.json()["trang_thai"] == "applied"

    # Kiểm tra BM-04 tự động chuyển resolved, gắn linked_proposal_ids và điền giải trình
    bm04 = gv_client.get(f"/api/v1/courses/{cid_a}/acceptance/revision-report").json()
    item1 = bm04["items"][0]
    assert item1["status"] == "resolved"
    assert prop_id in item1["linked_proposal_ids"]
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
    undo_res = gv_client.post(f"/api/v1/courses/{cid_a}/proposals/{prop_id}/undo")
    assert undo_res.status_code == 200
    bm04_after_undo = gv_client.get(f"/api/v1/courses/{cid_a}/acceptance/revision-report").json()
    assert bm04_after_undo["items"][0]["status"] == "open"
    assert "hoàn tác" in bm04_after_undo["items"][0]["ghi_chu"].lower()
