"""Proposal Engine managing lifecycle of EditProposals: dry-run, apply, reject, and undo (Prompt 11, SPEC N18, N19, N20, N21, N22, N23)."""

from typing import Any, Dict, List, Optional
from sqlalchemy.orm import Session

from app.core.errors import AQBBException, EntityNotFoundException
from app.core.logging import get_logger
from app.models.course import CourseModel
from app.models.matrix import MatrixModel
from app.models.proposal import AuditLogModel, EditProposalModel
from app.models.question import QuestionModel
from app.schemas.proposal import EditProposal, ProposalDiff, ProposalScope, ProposalStatus, ProposalCriticSummary
from app.services.agent.sandbox import DryRunSandbox
from app.services.agent.tools import TOOL_REGISTRY, tool_run_critic

logger = get_logger(__name__)


def create_proposal(
    course_id: int,
    lenh_goc: str,
    tool_actions: List[Dict[str, Any]],
    db: Session,
    user_id: str = "giang_vien",
) -> EditProposal:
    """Tạo đề xuất chỉnh sửa sau lượt chạy mô phỏng Dry-run sandbox 100% an toàn."""
    sandbox = DryRunSandbox(course_id=course_id, db=db)
    proposal, before_snapshot = sandbox.execute_dry_run(
        lenh_goc=lenh_goc,
        tool_actions=tool_actions,
        user_id=user_id,
    )

    # Lưu proposal vào CSDL với trạng thái pending
    db_proposal = EditProposalModel(
        id=proposal.id,
        course_id=course_id,
        lenh_goc=proposal.lenh_goc,
        pham_vi=proposal.pham_vi.value,
        thao_tac=[a.model_dump() for a in proposal.thao_tac],
        diff=proposal.diff.model_dump(),
        canh_bao=proposal.canh_bao,
        critic=proposal.critic.model_dump(),
        before_snapshot=before_snapshot,
        trang_thai="pending",
        nguoi_dung=user_id,
    )
    db.add(db_proposal)
    db.commit()

    logger.info("Đã tạo EditProposal %s cho học phần %d (phạm vi: %s)", proposal.id, course_id, proposal.pham_vi.value)
    return proposal


def discard_empty_proposal_if_noop(
    proposal: EditProposal,
    tool_actions: List[Dict[str, Any]],
    db: Session,
    llm_reply: Optional[str] = None,
) -> Optional[str]:
    """Nếu proposal không tạo ra thay đổi thực tế nào (0 câu và 0 ô ma trận), không hiển thị proposal rỗng."""
    has_diff = bool(proposal.diff.cau_hoi or proposal.diff.ma_tran)
    if has_diff:
        return None
    # Cho phép tool sync_matrices giữ behavior đề xuất nếu người dùng chủ đích đồng bộ ma trận
    if any(a.get("tool") == "sync_matrices" for a in tool_actions):
        return None

    db.query(EditProposalModel).filter_by(id=proposal.id).delete(synchronize_session=False)
    db.commit()

    is_critic_only = all(a.get("tool") == "run_critic" for a in tool_actions)
    if is_critic_only:
        c_sum = proposal.critic
        base_msg = (
            f"📋 **Kết quả kiểm tra cấu trúc ngân hàng:**\n"
            f"- Đạt chuẩn: **{c_sum.dat} câu** | Cần xem xét: **{c_sum.khong_dat} câu**.\n"
            f"- Toàn bộ câu hỏi đạt chuẩn hiện giữ nguyên trạng thái (`0` câu cần chỉnh sửa)."
        )
        return f"{llm_reply}\n\n{base_msg}" if llm_reply else base_msg

    if llm_reply:
        return f"{llm_reply}\n\n_(Không phát sinh thay đổi nào trong cơ sở dữ liệu vì trạng thái hiện tại đã khớp.)_"
    return "Không có thay đổi dữ liệu nào phát sinh (dữ liệu hiện tại đã ở đúng trạng thái bạn yêu cầu)."


def apply_proposal(
    proposal_id: str,
    db: Session,
    user_id: str = "giang_vien",
) -> EditProposal:
    """
    Áp dụng đề xuất trong một Database Transaction duy nhất (All-or-Nothing).
    Chỉ thực thi khi người dùng xác nhận (SPEC N19).
    Kiểm tra câu locked, chạy lại Critic cho câu sửa (SPEC N20), tăng phiên bản ngân hàng (SPEC N23).
    """
    prop = db.query(EditProposalModel).filter_by(id=proposal_id).first()
    if not prop:
        raise EntityNotFoundException("Bản đề xuất (EditProposal)", proposal_id)

    if prop.trang_thai != "pending":
        raise AQBBException(
            code="INVALID_PROPOSAL_STATUS",
            message=f"Bản đề xuất {proposal_id} đang ở trạng thái '{prop.trang_thai}', chỉ có thể áp dụng đề xuất 'pending'.",
        )

    course = db.query(CourseModel).filter_by(id=prop.course_id).first()
    if not course:
        raise EntityNotFoundException("Học phần", str(prop.course_id))

    # Kiểm tra bảo vệ câu locked trước khi thực thi
    actions = prop.thao_tac or []
    for act in actions:
        tool_name = act.get("tool")
        args = act.get("args", {})
        q_ma = args.get("question_ma")
        if q_ma:
            q = db.query(QuestionModel).filter_by(course_id=prop.course_id, ma=q_ma).first()
            if q and q.is_locked:
                raise AQBBException(
                    code="QUESTION_LOCKED",
                    message=f"Câu hỏi {q_ma} đã bị khóa (is_locked=True), không thể áp dụng thay đổi.",
                )

    affected_question_mas = []

    # Bắt đầu thực thi các công cụ trong transaction
    try:
        for act in actions:
            tool_name = act.get("tool")
            args = act.get("args", {})
            if tool_name not in TOOL_REGISTRY:
                raise AQBBException(code="UNKNOWN_TOOL", message=f"Không tìm thấy công cụ '{tool_name}'")

            tool_meta = TOOL_REGISTRY[tool_name]
            schema_cls = tool_meta["args_schema"]
            validated_args = schema_cls(**args)
            func = tool_meta["func"]

            # Thực thi trực tiếp trên database session
            func(prop.course_id, db, **validated_args.model_dump())

            q_ma = args.get("question_ma")
            if q_ma:
                affected_question_mas.append(q_ma)

        # Chạy lại Critic cho các câu bị sửa đổi (SPEC N20)
        if affected_question_mas:
            tool_run_critic(prop.course_id, db, question_mas=affected_question_mas)

        # Tăng phiên bản ngân hàng (SPEC N23)
        course.bank_version = (course.bank_version or 1) + 1

        # Ghi Audit Log truy vết
        audit = AuditLogModel(
            course_id=prop.course_id,
            entity_type="edit_proposal",
            entity_id=prop.id,
            action="apply_proposal",
            before_state=prop.diff,
            after_state={"status": "applied", "bank_version": course.bank_version},
            user_id=user_id,
        )
        db.add(audit)

        # Cập nhật trạng thái proposal
        prop.trang_thai = "applied"
        db.commit()

        logger.info("Đã áp dụng thành công EditProposal %s (bank_version: %d)", prop.id, course.bank_version)

        return _db_model_to_schema(prop)

    except Exception as e:
        db.rollback()
        logger.error("Lỗi khi áp dụng EditProposal %s: %s", prop.id, str(e), exc_info=True)
        raise e


def reject_proposal(
    proposal_id: str,
    db: Session,
    user_id: str = "giang_vien",
) -> EditProposal:
    """Từ chối / Hủy bản đề xuất chỉnh sửa."""
    prop = db.query(EditProposalModel).filter_by(id=proposal_id).first()
    if not prop:
        raise EntityNotFoundException("Bản đề xuất (EditProposal)", proposal_id)

    if prop.trang_thai != "pending":
        raise AQBBException(
            code="INVALID_PROPOSAL_STATUS",
            message=f"Chỉ có thể từ chối đề xuất đang ở trạng thái 'pending' (hiện tại: {prop.trang_thai}).",
        )

    prop.trang_thai = "rejected"
    audit = AuditLogModel(
        course_id=prop.course_id,
        entity_type="edit_proposal",
        entity_id=prop.id,
        action="reject_proposal",
        before_state={"status": "pending"},
        after_state={"status": "rejected"},
        user_id=user_id,
    )
    db.add(audit)
    db.commit()

    logger.info("Đã từ chối EditProposal %s", prop.id)
    return _db_model_to_schema(prop)


def undo_proposal(
    course_id: int,
    proposal_id: Optional[str],
    db: Session,
    user_id: str = "giang_vien",
) -> Dict[str, Any]:
    """
    Hoàn tác một đề xuất đã áp dụng theo thứ tự LIFO ngược lại (SPEC N23).
    Khôi phục trạng thái CSDL từ before_snapshot.
    """
    if proposal_id:
        prop = db.query(EditProposalModel).filter_by(id=proposal_id, course_id=course_id).first()
    else:
        # Lấy proposal applied gần nhất
        prop = (
            db.query(EditProposalModel)
            .filter_by(course_id=course_id, trang_thai="applied")
            .order_by(EditProposalModel.created_at.desc())
            .first()
        )

    if not prop:
        raise AQBBException(code="NO_PROPOSAL_TO_UNDO", message="Không tìm thấy đề xuất đã áp dụng để hoàn tác.")

    if prop.trang_thai != "applied":
        raise AQBBException(
            code="INVALID_UNDO_STATUS",
            message=f"Chỉ có thể hoàn tác đề xuất có trạng thái 'applied' (hiện tại: {prop.trang_thai}).",
        )

    # Kiểm tra xem có proposal nào được applied sau proposal này không (bắt buộc LIFO)
    later_prop = (
        db.query(EditProposalModel)
        .filter(
            EditProposalModel.course_id == course_id,
            EditProposalModel.trang_thai == "applied",
            EditProposalModel.created_at > prop.created_at,
        )
        .first()
    )
    if later_prop:
        raise AQBBException(
            code="LIFO_ORDER_REQUIRED",
            message=f"Không thể hoàn tác đề xuất {prop.id} vì có đề xuất mới hơn ({later_prop.id}) đã áp dụng. Vui lòng hoàn tác theo thứ tự ngược lại.",
        )

    snap = prop.before_snapshot or {}
    if not snap:
        raise AQBBException(code="NO_SNAPSHOT_DATA", message="Không có dữ liệu snapshot trước đó để hoàn tác.")

    course = db.query(CourseModel).filter_by(id=course_id).first()

    # 1. Khôi phục Ma trận nếu có trong snapshot
    if "exam_matrix" in snap and snap["exam_matrix"]:
        exam_mat = db.query(MatrixModel).filter_by(course_id=course_id, matrix_type="exam_matrix").first()
        if exam_mat:
            exam_mat.rows = snap["exam_matrix"].get("rows", [])
            exam_mat.tong_cau = snap["exam_matrix"].get("tong_cau", 0)
            exam_mat.ti_le_tong = snap["exam_matrix"].get("ti_le_tong", 100.0)
            exam_mat.is_approved = snap["exam_matrix"].get("is_approved", 0)

    if "bank_matrix" in snap and snap["bank_matrix"]:
        bank_mat = db.query(MatrixModel).filter_by(course_id=course_id, matrix_type="bank_matrix").first()
        if bank_mat:
            bank_mat.rows = snap["bank_matrix"].get("rows", [])
            bank_mat.tong_cau = snap["bank_matrix"].get("tong_cau", 0)
            bank_mat.ti_le_tong = snap["bank_matrix"].get("ti_le_tong", 100.0)
            bank_mat.is_approved = snap["bank_matrix"].get("is_approved", 0)

    # 2. Khôi phục Câu hỏi
    snap_questions = snap.get("questions", {})
    # Các câu hỏi hiện có trong CSDL
    current_questions = db.query(QuestionModel).filter_by(course_id=course_id).all()
    for q in current_questions:
        if q.ma in snap_questions:
            # Khôi phục lại trạng thái cũ
            old_data = snap_questions[q.ma]
            q.noi_dung = old_data.get("noi_dung")
            q.phuong_an = old_data.get("phuong_an")
            q.dap_an_dung = old_data.get("dap_an_dung")
            q.giai_thich = old_data.get("giai_thich")
            q.co_dinh = old_data.get("co_dinh")
            q.diem = old_data.get("diem")
            q.huong_dan_cham = old_data.get("huong_dan_cham")
            q.status = old_data.get("status")
            q.bloom = old_data.get("bloom")
            q.module_id = old_data.get("module_id")
            q.is_locked = old_data.get("is_locked", False)
        else:
            # Câu hỏi mới sinh trong proposal bị undo -> chuyển sang archived
            q.status = "archived"

    # 3. Cập nhật trạng thái proposal
    prop.trang_thai = "undone"

    # 4. Ghi Audit Log
    audit = AuditLogModel(
        course_id=course_id,
        entity_type="edit_proposal",
        entity_id=prop.id,
        action="undo_proposal",
        before_state={"status": "applied"},
        after_state={"status": "undone"},
        user_id=user_id,
    )
    db.add(audit)
    db.commit()

    logger.info("Đã hoàn tác thành công EditProposal %s cho học phần %d", prop.id, course_id)

    return {
        "proposal_id": prop.id,
        "course_id": course_id,
        "status": "undone",
        "message": f"Đã hoàn tác thành công đề xuất {prop.id} và khôi phục trạng thái trước đó.",
    }


def _db_model_to_schema(model: EditProposalModel) -> EditProposal:
    """Chuyển đổi EditProposalModel sang Pydantic EditProposal schema."""
    return EditProposal(
        id=model.id,
        lenh_goc=model.lenh_goc,
        pham_vi=ProposalScope(model.pham_vi),
        thao_tac=model.thao_tac or [],
        diff=ProposalDiff(**(model.diff or {})),
        canh_bao=model.canh_bao or [],
        critic=ProposalCriticSummary(**(model.critic or {})),
        trang_thai=ProposalStatus(model.trang_thai),
        nguoi_dung=model.nguoi_dung,
        thoi_gian=model.created_at,
    )

