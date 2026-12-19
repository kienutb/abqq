"""Common schemas, enums, and base configuration for AQBB Pydantic models."""

from enum import Enum
from typing import Any
from pydantic import BaseModel, ConfigDict


class BaseSchema(BaseModel):
    """Base schema with standard Pydantic v2 configuration."""
    model_config = ConfigDict(
        populate_by_name=True,
        validate_assignment=True,
        str_strip_whitespace=True,
    )


class BloomLevel(str, Enum):
    """Sáu mức độ nhận thức theo Bloom (SPEC N2)."""
    NHO = "nho"
    HIEU = "hieu"
    VAN_DUNG = "van_dung"
    PHAN_TICH = "phan_tich"
    DANH_GIA = "danh_gia"
    SANG_TAO = "sang_tao"


class ProvenanceSource(str, Enum):
    """Nguồn gốc của các thông số cấu hình (SPEC N12)."""
    QD1059 = "qd1059"
    MAU_TRUONG = "mau_truong"
    GIA_DINH = "gia_dinh"
    NGUOI_DUNG = "nguoi_dung"

