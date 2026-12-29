"""Kiểm thử trợ lý theo công đoạn bằng dữ liệu giả, không gọi Gemini thật."""
import json
from types import SimpleNamespace

from app.models import CourseModel, EditProposalModel
from app.services.agent.advisors import ADVISORS


def test_advisors_scoped_and_read_only(client, db_session, monkeypatch):
    calls = []

    async def respond(**kwargs):
        calls.append(json.loads(kwargs["contents"]))
        assert not kwargs["config"].tools
        return SimpleNamespace(text="Hãy kiểm tra lại dữ liệu đã lưu."), "mock"

    monkeypatch.setattr("app.services.agent.advisors.generate_content_with_fallback_async", respond)
    course = CourseModel(ma_hoc_phan="TEST_STAGE", ten_hoc_phan="Học phần mẫu", so_tin_chi=3)
    db_session.add(course)
    db_session.commit()
    base = f"/api/v1/courses/{course.id}/agent"
    directory = client.get(base + "/agents").json()["advisors"]
    assert set(directory) == set(ADVISORS)
    threads = {}
    for stage in directory:
        r = client.post(base + "/chat", json={"agent_type": stage, "message": "Kiểm tra bước này"})
        assert r.status_code == 200, r.text
        body = r.json()
        assert body["agent_type"] == stage and body["type"] == "answer"
        assert body["proposal"] is None and not body["tool_calls"]
        threads[stage] = body["conversation_id"]
        assert calls[-1]["history"] == []
    assert len(set(threads.values())) == len(directory)
    req = {"agent_type": "policy", "message": "Tiếp tục", "conversation_id": threads["policy"]}
    assert client.post(base + "/chat", json=req).status_code == 200
    assert len(calls[-1]["history"]) == 2
    assert "policy" in calls[-1]["saved_data"] and "recent" not in calls[-1]["saved_data"]
    assert client.post(base + "/chat", json={**req, "agent_type": "audit"}).status_code == 409
    assert client.post(base + "/chat", json={**req, "agent_type": "nonexistent"}).status_code == 422
    assert db_session.query(EditProposalModel).filter_by(course_id=course.id).count() == 0


def test_advisor_failure_and_history_scope(admin_client, gv_client, gv_user, assign_course_role, db_session, monkeypatch):
    async def respond(**kwargs):
        return SimpleNamespace(text="Nội dung mẫu"), "mock"

    monkeypatch.setattr("app.services.agent.advisors.generate_content_with_fallback_async", respond)
    course = CourseModel(ma_hoc_phan="TEST_USERS", ten_hoc_phan="Mẫu", so_tin_chi=2)
    db_session.add(course)
    db_session.commit()
    assign_course_role(course.id, gv_user, "chu_tri")
    base = f"/api/v1/courses/{course.id}/agent"
    req = {"agent_type": "audit", "message": "Xem nhật ký"}
    cid = admin_client.post(base + "/chat", json=req).json()["conversation_id"]
    url = base + "/history?conversation_id=" + cid
    assert len(admin_client.get(url).json()) == 2
    assert gv_client.get(url).json() == []
    assert gv_client.post(base + "/chat", json={**req, "conversation_id": cid}).status_code == 404

    async def unavailable(**kwargs):
        raise RuntimeError("synthetic internal failure")

    monkeypatch.setattr("app.services.agent.advisors.generate_content_with_fallback_async", unavailable)
    r = gv_client.post(base + "/chat", json=req)
    assert r.status_code == 503
    assert "synthetic internal failure" not in r.text


def test_edit_threads_follow_stage_and_user(
    admin_client, gv_client, gv_user, assign_course_role, db_session, monkeypatch, tmp_path
):
    monkeypatch.setenv("DATA_DIR", str(tmp_path))
    monkeypatch.setattr("app.services.agent.graph.resolve_api_key", lambda: None)
    course = CourseModel(ma_hoc_phan="TEST_EDIT", ten_hoc_phan="Mẫu", so_tin_chi=2)
    db_session.add(course)
    db_session.commit()
    assign_course_role(course.id, gv_user, "chu_tri")
    base = f"/api/v1/courses/{course.id}/agent"
    req = {"message": "Thống kê tình hình ngân hàng hiện tại"}
    first = admin_client.post(base + "/bank/chat", json=req)
    assert first.status_code == 200
    cid = first.json()["conversation_id"]
    req["conversation_id"] = cid
    assert gv_client.get(base + "/history", params={"conversation_id": cid}).json() == []
    assert gv_client.post(base + "/bank/chat", json=req).status_code == 404
    assert admin_client.post(base + "/matrix/chat", json=req).status_code == 409
    assert admin_client.post(base + "/bank/chat", json=req).status_code == 200
    assert len(admin_client.get(base + "/history", params={"conversation_id": cid}).json()) == 4


def test_all_thirteen_stage_routes(client, db_session, monkeypatch, tmp_path):
    """Mặc định dùng Gemini giả lập. Chỉ gọi thật khi bật cờ và có khóa môi trường riêng."""
    import os
    import pytest
    from app.models.question import QuestionModel, CriticReportModel
    from app.services.agent import advisors, llm_helper

    monkeypatch.setenv("DATA_DIR", str(tmp_path))
    live = os.getenv("AQBB_LIVE_STAGE_TEST") == "1"
    if live and not os.getenv("GEMINI_API_KEY"):
        pytest.fail("Cần cấu hình GEMINI_API_KEY trong môi trường thử nghiệm.")
    if not live:
        monkeypatch.setattr("app.services.agent.graph.resolve_api_key", lambda: "mock")
        monkeypatch.setattr(llm_helper, "resolve_api_key", lambda: "mock")

    calls = []

    def track(generate):
        async def respond(**kwargs):
            if live:
                result = await generate(**kwargs)
            else:
                result = SimpleNamespace(text="Kiểm tra dữ liệu mẫu.", function_calls=[]), "mock"
            calls.append(True)
            return result
        return respond

    for module in (advisors, llm_helper):
        monkeypatch.setattr(module, "generate_content_with_fallback_async",
                            track(module.generate_content_with_fallback_async))

    course = CourseModel(ma_hoc_phan="TEST_13", ten_hoc_phan="Học phần mẫu", so_tin_chi=1)
    db_session.add(course)
    db_session.flush()
    question = QuestionModel(course_id=course.id, ma="C1-1-001", module_id="M1", bloom="nho",
                             loai="trac_nghiem", noi_dung="Dữ liệu mẫu. Màu nào là màu cơ bản?")
    question.critic_report = CriticReportModel(
        dap_an_hop_ly={"pass": False}, khong_trung={"pass": True},
        dung_bloom={"pass": True}, cau_truc={"pass": False},
    )
    db_session.add(question)
    db_session.commit()
    base = f"/api/v1/courses/{course.id}/agent"
    directory = client.get(base + "/agents").json()
    prompts = {key: value["quick_commands"][0] for key, value in directory["advisors"].items()}
    prompts.update(matrix="Cho tôi xem ma trận đề thi", bank="Thống kê tình hình ngân hàng hiện tại")
    assert len(prompts) == 13
    threads = set()
    for stage, message in prompts.items():
        calls.clear()
        path = "/chat" if stage in ADVISORS else f"/{stage}/chat"
        req = {"message": message, "agent_type": stage,
               "selected_question_mas": [question.ma] if stage == "critic" else []}
        response = client.post(base + path, json=req)
        assert response.status_code == 200, stage
        body = response.json()
        assert calls and body["reply"].strip(), stage
        assert body["agent_type"] == stage and body["proposal"] is None, stage
        cid = body["conversation_id"]
        threads.add(cid)
        history = client.get(base + "/history", params={"conversation_id": cid}).json()
        assert [row["text"] for row in history] == [message, body["reply"]], stage
    assert len(threads) == 13
    assert db_session.query(EditProposalModel).count() == 0
