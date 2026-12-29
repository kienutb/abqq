"""Proposal Engine managing lifecycle of EditProposals: dry-run, apply, reject, and LIFO undo (SPEC N18-N23)."""

import asyncio
import sqlite3
from datetime import datetime, timedelta
from typing import Any, Dict, List, Optional
from sqlalchemy import Update, exists, update
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session, aliased

from app.core.errors import AQBBException, EntityNotFoundException
from app.core.logging import get_logger
from app.models.course import CourseModel
from app.models.matrix import ExamConfigModel, MatrixModel, ModuleModel
from app.models.proposal import AuditLogModel, EditProposalModel
from app.models.question import CriticReportModel, QuestionModel
from app.schemas.proposal import (
    EditProposal,
    ProposalCriticSummary,
    ProposalDiff,
    ProposalScope,
    ProposalStatus,
)
from app.services.agent.sandbox import DryRunSandbox, capture_course_snapshot
from app.services.agent.tools import (
    TOOL_REGISTRY,
    _invalidate_faiss_index_safely,
    tool_run_critic,
    tool_run_critic_async,
)

logger = get_logger(__name__)

# Các tool thay đổi nội dung / vị trí câu hỏi cần chạy lại Critic (N20)
_CONTENT_MUTATION_TOOLS = {
    "update_question",
    "regenerate_question",
    "add_questions",
    "restore_question",
    "reassign_module",
}


def _persist_proposal_record(
    course_id: int,
    proposal: EditProposal,
    before_snapshot: Dict[str, Any],
    user_id: str,
    db: Session,
) -> EditProposal:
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
        requires_large_batch_confirm=proposal.requires_large_batch_confirm,
        affected_question_count=proposal.affected_question_count,
        trang_thai="pending",
        nguoi_dung=user_id,
        applied_at=None,
    )
    db.add(db_proposal)
    db.commit()
    logger.info(
        "Đã tạo EditProposal %s cho học phần %d (phạm vi: %s, affected=%d, large_batch=%s)",
        proposal.id,
        course_id,
        proposal.pham_vi.value,
        proposal.affected_question_count,
        proposal.requires_large_batch_confirm,
    )
    return proposal


async def create_proposal_async(
    course_id: int,
    lenh_goc: str,
    tool_actions: List[Dict[str, Any]],
    db: Session,
    user_id: str = "giang_vien",
) -> EditProposal:
    """Tạo đề xuất chỉnh sửa bất đồng bộ sau lượt chạy mô phỏng Dry-run sandbox 100% an toàn."""
    sandbox = DryRunSandbox(course_id=course_id, db=db)
    proposal, before_snapshot = await sandbox.execute_dry_run_async(
        lenh_goc=lenh_goc,
        tool_actions=tool_actions,
        user_id=user_id,
    )
    return _persist_proposal_record(course_id, proposal, before_snapshot, user_id, db)


def create_proposal(
    course_id: int,
    lenh_goc: str,
    tool_actions: List[Dict[str, Any]],
    db: Session,
    user_id: str = "giang_vien",
) -> EditProposal:
    """Tạo đề xuất chỉnh sửa đồng bộ sau lượt chạy mô phỏng Dry-run sandbox."""
    sandbox = DryRunSandbox(course_id=course_id, db=db)
    proposal, before_snapshot = sandbox.execute_dry_run(
        lenh_goc=lenh_goc,
        tool_actions=tool_actions,
        user_id=user_id,
    )
    return _persist_proposal_record(course_id, proposal, before_snapshot, user_id, db)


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


def _apply_pregenerated_diff_if_available(
    prop: EditProposalModel,
    tool_name: str,
    args: Dict[str, Any],
    db: Session,
) -> Optional[List[str]]:
    """Nếu Dry-run đã sinh trước câu hỏi cho add_questions/regenerate_question, áp dụng đúng nội dung đã xem trước."""
    diff_qs = (prop.diff or {}).get("cau_hoi") or []
    if tool_name == "add_questions":
        target_mod = args.get("module_id")
        target_bloom = args.get("bloom")
        target_count = int(args.get("count", 1))
        matched_new: List[Dict[str, Any]] = []
        for item in diff_qs:
            if not isinstance(item, dict):
                continue
            truoc = item.get("truoc") or {}
            sau = item.get("sau") or {}
            if not truoc and sau.get("module_id") == target_mod and sau.get("bloom") == target_bloom:
                ma = item.get("ma") or sau.get("ma")
                if ma and not db.query(QuestionModel).filter_by(course_id=prop.course_id, ma=ma).first():
                    matched_new.append({"ma": ma, "sau": sau})
        if len(matched_new) >= target_count:
            created_mas: List[str] = []
            for entry in matched_new[:target_count]:
                sau = entry["sau"]
                ma = entry["ma"]
                q = QuestionModel(
                    course_id=prop.course_id,
                    ma=ma,
                    module_id=sau.get("module_id", target_mod),
                    clo_ids=sau.get("clo_ids") or ["CLO1"],
                    bloom=sau.get("bloom", target_bloom),
                    loai=sau.get("loai", args.get("loai", "trac_nghiem")),
                    noi_dung=sau.get("noi_dung", ""),
                    phuong_an=sau.get("phuong_an"),
                    dap_an_dung=sau.get("dap_an_dung"),
                    co_dinh=sau.get("co_dinh"),
                    loai_cau=sau.get("loai_cau"),
                    giai_thich=sau.get("giai_thich"),
                    diem=sau.get("diem"),
                    huong_dan_cham=sau.get("huong_dan_cham"),
                    source_refs=sau.get("source_refs") or ["de_cuong"],
                    status=sau.get("status", "draft"),
                    is_locked=False,
                )
                db.add(q)
                created_mas.append(ma)
            db.flush()
            return created_mas

    elif tool_name == "regenerate_question":
        q_ma = args.get("question_ma")
        for item in diff_qs:
            if isinstance(item, dict) and item.get("ma") == q_ma and item.get("truoc"):
                sau = item.get("sau") or {}
                if "noi_dung" in sau:
                    q = db.query(QuestionModel).filter_by(course_id=prop.course_id, ma=q_ma).first()
                    if not q:
                        return None
                    if q.is_locked:
                        raise AQBBException(
                            code="QUESTION_LOCKED",
                            message=f"Câu hỏi {q_ma} đã bị khóa, không thể sinh lại.",
                            status_code=409,
                        )
                    for field in ("noi_dung", "phuong_an", "dap_an_dung", "giai_thich", "co_dinh", "diem", "huong_dan_cham", "source_refs"):
                        if field in sau:
                            setattr(q, field, sau[field])
                    q.status = "repaired"
                    q.needs_regen = False
                    db.flush()
                    return [q_ma]
    return None


async def apply_proposal_async(
    proposal_id: str,
    db: Session,
    user_id: str = "giang_vien",
    course_id: Optional[int] = None,
    confirm_large_batch: bool = False,
    revision_item_tt: Optional[int] = None,
) -> EditProposal:
    """Phiên bản bất đồng bộ của apply_proposal (N19, N20, N21, N23 + IDOR guard)."""
    return await _apply_proposal_impl(
        proposal_id=proposal_id,
        db=db,
        user_id=user_id,
        course_id=course_id,
        confirm_large_batch=confirm_large_batch,
        revision_item_tt=revision_item_tt,
    )


def apply_proposal(
    proposal_id: str,
    db: Session,
    user_id: str = "giang_vien",
    course_id: Optional[int] = None,
    confirm_large_batch: bool = False,
) -> EditProposal:
    """Phiên bản đồng bộ của apply_proposal (phục vụ các test unit đồng bộ)."""
    try:
        asyncio.get_running_loop()
        raise RuntimeError("Gọi apply_proposal_async trong ngữ cảnh async.")
    except RuntimeError as exc:
        if "ngữ cảnh async" in str(exc):
            raise
        return asyncio.run(
            _apply_proposal_impl(
                proposal_id=proposal_id,
                db=db,
                user_id=user_id,
                course_id=course_id,
                confirm_large_batch=confirm_large_batch,
            )
        )


def _check_preview_cells(actions: list, before: dict, current: dict) -> None:
    """Compare only cells explicitly targeted by set_cell or move_between_cells."""
    targets = set()
    for action in actions:
        args = action.get("args") or {}
        if action["tool"] == "set_cell":
            targets.add((args["matrix_type"], args["module_id"], args["bloom_level"]))
        elif action["tool"] == "move_between_cells":
            for side in ("from", "to"):
                targets.add((args["matrix_type"], args[f"{side}_module"], args[f"{side}_bloom"]))

    def cells(snapshot):
        return {
            (kind, row.get("module_id") or row.get("module_code")): row.get("bloom", {})
            for kind in ("exam_matrix", "bank_matrix")
            for row in snapshot.get(kind, {}).get("rows", [])
        }

    if not targets:
        return
    previous, latest = cells(before), cells(current)
    for kind, module, level in sorted(targets):
        key = (kind, module)
        if key not in previous or key not in latest or previous[key].get(level, 0) != latest[key].get(level, 0):
            raise AQBBException(
                code="STALE_PROPOSAL",
                message=f"Ô ma trận của {module} đã thay đổi từ lúc xem trước. Hãy chọn Sửa lại để tạo đề xuất mới.",
                status_code=409,
                details={"matrix_type": kind, "module_id": module, "bloom": level},
            )


def _claim_bank_version(db: Session, prop: EditProposalModel, version: int) -> None:
    """Reserve this version before tools run. Rollback restores the counter."""
    pending = exists().where(
        EditProposalModel.id == prop.id,
        EditProposalModel.course_id == prop.course_id,
        EditProposalModel.trang_thai == "pending",
    )
    statement = (
        update(CourseModel)
        .where(CourseModel.id == prop.course_id, CourseModel.bank_version == version, pending)
        .values(bank_version=version + 1)
        .execution_options(synchronize_session=False)
    )
    _guarded_update(db, statement)


def _guarded_update(db: Session, statement: Update) -> None:
    """Acquire the write transaction only if the decision is still valid."""
    try:
        _execute_guarded_update(db, statement)
    except Exception:
        db.rollback()
        raise


def _execute_guarded_update(db: Session, statement: Update) -> None:
    connection = db.connection()
    sqlite = connection.dialect.name == "sqlite"
    if sqlite:
        # A second synchronous write must not block the event loop during Critic.
        timeout = connection.exec_driver_sql("PRAGMA busy_timeout").scalar_one()
        connection.exec_driver_sql("PRAGMA busy_timeout=0")
    try:
        claimed = connection.execute(statement).rowcount
    except OperationalError as exc:
        code = getattr(exc.orig, "sqlite_errorcode", 0) & 0xFF
        if not sqlite or code not in (sqlite3.SQLITE_BUSY, sqlite3.SQLITE_LOCKED):
            raise
        raise AQBBException(
            "BANK_BUSY", "Có thao tác ghi đang diễn ra. Vui lòng thử lại sau.", 409
        ) from None
    finally:
        if sqlite:
            connection.exec_driver_sql(f"PRAGMA busy_timeout={int(timeout)}")
    if claimed != 1:
        raise AQBBException(
            "PROPOSAL_CONFLICT",
            "Ngân hàng hoặc đề xuất vừa thay đổi. Hãy tải lại và kiểm tra trước khi xác nhận.",
            409,
        )


async def _apply_proposal_impl(
    proposal_id: str,
    db: Session,
    user_id: str,
    course_id: Optional[int],
    confirm_large_batch: bool,
    revision_item_tt: Optional[int] = None,
) -> EditProposal:
    query = db.query(EditProposalModel).filter_by(id=proposal_id)
    if course_id is not None:
        query = query.filter_by(course_id=course_id)
    prop = query.first()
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

    actions = prop.thao_tac or []

    # N19: Kiểm tra xác nhận lớp 2 cho thao tác lớn (>= 10 câu) hoặc có lưu trữ (archive_question)
    has_archive_op = any(act.get("tool") == "archive_question" for act in actions)
    affected_cnt = int(prop.affected_question_count or len((prop.diff or {}).get("cau_hoi") or []))
    needs_confirm = bool(prop.requires_large_batch_confirm) or (affected_cnt >= 10) or has_archive_op
    if needs_confirm and not confirm_large_batch:
        raise AQBBException(
            code="LARGE_BATCH_CONFIRM_REQUIRED",
            message=(
                f"Đề xuất {proposal_id} là thao tác lớn (ảnh hưởng {affected_cnt} câu hỏi hoặc có lưu trữ câu hỏi). "
                "Vui lòng xác nhận lại (confirm_large_batch=True) theo SPEC N19."
            ),
            status_code=409,
            details={
                "proposal_id": proposal_id,
                "affected_question_count": affected_cnt,
                "has_archive": has_archive_op,
            },
        )

    # N21: Chặn các thao tác chỉnh sửa/xóa trên câu locked (nhưng CHO PHÉP unlock_question!)
    for act in actions:
        tool_name = act.get("tool")
        if tool_name == "unlock_question":
            continue
        args = act.get("args", {})
        q_ma = args.get("question_ma")
        if q_ma:
            q = db.query(QuestionModel).filter_by(course_id=prop.course_id, ma=q_ma).first()
            if q and q.is_locked:
                raise AQBBException(
                    code="QUESTION_LOCKED",
                    message=f"Câu hỏi {q_ma} đã bị khóa (is_locked=True), không thể áp dụng thay đổi.",
                    status_code=409,
                    details={"question_ma": q_ma},
                )

    # Chụp snapshot ngay tại thời điểm trước khi apply để LIFO Undo khôi phục chính xác trạng thái liền kề
    current = capture_course_snapshot(prop.course_id, db)
    _check_preview_cells(actions, prop.before_snapshot or {}, current)
    # N19: the approved before/after values must still reflect the selected questions.
    for change in (prop.diff or {}).get("cau_hoi") or []:
        ma = change["ma"]
        expected = change.get("truoc") or {}
        actual = current["questions"].get(ma)
        if (not expected and actual is not None) or (
            expected and (actual is None or any(actual.get(k) != v for k, v in expected.items()))
        ):
            raise AQBBException(
                code="STALE_PROPOSAL",
                message=f"Câu {ma} đã thay đổi từ lúc xem trước. Hãy chọn Sửa lại để tạo đề xuất mới.",
                status_code=409,
                details={"question_ma": ma},
            )
    content_mutated_mas: List[str] = []
    try:
        _claim_bank_version(db, prop, current["bank_version"])
        db.refresh(course, attribute_names=["bank_version"])
        prop.before_snapshot = current
        for act in actions:
            tool_name = act.get("tool")
            args = act.get("args", {})
            if tool_name not in TOOL_REGISTRY:
                raise AQBBException(code="UNKNOWN_TOOL", message=f"Không tìm thấy công cụ '{tool_name}'")

            pregenerated_mas = _apply_pregenerated_diff_if_available(prop, tool_name, args, db)
            if pregenerated_mas is not None:
                content_mutated_mas.extend(pregenerated_mas)
                continue

            tool_meta = TOOL_REGISTRY[tool_name]
            schema_cls = tool_meta["args_schema"]
            validated_args = schema_cls(**args)

            if "async_func" in tool_meta:
                res = await tool_meta["async_func"](prop.course_id, db, **validated_args.model_dump())
            else:
                res = tool_meta["func"](prop.course_id, db, **validated_args.model_dump())

            if tool_name in _CONTENT_MUTATION_TOOLS:
                if tool_name == "add_questions" and isinstance(res, list):
                    for item in res:
                        if isinstance(item, dict) and item.get("ma"):
                            content_mutated_mas.append(item["ma"])
                elif args.get("question_ma"):
                    content_mutated_mas.append(args["question_ma"])

        # N20: Chạy CriticPipeline thật cho mọi câu bị sửa đổi nội dung hoặc mới sinh
        unique_mutated_mas = list(dict.fromkeys(content_mutated_mas))
        if unique_mutated_mas:
            critic_res = await tool_run_critic_async(prop.course_id, db, question_mas=unique_mutated_mas)
            prop.critic = {
                "dat": int(critic_res.get("dat", 0)),
                "khong_dat": int(critic_res.get("khong_dat", 0)),
            }

        # Gán applied_at đơn điệu tăng để đảm bảo thứ tự LIFO chính xác ngay cả trong các lệnh liên tiếp nhanh
        now = datetime.utcnow()
        latest_applied = (
            db.query(EditProposalModel.applied_at)
            .filter(EditProposalModel.course_id == prop.course_id, EditProposalModel.applied_at.isnot(None))
            .order_by(EditProposalModel.applied_at.desc())
            .first()
        )
        if latest_applied and latest_applied[0] and now <= latest_applied[0]:
            now = latest_applied[0] + timedelta(microseconds=1)
        prop.applied_at = now
        prop.trang_thai = "applied"

        audit = AuditLogModel(
            course_id=prop.course_id,
            entity_type="edit_proposal",
            entity_id=prop.id,
            action="apply_proposal",
            before_state=prop.diff,
            after_state={
                "status": "applied",
                "bank_version": course.bank_version,
                "applied_at": prop.applied_at.isoformat(),
            },
            user_id=user_id,
        )
        db.add(audit)
        if revision_item_tt is not None:
            from app.models.user import UserModel
            from app.services.acceptance.service import link_proposal_to_revision_item

            actor = db.query(UserModel).filter_by(username=user_id).one()
            link_proposal_to_revision_item(
                course_id=prop.course_id,
                item_tt=revision_item_tt,
                proposal_id=prop.id,
                current_user=actor,
                db=db,
                commit=False,
            )
        db.commit()
        db.refresh(prop)

        logger.info("Đã áp dụng thành công EditProposal %s (bank_version: %d)", prop.id, course.bank_version)
        return _db_model_to_schema(prop)

    except AQBBException:
        db.rollback()
        raise
    except Exception as e:
        db.rollback()
        logger.error("Lỗi khi áp dụng EditProposal %s: %s", prop.id, str(e), exc_info=True)
        raise


def reject_proposal(
    proposal_id: str,
    db: Session,
    user_id: str = "giang_vien",
    course_id: Optional[int] = None,
) -> EditProposal:
    """Từ chối / Hủy bản đề xuất chỉnh sửa (kèm kiểm tra course_id chống IDOR)."""
    query = db.query(EditProposalModel).filter_by(id=proposal_id)
    if course_id is not None:
        query = query.filter_by(course_id=course_id)
    prop = query.first()
    if not prop:
        raise EntityNotFoundException("Bản đề xuất (EditProposal)", proposal_id)

    if prop.trang_thai != "pending":
        raise AQBBException(
            code="INVALID_PROPOSAL_STATUS",
            message=f"Chỉ có thể từ chối đề xuất đang ở trạng thái 'pending' (hiện tại: {prop.trang_thai}).",
        )

    _guarded_update(db, update(EditProposalModel).where(
        EditProposalModel.id == prop.id,
        EditProposalModel.course_id == prop.course_id,
        EditProposalModel.trang_thai == "pending",
    ).values(trang_thai="rejected"))
    db.refresh(prop, attribute_names=["trang_thai"])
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
    db.refresh(prop)

    logger.info("Đã từ chối EditProposal %s", prop.id)
    return _db_model_to_schema(prop)


def undo_proposal(
    course_id: int,
    proposal_id: Optional[str],
    db: Session,
    user_id: str = "giang_vien",
) -> Dict[str, Any]:
    """
    Hoàn tác một đề xuất đã áp dụng theo thứ tự LIFO dựa trên `applied_at` (SPEC N23).
    Khôi phục toàn bộ trạng thái CSDL từ before_snapshot (matrices, modules, exam_config, bank_version, questions).
    """
    if proposal_id:
        prop = db.query(EditProposalModel).filter_by(id=proposal_id, course_id=course_id).first()
    else:
        prop = (
            db.query(EditProposalModel)
            .filter_by(course_id=course_id, trang_thai="applied")
            .order_by(EditProposalModel.applied_at.desc(), EditProposalModel.created_at.desc())
            .first()
        )

    if not prop:
        raise AQBBException(code="NO_PROPOSAL_TO_UNDO", message="Không tìm thấy đề xuất đã áp dụng để hoàn tác.")

    if prop.trang_thai != "applied":
        raise AQBBException(
            code="INVALID_UNDO_STATUS",
            message=f"Chỉ có thể hoàn tác đề xuất có trạng thái 'applied' (hiện tại: {prop.trang_thai}).",
        )

    # Kiểm tra LIFO nghiêm ngặt theo applied_at (không dùng created_at!)
    if prop.applied_at is not None:
        later_prop = (
            db.query(EditProposalModel)
            .filter(
                EditProposalModel.course_id == course_id,
                EditProposalModel.trang_thai == "applied",
                EditProposalModel.id != prop.id,
                EditProposalModel.applied_at > prop.applied_at,
            )
            .first()
        )
    else:
        later_prop = (
            db.query(EditProposalModel)
            .filter(
                EditProposalModel.course_id == course_id,
                EditProposalModel.trang_thai == "applied",
                EditProposalModel.id != prop.id,
                EditProposalModel.applied_at.isnot(None),
            )
            .first()
        )

    if later_prop:
        raise AQBBException(
            code="LIFO_ORDER_REQUIRED",
            message=f"Không thể hoàn tác đề xuất {prop.id} vì có đề xuất mới hơn ({later_prop.id}) đã áp dụng. Vui lòng hoàn tác theo thứ tự ngược lại.",
            status_code=409,
        )

    snap = prop.before_snapshot or {}
    if not snap:
        raise AQBBException(code="NO_SNAPSHOT_DATA", message="Không có dữ liệu snapshot trước đó để hoàn tác.")

    newer = aliased(EditProposalModel)
    later_applied = exists().where(
        newer.course_id == course_id,
        newer.trang_thai == "applied",
        newer.id != prop.id,
        newer.applied_at > prop.applied_at if prop.applied_at is not None else newer.applied_at.isnot(None),
    )
    _guarded_update(db, update(EditProposalModel).where(
        EditProposalModel.id == prop.id,
        EditProposalModel.course_id == course_id,
        EditProposalModel.trang_thai == "applied",
        ~later_applied,
    ).values(trang_thai="undone"))
    db.refresh(prop, attribute_names=["trang_thai"])
    course = db.query(CourseModel).filter_by(id=course_id).first()
    if course:
        if "bank_version" in snap and snap["bank_version"] is not None:
            course.bank_version = int(snap["bank_version"])
        if "bloom_distribution" in snap:
            course.bloom_distribution = snap["bloom_distribution"]

    # 1. Khôi phục Modules nếu có trong snapshot
    modules_changed = False
    if "modules" in snap and isinstance(snap["modules"], list):
        for old_m in db.query(ModuleModel).filter_by(course_id=course_id).all():
            db.delete(old_m)
        db.flush()
        for m in snap["modules"]:
            db.add(
                ModuleModel(
                    course_id=course_id,
                    module_code=m["module_code"],
                    ten=m["ten"],
                    so_tiet=int(m["so_tiet"]),
                    clo_ids=m.get("clo_ids") or [],
                    noi_dung=m.get("noi_dung") or "",
                    ma_kien_thuc=m["ma_kien_thuc"],
                    nguon_chuong=m.get("nguon_chuong") or [],
                )
            )
        modules_changed = True

    # 2. Khôi phục ExamConfig nếu có trong snapshot
    if "exam_config" in snap and isinstance(snap["exam_config"], dict):
        cfg_snap = snap["exam_config"]
        cfg = db.query(ExamConfigModel).filter_by(course_id=course_id).first()
        if cfg:
            for field in (
                "hinh_thuc",
                "thoi_gian_lam_bai_phut",
                "thang_diem",
                "trac_nghiem",
                "tu_luan",
                "van_dap",
                "quy_mo_ngan_hang",
                "tai_lieu_duoc_su_dung",
                "nguon",
                "ly_do_ngoai_le",
                "is_confirmed",
            ):
                if field in cfg_snap:
                    setattr(cfg, field, cfg_snap[field])

    # 3. Khôi phục Ma trận (bao gồm tong_cot và status)
    for m_type in ("exam_matrix", "bank_matrix"):
        m_snap = snap.get(m_type)
        if m_snap:
            mat_rec = db.query(MatrixModel).filter_by(course_id=course_id, matrix_type=m_type).first()
            if mat_rec:
                mat_rec.rows = m_snap.get("rows", [])
                mat_rec.tong_cau = m_snap.get("tong_cau", 0)
                mat_rec.tong_cot = m_snap.get("tong_cot", {})
                mat_rec.ti_le_tong = m_snap.get("ti_le_tong", 100.0)
                if "status" in m_snap and m_snap["status"]:
                    mat_rec.status = m_snap["status"]
                else:
                    mat_rec.is_approved = m_snap.get("is_approved", 0)

    # 4. Khôi phục Câu hỏi (bao gồm clo_ids, needs_regen, critic_report)
    snap_questions = snap.get("questions", {})
    current_questions = db.query(QuestionModel).filter_by(course_id=course_id).all()
    for q in current_questions:
        if q.ma in snap_questions:
            old_data = snap_questions[q.ma]
            q.module_id = old_data.get("module_id")
            q.clo_ids = old_data.get("clo_ids", [])
            q.bloom = old_data.get("bloom")
            q.loai = old_data.get("loai", q.loai)
            q.noi_dung = old_data.get("noi_dung")
            q.phuong_an = old_data.get("phuong_an")
            q.dap_an_dung = old_data.get("dap_an_dung")
            q.giai_thich = old_data.get("giai_thich")
            q.co_dinh = old_data.get("co_dinh")
            q.loai_cau = old_data.get("loai_cau")
            q.diem = old_data.get("diem")
            q.huong_dan_cham = old_data.get("huong_dan_cham")
            q.source_refs = old_data.get("source_refs", ["de_cuong"])
            q.needs_regen = bool(old_data.get("needs_regen", False))
            q.status = old_data.get("status")
            q.is_locked = bool(old_data.get("is_locked", False))

            old_rep = old_data.get("critic_report")
            existing_rep = db.query(CriticReportModel).filter_by(question_id=q.id).first()
            if old_rep is None:
                if existing_rep:
                    db.delete(existing_rep)
            else:
                if existing_rep:
                    existing_rep.dap_an_hop_ly = old_rep["dap_an_hop_ly"]
                    existing_rep.khong_trung = old_rep["khong_trung"]
                    existing_rep.dung_bloom = old_rep["dung_bloom"]
                    existing_rep.cau_truc = old_rep["cau_truc"]
                    existing_rep.so_vong_sua = old_rep.get("so_vong_sua", 0)
                    existing_rep.is_overall_pass = bool(old_rep.get("is_overall_pass", False))
                else:
                    db.add(
                        CriticReportModel(
                            question_id=q.id,
                            dap_an_hop_ly=old_rep["dap_an_hop_ly"],
                            khong_trung=old_rep["khong_trung"],
                            dung_bloom=old_rep["dung_bloom"],
                            cau_truc=old_rep["cau_truc"],
                            so_vong_sua=old_rep.get("so_vong_sua", 0),
                            is_overall_pass=bool(old_rep.get("is_overall_pass", False)),
                        )
                    )
        else:
            # Câu hỏi mới sinh trong proposal bị undo -> chuyển sang archived (N21)
            q.status = "archived"

    audit = AuditLogModel(
        course_id=course_id,
        entity_type="edit_proposal",
        entity_id=prop.id,
        action="undo_proposal",
        before_state={"status": "applied"},
        after_state={"status": "undone", "bank_version": course.bank_version if course else None},
        user_id=user_id,
    )
    db.add(audit)
    from app.services.acceptance.service import mark_proposal_undone_in_revision_report

    try:
        mark_proposal_undone_in_revision_report(course_id, prop.id, user_id, db)
        db.commit()
    except Exception:
        db.rollback()
        raise

    if modules_changed:
        _invalidate_faiss_index_safely(course_id)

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
        course_id=model.course_id,
        lenh_goc=model.lenh_goc,
        pham_vi=ProposalScope(model.pham_vi),
        thao_tac=model.thao_tac or [],
        diff=ProposalDiff(**(model.diff or {})),
        canh_bao=model.canh_bao or [],
        critic=ProposalCriticSummary(**(model.critic or {})),
        requires_large_batch_confirm=bool(getattr(model, "requires_large_batch_confirm", False)),
        affected_question_count=int(getattr(model, "affected_question_count", 0) or 0),
        trang_thai=ProposalStatus(model.trang_thai),
        nguoi_dung=model.nguoi_dung,
        thoi_gian=model.created_at,
        applied_at=model.applied_at,
    )
