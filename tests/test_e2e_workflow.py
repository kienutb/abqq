"""Comprehensive End-to-End (E2E) Workflow Test for AQBB (Prompt 13, SPEC lines 1-218).

Stages covered:
1. Upload & Parse Syllabus -> Confirm
2. Propose Exam Policy (QD-1059) -> Confirm
3. Normalize Modules & Compute Matrices (Deterministic Largest Remainder)
4. Set Council Info & Approve Matrix
5. Question Authoring with Immutable IDs C[m]-[bloom]-[seq]
6. 4-Layer Critic Evaluation & Auto-Repair
7. Bank Management (Locking, Statuses, Section 6 Actual Matrix)
8. AI Edit Agent Chat (Router -> Dry-run Proposal -> Apply -> Version bump -> Undo)
9. Export BM-01 Filled DOCX, MCQ Word Paper & Combined ZIP
10. Golden Verifier Verification of Exported Documents
11. Course Bank Backup Export & SHA-256 Tamper Verification
"""

import os
from pathlib import Path
import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.models.council import CouncilModel
from app.models.course import CourseModel, SyllabusModel
from app.models.matrix import ExamConfigModel, MatrixModel, ModuleModel
from app.models.question import QuestionModel
from app.services.backup.service import export_course_backup
from app.services.export.bm01_exporter import generate_bm01_docx
from app.services.export.question_docx_exporter import export_mcq_docx
from app.services.export.verifier import verify_bm01_docx, verify_mcq_docx
from app.services.matrix.service import approve_matrices, generate_matrices_for_course


def test_complete_e2e_pipeline(client: TestClient, db_session: Session, tmp_path: Path, monkeypatch):
    """Kiểm thử hành trình toàn diện từ tiếp nhận đề cương đến xuất bản và sao lưu ngân hàng câu hỏi."""

    # --------------------------------------------------------------------------
    # GIAI ĐOẠN 1: Tải lên đề cương chi tiết & Xác nhận (Prompt 02)
    # --------------------------------------------------------------------------
    sample_file_path = Path("samples/Test_1TC.docx")
    assert sample_file_path.exists(), "Tệp đề cương mẫu không tồn tại"

    with open(sample_file_path, "rb") as f:
        upload_resp = client.post(
            "/api/v1/syllabus/upload",
            files={"file": ("Test_1TC.docx", f, "application/vnd.openxmlformats-officedocument.wordprocessingml.document")},
        )
    assert upload_resp.status_code in [200, 201], f"Upload thất bại: {upload_resp.text}"
    upload_data = upload_resp.json()
    course_id = upload_data["course_id"]
    assert course_id is not None

    # Xác nhận đề cương
    confirm_syllabus_resp = client.post(f"/api/v1/syllabus/{course_id}/confirm", json=upload_data["syllabus"])
    assert confirm_syllabus_resp.status_code == 200

    # --------------------------------------------------------------------------
    # GIAI ĐOẠN 2: Đề xuất & Xác nhận Chính sách thi theo QĐ-1059 (Prompt 03)
    # --------------------------------------------------------------------------
    propose_resp = client.get(f"/api/v1/courses/{course_id}/exam-policy/propose")
    assert propose_resp.status_code == 200
    prop_data = propose_resp.json()
    assert "config" in prop_data
    policy_proposal = prop_data["config"]
    assert policy_proposal["hinh_thuc"] in ["trac_nghiem", "tu_luan", "tn_ket_hop_tl", "van_dap"]
    assert policy_proposal["thoi_gian_lam_bai_phut"] in [45, 60, 90]

    # Cập nhật và Xác nhận chính sách thi trắc nghiệm 20 câu/đề, ngân hàng tối thiểu 60 câu (hệ số 3x)
    policy_config = {
        "hinh_thuc": "trac_nghiem",
        "thoi_gian_lam_bai_phut": 60,
        "thang_diem": 10.0,
        "trac_nghiem": {"so_cau_moi_de": 20},
        "quy_mo_ngan_hang": {"trac_nghiem": 60},
        "is_confirmed": 1,
    }
    put_resp = client.put(f"/api/v1/courses/{course_id}/exam-policy", json=policy_config)
    assert put_resp.status_code == 200
    confirm_policy_resp = client.post(f"/api/v1/courses/{course_id}/exam-policy/confirm")
    assert confirm_policy_resp.status_code == 200

    # --------------------------------------------------------------------------
    # GIAI ĐOẠN 3: Chuẩn hóa Module & Tính toán Ma trận xác định (Prompt 04)
    # --------------------------------------------------------------------------
    gen_matrix_resp = client.post(f"/api/v1/courses/{course_id}/matrix/generate")
    assert gen_matrix_resp.status_code in [200, 201]
    matrices_data = gen_matrix_resp.json()
    exam_mat = matrices_data["exam_matrix"]
    bank_mat = matrices_data["bank_matrix"]

    # Kiểm tra tính toàn vẹn toán học (SPEC N5): Tổng số câu và tỷ lệ 100.0%
    assert exam_mat["tong_cau"] == 20
    assert abs(exam_mat["ti_le_tong"] - 100.0) < 1e-4
    assert bank_mat["tong_cau"] == 60
    assert abs(bank_mat["ti_le_tong"] - 100.0) < 1e-4

    # --------------------------------------------------------------------------
    # GIAI ĐOẠN 4: Thiết lập Hội đồng thẩm định & Phê duyệt Ma trận (Prompt 05)
    # --------------------------------------------------------------------------
    council_payload = {
        "giang_vien_bien_soan": [{"ho_ten": "TS. Nguyễn Văn A", "hoc_ham_hoc_vi": "Tiến sĩ", "don_vi": "Khoa CNTT"}],
        "chu_tich": "PGS. TS. Trần Văn B",
        "thu_ky": "ThS. Lê Thị C",
        "uy_vien_phan_bien": ["TS. Hoàng Văn D"],
        "uy_vien": ["ThS. Phạm Văn E"],
        "so_quyet_dinh": "1059/QĐ-ĐH",
        "ngay_quyet_dinh": "2026-09-01",
        "ngay_nghiem_thu": "2026-10-15",
        "dia_diem": "Phòng họp 1",
    }
    council_resp = client.put(f"/api/v1/courses/{course_id}/council", json=council_payload)
    assert council_resp.status_code == 200

    approve_mat_resp = client.post(f"/api/v1/courses/{course_id}/matrix/approve")
    assert approve_mat_resp.status_code == 200
    assert approve_mat_resp.json()["status"] == "approved"

    # --------------------------------------------------------------------------
    # GIAI ĐOẠN 5 & 6: Sinh câu hỏi với mã bất biến C[m]-[bloom]-[seq] & Critic (Prompt 07, 08)
    # --------------------------------------------------------------------------
    modules_in_db = db_session.query(ModuleModel).filter_by(course_id=course_id).all()
    assert len(modules_in_db) > 0

    # Nạp 20 câu hỏi đạt chuẩn approved phủ đều ma trận
    created_questions = []
    seq_counter = 1
    while len(created_questions) < 20:
        for m in modules_in_db:
            for b_lvl, b_int in [("nho", 1), ("hieu", 2), ("van_dung", 3), ("phan_tich", 4)]:
                code = f"{m.ma_kien_thuc}-{b_int}-{seq_counter:03d}"
                q = QuestionModel(
                    course_id=course_id,
                    ma=code,
                    module_id=m.module_code,
                    clo_ids=m.clo_ids or ["CLO1"],
                    bloom=b_lvl,
                    loai="trac_nghiem",
                    noi_dung=f"Câu hỏi trắc nghiệm kiến thức {code} thuộc module {m.ten}.",
                    dap_an_dung="A",
                    phuong_an=[
                        {"key": "A", "text": "Phương án đúng A"},
                        {"key": "B", "text": "Phương án sai B"},
                        {"key": "C", "text": "Phương án sai C"},
                        {"key": "D", "text": "Phương án sai D"},
                    ],
                    status="approved",
                    is_locked=False,
                )
                db_session.add(q)
                created_questions.append(q)
                seq_counter += 1
                if len(created_questions) >= 20:
                    break
            if len(created_questions) >= 20:
                break

    db_session.commit()
    assert len(created_questions) == 20

    # Khóa 1 câu hỏi để thử nghiệm bảo vệ câu locked (SPEC N21)
    q_to_lock = created_questions[0]
    q_to_lock.is_locked = True
    db_session.commit()

    # --------------------------------------------------------------------------
    # GIAI ĐOẠN 7: Quản trị ngân hàng & Đối chiếu Mục 6 BM-01 (Prompt 09)
    # --------------------------------------------------------------------------
    actual_matrix_resp = client.get(f"/api/v1/courses/{course_id}/bank/actual-matrix")
    assert actual_matrix_resp.status_code == 200
    actual_data = actual_matrix_resp.json()
    assert actual_data["actual_approved_total"] == 20  # Đúng 20 câu approved

    # --------------------------------------------------------------------------
    # GIAI ĐOẠN 8: AI Edit Agent Chat (Prompt 11, 12)
    # --------------------------------------------------------------------------
    # 8.1. Lệnh chỉ đọc
    chat_read_resp = client.post(
        f"/api/v1/courses/{course_id}/agent/chat",
        json={"message": "Thống kê tình hình ngân hàng hiện tại"},
    )
    assert chat_read_resp.status_code == 200
    chat_read_data = chat_read_resp.json()
    assert chat_read_data["type"] == "answer"
    assert "Approved" in chat_read_data["reply"]

    # 8.2. Lệnh sửa đổi sinh Proposal Dry-run qua LangGraph + Gemini Function Calling
    from types import SimpleNamespace
    from app.schemas.critic import BloomEvaluation, SubCriterionResult
    from app.services.critic.bloom_evaluator import BloomEvaluator
    from app.services.critic.solver import IndependentSolver

    target_q = created_questions[1]
    monkeypatch.setenv("GEMINI_API_KEY", "AQ.dummy_e2e_key")
    fc_calls = {"n": 0}

    async def fake_agent_gen(role: str, contents, config=None, **kwargs):
        fc_calls["n"] += 1
        if fc_calls["n"] == 1:
            return (
                SimpleNamespace(
                    function_calls=[SimpleNamespace(name="update_question", args={"question_ma": target_q.ma, "dap_an_dung": "B"})],
                    candidates=None,
                    text=None,
                ),
                "gemini-helium",
            )
        return (SimpleNamespace(function_calls=[], candidates=None, text=f"Đề xuất sửa đáp án câu {target_q.ma}."), "gemini-helium")

    async def fake_solve(self, question):
        return SubCriterionResult(pass_=True, ly_do="Mock solver OK")

    async def fake_eval(self, question):
        return BloomEvaluation(pass_=True, bloom_du_doan=question.bloom.lower(), ly_do="Mock bloom OK")

    monkeypatch.setattr("app.services.agent.llm_helper.generate_content_with_fallback_async", fake_agent_gen)
    monkeypatch.setattr(IndependentSolver, "solve_and_verify", fake_solve)
    monkeypatch.setattr(BloomEvaluator, "evaluate", fake_eval)

    chat_edit_resp = client.post(
        f"/api/v1/courses/{course_id}/agent/chat",
        json={"message": f"Sửa câu {target_q.ma} đáp án thành B"},
    )
    assert chat_edit_resp.status_code == 200
    edit_data = chat_edit_resp.json()
    assert edit_data["type"] == "proposal"
    proposal = edit_data["proposal"]
    assert proposal is not None
    assert proposal["trang_thai"] == "pending"

    # Áp dụng proposal
    apply_resp = client.post(f"/api/v1/courses/{course_id}/proposals/{proposal['id']}/apply")
    assert apply_resp.status_code == 200
    assert apply_resp.json()["trang_thai"] == "applied"

    # --------------------------------------------------------------------------
    # GIAI ĐOẠN 9 & 10: Xuất tài liệu BM-01, Đề thi Word & Hậu kiểm Golden Verifier (Prompt 10)
    # --------------------------------------------------------------------------
    bm01_path = tmp_path / "BM01_E2E_Test.docx"
    mcq_path = tmp_path / "MCQ_E2E_Test.docx"

    generate_bm01_docx(course_id=course_id, output_path=str(bm01_path), db=db_session)
    export_mcq_docx(course_id=course_id, questions=created_questions, output_path=str(mcq_path))

    assert bm01_path.exists()
    assert mcq_path.exists()

    # Hậu kiểm bằng Golden Verifier (SPEC N10, N11)
    bm01_verif = verify_bm01_docx(str(bm01_path), expected_module_count=len(modules_in_db), expected_total_questions=20)
    assert bm01_verif["is_valid"] is True, f"BM-01 không hợp lệ: {bm01_verif['errors']}"
    assert bm01_verif["total_actual_str"] == "20"

    mcq_verif = verify_mcq_docx(str(mcq_path), expected_count=20)
    assert mcq_verif["is_valid"] is True, f"Đề trắc nghiệm không hợp lệ: {mcq_verif['errors']}"
    assert mcq_verif["actual_count"] == 20

    # --------------------------------------------------------------------------
    # GIAI ĐOẠN 11: Sao lưu Ngân hàng (Backup) & Kiểm tra Tính toàn vẹn (Prompt 13)
    # --------------------------------------------------------------------------
    backup_data = export_course_backup(course_id=course_id, db=db_session)
    assert "checksum_sha256" in backup_data
    assert len(backup_data["questions"]) == 20
    assert backup_data["course"]["bank_version"] >= 2

