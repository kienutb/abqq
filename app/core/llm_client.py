"""Shared singleton Google Gemini Client, role-based model resolution, and fallback caller."""

import asyncio
import json
import os
import threading
import time
from typing import Any, Callable, Dict, List, Optional, Tuple, TypeVar

from app.core.config import get_app_config, get_settings
from app.core.logging import get_logger

logger = get_logger(__name__)

DEFAULT_TIMEOUT_MS = 25000
_CLIENT_LOCK = threading.Lock()
_CLIENT_CACHE: Dict[Tuple[str, int], Any] = {}
_STICKY_LOCK = threading.Lock()
_LAST_WORKING_MODEL: Dict[str, Tuple[str, float]] = {}
_STICKY_TTL_SEC = 300.0

_DEFAULT_FALLBACKS = [
    "gemini-helium",
    "gemini-3.5-flash-lite",
    "gemini-3.1-flash-lite",
    "gemini-3.6-flash",
]

# Các role ưu tiên độ trễ thấp mặc định dùng fast model trong models.yaml
_FAST_ROLES = {"syllabus_parser", "critic_solver", "critic_evaluator"}

T = TypeVar("T")


def _is_transient_error(exc: Exception) -> bool:
    """Kiểm tra lỗi tạm thời (429/503/504/timeout/JSONDecodeError) có thể retry với backoff."""
    if isinstance(exc, json.JSONDecodeError):
        return True
    msg = str(exc).lower()
    transient_markers = (
        "429",
        "503",
        "504",
        "unavailable",
        "resource_exhausted",
        "rate limit",
        "overloaded",
        "timeout",
        "timed out",
        "json",
    )
    return any(marker in msg for marker in transient_markers)


def retry_with_exponential_backoff(
    fn: Callable[[], T],
    max_attempts: int = 3,
    base_delay_sec: float = 0.5,
    max_delay_sec: float = 8.0,
    should_retry: Optional[Callable[[Exception], bool]] = None,
) -> T:
    """Thực thi hàm với cơ chế exponential backoff khi gặp lỗi tạm thời."""
    checker = should_retry or _is_transient_error
    last_exc: Optional[Exception] = None
    attempts = max(1, max_attempts)
    for attempt in range(attempts):
        try:
            return fn()
        except Exception as exc:
            last_exc = exc
            if attempt >= attempts - 1 or not checker(exc):
                raise
            delay = min(max_delay_sec, base_delay_sec * (2 ** attempt))
            time.sleep(delay)
    assert last_exc is not None
    raise last_exc


def resolve_api_key(explicit_key: Optional[str] = None) -> Optional[str]:
    """Lấy GEMINI_API_KEY theo thứ tự ưu tiên: tham số truyền vào -> os.environ -> Settings (.env)."""
    if explicit_key is not None:
        cleaned = explicit_key.strip()
        return cleaned or None
    if "GEMINI_API_KEY" in os.environ:
        cleaned = (os.environ.get("GEMINI_API_KEY") or "").strip()
        return cleaned or None
    settings = get_settings()
    cleaned = (getattr(settings, "GEMINI_API_KEY", None) or "").strip()
    return cleaned or None


def get_role_config(role: str) -> Dict[str, Any]:
    """Lấy cấu hình riêng của vai trò từ config/models.yaml (model, temperature, max_output_tokens)."""
    app_config = get_app_config()
    cfg = (app_config.models or {}).get("roles", {}).get(role, {})
    return dict(cfg) if isinstance(cfg, dict) else {}


def build_generation_config(role: str, **overrides: Any) -> Dict[str, Any]:
    """Tạo dict config chuẩn cho Gemini SDK, tự động nạp temperature và max_output_tokens từ models.yaml."""
    role_cfg = get_role_config(role)
    cfg: Dict[str, Any] = {}
    if "temperature" in role_cfg and role_cfg["temperature"] is not None:
        cfg["temperature"] = float(role_cfg["temperature"])
    if "max_output_tokens" in role_cfg and role_cfg["max_output_tokens"] is not None:
        cfg["max_output_tokens"] = int(role_cfg["max_output_tokens"])
    for k, v in overrides.items():
        if v is not None:
            cfg[k] = v
    return cfg


def get_model_chain_for_role(role: str, preferred_model: Optional[str] = None) -> List[str]:
    """Trả về danh sách model Gemini theo thứ tự ưu tiên + fallback cho từng vai trò."""
    settings = get_settings()
    role_cfg = get_role_config(role)

    candidates: List[str] = []
    if preferred_model and preferred_model.strip():
        candidates.append(preferred_model.strip())

    env_model = (os.environ.get("GEMINI_MODEL") or "").strip()
    if env_model:
        candidates.append(env_model)

    role_model = (role_cfg.get("model") or "").strip()
    settings_model = (getattr(settings, "GEMINI_MODEL", None) or "").strip()
    settings_fast = (getattr(settings, "GEMINI_FAST_MODEL", None) or "").strip()

    if role in _FAST_ROLES:
        if role_model:
            candidates.append(role_model)
        if settings_fast:
            candidates.append(settings_fast)
        if settings_model:
            candidates.append(settings_model)
    else:
        if role_model:
            candidates.append(role_model)
        if settings_model:
            candidates.append(settings_model)
        if settings_fast:
            candidates.append(settings_fast)

    for m in (role_cfg.get("fallback_models") or []):
        if m and str(m).strip():
            candidates.append(str(m).strip())

    for m in getattr(settings, "gemini_fallback_list", []):
        if m and m.strip():
            candidates.append(m.strip())

    for m in _DEFAULT_FALLBACKS:
        candidates.append(m)

    # Khử trùng lặp mà vẫn giữ thứ tự ưu tiên
    unique_chain: List[str] = []
    seen = set()
    for m in candidates:
        if m and m not in seen:
            seen.add(m)
            unique_chain.append(m)
    return unique_chain


def get_gemini_client(api_key: Optional[str] = None, timeout_ms: int = DEFAULT_TIMEOUT_MS) -> Any:
    """Lấy (hoặc khởi tạo 1 lần duy nhất) Google GenAI Client để tránh độ trễ ~35s mỗi lần tạo mới."""
    resolved_key = resolve_api_key(api_key)
    if not resolved_key:
        return None

    cache_key = (resolved_key, timeout_ms)
    with _CLIENT_LOCK:
        cached = _CLIENT_CACHE.get(cache_key)
        if cached is not None:
            return cached
        try:
            from google import genai
            from google.genai import types

            client = genai.Client(
                api_key=resolved_key,
                http_options=types.HttpOptions(
                    timeout=timeout_ms,
                    retry_options=types.HttpRetryOptions(attempts=1),
                ),
            )
            _CLIENT_CACHE[cache_key] = client
            logger.info("Đã khởi tạo singleton Gemini Client thành công (timeout=%dms).", timeout_ms)
            return client
        except Exception as e:
            logger.warning("Không thể khởi tạo Gemini Client: %s", str(e))
            return None


def warmup_gemini_client() -> None:
    """Khởi tạo trước Gemini Client ở luồng nền khi FastAPI khởi động."""
    if os.environ.get("PYTEST_CURRENT_TEST"):
        return
    if not resolve_api_key():
        return

    def _bg_init() -> None:
        get_gemini_client()

    t = threading.Thread(target=_bg_init, name="gemini-client-warmup", daemon=True)
    t.start()


def generate_content_with_fallback(
    role: str,
    contents: Any,
    config: Any = None,
    client: Any = None,
    api_key: Optional[str] = None,
    model_override: Optional[str] = None,
    timeout_ms: int = DEFAULT_TIMEOUT_MS,
    max_rounds: int = 2,
) -> Tuple[Any, str]:
    """Gọi Gemini API đồng bộ, tự động xoay vòng qua danh sách model fallback và backoff nếu lỗi 429/503/504."""
    active_client = client if client is not None else get_gemini_client(api_key=api_key, timeout_ms=timeout_ms)
    if active_client is None:
        raise RuntimeError("Gemini Client chưa được cấu hình (thiếu GEMINI_API_KEY).")

    models = get_model_chain_for_role(role, preferred_model=model_override)
    # Ưu tiên model vừa chạy thành công trong 5 phút gần nhất để tránh mất thời gian chờ timeout model đang nghẽn
    if client is None and not model_override:
        with _STICKY_LOCK:
            sticky = _LAST_WORKING_MODEL.get(role) or _LAST_WORKING_MODEL.get("_global")
        if sticky and (time.time() - sticky[1]) < _STICKY_TTL_SEC and sticky[0] in models:
            models = [sticky[0]] + [m for m in models if m != sticky[0]]

    last_err: Optional[Exception] = None
    rounds = max(1, max_rounds)

    for round_idx in range(rounds):
        had_transient = False
        for idx, model_name in enumerate(models):
            started = time.perf_counter()
            try:
                logger.info(
                    "Gọi Gemini [%s] với model '%s' (lựa chọn %d/%d, vòng %d/%d)...",
                    role,
                    model_name,
                    idx + 1,
                    len(models),
                    round_idx + 1,
                    rounds,
                )
                resp = active_client.models.generate_content(
                    model=model_name,
                    contents=contents,
                    config=config,
                )
                elapsed_ms = round((time.perf_counter() - started) * 1000, 1)
                if client is None:
                    now = time.time()
                    with _STICKY_LOCK:
                        _LAST_WORKING_MODEL[role] = (model_name, now)
                        _LAST_WORKING_MODEL["_global"] = (model_name, now)
                usage = getattr(resp, "usage_metadata", None)
                p_tok = getattr(usage, "prompt_token_count", None) if usage is not None else None
                c_tok = getattr(usage, "candidates_token_count", None) if usage is not None else None
                if p_tok is not None or c_tok is not None:
                    logger.info(
                        "Gemini [%s] (%s) thành công trong %.1fms (usage: input=%s, output=%s tokens).",
                        role,
                        model_name,
                        elapsed_ms,
                        p_tok,
                        c_tok,
                    )
                else:
                    logger.info("Gemini [%s] (%s) thành công trong %.1fms.", role, model_name, elapsed_ms)
                return resp, model_name
            except Exception as exc:
                elapsed_ms = round((time.perf_counter() - started) * 1000, 1)
                last_err = exc
                if _is_transient_error(exc):
                    had_transient = True
                if client is None:
                    with _STICKY_LOCK:
                        if _LAST_WORKING_MODEL.get(role, (None,))[0] == model_name:
                            _LAST_WORKING_MODEL.pop(role, None)
                logger.warning(
                    "Gemini [%s] model '%s' thất bại sau %.1fms (%s): %s",
                    role,
                    model_name,
                    elapsed_ms,
                    type(exc).__name__,
                    str(exc)[:200],
                )
        if not had_transient or round_idx >= rounds - 1:
            break
        backoff_sec = min(4.0, 0.5 * (2 ** round_idx))
        logger.info("Gemini [%s] gặp lỗi tạm thời trên toàn bộ chuỗi model, chờ %.1fs rồi thử lại...", role, backoff_sec)
        time.sleep(backoff_sec)

    if last_err is not None:
        raise last_err
    raise RuntimeError(f"Không có model khả dụng cho vai trò '{role}'.")


def generate_json_with_fallback(
    role: str,
    contents: Any,
    config: Any = None,
    client: Any = None,
    api_key: Optional[str] = None,
    model_override: Optional[str] = None,
    timeout_ms: int = DEFAULT_TIMEOUT_MS,
    max_parse_retries: int = 2,
) -> Tuple[Any, str]:
    """Gọi Gemini API và parse JSON, tự động retry với exponential backoff nếu JSON trả về không hợp lệ."""
    def _call_and_parse() -> Tuple[Any, str]:
        resp, used_model = generate_content_with_fallback(
            role=role,
            contents=contents,
            config=config,
            client=client,
            api_key=api_key,
            model_override=model_override,
            timeout_ms=timeout_ms,
        )
        raw_text = (getattr(resp, "text", None) or "").strip()
        if raw_text.startswith("```"):
            lines = raw_text.splitlines()
            if lines and lines[0].startswith("```"):
                lines = lines[1:]
            if lines and lines[-1].strip() == "```":
                lines = lines[:-1]
            raw_text = "\n".join(lines).strip()
        parsed = json.loads(raw_text)
        return parsed, used_model

    return retry_with_exponential_backoff(
        _call_and_parse,
        max_attempts=max(1, max_parse_retries),
        base_delay_sec=0.5,
        should_retry=lambda exc: isinstance(exc, json.JSONDecodeError) or _is_transient_error(exc),
    )


async def generate_content_with_fallback_async(
    role: str,
    contents: Any,
    config: Any = None,
    client: Any = None,
    api_key: Optional[str] = None,
    model_override: Optional[str] = None,
    timeout_ms: int = DEFAULT_TIMEOUT_MS,
) -> Tuple[Any, str]:
    """Phiên bản bất đồng bộ không chặn event loop của FastAPI."""
    return await asyncio.to_thread(
        generate_content_with_fallback,
        role,
        contents,
        config,
        client,
        api_key,
        model_override,
        timeout_ms,
    )
