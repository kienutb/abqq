"""Tests verifying P0 LLM cost, accuracy, schema compatibility, fail-fast, batching, and concurrency improvements."""

import json
import logging
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.core.llm_client import build_generation_config, generate_content_with_fallback
from app.models.course import CourseModel, SyllabusModel
from app.models.material import MaterialChunkModel, MaterialModel
from app.models.matrix import ExamConfigModel, ModuleModel
from app.models.question import QuestionModel
from app.schemas.critic import (
    BloomBatchLLMOutput,
    BloomLLMOutput,
    RepairLLMOutput,
    SolverLLMOutput,
)
from app.schemas.question import Option, Question, QuestionStatus, QuestionType
from app.schemas.syllabus import Syllabus
from app.services.agent.llm_helper import AgentDecisionLLMOutput, plan_with_gemini_agent
from app.services.authoring.generator import QuestionGeneratorEngine
from app.services.authoring.schemas import GeneratedEssayLLMBatch, GeneratedMCQBatch
from app.services.critic.bloom_evaluator import BloomEvaluator
from app.services.critic.pipeline import CriticPipeline
from app.services.critic.repairer import AutoRepairer
from app.services.critic.solver import IndependentSolver


def _make_q(
    qid: str,
    noi_dung: str = "Thuật toán sắp xếp nhanh QuickSort có độ phức tạp trung bình là gì?",
    bloom: str = "nho",
    opts_count: int = 4,
) -> Question:
    all_opts = [
        Option(key="A", text="O(n log n)"),
        Option(key="B", text="O(n^2)"),
        Option(key="C", text="O(1)"),
        Option(key="D", text="O(2^n)"),
    ]
    return Question(
        id=qid,
        module_id="M1",
        clo_ids=["CLO1"],
        bloom=bloom,
        loai=QuestionType.TRAC_NGHIEM,
        noi_dung=noi_dung,
        phuong_an=all_opts[:opts_count],
        dap_an_dung="A",
        source_refs=["de_cuong"],
        status=QuestionStatus.DRAFT,
    )


def test_models_yaml_config_and_usage_metadata_logging(caplog, monkeypatch):
    """Kiểm tra build_generation_config đọc models.yaml và log usage_metadata an toàn."""
    monkeypatch.delenv("GEMINI_MODEL", raising=False)

    solver_cfg = build_generation_config("critic_solver", response_mime_type="application/json")
    assert solver_cfg["temperature"] == 0.1
    assert solver_cfg["max_output_tokens"] == 1024

    gen_cfg = build_generation_config("question_generator")
    assert gen_cfg["temperature"] == 0.7
    assert gen_cfg["max_output_tokens"] == 8192

    fake_resp = SimpleNamespace(
        text='{"ok": true}',
        usage_metadata=SimpleNamespace(prompt_token_count=120, candidates_token_count=45),
    )
    fake_client = SimpleNamespace(models=SimpleNamespace(generate_content=lambda **kw: fake_resp))

    with caplog.at_level(logging.INFO):
        resp, _ = generate_content_with_fallback(
            role="critic_solver",
            contents="test",
            config=solver_cfg,
            client=fake_client,
        )
    assert resp.text == '{"ok": true}'
    assert any("input=120, output=45" in rec.message for rec in caplog.records)


def test_all_llm_schemas_compatible_with_google_genai():
    """Đảm bảo mọi response_schema truyền cho Gemini SDK đều hợp lệ với t_schema (không lỗi exclusiveMinimum/Dict)."""
    from google.genai import _transformers as t

    for schema_cls in (
        Syllabus,
        GeneratedMCQBatch,
        GeneratedEssayLLMBatch,
        SolverLLMOutput,
        BloomLLMOutput,
        BloomBatchLLMOutput,
        RepairLLMOutput,
        AgentDecisionLLMOutput,
    ):
        g_schema = t.t_schema(None, schema_cls)
        assert g_schema is not None


@pytest.mark.anyio
async def test_critic_fail_fast_skips_llm_on_structural_and_duplicate():
    """Câu hỏi sai cấu trúc hoặc trùng lặp bị chặn ở lớp 0-token và KHÔNG gọi LLM."""
    mock_client = MagicMock()
    pipeline = CriticPipeline(
        solver=IndependentSolver(client=mock_client),
        bloom_evaluator=BloomEvaluator(client=mock_client),
        repairer=AutoRepairer(client=mock_client),
        fail_fast=True,
    )

    # 1. Sai cấu trúc (chỉ có 2 phương án)
    q_bad_struct = _make_q("C1-1-001", opts_count=2)
    rep1 = await pipeline.evaluate_single_question(q_bad_struct, bank_questions=[], module_clos=["CLO1"])
    assert rep1.cau_truc.pass_ is False
    assert rep1.is_all_passed is False
    assert mock_client.models.generate_content.call_count == 0

    # 2. Trùng lặp cao với ngân hàng
    q_dup = _make_q("C1-1-002", noi_dung="Định nghĩa về con trỏ trong ngôn ngữ lập trình C và vùng nhớ stack?")
    q_existing = _make_q("C1-1-000", noi_dung="Định nghĩa về con trỏ trong ngôn ngữ lập trình C và vùng nhớ stack?")
    rep2 = await pipeline.evaluate_single_question(q_dup, bank_questions=[q_existing], module_clos=["CLO1"])
    assert rep2.khong_trung.pass_ is False
    assert rep2.is_all_passed is False
    assert mock_client.models.generate_content.call_count == 0


@pytest.mark.anyio
async def test_bloom_evaluator_batch_groups_requests(monkeypatch):
    """BloomEvaluator.evaluate_batch gom nhóm 8 câu/request để giảm 80% số lần gọi API."""
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.setenv("GEMINI_API_KEY", "AQ.test_dummy_key_for_unit")

    questions = [_make_q(f"C1-1-{i:03d}", noi_dung=f"Định nghĩa khái niệm số {i} trong lập trình?", bloom="nho") for i in range(1, 11)]

    def fake_gen(model, contents, config=None):
        # Đọc id trong prompt để trả về đủ từng batch
        import re
        ids = re.findall(r'id:\s*"([^"]+)"', str(contents))
        items = [{"id": qid, "bloom_du_doan": "nho", "ly_do": "Nhận diện định nghĩa"} for qid in ids]
        return SimpleNamespace(text=json.dumps({"items": items}))

    mock_client = SimpleNamespace(models=SimpleNamespace(generate_content=MagicMock(side_effect=fake_gen)))
    evaluator = BloomEvaluator(client=mock_client)

    results = await evaluator.evaluate_batch(questions, batch_size=8)
    assert len(results) == 10
    assert all(r.pass_ is True and r.bloom_du_doan == "nho" for r in results.values())
    # 10 câu với batch_size=8 -> chỉ gọi 2 lần thay vì 10 lần!
    assert mock_client.models.generate_content.call_count == 2


@pytest.mark.anyio
async def test_generator_batches_large_cell_filters_module_and_cleans_rag_query(db_session: Session, monkeypatch):
    """Kiểm tra generator: (1) bỏ bloom khỏi RAG query, (2) lọc câu cũ theo đúng module, (3) chia batch 8 câu, (4) EssayLLMBatch hợp lệ."""
    course = CourseModel(ma_hoc_phan="OPT101", ten_hoc_phan="Cấu trúc dữ liệu", so_tin_chi=3)
    db_session.add(course)
    db_session.flush()
    m1 = ModuleModel(course_id=course.id, module_code="M1", ten="Chương 1: Mảng và Danh sách", so_tiet=15, clo_ids=["CLO1"], ma_kien_thuc="C1", noi_dung="Mảng tĩnh, danh sách liên kết")
    m2 = ModuleModel(course_id=course.id, module_code="M2", ten="Chương 2: Cây và Đồ thị", so_tiet=15, clo_ids=["CLO2"], ma_kien_thuc="C2", noi_dung="Cây nhị phân tìm kiếm, duyệt BFS/DFS")
    db_session.add_all([m1, m2])
    db_session.flush()

    # Tạo 12 câu cũ ở M1 (để thử nếu không lọc module sẽ bị M1[:10] che mất M2!) và 1 câu ở M2
    for i in range(1, 13):
        db_session.add(
            QuestionModel(
                ma=f"C1-1-{i:03d}",
                course_id=course.id,
                module_id="M1",
                clo_ids=["CLO1"],
                bloom="nho",
                loai="trac_nghiem",
                noi_dung=f"Câu hỏi cũ thuộc Module M1 số {i} không liên quan M2?",
                dap_an_dung="A",
                status="approved",
            )
        )
    db_session.add(
        QuestionModel(
            ma="C2-1-013",
            course_id=course.id,
            module_id="M2",
            clo_ids=["CLO2"],
            bloom="nho",
            loai="trac_nghiem",
            noi_dung="ĐẶC TRƯNG DUY NHẤT CỦA M2 ĐÃ TỒN TẠI TRONG NGÂN HÀNG?",
            dap_an_dung="A",
            status="approved",
        )
    )
    mat = MaterialModel(course_id=course.id, file_name="GT.pdf", file_path="/tmp/gt.pdf", file_type="pdf", file_hash="h_opt", total_chunks=1)
    db_session.add(mat)
    db_session.flush()
    db_session.add(
        MaterialChunkModel(
            material_id=mat.id,
            course_id=course.id,
            chunk_id="ck1",
            file_name="GT.pdf",
            page_or_slide="Trang 10",
            text="Cây nhị phân tìm kiếm cho phép tìm kiếm theo độ phức tạp O(log n).",
            module_id="M2",
            clo_ids=["CLO2"],
            chunk_hash="ckhash_m2",
        )
    )
    db_session.commit()

    captured_rag_queries = []
    from app.services.authoring import generator as gen_mod

    orig_retrieve = gen_mod.retrieve

    def spy_retrieve(*args, **kwargs):
        captured_rag_queries.append(kwargs.get("query", ""))
        return orig_retrieve(*args, **kwargs)

    monkeypatch.setattr(gen_mod, "retrieve", spy_retrieve)

    recorded_prompts = []
    recorded_schemas = []

    unique_topics = [
        "Nguyên lý cân bằng nhánh bằng phép quay đơn trong cây nhị phân AVL là gì?",
        "Hàng đợi FIFO được sử dụng trong thuật toán duyệt đồ thị theo chiều rộng nào?",
        "Độ phức tạp tìm kiếm trung bình trên cây nhị phân tìm kiếm cân bằng là bao nhiêu?",
        "Kỹ thuật thăm các đỉnh kề sâu nhất trước khi quay lui thuộc giải thuật nào?",
        "Cấu trúc Heap tối thiểu bảo đảm giá trị nút gốc luôn có tính chất gì?",
        "Thuật toán Dijkstra giải quyết bài toán đường đi ngắn nhất với điều kiện trọng số ra sao?",
        "Phương pháp nối kết trực tiếp trong bảng băm dùng để xử lý hiện tượng gì?",
        "Đặc điểm thứ tự duyệt nút LNR trên cây nhị phân tìm kiếm mang lại kết quả thế nào?",
        "Điều kiện dừng đệ quy khi tìm phần tử nhỏ nhất trong cây nhị phân tìm kiếm là gì?",
        "Cây khung nhỏ nhất của đồ thị vô hướng liên thông có bao nhiêu cạnh?",
    ]
    topic_cursor = 0

    essay_topics = [
        "Hãy thiết kế thuật toán xoay đơn và xoay kép để duy trì cân bằng chiều cao trên cây AVL khi chèn nút mới?",
        "Đề xuất cấu trúc hàng đợi ưu tiên dùng Binary Heap và chứng minh độ phức tạp thao tác trích xuất phần tử nhỏ nhất?",
        "Xây dựng giải thuật tìm đường đi ngắn nhất cho đồ thị có trọng số không âm bằng phương pháp tham lam Dijkstra?",
        "Phát triển cơ chế xử lý đụng độ trong bảng băm động khi hệ số tải vượt ngưỡng cho phép?",
    ]
    essay_cursor = 0

    def fake_llm(model, contents, config=None):
        nonlocal topic_cursor, essay_cursor
        prompt_str = str(contents)
        recorded_prompts.append(prompt_str)
        if config:
            recorded_schemas.append(config.get("response_schema"))
        import re
        cnt_m = re.search(r"sinh chính xác\s+(\d+)\s+câu hỏi", prompt_str)
        req_cnt = int(cnt_m.group(1)) if cnt_m else 1
        if config and config.get("response_schema") is GeneratedEssayLLMBatch:
            items = []
            for _ in range(req_cnt):
                e_stem = essay_topics[essay_cursor % len(essay_topics)]
                essay_cursor += 1
                items.append(
                    {
                        "noi_dung": e_stem,
                        "diem": 2.0,
                        "huong_dan_cham": [{"y": 1, "noi_dung": "Phân tích chi tiết thuật toán", "diem": 2.0}],
                        "clo_id": "CLO2",
                    }
                )
        else:
            items = []
            for _ in range(req_cnt):
                stem = unique_topics[topic_cursor % len(unique_topics)]
                topic_cursor += 1
                items.append(
                    {
                        "noi_dung": stem,
                        "phuong_an": [
                            {"key": "A", "text": "Phương án A"},
                            {"key": "B", "text": "Phương án B"},
                            {"key": "C", "text": "Phương án C"},
                            {"key": "D", "text": "Phương án D"},
                        ],
                        "dap_an_dung": "A",
                        "giai_thich": "Giải thích chuẩn",
                        "clo_id": "CLO2",
                    }
                )
        return SimpleNamespace(text=json.dumps({"items": items}))

    engine = QuestionGeneratorEngine(api_key="")
    engine.api_key = "AQ.dummy_test"
    engine.client = SimpleNamespace(models=SimpleNamespace(generate_content=MagicMock(side_effect=fake_llm)))

    # 1. Sinh 10 câu trắc nghiệm cho M2 -> chia thành batch 8 + batch 2
    created_mcq = await engine.generate_cell_questions(
        course_id=course.id,
        module=m2,
        bloom_level="nho",
        target_count=10,
        question_type=QuestionType.TRAC_NGHIEM,
        score_per_question=1.0,
        db=db_session,
    )
    assert len(created_mcq) == 10
    assert len(recorded_prompts) == 2  # Batch 8 + Batch 2
    assert "sinh chính xác 8 câu hỏi" in recorded_prompts[0]
    assert "sinh chính xác 2 câu hỏi" in recorded_prompts[1]
    assert "nho" not in captured_rag_queries[0].lower()  # Không chứa tên bloom trong BM25 query
    assert "ĐẶC TRƯNG DUY NHẤT CỦA M2" in recorded_prompts[0]
    assert "Câu hỏi cũ thuộc Module M1" not in recorded_prompts[0]

    # 2. Sinh 2 câu tự luận -> dùng GeneratedEssayLLMBatch (an toàn OpenAPI)
    created_essay = await engine.generate_cell_questions(
        course_id=course.id,
        module=m2,
        bloom_level="sang_tao",
        target_count=2,
        question_type=QuestionType.TU_LUAN,
        score_per_question=2.0,
        db=db_session,
    )
    assert len(created_essay) == 2
    assert recorded_schemas[-1] is GeneratedEssayLLMBatch


def test_llm_helper_parses_structured_args_json():
    """plan_with_gemini_agent parse được args_json từ AgentDecisionLLMOutput chuẩn Gemini."""
    fake_resp = SimpleNamespace(
        text=json.dumps({
            "mode": "tool_calls",
            "reply": "Đề xuất đặt lại quy mô đề 30 câu.",
            "tool_actions": [
                {"tool": "set_exam_size", "args_json": json.dumps({"new_size": 30})}
            ],
        })
    )
    fake_client = SimpleNamespace(models=SimpleNamespace(generate_content=lambda **kw: fake_resp))

    out = plan_with_gemini_agent(
        system_prompt="Assistant",
        user_message="Đặt đề thi 30 câu",
        compact_context={"course": {"id": 1}},
        allowed_tools=["set_exam_size"],
        client=fake_client,
    )
    assert out is not None
    assert out["mode"] == "tool_calls"
    assert out["tool_actions"] == [{"tool": "set_exam_size", "args": {"new_size": 30}}]
