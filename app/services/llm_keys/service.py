"""Service quản lý danh sách Gemini API key mã hóa trong DB và đồng bộ với GeminiKeyPool runtime."""

import time
from typing import Dict, List, Optional, Tuple
from sqlalchemy.orm import Session

from app.core.crypto import (
    compute_key_fingerprint,
    decrypt_api_key,
    encrypt_api_key,
    mask_api_key_preview,
)
from app.core.errors import AQBBException, EntityNotFoundException
from app.core.llm_client import (
    generate_content_with_fallback,
    get_key_pool,
    get_model_chain_for_role,
)
from app.core.logging import get_logger, mask_sensitive_text
from app.models.api_key import GeminiApiKeyModel, SystemSettingModel
from app.models.proposal import AuditLogModel
from app.schemas.llm_key import (
    GeminiCooldownResetResponse,
    GeminiKeyBulkCreateRequest,
    GeminiKeyBulkCreateResponse,
    GeminiKeyCreateRequest,
    GeminiKeyItem,
    GeminiKeyPoolOverview,
    GeminiKeyTestResponse,
    GeminiKeyUpdateRequest,
    GeminiPoolSettingsUpdateRequest,
)

logger = get_logger(__name__)

_SETTING_STRATEGY = "gemini_key_rotation_strategy"
_SETTING_COOLDOWN = "gemini_key_cooldown_sec"
_SETTING_MAX_COOLDOWN = "gemini_key_max_cooldown_sec"


def _iso(dt) -> Optional[str]:
    if dt is None:
        return None
    s = dt.isoformat()
    return s if s.endswith("Z") or "+" in s else s + "Z"


def sync_pool_from_db(db: Session) -> None:
    """Nạp toàn bộ API key đang bật và cấu hình quay vòng từ SQLite vào GeminiKeyPool."""
    pool = get_key_pool()

    # 1. Nạp cấu hình chiến lược & cooldown từ system_settings (nếu Admin đã lưu)
    try:
        rows = db.query(SystemSettingModel).filter(
            SystemSettingModel.key.in_([_SETTING_STRATEGY, _SETTING_COOLDOWN, _SETTING_MAX_COOLDOWN])
        ).all()
        kv = {r.key: r.value for r in rows}
        pool.configure(
            strategy=kv.get(_SETTING_STRATEGY),
            cooldown_sec=int(kv[_SETTING_COOLDOWN]) if _SETTING_COOLDOWN in kv else None,
            max_cooldown_sec=int(kv[_SETTING_MAX_COOLDOWN]) if _SETTING_MAX_COOLDOWN in kv else None,
        )
    except Exception as exc:
        logger.warning("Không thể đọc cấu hình system_settings cho key pool: %s", str(exc)[:150])

    # 2. Giải mã các key đang bật và nạp vào pool
    active_rows = (
        db.query(GeminiApiKeyModel)
        .filter(GeminiApiKeyModel.is_active == True)  # noqa: E712
        .order_by(GeminiApiKeyModel.priority.asc(), GeminiApiKeyModel.id.asc())
        .all()
    )
    entries: List[Dict] = []
    for row in active_rows:
        try:
            plaintext = decrypt_api_key(row.encrypted_key)
            entries.append(
                {
                    "id": row.id,
                    "label": row.label,
                    "api_key": plaintext,
                    "priority": row.priority,
                }
            )
        except Exception as exc:
            logger.error("Không thể giải mã Gemini API key id=%s (%s): %s", row.id, row.label, str(exc)[:150])

    pool.sync_db_keys(entries)


def _record_to_item(row: GeminiApiKeyModel) -> GeminiKeyItem:
    pool = get_key_pool()
    health = pool.get_health_for_fingerprint(row.key_fingerprint)
    runtime_status = "disabled" if not row.is_active else health["runtime_status"]
    return GeminiKeyItem(
        id=row.id,
        slot_id=f"db:{row.id}",
        source="db",
        label=row.label,
        masked_preview=row.masked_preview,
        priority=row.priority,
        is_active=bool(row.is_active),
        notes=row.notes,
        created_by=row.created_by,
        created_at=_iso(row.created_at),
        runtime_status=runtime_status,
        cooldown_remaining_sec=0 if not row.is_active else health["cooldown_remaining_sec"],
        total_requests=health["total_requests"],
        total_success=health["total_success"],
        total_errors=health["total_errors"],
        total_429=health["total_429"],
        last_error=health["last_error"],
        last_used_at=health["last_used_at"],
    )


def get_key_pool_overview(db: Session) -> GeminiKeyPoolOverview:
    """Trả về toàn bộ danh sách key (DB + env read-only) và trạng thái sức khỏe runtime."""
    sync_pool_from_db(db)
    pool = get_key_pool()
    summary = pool.get_status_summary()

    db_rows = (
        db.query(GeminiApiKeyModel)
        .order_by(GeminiApiKeyModel.priority.asc(), GeminiApiKeyModel.id.asc())
        .all()
    )
    db_fps = {r.key_fingerprint for r in db_rows}
    items: List[GeminiKeyItem] = [_record_to_item(r) for r in db_rows]

    # Gắn thêm các key từ biến môi trường (chỉ đọc) nếu chưa trùng với DB
    for entry in pool.list_active_entries():
        if entry.source == "env" and entry.fingerprint not in db_fps:
            health = pool.get_health_for_fingerprint(entry.fingerprint)
            items.append(
                GeminiKeyItem(
                    id=None,
                    slot_id=entry.slot_id,
                    source="env",
                    label=entry.label,
                    masked_preview=mask_api_key_preview(entry.api_key),
                    priority=entry.priority,
                    is_active=True,
                    notes="Đọc từ biến môi trường / .env (chỉ xem)",
                    created_by="system",
                    created_at=None,
                    runtime_status=health["runtime_status"],
                    cooldown_remaining_sec=health["cooldown_remaining_sec"],
                    total_requests=health["total_requests"],
                    total_success=health["total_success"],
                    total_errors=health["total_errors"],
                    total_429=health["total_429"],
                    last_error=health["last_error"],
                    last_used_at=health["last_used_at"],
                )
            )

    return GeminiKeyPoolOverview(
        strategy=summary["strategy"],
        cooldown_sec=summary["cooldown_sec"],
        max_cooldown_sec=summary["max_cooldown_sec"],
        env_key_count=summary["env_key_count"],
        total_active_keys=summary["total_active_keys"],
        healthy_keys=summary["healthy_keys"],
        keys=items,
    )


def create_gemini_key(req: GeminiKeyCreateRequest, db: Session, actor: str) -> GeminiKeyItem:
    """Thêm mới 1 Gemini API key đã mã hóa Fernet vào DB."""
    cleaned_key = req.api_key.strip()
    if len(cleaned_key) < 10:
        raise AQBBException(
            code="INVALID_API_KEY",
            message="API key không hợp lệ (độ dài tối thiểu 10 ký tự).",
            status_code=400,
        )

    fp = compute_key_fingerprint(cleaned_key)
    existing = db.query(GeminiApiKeyModel).filter_by(key_fingerprint=fp).first()
    if existing:
        raise AQBBException(
            code="API_KEY_CONFLICT",
            message=f"API key này đã tồn tại trong hệ thống (nhãn '{existing.label}').",
            status_code=409,
        )

    record = GeminiApiKeyModel(
        label=req.label.strip(),
        encrypted_key=encrypt_api_key(cleaned_key),
        key_fingerprint=fp,
        masked_preview=mask_api_key_preview(cleaned_key),
        priority=req.priority,
        is_active=req.is_active,
        notes=(req.notes or "").strip() or None,
        created_by=actor,
    )
    db.add(record)
    db.flush()

    db.add(
        AuditLogModel(
            course_id=None,
            entity_type="llm_api_key",
            entity_id=str(record.id),
            action="create_gemini_key",
            after_state={
                "label": record.label,
                "masked_preview": record.masked_preview,
                "priority": record.priority,
                "is_active": record.is_active,
            },
            user_id=actor,
        )
    )
    db.commit()
    db.refresh(record)
    sync_pool_from_db(db)
    return _record_to_item(record)


def _parse_bulk_key_lines(raw_text: str, label_prefix: str) -> List[Tuple[str, str]]:
    """Phân tách chuỗi nhập hàng loạt thành các cặp (label, api_key). Hỗ trợ 'Nhãn: AIza...' hoặc mỗi dòng 1 key."""
    results: List[Tuple[str, str]] = []
    idx = 0
    for raw_line in raw_text.replace(";", "\n").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        # Nếu 1 dòng có nhiều key phân tách dấu phẩy và không có dấu ':'
        if "," in line and ":" not in line:
            parts = [p.strip() for p in line.split(",") if p.strip()]
            for p in parts:
                idx += 1
                results.append((f"{label_prefix} #{idx}", p))
            continue
        if ":" in line:
            left, right = line.split(":", 1)
            lbl = left.strip()
            key_val = right.strip()
            if key_val:
                idx += 1
                results.append((lbl or f"{label_prefix} #{idx}", key_val))
                continue
        idx += 1
        results.append((f"{label_prefix} #{idx}", line))
    return results


def bulk_create_gemini_keys(
    req: GeminiKeyBulkCreateRequest,
    db: Session,
    actor: str,
) -> GeminiKeyBulkCreateResponse:
    """Nhập hàng loạt nhiều Gemini API key cùng lúc (bỏ qua key trùng lặp hoặc quá ngắn)."""
    pairs = _parse_bulk_key_lines(req.raw_keys, req.label_prefix.strip())
    added_records: List[GeminiApiKeyModel] = []
    skipped_dup = 0
    invalid_cnt = 0

    existing_fps = {r[0] for r in db.query(GeminiApiKeyModel.key_fingerprint).all()}
    priority = req.starting_priority

    for lbl, key_val in pairs:
        if len(key_val) < 10:
            invalid_cnt += 1
            continue
        fp = compute_key_fingerprint(key_val)
        if fp in existing_fps:
            skipped_dup += 1
            continue
        existing_fps.add(fp)
        rec = GeminiApiKeyModel(
            label=lbl[:120],
            encrypted_key=encrypt_api_key(key_val),
            key_fingerprint=fp,
            masked_preview=mask_api_key_preview(key_val),
            priority=priority,
            is_active=True,
            notes="Nhập hàng loạt bởi quản trị viên",
            created_by=actor,
        )
        priority += 1
        db.add(rec)
        added_records.append(rec)

    if added_records:
        db.flush()
        db.add(
            AuditLogModel(
                course_id=None,
                entity_type="llm_api_key",
                entity_id="bulk",
                action="bulk_create_gemini_keys",
                after_state={"added_count": len(added_records), "skipped_duplicate": skipped_dup},
                user_id=actor,
            )
        )
        db.commit()
        for rec in added_records:
            db.refresh(rec)

    sync_pool_from_db(db)
    return GeminiKeyBulkCreateResponse(
        added_count=len(added_records),
        skipped_duplicate_count=skipped_dup,
        invalid_count=invalid_cnt,
        items=[_record_to_item(r) for r in added_records],
    )


def update_gemini_key(
    key_id: int,
    req: GeminiKeyUpdateRequest,
    db: Session,
    actor: str,
) -> GeminiKeyItem:
    """Cập nhật nhãn, ưu tiên, bật/tắt, ghi chú hoặc xoay giá trị API key."""
    record = db.query(GeminiApiKeyModel).filter_by(id=key_id).first()
    if not record:
        raise EntityNotFoundException("Gemini API Key", str(key_id))

    before = {
        "label": record.label,
        "masked_preview": record.masked_preview,
        "priority": record.priority,
        "is_active": bool(record.is_active),
    }

    if req.label is not None:
        record.label = req.label.strip()
    if req.priority is not None:
        record.priority = req.priority
    if req.is_active is not None:
        record.is_active = req.is_active
    if req.notes is not None:
        record.notes = req.notes.strip() or None
    if req.api_key is not None:
        cleaned = req.api_key.strip()
        new_fp = compute_key_fingerprint(cleaned)
        dup = (
            db.query(GeminiApiKeyModel)
            .filter(GeminiApiKeyModel.key_fingerprint == new_fp, GeminiApiKeyModel.id != key_id)
            .first()
        )
        if dup:
            raise AQBBException(
                code="API_KEY_CONFLICT",
                message=f"API key mới trùng với key đã có ('{dup.label}').",
                status_code=409,
            )
        record.encrypted_key = encrypt_api_key(cleaned)
        record.key_fingerprint = new_fp
        record.masked_preview = mask_api_key_preview(cleaned)

    db.add(record)
    db.add(
        AuditLogModel(
            course_id=None,
            entity_type="llm_api_key",
            entity_id=str(record.id),
            action="update_gemini_key",
            before_state=before,
            after_state={
                "label": record.label,
                "masked_preview": record.masked_preview,
                "priority": record.priority,
                "is_active": bool(record.is_active),
                "rotated_secret": req.api_key is not None,
            },
            user_id=actor,
        )
    )
    db.commit()
    db.refresh(record)
    sync_pool_from_db(db)
    return _record_to_item(record)


def delete_gemini_key(key_id: int, db: Session, actor: str) -> Dict[str, object]:
    """Xóa 1 Gemini API key khỏi DB và cập nhật lại pool runtime."""
    record = db.query(GeminiApiKeyModel).filter_by(id=key_id).first()
    if not record:
        raise EntityNotFoundException("Gemini API Key", str(key_id))

    before = {
        "label": record.label,
        "masked_preview": record.masked_preview,
        "priority": record.priority,
    }
    db.delete(record)
    db.add(
        AuditLogModel(
            course_id=None,
            entity_type="llm_api_key",
            entity_id=str(key_id),
            action="delete_gemini_key",
            before_state=before,
            user_id=actor,
        )
    )
    db.commit()
    sync_pool_from_db(db)
    return {"status": "deleted", "id": key_id, "message": f"Đã xóa API key '{before['label']}'."}


def update_pool_settings(
    req: GeminiPoolSettingsUpdateRequest,
    db: Session,
    actor: str,
) -> GeminiKeyPoolOverview:
    """Lưu chiến lược quay vòng và tham số cooldown vào system_settings và áp dụng ngay."""
    if req.max_cooldown_sec < req.cooldown_sec:
        raise AQBBException(
            code="VALIDATION_ERROR",
            message="Thời gian cooldown tối đa phải lớn hơn hoặc bằng thời gian cooldown cơ sở.",
            status_code=422,
        )

    updates = {
        _SETTING_STRATEGY: req.strategy,
        _SETTING_COOLDOWN: str(req.cooldown_sec),
        _SETTING_MAX_COOLDOWN: str(req.max_cooldown_sec),
    }
    for k, v in updates.items():
        row = db.query(SystemSettingModel).filter_by(key=k).first()
        if row:
            row.value = v
            row.updated_by = actor
        else:
            db.add(SystemSettingModel(key=k, value=v, updated_by=actor))

    db.add(
        AuditLogModel(
            course_id=None,
            entity_type="system_setting",
            entity_id="gemini_key_pool",
            action="update_key_pool_settings",
            after_state=updates,
            user_id=actor,
        )
    )
    db.commit()
    sync_pool_from_db(db)
    return get_key_pool_overview(db)


def reset_key_cooldown(
    db: Session,
    actor: str,
    key_id: Optional[int] = None,
) -> GeminiCooldownResetResponse:
    """Đặt lại trạng thái cooldown/invalid cho 1 key cụ thể hoặc toàn bộ pool."""
    pool = get_key_pool()
    if key_id is not None:
        record = db.query(GeminiApiKeyModel).filter_by(id=key_id).first()
        if not record:
            raise EntityNotFoundException("Gemini API Key", str(key_id))
        cnt = pool.reset_cooldown(record.key_fingerprint)
        msg = f"Đã đặt lại trạng thái sẵn sàng cho key '{record.label}'."
    else:
        cnt = pool.reset_cooldown(None)
        msg = f"Đã đặt lại trạng thái sẵn sàng cho {cnt} slot API key trong pool."

    db.add(
        AuditLogModel(
            course_id=None,
            entity_type="llm_api_key",
            entity_id=str(key_id) if key_id is not None else "all",
            action="reset_cooldown",
            after_state={"reset_count": cnt},
            user_id=actor,
        )
    )
    db.commit()
    return GeminiCooldownResetResponse(reset_count=cnt, message=msg)


def test_gemini_key_connection(key_id: int, db: Session) -> GeminiKeyTestResponse:
    """Kiểm tra nhanh khả năng kết nối của 1 Gemini API key cụ thể bằng 1 request tối thiểu."""
    record = db.query(GeminiApiKeyModel).filter_by(id=key_id).first()
    if not record:
        raise EntityNotFoundException("Gemini API Key", str(key_id))

    plaintext = decrypt_api_key(record.encrypted_key)
    models = get_model_chain_for_role("critic_solver")
    target_model = models[0] if models else "gemini-3.5-flash-lite"

    started = time.perf_counter()
    try:
        resp, used_model = generate_content_with_fallback(
            role="critic_solver",
            contents="Trả lời đúng 1 chữ: OK",
            config={"temperature": 0.0, "max_output_tokens": 8},
            api_key=plaintext,
            model_override=target_model,
            timeout_ms=15000,
            max_rounds=1,
        )
        elapsed_ms = round((time.perf_counter() - started) * 1000, 1)
        get_key_pool().reset_cooldown(record.key_fingerprint)
        preview_txt = (getattr(resp, "text", None) or "").strip()[:30]
        return GeminiKeyTestResponse(
            ok=True,
            key_id=record.id,
            label=record.label,
            model=used_model,
            latency_ms=elapsed_ms,
            message=f"Kết nối thành công ({used_model}, {elapsed_ms}ms, phản hồi: '{preview_txt}').",
        )
    except Exception as exc:
        elapsed_ms = round((time.perf_counter() - started) * 1000, 1)
        safe_msg = mask_sensitive_text(str(exc))[:220]
        return GeminiKeyTestResponse(
            ok=False,
            key_id=record.id,
            label=record.label,
            model=target_model,
            latency_ms=elapsed_ms,
            message=f"Kiểm tra thất bại: {safe_msg}",
        )
