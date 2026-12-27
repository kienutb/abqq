"""Authenticated symmetric encryption (Fernet) and fingerprinting for stored API keys."""

import base64
import hashlib
from cryptography.fernet import Fernet, InvalidToken

from app.core.config import get_settings


def _build_fernet() -> Fernet:
    """Suy dẫn khóa Fernet 32-byte từ SECRET_KEY của hệ thống."""
    secret = (get_settings().SECRET_KEY or "dev-only-change-in-production-aqbb-secret-key").encode("utf-8")
    digest = hashlib.sha256(b"aqbb-gemini-key-v1:" + secret).digest()
    return Fernet(base64.urlsafe_b64encode(digest))


def encrypt_api_key(plaintext: str) -> str:
    """Mã hóa API key trước khi lưu xuống SQLite."""
    cleaned = (plaintext or "").strip()
    if not cleaned:
        raise ValueError("API key không được để trống.")
    return _build_fernet().encrypt(cleaned.encode("utf-8")).decode("ascii")


def decrypt_api_key(ciphertext: str) -> str:
    """Giải mã API key đã lưu trong SQLite."""
    if not ciphertext:
        raise ValueError("Ciphertext rỗng.")
    try:
        return _build_fernet().decrypt(ciphertext.encode("ascii")).decode("utf-8")
    except InvalidToken as exc:
        raise ValueError("Không thể giải mã API key (SECRET_KEY có thể đã thay đổi).") from exc


def compute_key_fingerprint(plaintext: str) -> str:
    """Tính mã băm SHA-256 của API key để chống trùng lặp mà không lưu plaintext."""
    return hashlib.sha256((plaintext or "").strip().encode("utf-8")).hexdigest()


def mask_api_key_preview(plaintext: str) -> str:
    """Tạo chuỗi hiển thị rút gọn an toàn cho giao diện Admin (không lộ toàn văn key)."""
    cleaned = (plaintext or "").strip()
    if len(cleaned) <= 8:
        return "••••" + cleaned[-2:] if len(cleaned) >= 2 else "••••"
    return f"{cleaned[:4]}••••••{cleaned[-4:]}"
