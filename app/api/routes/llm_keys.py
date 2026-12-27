"""Admin-only API routes for managing Gemini API key pool and rotation settings."""

import asyncio
from typing import Dict
from fastapi import APIRouter, Depends, status
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.security import require_roles
from app.models.user import UserModel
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
from app.services.llm_keys.service import (
    bulk_create_gemini_keys,
    create_gemini_key,
    delete_gemini_key,
    get_key_pool_overview,
    reset_key_cooldown,
    test_gemini_key_connection,
    update_gemini_key,
    update_pool_settings,
)

router = APIRouter(prefix="/api/v1/admin/llm-keys", tags=["Admin · Gemini API Keys"])


@router.get("", response_model=GeminiKeyPoolOverview, status_code=status.HTTP_200_OK)
def get_llm_keys_overview_endpoint(
    current_user: UserModel = Depends(require_roles("admin")),
    db: Session = Depends(get_db),
) -> GeminiKeyPoolOverview:
    """Xem danh sách API key (đã che bí mật), trạng thái sức khỏe runtime và cấu hình quay vòng (ADMIN)."""
    return get_key_pool_overview(db)


@router.post("", response_model=GeminiKeyItem, status_code=status.HTTP_201_CREATED)
def create_llm_key_endpoint(
    req: GeminiKeyCreateRequest,
    current_user: UserModel = Depends(require_roles("admin")),
    db: Session = Depends(get_db),
) -> GeminiKeyItem:
    """Thêm mới 1 Gemini API key đã mã hóa Fernet vào pool (ADMIN)."""
    return create_gemini_key(req, db, actor=current_user.username)


@router.post("/bulk", response_model=GeminiKeyBulkCreateResponse, status_code=status.HTTP_201_CREATED)
def bulk_create_llm_keys_endpoint(
    req: GeminiKeyBulkCreateRequest,
    current_user: UserModel = Depends(require_roles("admin")),
    db: Session = Depends(get_db),
) -> GeminiKeyBulkCreateResponse:
    """Nhập hàng loạt nhiều Gemini API key cùng lúc (ADMIN)."""
    return bulk_create_gemini_keys(req, db, actor=current_user.username)


@router.put("/settings", response_model=GeminiKeyPoolOverview, status_code=status.HTTP_200_OK)
def update_llm_key_pool_settings_endpoint(
    req: GeminiPoolSettingsUpdateRequest,
    current_user: UserModel = Depends(require_roles("admin")),
    db: Session = Depends(get_db),
) -> GeminiKeyPoolOverview:
    """Cập nhật chiến lược quay vòng (round_robin / failover) và tham số cooldown (ADMIN)."""
    return update_pool_settings(req, db, actor=current_user.username)


@router.post("/reset-all-cooldowns", response_model=GeminiCooldownResetResponse, status_code=status.HTTP_200_OK)
def reset_all_llm_key_cooldowns_endpoint(
    current_user: UserModel = Depends(require_roles("admin")),
    db: Session = Depends(get_db),
) -> GeminiCooldownResetResponse:
    """Đặt lại trạng thái cooldown/invalid cho toàn bộ API key trong pool (ADMIN)."""
    return reset_key_cooldown(db, actor=current_user.username, key_id=None)


@router.put("/{key_id}", response_model=GeminiKeyItem, status_code=status.HTTP_200_OK)
def update_llm_key_endpoint(
    key_id: int,
    req: GeminiKeyUpdateRequest,
    current_user: UserModel = Depends(require_roles("admin")),
    db: Session = Depends(get_db),
) -> GeminiKeyItem:
    """Cập nhật thông tin, bật/tắt hoặc thay thế giá trị của 1 Gemini API key (ADMIN)."""
    return update_gemini_key(key_id, req, db, actor=current_user.username)


@router.delete("/{key_id}", status_code=status.HTTP_200_OK)
def delete_llm_key_endpoint(
    key_id: int,
    current_user: UserModel = Depends(require_roles("admin")),
    db: Session = Depends(get_db),
) -> Dict[str, object]:
    """Xóa 1 Gemini API key khỏi DB và gỡ khỏi pool (ADMIN)."""
    return delete_gemini_key(key_id, db, actor=current_user.username)


@router.post("/{key_id}/test", response_model=GeminiKeyTestResponse, status_code=status.HTTP_200_OK)
async def test_llm_key_endpoint(
    key_id: int,
    current_user: UserModel = Depends(require_roles("admin")),
    db: Session = Depends(get_db),
) -> GeminiKeyTestResponse:
    """Kiểm tra trực tiếp khả năng kết nối Gemini của 1 API key cụ thể (ADMIN)."""
    return await asyncio.to_thread(test_gemini_key_connection, key_id, db)


@router.post("/{key_id}/reset-cooldown", response_model=GeminiCooldownResetResponse, status_code=status.HTTP_200_OK)
def reset_single_llm_key_cooldown_endpoint(
    key_id: int,
    current_user: UserModel = Depends(require_roles("admin")),
    db: Session = Depends(get_db),
) -> GeminiCooldownResetResponse:
    """Đặt lại trạng thái cooldown/invalid cho 1 API key cụ thể (ADMIN)."""
    return reset_key_cooldown(db, actor=current_user.username, key_id=key_id)
