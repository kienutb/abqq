"""Logging configuration with Correlation ID context and secret masking."""

import logging
import re
from contextvars import ContextVar
from typing import Optional


# Context variable lưu trữ correlation_id của từng request
correlation_id_ctx: ContextVar[Optional[str]] = ContextVar("correlation_id_ctx", default=None)

# Biểu thức chính quy phát hiện API key hoặc Token nhạy cảm (Google AIza..., AQ..., Bearer..., etc.)
SENSITIVE_PATTERNS = [
    re.compile(r"AIza[0-9A-Za-z\-_]{35}"),
    re.compile(r"AQ\.[0-9A-Za-z\-_]{20,80}"),
    re.compile(r"(api[-_]?key\s*[:=]\s*['\"]?)([0-9A-Za-z\-_\.]{16,})(['\"]?)", re.IGNORECASE),
    re.compile(r"(Bearer\s+)([0-9A-Za-z\-_\.]{20,})", re.IGNORECASE),
]


class SecretMaskingFilter(logging.Filter):
    """Lọc và che giấu các khóa bí mật hoặc API Key khỏi log (SPEC & AGENTS.md N8)."""
    def filter(self, record: logging.LogRecord) -> bool:
        if isinstance(record.msg, str):
            msg = record.msg
            # Mask Google API keys (AIza... and AQ....)
            msg = re.sub(r"AIza[0-9A-Za-z\-_]{30,45}", "[MASKED_API_KEY]", msg)
            msg = re.sub(r"AQ\.[0-9A-Za-z\-_]{20,80}", "[MASKED_API_KEY]", msg)
            # Mask generic API keys
            msg = re.sub(r"(api[-_]?key\s*[:=]\s*['\"]?)[0-9A-Za-z\-_\.]{16,}(['\"]?)", r"\1[MASKED_SECRET]\2", msg, flags=re.IGNORECASE)
            # Mask Bearer tokens
            msg = re.sub(r"(Bearer\s+)[0-9A-Za-z\-_\.]{20,}", r"\1[MASKED_SECRET]", msg, flags=re.IGNORECASE)
            record.msg = msg
        return True


class CorrelationIdFormatter(logging.Formatter):
    """Formatter bổ sung correlation_id vào từng dòng log."""
    def format(self, record: logging.LogRecord) -> str:
        cid = correlation_id_ctx.get()
        record.correlation_id = f"[{cid}]" if cid else "[-]"
        return super().format(record)


def setup_logging(log_level: str = "INFO") -> None:
    """Khởi tạo cấu hình logging toàn hệ thống."""
    numeric_level = getattr(logging, log_level.upper(), logging.INFO)
    
    root_logger = logging.getLogger()
    root_logger.setLevel(numeric_level)
    
    # Xóa các handler mặc định cũ để tránh trùng lặp log
    for handler in list(root_logger.handlers):
        root_logger.removeHandler(handler)
        
    handler = logging.StreamHandler()
    formatter = CorrelationIdFormatter(
        fmt="%(asctime)s | %(levelname)-7s | %(correlation_id)s | %(name)s:%(lineno)d - %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S"
    )
    handler.setFormatter(formatter)
    handler.addFilter(SecretMaskingFilter())
    root_logger.addHandler(handler)


def get_logger(name: str) -> logging.Logger:
    """Lấy logger theo tên module."""
    return logging.getLogger(name)
