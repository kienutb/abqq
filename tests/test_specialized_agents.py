"""Unit & Integration tests for Specialized AI Agents (MatrixEditAgent & QuestionBankAgent)."""

import pytest
from fastapi.testclient import TestClient
from app.main import app

client = TestClient(app)


@pytest.fixture(scope="module")
def setup_course_with_data():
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

    # 5. Sinh 1 số câu hỏi mẫu
    client.post(
        f"/api/v1/courses/{cid}/questions/generate-cell",
        json={"module_id": "M1", "bloom_level": "nho", "count": 2},
    )

    return cid


def test_list_agents(setup_course_with_data):
    cid = setup_course_with_data
    res = client.get(f"/api/v1/courses/{cid}/agent/agents")
    assert res.status_code == 200
    data = res.json()
    agents = data["agents"]
    assert len(agents) == 2
    types = [a["type"] for a in agents]
    assert "matrix" in types
    assert "bank" in types


def test_matrix_agent_read_and_check(setup_course_with_data):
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


def test_matrix_agent_edit_proposal(setup_course_with_data):
    cid = setup_course_with_data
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


def test_matrix_agent_sync_command(setup_course_with_data):
    cid = setup_course_with_data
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



def test_bank_agent_read_tools(setup_course_with_data):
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


def test_bank_agent_edit_proposal_and_lock_protection(setup_course_with_data):
    cid = setup_course_with_data
    # Lấy 1 câu hỏi chưa bị khóa
    q_res = client.get(f"/api/v1/courses/{cid}/questions")
    questions = q_res.json()
    assert len(questions) > 0

    # Đảm bảo có ít nhất 1 câu chưa khóa
    unlocked_q = next((q for q in questions if not q.get("is_locked")), None)
    if not unlocked_q:
        # Mở khóa câu đầu tiên nếu tất cả đều bị khóa
        q_ma = questions[0]["id"]
        client.post(
            f"/api/v1/courses/{cid}/agent/bank/chat",
            json={"message": f"Mở khóa câu {q_ma}"},
        )
        unlocked_q = questions[0]

    target_ma = unlocked_q["id"]

    # 1. Sửa đáp án câu hỏi chưa khóa -> Phải sinh EditProposal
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

    # 2. Khóa câu hỏi bằng Agent
    lock_res = client.post(
        f"/api/v1/courses/{cid}/agent/bank/chat",
        json={"message": f"Khóa câu {target_ma}"},
    )
    assert lock_res.status_code == 200
    if lock_res.json().get("proposal"):
        prop_id = lock_res.json()["proposal"]["id"]
        client.post(f"/api/v1/courses/{cid}/proposals/{prop_id}/apply")

    # 3. Thử sửa câu đã bị khóa -> Phải bị TỪ CHỐI theo SPEC N21
    res_locked = client.post(
        f"/api/v1/courses/{cid}/agent/bank/chat",
        json={"message": f"Sửa câu {target_ma} đáp án thành C"},
    )
    assert res_locked.status_code == 200
    data_l = res_locked.json()
    assert data_l["type"] == "rejected"
    assert "đã được khóa" in data_l["reply"] or "đã bị khóa" in data_l["reply"] or "khóa bảo vệ" in data_l["reply"]
