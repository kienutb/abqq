"""Pydantic schemas for Admin Gemini API Key Pool management."""

from typing import List, Literal, Optional
from pydantic import BaseModel, Field


RotationStrategy = Literal["round_robin", "failover"]
KeySourceType = Literal["db", "env"]
KeyRuntimeStatus = Literal["healthy", "cooldown", "invalid", "disabled"]


class GeminiKeyItem(BaseModel):
    """Thông tin hiển thị an toàn của 1 API key trong pool (không bao giờ trả về plaintext key)."""
    id: Optional[int] = Field(default=None, description="ID bản ghi DB (null nếu đến từ biến môi trường)")
    slot_id: str = Field(..., description="Định danh slot trong pool (db:<id> hoặc env:<idx>)")
    source: KeySourceType = Field(..., description="Nguồn cấu hình: 'db' (Admin quản lý) hoặc 'env' (.env)")
    label: str = Field(..., description="Tên gợi nhớ của API key")
    masked_preview: str = Field(..., description="Bản rút gọn đã che (ví dụ AIza••••••1234)")
    priority: int = Field(default=100, description="Thứ tự ưu tiên (số nhỏ ưu tiên trước)")
    is_active: bool = Field(default=True, description="Trạng thái bật/tắt sử dụng")
    notes: Optional[str] = Field(default=None, description="Ghi chú nội bộ")
    created_by: Optional[str] = Field(default=None)
    created_at: Optional[str] = Field(default=None)
    runtime_status: KeyRuntimeStatus = Field(default="healthy")
    cooldown_remaining_sec: int = Field(default=0)
    total_requests: int = Field(default=0)
    total_success: int = Field(default=0)
    total_errors: int = Field(default=0)
    total_429: int = Field(default=0)
    last_error: Optional[str] = Field(default=None)
    last_used_at: Optional[str] = Field(default=None)


class GeminiKeyPoolOverview(BaseModel):
    """Tổng quan trạng thái pool đa API key và cấu hình quay vòng."""
    strategy: RotationStrategy = Field(default="round_robin")
    cooldown_sec: int = Field(default=60, ge=5, le=3600)
    max_cooldown_sec: int = Field(default=600, ge=10, le=7200)
    env_key_count: int = Field(default=0)
    total_active_keys: int = Field(default=0)
    healthy_keys: int = Field(default=0)
    keys: List[GeminiKeyItem] = Field(default_factory=list)


class GeminiKeyCreateRequest(BaseModel):
    """Tạo mới 1 Gemini API key (Admin)."""
    label: str = Field(..., min_length=1, max_length=120)
    api_key: str = Field(..., min_length=10, max_length=256)
    priority: int = Field(default=100, ge=1, le=9999)
    is_active: bool = Field(default=True)
    notes: Optional[str] = Field(default=None, max_length=500)


class GeminiKeyBulkCreateRequest(BaseModel):
    """Nhập hàng loạt nhiều Gemini API key (mỗi dòng 1 key hoặc phân tách bằng dấu phẩy)."""
    raw_keys: str = Field(..., min_length=10, description="Danh sách API key, mỗi dòng 1 key (có thể kèm 'Nhãn: AIza...')")
    label_prefix: str = Field(default="Gemini Key", min_length=1, max_length=80)
    starting_priority: int = Field(default=100, ge=1, le=9999)


class GeminiKeyBulkCreateResponse(BaseModel):
    """Kết quả nhập hàng loạt API key."""
    added_count: int
    skipped_duplicate_count: int
    invalid_count: int
    items: List[GeminiKeyItem] = Field(default_factory=list)


class GeminiKeyUpdateRequest(BaseModel):
    """Cập nhật thông tin hoặc xoay giá trị 1 Gemini API key trong DB."""
    label: Optional[str] = Field(default=None, min_length=1, max_length=120)
    api_key: Optional[str] = Field(default=None, min_length=10, max_length=256)
    priority: Optional[int] = Field(default=None, ge=1, le=9999)
    is_active: Optional[bool] = Field(default=None)
    notes: Optional[str] = Field(default=None, max_length=500)


class GeminiPoolSettingsUpdateRequest(BaseModel):
    """Cập nhật chiến lược quay vòng và tham số cooldown."""
    strategy: RotationStrategy = Field(default="round_robin")
    cooldown_sec: int = Field(default=60, ge=5, le=3600)
    max_cooldown_sec: int = Field(default=600, ge=10, le=7200)


class GeminiKeyTestResponse(BaseModel):
    """Kết quả kiểm tra kết nối trực tiếp của 1 API key."""
    ok: bool
    key_id: int
    label: str
    model: Optional[str] = None
    latency_ms: float = 0.0
    message: str


class GeminiCooldownResetResponse(BaseModel):
    """Kết quả đặt lại trạng thái cooldown/invalid."""
    reset_count: int
    message: str
