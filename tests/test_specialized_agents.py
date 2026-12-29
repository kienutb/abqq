"""Unit & Integration tests for Specialized AI Agents (MatrixEditAgent & QuestionBankAgent)."""

from types import SimpleNamespace
import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.models.question import QuestionModel


def _mock_specialized_agent_fc(monkeypatch, tool_name: str, args: dict, reply: str = "Đã lập kế hoạch đề xuất."):
    monkeypatch.setenv("GEMINI_API_KEY", "AQ.dummy_specialized_agent")
    calls = {"n": 0}

    async def fake_gen(role: str, contents, config=None, **kwargs):
        calls["n"] += 1
        if calls["n"] == 1:
            return (
                SimpleNamespace(
                    function_calls=[SimpleNamespace(name=tool_name, args=args)],
                    candidates=None,
                    text=None,
                ),
                "gemini-helium",
            )
        return (SimpleNamespace(function_calls=[], candidates=None, text=reply), "gemini-helium")

    monkeypatch.setattr("app.services.agent.llm_helper.generate_content_with_fallback_async", fake_gen)


@pytest.fixture(scope="function")
def setup_course_with_data(client: TestClient, db_session: Session):
    """Tạo học phần mẫu đầy đủ đề cương, ma trận và câu hỏi."""
    # 1. Tạo học phần từ mẫu Test_1TC.docx
    res = client.post("/api/v1/syllabus/sample?sample_name=Test_1TC.docx")
    assert res.status_code == 201
    cid = res.json()["course_id"]

    # 2. Confirm đề cương
    client.post(f"/api/v1/syllabus/{cid}/confirm")

    # 3. Tạo policy
    p = client.get(f"/api/v1/courses/{cid}/exam-policy/propose").json()
    cfg = p["config"]
    client.put(f"/api/v1/courses/{cid}/exam-policy", json=cfg)
    client.post(f"/api/v1/courses/{cid}/exam-policy/confirm")

    # 4. Sinh ma trận
    client.post(f"/api/v1/courses/{cid}/matrix/generate")

    # 5. Seed 2 câu hỏi mẫu trong ngân hàng (không gọi LLM thật khi offline)
    q1 = QuestionModel(
        ma="C1-1-001",
        course_id=cid,
        module_id="M1",
        clo_ids=["CLO1"],
        bloom="nho",
        loai="trac_nghiem",
        noi_dung="Khái niệm cơ bản của học phần là gì?",
        phuong_an=[
            {"key": "A", "text": "Phương án đúng"},
            {"key": "B", "text": "Phương án nhiễu 1"},
            {"key": "C", "text": "Phương án nhiễu 2"},
            {"key": "D", "text": "Phương án nhiễu 3"},
        ],
        dap_an_dung="A",
        status="approved",
        is_locked=False,
    )
    q2 = QuestionModel(
        ma="C1-1-002",
        course_id=cid,
        module_id="M1",
        clo_ids=["CLO1"],
        bloom="nho",
        loai="trac_nghiem",
        noi_dung="Đặc điểm nền tảng thứ hai cần ghi nhớ là gì?",
        phuong_an=[
            {"key": "A", "text": "Phương án đúng 2"},
            {"key": "B", "text": "Phương án nhiễu 1"},
            {"key": "C", "text": "Phương án nhiễu 2"},
            {"key": "D", "text": "Phương án nhiễu 3"},
        ],
        dap_an_dung="A",
        status="draft",
        is_locked=False,
    )
    db_session.add_all([q1, q2])
    db_session.commit()

    return cid


def test_list_agents(setup_course_with_data, client: TestClient):
    cid = setup_course_with_data
    res = client.get(f"/api/v1/courses/{cid}/agent/agents")
    assert res.status_code == 200
    data = res.json()
    agents = data["agents"]
    assert len(agents) == 2
    types = [a["type"] for a in agents]
    assert "matrix" in types
    assert "bank" in types


def test_matrix_agent_read_and_check(setup_course_with_data, client: TestClient):
    cid = setup_course_with_data
    # 1. Kiểm tra ràng buộc qua Matrix Agent
    res = client.post(
        f"/api/v1/courses/{cid}/agent/matrix/chat",
        json={"message": "Kiểm tra ràng buộc ma trận giữa đề thi và ngân hàng"},
    )
    assert res.status_code == 200
    data = res.json()
    assert data["agent_type"] == "matrix"
    assert "Ma trận" in data["reply"]

    # 2. Xem ma trận qua Matrix Agent
    res2 = client.post(
        f"/api/v1/courses/{cid}/agent/matrix/chat",
        json={"message": "Cho tôi xem ma trận đề thi"},
    )
    assert res2.status_code == 200
    assert "Ma trận Đề thi" in res2.json()["reply"]


def test_matrix_agent_edit_proposal(setup_course_with_data, client: TestClient, monkeypatch):
    cid = setup_course_with_data
    _mock_specialized_agent_fc(
        monkeypatch,
        "set_cell",
        {"matrix_type": "exam_matrix", "module_id": "M1", "bloom_level": "van_dung", "count": 4},
    )
    # Yêu cầu tăng số câu ô ma trận
    res = client.post(
        f"/api/v1/courses/{cid}/agent/matrix/chat",
        json={"message": "Tăng ô M1-van_dung lên 4 câu"},
    )
    assert res.status_code == 200
    data = res.json()
    assert data["type"] == "proposal"
    assert data["agent_type"] == "matrix"
    assert data["proposal"] is not None
    prop = data["proposal"]
    assert prop["pham_vi"] in ["ma_tran", "tong_hop"]
    assert len(prop["diff"]["ma_tran"]) > 0


def test_matrix_agent_sync_command(setup_course_with_data, client: TestClient, monkeypatch):
    cid = setup_course_with_data
    _mock_specialized_agent_fc(
        monkeypatch,
        "sync_matrices",
        {"direction": "exam_to_bank"},
    )
    # Yêu cầu đồng bộ ma trận qua Matrix Agent
    res = client.post(
        f"/api/v1/courses/{cid}/agent/matrix/chat",
        json={"message": "Đồng bộ ma trận ngân hàng theo đề thi để tỉ lệ câu hỏi hoàn toàn tương ứng"},
    )
    assert res.status_code == 200
    data = res.json()
    assert data["type"] == "proposal"
    assert data["agent_type"] == "matrix"
    assert any(tc["tool"] == "sync_matrices" for tc in data["tool_calls"])


def test_bank_agent_read_tools(setup_course_with_data, client: TestClient):
    cid = setup_course_with_data
    # 1. Thống kê qua Bank Agent
    res = client.post(
        f"/api/v1/courses/{cid}/agent/bank/chat",
        json={"message": "Thống kê tình hình ngân hàng hiện tại"},
    )
    assert res.status_code == 200
    data = res.json()
    assert data["agent_type"] == "bank"
    assert "Ngân hàng câu hỏi" in data["reply"]

    # 2. Kiểm tra trùng lặp
    res2 = client.post(
        f"/api/v1/courses/{cid}/agent/bank/chat",
        json={"message": "Kiểm tra các câu hỏi trùng lặp"},
    )
    assert res2.status_code == 200
    assert "trùng lặp" in res2.json()["reply"].lower()


def test_bank_agent_edit_proposal_and_lock_protection(setup_course_with_data, client: TestClient, monkeypatch):
    cid = setup_course_with_data
    # Lấy 1 câu hỏi chưa bị khóa
    q_res = client.get(f"/api/v1/courses/{cid}/questions")
    questions = q_res.json()
    assert len(questions) > 0

    # Đảm bảo có ít nhất 1 câu chưa khóa
    unlocked_q = next((q for q in questions if not q.get("is_locked")), None)
    assert unlocked_q is not None
    target_ma = unlocked_q["id"]

    # 1. Sửa đáp án câu hỏi chưa khóa -> Phải sinh EditProposal
    _mock_specialized_agent_fc(monkeypatch, "update_question", {"question_ma": target_ma, "dap_an_dung": "B"})
    res = client.post(
        f"/api/v1/courses/{cid}/agent/bank/chat",
        json={"message": f"Sửa câu {target_ma} đáp án thành B"},
    )
    assert res.status_code == 200
    data = res.json()
    assert data["type"] == "proposal"
    assert data["agent_type"] == "bank"
    assert data["proposal"] is not None
    assert len(data["proposal"]["diff"]["cau_hoi"]) > 0

    # 2. Khóa câu hỏi bằng Agent -> tạo proposal và apply
    _mock_specialized_agent_fc(monkeypatch, "lock_question", {"question_ma": target_ma})
    lock_res = client.post(
        f"/api/v1/courses/{cid}/agent/bank/chat",
        json={"message": f"Khóa câu {target_ma}"},
    )
    assert lock_res.status_code == 200
    if lock_res.json().get("proposal"):
        prop_id = lock_res.json()["proposal"]["id"]
        apply_res = client.post(f"/api/v1/courses/{cid}/proposals/{prop_id}/apply")
        assert apply_res.status_code == 200

    # 3. Thử sửa câu đã bị khóa -> Phải bị TỪ CHỐI theo SPEC N21
    _mock_specialized_agent_fc(monkeypatch, "update_question", {"question_ma": target_ma, "dap_an_dung": "C"})
    res_locked = client.post(
        f"/api/v1/courses/{cid}/agent/bank/chat",
        json={"message": f"Sửa câu {target_ma} đáp án thành C"},
    )
    assert res_locked.status_code == 200
    data_l = res_locked.json()
    assert data_l["type"] == "rejected"
    assert "đã được khóa" in data_l["reply"] or "đã bị khóa" in data_l["reply"] or "khóa bảo vệ" in data_l["reply"]


def test_matrix_stale_preview_is_scoped_to_target_cells(setup_course_with_data, client, db_session):
    from app.models.matrix import MatrixModel

    cid = setup_course_with_data
    base = f"/api/v1/courses/{cid}/proposals"

    def count(kind, level):
        db_session.expire_all()
        matrix = db_session.query(MatrixModel).filter_by(course_id=cid, matrix_type=kind).one()
        row = next(r for r in matrix.rows if (r.get("module_id") or r.get("module_code")) == "M1")
        return row["bloom"].get(level, 0)

    def preview(kind, level, value):
        r = client.post(base + "/dry-run", json={
            "lenh_goc": "Thử cập nhật ô ma trận",
            "thao_tac": [{"tool": "set_cell", "args": {
                "matrix_type": kind, "module_id": "M1", "bloom_level": level, "count": value,
            }}],
        })
        assert r.status_code == 201
        return base + "/" + r.json()["id"] + "/apply"

    bank, exam = "bank_matrix", "exam_matrix"
    start = count(bank, "nho")
    other = count(bank, "hieu")
    exam_start = count(exam, "nho")
    first = preview(bank, "nho", start + 2)
    stale = preview(bank, "nho", start + 3)
    independent = preview(bank, "hieu", other + 1)
    different_matrix = preview(exam, "nho", max(0, exam_start - 1) if exam_start else 1)
    assert client.post(first).status_code == 200
    assert client.post(independent).status_code == 200
    assert client.post(different_matrix).status_code == 200
    conflict = client.post(stale)
    assert conflict.status_code == 409
    assert conflict.json()["error"]["code"] == "STALE_PROPOSAL"
    assert count(bank, "nho") == start + 2
    assert count(bank, "hieu") == other + 1
    assert count(exam, "nho") != exam_start

    # A move must not change either cell when its destination has changed.
    move = client.post(base + "/dry-run", json={
        "lenh_goc": "Chuyển một câu từ Nhớ sang Hiểu",
        "thao_tac": [{"tool": "move_between_cells", "args": {
            "matrix_type": bank, "from_module": "M1", "from_bloom": "nho",
            "to_module": "M1", "to_bloom": "hieu", "count": 1,
        }}],
    })
    assert move.status_code == 201
    assert client.post(preview(bank, "hieu", other + 2)).status_code == 200
    blocked = client.post(f"{base}/{move.json()['id']}/apply")
    assert blocked.status_code == 409
    assert blocked.json()["error"]["code"] == "STALE_PROPOSAL"
    assert count(bank, "nho") == start + 2
    assert count(bank, "hieu") == other + 2
