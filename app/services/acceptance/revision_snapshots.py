"""Deterministic pre-revision baseline and post-revision checkpoint service."""

from datetime import datetime
from typing import Any, Dict, List, Optional
from sqlalchemy.orm import Session

from app.core.errors import EntityNotFoundException
from app.core.logging import get_logger
from app.models.acceptance import (
    CouncilMinutesBM03Model,
    CouncilReviewBM02Model,
    RevisionReportBM04Model,
    RevisionSnapshotModel,
)
from app.models.course import CourseModel
from app.models.matrix import ExamConfigModel, MatrixModel, ModuleModel
from app.models.proposal import AuditLogModel
from app.models.question import QuestionModel

logger = get_logger(__name__)

_TRACKED_QUESTION_FIELDS = (
    ("noi_dung", "Nội dung câu hỏi"),
    ("phuong_an", "Phương án trả lời"),
    ("dap_an_dung", "Đáp án đúng"),
    ("giai_thich", "Giải thích"),
    ("bloom", "Mức Bloom"),
    ("clo_ids", "Chuẩn đầu ra (CLO)"),
    ("module_id", "Module"),
    ("diem", "Điểm"),
    ("huong_dan_cham", "Hướng dẫn chấm / Rubric"),
    ("status", "Trạng thái"),
    ("is_locked", "Trạng thái khóa"),
)

_TRACKED_EXAM_FIELDS = (
    ("hinh_thuc", "Hình thức thi"),
    ("thoi_gian_lam_bai_phut", "Thời gian làm bài (phút)"),
    ("thang_diem", "Thang điểm"),
    ("quy_mo_ngan_hang", "Quy mô ngân hàng"),
)


def _ensure_course(course_id: int, db: Session) -> CourseModel:
    course = db.query(CourseModel).filter_by(id=course_id).first()
    if not course:
        raise EntityNotFoundException("Học phần", str(course_id))
    return course


def _matrix_cell_map(matrix_obj: Optional[Dict[str, Any]]) -> Dict[str, int]:
    """Trải phẳng bảng ma trận thành map 'module_id::bloom' -> số câu."""
    out: Dict[str, int] = {}
    if not isinstance(matrix_obj, dict):
        return out
    for row in matrix_obj.get("rows") or []:
        if not isinstance(row, dict):
            continue
        mod_id = str(row.get("module_id") or "")
        bloom = row.get("bloom") or {}
        if isinstance(bloom, dict):
            for level, cnt in bloom.items():
                key = f"{mod_id}::{level}"
                out[key] = int(cnt or 0)
    return out


def _serialize_question(q: QuestionModel) -> Dict[str, Any]:
    return {
        "ma": q.ma,
        "module_id": q.module_id,
        "clo_ids": list(q.clo_ids or []),
        "bloom": q.bloom,
        "loai": q.loai,
        "noi_dung": q.noi_dung,
        "phuong_an": list(q.phuong_an) if q.phuong_an is not None else None,
        "dap_an_dung": q.dap_an_dung,
        "co_dinh": bool(q.co_dinh),
        "loai_cau": q.loai_cau,
        "giai_thich": q.giai_thich,
        "diem": float(q.diem) if q.diem is not None else None,
        "huong_dan_cham": q.huong_dan_cham,
        "source_refs": list(q.source_refs or []),
        "status": q.status,
        "is_locked": bool(q.is_locked),
        "needs_regen": bool(q.needs_regen),
    }


def _compute_counts(state: Dict[str, Any]) -> Dict[str, int]:
    questions = state.get("questions") or []
    total_q = len(questions)
    archived_q = sum(1 for q in questions if q.get("status") == "archived")
    active_q = total_q - archived_q
    approved_q = sum(1 for q in questions if q.get("status") == "approved")

    matrices = state.get("matrices") or {}
    exam_total = int((matrices.get("exam_matrix") or {}).get("tong_cau") or 0)
    bank_total = int((matrices.get("bank_matrix") or {}).get("tong_cau") or 0)

    bm04_items = (state.get("bm04_report") or {}).get("items") or []
    bm04_total = len(bm04_items)
    bm04_resolved = sum(1 for it in bm04_items if isinstance(it, dict) and it.get("status") == "resolved")

    return {
        "total_questions": total_q,
        "active_questions": active_q,
        "approved_questions": approved_q,
        "archived_questions": archived_q,
        "matrix_exam_total": exam_total,
        "matrix_bank_total": bank_total,
        "bm04_total": bm04_total,
        "bm04_resolved": bm04_resolved,
    }


def capture_course_state(course_id: int, db: Session) -> Dict[str, Any]:
    """Chụp toàn bộ trạng thái ngân hàng, ma trận, chính sách thi và hồ sơ nghiệm thu bằng Python thuần."""
    course = _ensure_course(course_id, db)

    exam_cfg = db.query(ExamConfigModel).filter_by(course_id=course_id).first()
    exam_config_data: Optional[Dict[str, Any]] = None
    if exam_cfg:
        exam_config_data = {
            "hinh_thuc": exam_cfg.hinh_thuc,
            "thoi_gian_lam_bai_phut": exam_cfg.thoi_gian_lam_bai_phut,
            "thang_diem": exam_cfg.thang_diem,
            "trac_nghiem": exam_cfg.trac_nghiem,
            "tu_luan": exam_cfg.tu_luan,
            "van_dap": exam_cfg.van_dap,
            "quy_mo_ngan_hang": exam_cfg.quy_mo_ngan_hang,
            "tai_lieu_duoc_su_dung": exam_cfg.tai_lieu_duoc_su_dung,
            "nguon": exam_cfg.nguon,
            "ly_do_ngoai_le": exam_cfg.ly_do_ngoai_le,
            "is_confirmed": int(exam_cfg.is_confirmed or 0),
        }

    modules = (
        db.query(ModuleModel)
        .filter_by(course_id=course_id)
        .order_by(ModuleModel.module_code.asc())
        .all()
    )
    modules_data = [
        {
            "module_code": m.module_code,
            "ten": m.ten,
            "so_tiet": m.so_tiet,
            "clo_ids": list(m.clo_ids or []),
            "noi_dung": m.noi_dung,
            "ma_kien_thuc": m.ma_kien_thuc,
            "nguon_chuong": m.nguon_chuong,
        }
        for m in modules
    ]

    matrices = (
        db.query(MatrixModel)
        .filter_by(course_id=course_id)
        .order_by(MatrixModel.matrix_type.asc())
        .all()
    )
    matrices_data: Dict[str, Any] = {}
    for mat in matrices:
        matrices_data[mat.matrix_type] = {
            "matrix_type": mat.matrix_type,
            "tong_cau": int(mat.tong_cau or 0),
            "ti_le_tong": float(mat.ti_le_tong or 0.0),
            "status": mat.status,
            "rows": list(mat.rows or []),
            "tong_cot": dict(mat.tong_cot or {}),
        }

    questions = (
        db.query(QuestionModel)
        .filter_by(course_id=course_id)
        .order_by(QuestionModel.ma.asc())
        .all()
    )
    questions_data = [_serialize_question(q) for q in questions]

    reviews = (
        db.query(CouncilReviewBM02Model)
        .filter_by(course_id=course_id)
        .order_by(CouncilReviewBM02Model.id.asc())
        .all()
    )
    bm02_data = [
        {
            "id": r.id,
            "reviewer_name": r.reviewer_name,
            "reviewer_role_label": r.reviewer_role_label,
            "tong_diem": float(r.tong_diem or 0.0),
            "danh_gia_chung": r.danh_gia_chung,
            "noi_dung_chinh_sua": r.noi_dung_chinh_sua or "",
            "trang_thai": r.trang_thai,
        }
        for r in reviews
    ]

    minutes = db.query(CouncilMinutesBM03Model).filter_by(course_id=course_id).first()
    bm03_data: Optional[Dict[str, Any]] = None
    if minutes:
        bm03_data = {
            "tong_diem_tb": float(minutes.tong_diem_tb or 0.0),
            "source_review_count": int(minutes.source_review_count or 0),
            "noi_dung_chinh_sua": minutes.noi_dung_chinh_sua or "",
            "ket_luan": minutes.ket_luan,
            "ngay_ky": minutes.ngay_ky,
            "trang_thai": minutes.trang_thai,
        }

    report = db.query(RevisionReportBM04Model).filter_by(course_id=course_id).first()
    bm04_data: Optional[Dict[str, Any]] = None
    if report:
        bm04_data = {
            "items": [dict(it) for it in (report.items or []) if isinstance(it, dict)],
            "trang_thai_duyet": report.trang_thai_duyet,
            "ngay_ky": report.ngay_ky,
        }

    state: Dict[str, Any] = {
        "captured_at": datetime.utcnow().isoformat() + "Z",
        "course": {
            "id": course.id,
            "ma_hoc_phan": course.ma_hoc_phan,
            "ten_hoc_phan": course.ten_hoc_phan,
            "so_tin_chi": course.so_tin_chi,
            "bank_version": int(course.bank_version or 1),
            "version_label": course.version_label,
        },
        "exam_config": exam_config_data,
        "modules": modules_data,
        "matrices": matrices_data,
        "questions": questions_data,
        "bm02_reviews": bm02_data,
        "bm03_minutes": bm03_data,
        "bm04_report": bm04_data,
    }
    state["counts"] = _compute_counts(state)
    return state


def compute_state_diff(baseline_data: Dict[str, Any], current_data: Dict[str, Any]) -> Dict[str, Any]:
    """So sánh xác định giữa bản trước chỉnh sửa (baseline) và trạng thái hiện tại."""
    base_qs = {str(q.get("ma")): q for q in (baseline_data.get("questions") or []) if q.get("ma")}
    curr_qs = {str(q.get("ma")): q for q in (current_data.get("questions") or []) if q.get("ma")}

    questions_added: List[Dict[str, Any]] = []
    questions_removed_or_archived: List[Dict[str, Any]] = []
    questions_modified: List[Dict[str, Any]] = []

    for ma in sorted(curr_qs.keys()):
        cq = curr_qs[ma]
        if ma not in base_qs:
            questions_added.append(
                {
                    "ma": ma,
                    "module_id": cq.get("module_id"),
                    "bloom": cq.get("bloom"),
                    "status": cq.get("status"),
                    "noi_dung": cq.get("noi_dung"),
                }
            )
            continue

        bq = base_qs[ma]
        changes: List[Dict[str, Any]] = []
        for field, label in _TRACKED_QUESTION_FIELDS:
            bval = bq.get(field)
            cval = cq.get(field)
            if bval != cval:
                changes.append(
                    {
                        "field": field,
                        "label": label,
                        "before": bval,
                        "after": cval,
                    }
                )
        if bq.get("status") != "archived" and cq.get("status") == "archived":
            questions_removed_or_archived.append(
                {
                    "ma": ma,
                    "reason": "archived",
                    "before_status": bq.get("status"),
                    "after_status": "archived",
                    "noi_dung": bq.get("noi_dung"),
                }
            )
        if changes:
            questions_modified.append(
                {
                    "ma": ma,
                    "module_id": cq.get("module_id"),
                    "bloom": cq.get("bloom"),
                    "changes": changes,
                }
            )

    for ma in sorted(base_qs.keys()):
        if ma not in curr_qs:
            bq = base_qs[ma]
            questions_removed_or_archived.append(
                {
                    "ma": ma,
                    "reason": "removed",
                    "before_status": bq.get("status"),
                    "after_status": None,
                    "noi_dung": bq.get("noi_dung"),
                }
            )

    # Matrix changes
    base_mats = baseline_data.get("matrices") or {}
    curr_mats = current_data.get("matrices") or {}
    matrix_changes: List[Dict[str, Any]] = []
    for mat_type in sorted(set(base_mats.keys()) | set(curr_mats.keys())):
        bm = base_mats.get(mat_type) or {}
        cm = curr_mats.get(mat_type) or {}
        if bm.get("tong_cau") != cm.get("tong_cau"):
            matrix_changes.append(
                {
                    "matrix_type": mat_type,
                    "target": "Tổng số câu",
                    "before": bm.get("tong_cau"),
                    "after": cm.get("tong_cau"),
                }
            )
        if bm.get("status") != cm.get("status"):
            matrix_changes.append(
                {
                    "matrix_type": mat_type,
                    "target": "Trạng thái duyệt",
                    "before": bm.get("status"),
                    "after": cm.get("status"),
                }
            )
        b_cells = _matrix_cell_map(bm)
        c_cells = _matrix_cell_map(cm)
        for key in sorted(set(b_cells.keys()) | set(c_cells.keys())):
            bv = b_cells.get(key, 0)
            cv = c_cells.get(key, 0)
            if bv != cv:
                mod_id, bloom_lvl = key.split("::", 1)
                matrix_changes.append(
                    {
                        "matrix_type": mat_type,
                        "target": f"{mod_id} · {bloom_lvl}",
                        "module_id": mod_id,
                        "bloom": bloom_lvl,
                        "before": bv,
                        "after": cv,
                    }
                )

    # Exam config changes
    base_cfg = baseline_data.get("exam_config") or {}
    curr_cfg = current_data.get("exam_config") or {}
    exam_config_changes: List[Dict[str, Any]] = []
    for field, label in _TRACKED_EXAM_FIELDS:
        bv = base_cfg.get(field)
        cv = curr_cfg.get(field)
        if bv != cv:
            exam_config_changes.append(
                {
                    "field": field,
                    "label": label,
                    "before": bv,
                    "after": cv,
                }
            )

    # BM-04 changes
    base_bm04 = baseline_data.get("bm04_report") or {}
    curr_bm04 = current_data.get("bm04_report") or {}
    base_items = base_bm04.get("items") or []
    curr_items = curr_bm04.get("items") or []
    bm04_diff = {
        "before_total": len(base_items),
        "after_total": len(curr_items),
        "before_resolved": sum(1 for it in base_items if isinstance(it, dict) and it.get("status") == "resolved"),
        "after_resolved": sum(1 for it in curr_items if isinstance(it, dict) and it.get("status") == "resolved"),
        "items_changed": base_items != curr_items,
    }

    stats = {
        "added_count": len(questions_added),
        "modified_count": len(questions_modified),
        "archived_count": len(questions_removed_or_archived),
        "matrix_change_count": len(matrix_changes),
        "exam_config_change_count": len(exam_config_changes),
        "bm04_changed": bool(bm04_diff["items_changed"]),
    }
    has_changes = any(
        [
            stats["added_count"] > 0,
            stats["modified_count"] > 0,
            stats["archived_count"] > 0,
            stats["matrix_change_count"] > 0,
            stats["exam_config_change_count"] > 0,
            stats["bm04_changed"],
        ]
    )

    return {
        "has_changes": has_changes,
        "stats": stats,
        "questions_added": questions_added,
        "questions_modified": questions_modified,
        "questions_removed_or_archived": questions_removed_or_archived,
        "matrix_changes": matrix_changes,
        "exam_config_changes": exam_config_changes,
        "bm04_diff": bm04_diff,
    }


def _snapshot_to_summary(model: RevisionSnapshotModel) -> Dict[str, Any]:
    snap_data = model.snapshot_data if isinstance(model.snapshot_data, dict) else {}
    counts = snap_data.get("counts") or _compute_counts(snap_data)
    diff = model.diff_from_baseline if isinstance(model.diff_from_baseline, dict) else None
    diff_summary = diff.get("stats") if diff else None
    return {
        "id": model.id,
        "course_id": model.course_id,
        "snapshot_type": model.snapshot_type,
        "revision_number": int(model.revision_number or 0),
        "label": model.label,
        "summary": model.summary or "",
        "counts": counts,
        "diff_summary": diff_summary,
        "diff_from_baseline": diff,
        "created_by": model.created_by,
        "created_at": model.created_at,
    }


def _snapshot_to_detail(model: RevisionSnapshotModel) -> Dict[str, Any]:
    out = _snapshot_to_summary(model)
    out["snapshot_data"] = model.snapshot_data if isinstance(model.snapshot_data, dict) else {}
    return out


def ensure_pre_revision_baseline(
    course_id: int,
    actor: str,
    db: Session,
    label: Optional[str] = None,
    summary: str = "",
    commit: bool = True,
) -> RevisionSnapshotModel:
    """Chốt bản chụp dữ liệu gốc trước chỉnh sửa (chỉ tạo đúng 1 lần, tuyệt đối không ghi đè)."""
    existing = (
        db.query(RevisionSnapshotModel)
        .filter_by(course_id=course_id, snapshot_type="pre_revision")
        .order_by(RevisionSnapshotModel.id.asc())
        .first()
    )
    if existing:
        return existing

    state = capture_course_state(course_id, db)
    model = RevisionSnapshotModel(
        course_id=course_id,
        snapshot_type="pre_revision",
        revision_number=0,
        label=(label or "").strip() or "Dữ liệu trước chỉnh sửa sau nghiệm thu",
        summary=(summary or "").strip(),
        snapshot_data=state,
        diff_from_baseline=None,
        created_by=actor or "system",
    )
    db.add(model)
    db.flush()
    db.add(
        AuditLogModel(
            course_id=course_id,
            entity_type="revision_snapshot",
            entity_id=str(model.id),
            action="capture_pre_revision_baseline",
            after_state={"label": model.label, "counts": state.get("counts")},
            user_id=actor or "system",
        )
    )
    if commit:
        db.commit()
        db.refresh(model)
    return model


def maybe_ensure_baseline_for_post_review(course_id: int, actor: str, db: Session) -> Optional[RevisionSnapshotModel]:
    """Tự động chụp bản gốc trước chỉnh sửa nếu học phần đã bước vào giai đoạn nghiệm thu (có BM-02/BM-03/BM-04)."""
    has_acceptance = (
        db.query(CouncilReviewBM02Model.id).filter_by(course_id=course_id).first() is not None
        or db.query(CouncilMinutesBM03Model.id).filter_by(course_id=course_id).first() is not None
        or db.query(RevisionReportBM04Model.id).filter_by(course_id=course_id).first() is not None
    )
    if not has_acceptance:
        return None
    return ensure_pre_revision_baseline(course_id, actor, db, commit=False)


def get_revision_overview(course_id: int, db: Session) -> Dict[str, Any]:
    """Lấy bản dữ liệu trước chỉnh sửa, danh sách đợt chỉnh sửa đã lưu và diff trực tiếp hiện tại."""
    _ensure_course(course_id, db)
    rows = (
        db.query(RevisionSnapshotModel)
        .filter_by(course_id=course_id)
        .order_by(RevisionSnapshotModel.revision_number.desc(), RevisionSnapshotModel.id.desc())
        .all()
    )
    baseline = next((r for r in rows if r.snapshot_type == "pre_revision"), None)
    checkpoints = [r for r in rows if r.snapshot_type == "revision_checkpoint"]

    current_state = capture_course_state(course_id, db)
    live_diff: Optional[Dict[str, Any]] = None
    if baseline and isinstance(baseline.snapshot_data, dict):
        live_diff = compute_state_diff(baseline.snapshot_data, current_state)

    return {
        "pre_revision": _snapshot_to_summary(baseline) if baseline else None,
        "checkpoints": [_snapshot_to_summary(c) for c in checkpoints],
        "live_diff": live_diff,
        "current_counts": current_state.get("counts") or {},
    }


def save_revision_checkpoint(
    course_id: int,
    label: Optional[str],
    summary: str,
    actor: str,
    db: Session,
) -> Dict[str, Any]:
    """Lưu lại một đợt chỉnh sửa sau nghiệm thu kèm bản chụp đầy đủ và diff so với trước chỉnh sửa."""
    baseline = ensure_pre_revision_baseline(course_id, actor, db, commit=False)
    current_state = capture_course_state(course_id, db)
    diff = compute_state_diff(baseline.snapshot_data, current_state)

    latest = (
        db.query(RevisionSnapshotModel)
        .filter_by(course_id=course_id, snapshot_type="revision_checkpoint")
        .order_by(RevisionSnapshotModel.revision_number.desc())
        .first()
    )
    next_num = (int(latest.revision_number or 0) + 1) if latest else 1

    model = RevisionSnapshotModel(
        course_id=course_id,
        snapshot_type="revision_checkpoint",
        revision_number=next_num,
        label=(label or "").strip() or f"Đợt chỉnh sửa #{next_num}",
        summary=(summary or "").strip(),
        snapshot_data=current_state,
        diff_from_baseline=diff,
        created_by=actor or "system",
    )
    db.add(model)
    db.flush()
    db.add(
        AuditLogModel(
            course_id=course_id,
            entity_type="revision_snapshot",
            entity_id=str(model.id),
            action="save_revision_checkpoint",
            after_state={
                "revision_number": next_num,
                "label": model.label,
                "stats": diff.get("stats"),
            },
            user_id=actor or "system",
        )
    )
    db.commit()
    db.refresh(model)
    return _snapshot_to_summary(model)


def get_revision_snapshot_detail(course_id: int, snapshot_id: int, db: Session) -> Dict[str, Any]:
    """Lấy chi tiết đầy đủ (gồm snapshot_data) của 1 bản chụp, cô lập theo course_id."""
    _ensure_course(course_id, db)
    model = (
        db.query(RevisionSnapshotModel)
        .filter_by(id=snapshot_id, course_id=course_id)
        .first()
    )
    if not model:
        raise EntityNotFoundException("Bản lưu chỉnh sửa", str(snapshot_id))
    return _snapshot_to_detail(model)


def restore_revision_snapshot(
    course_id: int,
    snapshot_id: int,
    actor: str,
    db: Session,
) -> Dict[str, Any]:
    """Khôi phục câu hỏi, ma trận, chính sách thi và BM-04 về 1 bản lưu (tự sao lưu bản hiện tại trước)."""
    _ensure_course(course_id, db)
    target = (
        db.query(RevisionSnapshotModel)
        .filter_by(id=snapshot_id, course_id=course_id)
        .first()
    )
    if not target:
        raise EntityNotFoundException("Bản lưu chỉnh sửa", str(snapshot_id))

    baseline = ensure_pre_revision_baseline(course_id, actor, db, commit=False)
    current_state = capture_course_state(course_id, db)

    # Tạo checkpoint sao lưu an toàn trước khi khôi phục nếu có khác biệt với bản đích
    safety_snapshot_id: Optional[int] = None
    target_data = target.snapshot_data if isinstance(target.snapshot_data, dict) else {}
    diff_before_restore = compute_state_diff(target_data, current_state)
    if diff_before_restore.get("has_changes"):
        latest = (
            db.query(RevisionSnapshotModel)
            .filter_by(course_id=course_id, snapshot_type="revision_checkpoint")
            .order_by(RevisionSnapshotModel.revision_number.desc())
            .first()
        )
        next_num = (int(latest.revision_number or 0) + 1) if latest else 1
        safety = RevisionSnapshotModel(
            course_id=course_id,
            snapshot_type="revision_checkpoint",
            revision_number=next_num,
            label=f"Sao lưu tự động trước khi khôi phục #{target.revision_number}",
            summary=f"Tự động lưu trước khi khôi phục về '{target.label}'",
            snapshot_data=current_state,
            diff_from_baseline=compute_state_diff(baseline.snapshot_data, current_state),
            created_by=actor or "system",
        )
        db.add(safety)
        db.flush()
        safety_snapshot_id = safety.id

    # 1. Khôi phục câu hỏi (không xóa vật lý câu phát sinh thêm — chuyển sang archived)
    snap_questions = target_data.get("questions") or []
    snap_by_ma = {str(q.get("ma")): q for q in snap_questions if q.get("ma")}
    existing_qs = db.query(QuestionModel).filter_by(course_id=course_id).all()
    existing_by_ma = {q.ma: q for q in existing_qs}

    restored_fields = (
        "module_id", "clo_ids", "bloom", "loai", "noi_dung", "phuong_an",
        "dap_an_dung", "co_dinh", "loai_cau", "giai_thich", "diem",
        "huong_dan_cham", "source_refs", "status", "is_locked", "needs_regen",
    )
    for ma, qdata in snap_by_ma.items():
        if ma in existing_by_ma:
            qm = existing_by_ma[ma]
            for f in restored_fields:
                if f in qdata:
                    setattr(qm, f, qdata[f])
        else:
            db.add(
                QuestionModel(
                    course_id=course_id,
                    ma=ma,
                    module_id=qdata.get("module_id") or "",
                    clo_ids=list(qdata.get("clo_ids") or []),
                    bloom=qdata.get("bloom") or "nho",
                    loai=qdata.get("loai") or "trac_nghiem",
                    noi_dung=qdata.get("noi_dung") or "",
                    phuong_an=qdata.get("phuong_an"),
                    dap_an_dung=qdata.get("dap_an_dung"),
                    co_dinh=bool(qdata.get("co_dinh")),
                    loai_cau=qdata.get("loai_cau"),
                    giai_thich=qdata.get("giai_thich"),
                    diem=qdata.get("diem"),
                    huong_dan_cham=qdata.get("huong_dan_cham"),
                    source_refs=list(qdata.get("source_refs") or []),
                    status=qdata.get("status") or "draft",
                    is_locked=bool(qdata.get("is_locked")),
                    needs_regen=bool(qdata.get("needs_regen")),
                )
            )

    for ma, qm in existing_by_ma.items():
        if ma not in snap_by_ma and qm.status != "archived":
            qm.status = "archived"

    # 2. Khôi phục ma trận
    snap_matrices = target_data.get("matrices") or {}
    existing_mats = {
        m.matrix_type: m for m in db.query(MatrixModel).filter_by(course_id=course_id).all()
    }
    for mat_type, mdata in snap_matrices.items():
        if not isinstance(mdata, dict):
            continue
        if mat_type in existing_mats:
            mm = existing_mats[mat_type]
            mm.tong_cau = int(mdata.get("tong_cau") or 0)
            mm.ti_le_tong = float(mdata.get("ti_le_tong") or 0.0)
            mm.rows = list(mdata.get("rows") or [])
            mm.tong_cot = dict(mdata.get("tong_cot") or {})
            mm.status = mdata.get("status") or "draft"
        else:
            db.add(
                MatrixModel(
                    course_id=course_id,
                    matrix_type=mat_type,
                    tong_cau=int(mdata.get("tong_cau") or 0),
                    ti_le_tong=float(mdata.get("ti_le_tong") or 0.0),
                    rows=list(mdata.get("rows") or []),
                    tong_cot=dict(mdata.get("tong_cot") or {}),
                    status=mdata.get("status") or "draft",
                )
            )

    # 3. Khôi phục chính sách thi nếu có trong bản lưu
    snap_cfg = target_data.get("exam_config")
    if isinstance(snap_cfg, dict):
        cfg = db.query(ExamConfigModel).filter_by(course_id=course_id).first()
        cfg_fields = (
            "hinh_thuc", "thoi_gian_lam_bai_phut", "thang_diem", "trac_nghiem",
            "tu_luan", "van_dap", "quy_mo_ngan_hang", "tai_lieu_duoc_su_dung",
            "nguon", "ly_do_ngoai_le", "is_confirmed",
        )
        if cfg:
            for f in cfg_fields:
                if f in snap_cfg:
                    setattr(cfg, f, snap_cfg[f])

    # 4. Khôi phục BM-04 nếu chưa duyệt
    snap_bm04 = target_data.get("bm04_report")
    if isinstance(snap_bm04, dict):
        report = db.query(RevisionReportBM04Model).filter_by(course_id=course_id).first()
        if report and report.trang_thai_duyet != "approved":
            report.items = [dict(it) for it in (snap_bm04.get("items") or []) if isinstance(it, dict)]
            report.ngay_ky = snap_bm04.get("ngay_ky")

    db.add(
        AuditLogModel(
            course_id=course_id,
            entity_type="revision_snapshot",
            entity_id=str(target.id),
            action="restore_revision_snapshot",
            after_state={
                "restored_snapshot_id": target.id,
                "restored_label": target.label,
                "safety_snapshot_id": safety_snapshot_id,
            },
            user_id=actor or "system",
        )
    )
    db.commit()
    return {
        "restored_snapshot_id": target.id,
        "restored_label": target.label,
        "safety_snapshot_id": safety_snapshot_id,
        "message": f"Đã khôi phục dữ liệu về bản '{target.label}'."
        + (f" Bản trước khôi phục đã được lưu tự động (#{safety_snapshot_id})." if safety_snapshot_id else ""),
    }
