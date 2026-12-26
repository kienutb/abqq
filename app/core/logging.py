"""Logging configuration with Correlation ID context and comprehensive secret masking."""

import logging
import os
import re
import traceback
from contextvars import ContextVar
from typing import Any, Optional

# Context variable lưu trữ correlation_id của từng request
correlation_id_ctx: ContextVar[Optional[str]] = ContextVar("correlation_id_ctx", default=None)

# Biểu thức chính quy phát hiện API key, Secret, JWT hoặc Bearer Token nhạy cảm
SENSITIVE_PATTERNS = [
    (re.compile(r"AIza[0-9A-Za-z\-_]{20,60}"), "[MASKED_API_KEY]"),
    (re.compile(r"AQ\.[0-9A-Za-z\-_]{20,100}"), "[MASKED_API_KEY]"),
    (
        re.compile(
            r"((?:gemini_api_key|secret_key|api[-_]?key|access_token|password)\s*[:=]\s*['\"]?)([^'\"\s,;}{]{6,})(['\"]?)",
            re.IGNORECASE,
        ),
        r"\1[MASKED_SECRET]\3",
    ),
    (re.compile(r"(Bearer\s+)[0-9A-Za-z\-_\.]{16,}", re.IGNORECASE), r"\1[MASKED_SECRET]"),
    (re.compile(r"\beyJ[0-9A-Za-z\-_]+\.[0-9A-Za-z\-_]+\.[0-9A-Za-z\-_]+\b"), "[MASKED_JWT]"),
]


def _get_runtime_secrets() -> list[str]:
    """Thu thập giá trị bí mật đang cấu hình ở runtime để che giấu tuyệt đối nếu lọt vào log."""
    secrets_list: list[str] = []
    for env_name in ("GEMINI_API_KEY", "SECRET_KEY"):
        val = (os.environ.get(env_name) or "").strip()
        if len(val) >= 8:
            secrets_list.append(val)
    try:
        from app.core.config import get_settings

        settings = get_settings()
        for attr in ("GEMINI_API_KEY", "SECRET_KEY"):
            val = (getattr(settings, attr, None) or "").strip()
            if len(val) >= 8 and val not in secrets_list:
                secrets_list.append(val)
    except Exception:
        pass
    return secrets_list


def mask_sensitive_text(text: str) -> str:
    """Che giấu API key, SECRET_KEY, JWT và Bearer token trong chuỗi log hoặc traceback."""
    if not isinstance(text, str) or not text:
        return text

    masked = text
    for secret_val in _get_runtime_secrets():
        if secret_val in masked:
            replacement = "[MASKED_API_KEY]" if secret_val.startswith("AIza") else "[MASKED_SECRET]"
            masked = masked.replace(secret_val, replacement)

    for pattern, repl in SENSITIVE_PATTERNS:
        masked = pattern.sub(repl, masked)
    return masked


def _mask_value(val: Any) -> Any:
    """Đệ quy che giấu chuỗi nhạy cảm trong record.args (tuple/list/dict)."""
    if isinstance(val, str):
        return mask_sensitive_text(val)
    if isinstance(val, tuple):
        return tuple(_mask_value(item) for item in val)
    if isinstance(val, list):
        return [_mask_value(item) for item in val]
    if isinstance(val, dict):
        return {k: _mask_value(v) for k, v in val.items()}
    return val


class SecretMaskingFilter(logging.Filter):
    """Lọc và che giấu khóa bí mật khỏi msg, args và exc_info/traceback (SPEC N24, AGENTS.md §8)."""

    def filter(self, record: logging.LogRecord) -> bool:
        if isinstance(record.msg, str):
            record.msg = mask_sensitive_text(record.msg)
        elif record.msg is not None:
            record.msg = mask_sensitive_text(str(record.msg))

        if record.args:
            record.args = _mask_value(record.args)

        if record.exc_info:
            formatted_exc = "".join(traceback.format_exception(*record.exc_info)).rstrip()
            record.exc_text = mask_sensitive_text(formatted_exc)
            record.exc_info = None
        elif isinstance(record.exc_text, str) and record.exc_text:
            record.exc_text = mask_sensitive_text(record.exc_text)

        if isinstance(record.stack_info, str) and record.stack_info:
            record.stack_info = mask_sensitive_text(record.stack_info)

        return True


class CorrelationIdFormatter(logging.Formatter):
    """Formatter bổ sung correlation_id vào từng dòng log và đảm bảo output đã mask."""

    def format(self, record: logging.LogRecord) -> str:
        cid = correlation_id_ctx.get()
        record.correlation_id = f"[{cid}]" if cid else "[-]"
        return mask_sensitive_text(super().format(record))


def setup_logging(log_level: str = "INFO") -> None:
    """Khởi tạo cấu hình logging toàn hệ thống."""
    numeric_level = getattr(logging, log_level.upper(), logging.INFO)

    root_logger = logging.getLogger()
    root_logger.setLevel(numeric_level)

    for handler in list(root_logger.handlers):
        root_logger.removeHandler(handler)

    handler = logging.StreamHandler()
    formatter = CorrelationIdFormatter(
        fmt="%(asctime)s | %(levelname)-7s | %(correlation_id)s | %(name)s:%(lineno)d - %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )
    handler.setFormatter(formatter)
    handler.addFilter(SecretMaskingFilter())
    root_logger.addHandler(handler)


def get_logger(name: str) -> logging.Logger:
    """Lấy logger theo tên module."""
    return logging.getLogger(name)
