"""Tests for shared Gemini LLM client, model fallback chain, key masking, and AI-enabled agents."""

import logging
from types import SimpleNamespace
from unittest.mock import MagicMock
import pytest

from app.core.llm_client import (
    generate_content_with_fallback,
    get_model_chain_for_role,
    resolve_api_key,
)
from app.core.logging import SecretMaskingFilter
from app.models.course import CourseModel, SyllabusModel
from app.models.matrix import ExamConfigModel, ModuleModel
from app.models.question import QuestionModel
from app.schemas.critic import SubCriterionResult, BloomEvaluation, DuplicateEvaluation, CriticReport
from app.schemas.question import Question, QuestionType, Option, QuestionStatus
from app.services.agent.bank_agent import QuestionBankAgent
from app.services.agent.matrix_agent import MatrixEditAgent
from app.services.agent.planner import AgentPlanner
from app.services.critic.bloom_evaluator import BloomEvaluator
from app.services.critic.repairer import AutoRepairer
from app.services.critic.solver import IndependentSolver
from app.services.matrix.service import generate_matrices_for_course


def test_aq_api_key_masking_in_logs():
    """Đảm bảo SecretMaskingFilter che giấu cả key dạng AQ.... lẫn AIza... khỏi log."""
    filt = SecretMaskingFilter()
    fake_key = "AQ." + "FakeTestKey0123456789abcdefghijklmnopqrstuvwxyz12"
    rec = logging.LogRecord(
        name="test",
        level=logging.INFO,
        pathname="",
        lineno=0,
        msg=f"Calling Gemini with key {fake_key}",
        args=(),
        exc_info=None,
    )
    filt.filter(rec)
    assert "FakeTestKey" not in rec.msg
    assert "[MASKED_API_KEY]" in rec.msg


def test_resolve_api_key_priority_and_empty_override(monkeypatch):
    """Kiểm tra ưu tiên key: explicit -> os.environ -> Settings (.env)."""
    from types import SimpleNamespace

    settings = SimpleNamespace(GEMINI_API_KEY="settings-test-key")
    monkeypatch.setattr("app.core.llm_client.get_settings", lambda: settings)
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    assert resolve_api_key() == "settings-test-key"

    monkeypatch.setenv("GEMINI_API_KEY", "env-test-key")
    assert resolve_api_key() == "env-test-key"
    assert resolve_api_key("explicit-test-key") == "explicit-test-key"

    # Explicit empty string forces offline mode (None)
    assert resolve_api_key("") is None

    # os.environ empty string overrides Settings for offline unit tests
    monkeypatch.setenv("GEMINI_API_KEY", "")
    assert resolve_api_key() is None


def test_model_chains_avoid_deprecated_25_and_unstable_38(monkeypatch):
    """Kiểm tra chuỗi model theo vai trò sử dụng thế hệ 3.x mới nhất còn hoạt động + có fallback."""
    monkeypatch.delenv("GEMINI_MODEL", raising=False)

    gen_chain = get_model_chain_for_role("question_generator")
    assert gen_chain[0] == "gemini-helium"
    assert "gemini-3.5-flash-lite" in gen_chain
    assert "gemini-3.1-flash-lite" in gen_chain
    assert "gemini-3.6-flash" in gen_chain
    assert "gemini-2.5-flash" not in gen_chain
    assert "gemini-3.5-flash" not in gen_chain

    fast_chain = get_model_chain_for_role("critic_solver")
    assert fast_chain[0] == "gemini-3.5-flash-lite"
    assert "gemini-helium" in fast_chain
    assert "gemini-3.1-flash-lite" in fast_chain


def test_generate_content_with_fallback_rotates_on_503_504(monkeypatch):
    """Nếu model chính lỗi (vd 503/504), tự động chuyển sang model fallback kế tiếp."""
    monkeypatch.delenv("GEMINI_MODEL", raising=False)
    called_models = []

    def fake_generate(model, contents, config=None):
        called_models.append(model)
        if len(called_models) == 1:
            raise RuntimeError("503 UNAVAILABLE: overloaded")
        return SimpleNamespace(text='{"ok": true}')

    fake_client = SimpleNamespace(models=SimpleNamespace(generate_content=fake_generate))
    resp, used_model = generate_content_with_fallback(
        role="question_generator",
        contents="Hello",
        client=fake_client,
    )
    assert resp.text == '{"ok": true}'
    assert len(called_models) == 2
    assert used_model == called_models[1]


@pytest.mark.anyio
async def test_critic_agents_call_injected_llm_client():
    """Xác nhận Solver, BloomEvaluator và AutoRepairer thực sự gọi Gemini API khi có client."""
    q = Question(
        id="C1-2-001",
        module_id="M1",
        clo_ids=["CLO1"],
        bloom="hieu",
        loai=QuestionType.TRAC_NGHIEM,
        noi_dung="Giải thích sự khác biệt giữa TCP và UDP?",
        phuong_an=[
            Option(key="A", text="TCP hướng kết nối, UDP phi kết nối"),
            Option(key="B", text="UDP hướng kết nối"),
            Option(key="C", text="Cả hai giống hệt nhau"),
            Option(key="D", text="TCP không có kiểm soát lỗi"),
        ],
        dap_an_dung="A",
        status=QuestionStatus.DRAFT,
    )

    mock_client = MagicMock()
    mock_client.models.generate_content.side_effect = [
        SimpleNamespace(text='{"dap_an_giai_duoc": "A", "ly_giai": "TCP hướng kết nối tin cậy."}'),
        SimpleNamespace(text='{"bloom_du_doan": "hieu", "ly_do": "Câu hỏi giải thích sự khác biệt."}'),
        SimpleNamespace(
            text='{"noi_dung": "Giải thích rõ sự khác biệt giữa TCP và UDP ở tầng giao vận?", "giai_thich": "TCP hướng kết nối."}'
        ),
    ]

    solver = IndependentSolver(client=mock_client)
    s_res = await solver.solve_and_verify(q)
    assert s_res.pass_ is True
    assert "Mock" not in s_res.ly_do

    bloom_eval = BloomEvaluator(client=mock_client)
    b_res = await bloom_eval.evaluate(q)
    assert b_res.pass_ is True
    assert b_res.bloom_du_doan == "hieu"

    bad_report = CriticReport(
        dap_an_hop_ly=SubCriterionResult(pass_=True, ly_do="OK"),
        khong_trung=DuplicateEvaluation(pass_=True, do_tuong_dong=0.1, ly_do="OK"),
        dung_bloom=BloomEvaluation(pass_=False, bloom_du_doan="nho", ly_do="Cần chỉnh rõ hơn"),
        cau_truc=SubCriterionResult(pass_=True, ly_do="OK"),
    )
    repairer = AutoRepairer(client=mock_client)
    repaired_q = await repairer.repair_question(q, bad_report)
    assert "tầng giao vận" in repaired_q.noi_dung
    assert mock_client.models.generate_content.call_count == 3


def test_chat_agents_use_llm_for_natural_language_and_respect_lock(db_session, monkeypatch):
    """Xác nhận MatrixEditAgent, QuestionBankAgent và AgentPlanner gọi Gemini cho lệnh tự nhiên
    nhưng vẫn đi qua Dry-run EditProposal và từ chối câu hỏi đang bị khóa (SPEC N21).
    """
    course = CourseModel(ma_hoc_phan="AI_CHAT", ten_hoc_phan="AI Chat Course", so_tin_chi=2)
    db_session.add(course)
    db_session.flush()
    db_session.add(ModuleModel(course_id=course.id, module_code="M1", ten="Chương 1", so_tiet=15, clo_ids=["CLO1"], ma_kien_thuc="C1"))
    db_session.add(SyllabusModel(course_id=course.id, clos=[{"id": "CLO1", "noi_dung": "CLO1"}], is_confirmed=1))
    db_session.add(ExamConfigModel(course_id=course.id, hinh_thuc="trac_nghiem", quy_mo_ngan_hang={"trac_nghiem": 50}, trac_nghiem={"so_cau_moi_de": 20}, is_confirmed=1))
    db_session.add(QuestionModel(
        ma="C1-1-001",
        course_id=course.id,
        module_id="M1",
        clo_ids=["CLO1"],
        bloom="nho",
        loai="trac_nghiem",
        noi_dung="Câu hỏi khóa",
        dap_an_dung="A",
        phuong_an=[{"key": "A", "text": "1"}, {"key": "B", "text": "2"}, {"key": "C", "text": "3"}, {"key": "D", "text": "4"}],
        status="approved",
        is_locked=True,
    ))
    db_session.commit()
    generate_matrices_for_course(course.id, db_session)

    # Mock helper Gemini trả về tool call cho lệnh tự nhiên không khớp regex
    from app.services.agent import matrix_agent as ma_mod
    from app.services.agent import bank_agent as ba_mod

    async def fake_solve(self, question):
        return SubCriterionResult(pass_=True, ly_do="Mock solver OK")

    async def fake_eval(self, question):
        return BloomEvaluation(pass_=True, bloom_du_doan=question.bloom.lower(), ly_do="Mock bloom OK")

    monkeypatch.setattr(IndependentSolver, "solve_and_verify", fake_solve)
    monkeypatch.setattr(BloomEvaluator, "evaluate", fake_eval)
    from app.services.agent import planner as pl_mod

    monkeypatch.setattr(
        ma_mod,
        "plan_with_gemini_agent",
        lambda **kwargs: {
            "mode": "tool_calls",
            "reply": "Đề xuất đặt quy mô đề thi 25 câu.",
            "tool_actions": [{"tool": "set_exam_size", "args": {"new_size": 25}}],
        },
    )
    m_agent = MatrixEditAgent(course.id, db_session)
    m_resp = m_agent.plan_and_execute("Nhờ trợ lý điều chỉnh lại quy mô đề hợp lý khoảng 25 câu nhé")
    assert m_resp.type == "proposal"
    assert m_resp.proposal is not None

    monkeypatch.setattr(
        ba_mod,
        "plan_with_gemini_agent",
        lambda **kwargs: {
            "mode": "tool_calls",
            "reply": "Đổi đáp án câu C1-1-001.",
            "tool_actions": [{"tool": "update_question", "args": {"question_ma": "C1-1-001", "dap_an_dung": "B"}}],
        },
    )
    b_agent = QuestionBankAgent(course.id, db_session)
    b_resp = b_agent.plan_and_execute("Hãy giúp tôi sửa nội dung đáp án cho câu đầu tiên giúp rõ hơn")
    assert b_resp.type == "rejected"  # Bảo vệ câu đã khóa (SPEC N21)!

    monkeypatch.setattr(
        pl_mod,
        "plan_with_gemini_agent",
        lambda **kwargs: {
            "mode": "answer",
            "reply": "Ngân hàng hiện có 1 câu approved và đang khóa.",
            "tool_actions": [],
        },
    )
    planner = AgentPlanner(course.id, db_session)
    p_resp = planner.plan_and_execute("Hãy tóm tắt ngắn gọn tình trạng ngân hàng học phần này giúp tôi")
    assert p_resp["type"] == "answer"
    assert "approved" in p_resp["reply"].lower()


def test_essay_rubric_update_diff_and_noop_critic_never_zero_proposal(db_session, monkeypatch):
    """Hồi quy:
    1) Sửa hướng dẫn chấm (huong_dan_cham) / giải thích câu tự luận-vấn đáp phải hiện diff > 0 câu (không bị 0 câu).
    2) Kiểm tra câu hỏi qua run_critic không đổi trạng thái phải trả về mode='answer' báo cáo kết quả, KHÔNG tạo EditProposal '0 câu'.
    3) build_compact_context nạp đầy đủ nội dung câu hỏi được nhắc mã (C1-1-001) để Gemini đánh giá đúng.
    """
    from app.services.agent.planner import build_compact_context
    from app.services.agent.proposal_engine import create_proposal

    course = CourseModel(ma_hoc_phan="SEC7", ten_hoc_phan="An toàn thông tin", so_tin_chi=3)
    db_session.add(course)
    db_session.flush()
    db_session.add(ModuleModel(course_id=course.id, module_code="M1", ten="CIA", so_tiet=15, clo_ids=["CLO1"], ma_kien_thuc="C1"))
    db_session.add(SyllabusModel(course_id=course.id, clos=[{"id": "CLO1", "noi_dung": "Hiểu CIA"}], is_confirmed=1))
    db_session.add(ExamConfigModel(course_id=course.id, hinh_thuc="van_dap", quy_mo_ngan_hang={"van_dap": 20}, van_dap={"so_cau_moi_phieu": 2}, is_confirmed=1))
    db_session.add(QuestionModel(
        ma="C1-1-001",
        course_id=course.id,
        module_id="M1",
        clo_ids=["CLO1"],
        bloom="nho",
        loai="tu_luan",
        noi_dung="Giải thích tính bí mật, toàn vẹn, sẵn sàng.",
        diem=4.0,
        huong_dan_cham=[{"y": 1, "noi_dung": "Bí mật là kiểm soát quyền truy cập.", "diem": 2.0}, {"y": 2, "noi_dung": "Toàn vẹn và sẵn sàng.", "diem": 2.0}],
        status="approved",
        is_locked=False,
    ))
    db_session.commit()
    generate_matrices_for_course(course.id, db_session)

    # 1. Context phải chứa full rubric của câu C1-1-001 được nhắc tới
    ctx = build_compact_context(course.id, db_session, message="Kiểm tra đáp án câu C1-1-001 hợp lý không?")
    assert len(ctx["referenced_questions"]) == 1
    assert ctx["referenced_questions"][0]["ma"] == "C1-1-001"
    assert len(ctx["referenced_questions"][0]["huong_dan_cham"]) == 2

    # 2. Sửa huong_dan_cham / giai_thich phải xuất hiện trong diff (không bị 0 câu)
    prop = create_proposal(
        course_id=course.id,
        lenh_goc="Cập nhật hướng dẫn chấm câu C1-1-001",
        tool_actions=[{
            "tool": "update_question",
            "args": {
                "question_ma": "C1-1-001",
                "huong_dan_cham": [{"y": 1, "noi_dung": "Bí mật: kiểm soát đọc.", "diem": 2.0}, {"y": 2, "noi_dung": "Toàn vẹn & Sẵn sàng.", "diem": 2.0}],
            },
        }],
        db=db_session,
    )
    assert len(prop.diff.cau_hoi) == 1
    assert "huong_dan_cham" in prop.diff.cau_hoi[0].sau

    # 3. Hỏi kiểm tra -> kể cả LLM chọn run_critic (không đổi gì), không được tạo EditProposal "0 câu"
    from app.services.agent import bank_agent as ba_mod

    async def fake_solve(self, question):
        return SubCriterionResult(pass_=True, ly_do="Mock solver OK")

    async def fake_eval(self, question):
        return BloomEvaluation(pass_=True, bloom_du_doan=question.bloom.lower(), ly_do="Mock bloom OK")

    monkeypatch.setattr(IndependentSolver, "solve_and_verify", fake_solve)
    monkeypatch.setattr(BloomEvaluator, "evaluate", fake_eval)
    monkeypatch.setattr(
        ba_mod,
        "plan_with_gemini_agent",
        lambda **kwargs: {
            "mode": "tool_calls",
            "reply": "Đáp án câu C1-1-001 đã đầy đủ 2 ý trọng tâm (tổng 4,0 điểm).",
            "tool_actions": [{"tool": "run_critic", "args": {"question_mas": ["C1-1-001"]}}],
        },
    )
    b_agent = QuestionBankAgent(course.id, db_session)
    b_resp = b_agent.plan_and_execute("kiểm tra các đáp án của câu C1-1-001 có hợp lý không?")
    assert b_resp.type == "answer"
    assert b_resp.proposal is None
    assert "0 câu" not in b_resp.reply or "Đạt chuẩn" in b_resp.reply

