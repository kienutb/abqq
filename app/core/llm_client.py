"""Shared singleton Google Gemini Client, multi-API-key rotation pool, and role-based fallback caller."""

import asyncio
from dataclasses import dataclass
from datetime import datetime, timezone
import hashlib
import json
import os
import re
import threading
import time
from typing import Any, Callable, Dict, List, Optional, Tuple, TypeVar

from app.core.config import get_app_config, get_settings
from app.core.logging import get_logger, mask_sensitive_text, register_runtime_secrets

logger = get_logger(__name__)

DEFAULT_TIMEOUT_MS = 25000
_INVALID_KEY_COOLDOWN_SEC = 900.0
_MAX_AUTO_WAIT_SEC = 3.0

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


def _split_key_string(raw: Optional[str]) -> List[str]:
    """Tách danh sách API key phân tách bằng dấu phẩy, chấm phẩy hoặc xuống dòng."""
    if not raw:
        return []
    out: List[str] = []
    for token in raw.replace(";", ",").replace("\n", ",").split(","):
        cleaned = token.strip()
        if cleaned and cleaned not in out:
            out.append(cleaned)
    return out


def _fingerprint(key: str) -> str:
    return hashlib.sha256(key.encode("utf-8")).hexdigest()


def _is_rate_limit_error(exc: Exception) -> bool:
    """Kiểm tra lỗi giới hạn quota / tốc độ (429 / RESOURCE_EXHAUSTED) gắn với API key."""
    msg = str(exc).lower()
    markers = ("429", "resource_exhausted", "rate limit", "quota", "too many requests")
    return any(m in msg for m in markers)


def _is_auth_key_error(exc: Exception) -> bool:
    """Kiểm tra lỗi API key không hợp lệ / bị từ chối quyền (401 / 403 / API_KEY_INVALID)."""
    msg = str(exc).lower()
    markers = (
        "api_key_invalid",
        "api key not valid",
        "invalid api key",
        "permission_denied",
        "401",
        "403",
        "unauthenticated",
        "api key expired",
    )
    return any(m in msg for m in markers)


def _extract_retry_after_sec(exc: Exception) -> Optional[float]:
    """Thử đọc thời gian chờ từ thông điệp lỗi (ví dụ 'retry in 42s' hoặc 'Retry-After: 30')."""
    msg = str(exc)
    m = re.search(r"retry(?:\s+after|\s+in|[-_]after)?\s*[:=]?\s*(\d+(?:\.\d+)?)\s*s", msg, flags=re.IGNORECASE)
    if m:
        try:
            val = float(m.group(1))
            if 0 < val <= 3600:
                return val
        except ValueError:
            pass
    return None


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


@dataclass
class _KeyEntry:
    """Định nghĩa 1 slot API key trong pool (nguồn DB hoặc môi trường)."""
    slot_id: str
    source: str  # "db" | "env"
    label: str
    api_key: str
    fingerprint: str
    priority: int = 100
    db_id: Optional[int] = None


@dataclass
class _SlotHealth:
    """Trạng thái sức khỏe runtime theo từng fingerprint key (thread-safe dưới _lock)."""
    status: str = "healthy"  # "healthy" | "cooldown" | "invalid"
    cooldown_until: float = 0.0
    consecutive_429: int = 0
    total_requests: int = 0
    total_success: int = 0
    total_errors: int = 0
    total_429: int = 0
    last_error: Optional[str] = None
    last_used_at: Optional[str] = None


class GeminiKeyPool:
    """Bộ điều phối quay vòng nhiều Gemini API key (round_robin / failover) an toàn đa luồng."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._db_entries: List[_KeyEntry] = []
        self._health: Dict[str, _SlotHealth] = {}
        self._rr_cursor: int = 0
        self._strategy_override: Optional[str] = None
        self._cooldown_override: Optional[int] = None
        self._max_cooldown_override: Optional[int] = None

    def configure(
        self,
        strategy: Optional[str] = None,
        cooldown_sec: Optional[int] = None,
        max_cooldown_sec: Optional[int] = None,
    ) -> None:
        with self._lock:
            if strategy is not None:
                norm = strategy.strip().lower()
                if norm in {"round_robin", "failover"}:
                    self._strategy_override = norm
            if cooldown_sec is not None:
                self._cooldown_override = max(5, min(3600, int(cooldown_sec)))
            if max_cooldown_sec is not None:
                self._max_cooldown_override = max(10, min(7200, int(max_cooldown_sec)))

    def get_settings_snapshot(self) -> Dict[str, Any]:
        settings = get_settings()
        with self._lock:
            strategy = self._strategy_override or (
                os.environ.get("GEMINI_KEY_ROTATION_STRATEGY")
                or getattr(settings, "GEMINI_KEY_ROTATION_STRATEGY", None)
                or "round_robin"
            ).strip().lower()
            if strategy not in {"round_robin", "failover"}:
                strategy = "round_robin"
            cooldown = (
                self._cooldown_override
                if self._cooldown_override is not None
                else int(os.environ.get("GEMINI_KEY_COOLDOWN_SEC") or getattr(settings, "GEMINI_KEY_COOLDOWN_SEC", None) or 60)
            )
            max_cooldown = (
                self._max_cooldown_override
                if self._max_cooldown_override is not None
                else int(os.environ.get("GEMINI_KEY_MAX_COOLDOWN_SEC") or getattr(settings, "GEMINI_KEY_MAX_COOLDOWN_SEC", None) or 600)
            )
        return {
            "strategy": strategy,
            "cooldown_sec": max(5, cooldown),
            "max_cooldown_sec": max(max(5, cooldown), max_cooldown),
        }

    def sync_db_keys(self, entries: List[Dict[str, Any]]) -> None:
        """Đồng bộ danh sách key đang hoạt động từ bảng gemini_api_keys vào pool runtime."""
        new_entries: List[_KeyEntry] = []
        seen: set[str] = set()
        raw_keys: List[str] = []
        sorted_items = sorted(entries, key=lambda x: (int(x.get("priority", 100)), int(x.get("id", 0))))
        for item in sorted_items:
            key_val = (item.get("api_key") or "").strip()
            if not key_val:
                continue
            fp = _fingerprint(key_val)
            if fp in seen:
                continue
            seen.add(fp)
            raw_keys.append(key_val)
            db_id = item.get("id")
            new_entries.append(
                _KeyEntry(
                    slot_id=f"db:{db_id}",
                    source="db",
                    label=str(item.get("label") or f"DB Key #{db_id}"),
                    api_key=key_val,
                    fingerprint=fp,
                    priority=int(item.get("priority", 100)),
                    db_id=db_id,
                )
            )
        if raw_keys:
            register_runtime_secrets(raw_keys)
        with self._lock:
            self._db_entries = new_entries
            if new_entries:
                self._rr_cursor = self._rr_cursor % len(new_entries)

    def _collect_env_entries(self) -> List[_KeyEntry]:
        """Thu thập danh sách key từ biến môi trường và Settings (.env), bảo toàn ưu tiên cũ."""
        keys: List[str] = []
        has_explicit_env_single = "GEMINI_API_KEY" in os.environ
        has_explicit_env_multi = "GEMINI_API_KEYS" in os.environ

        # 1. GEMINI_API_KEYS trong os.environ
        for k in _split_key_string(os.environ.get("GEMINI_API_KEYS")):
            if k not in keys:
                keys.append(k)

        # 2. GEMINI_API_KEY trong os.environ
        for k in _split_key_string(os.environ.get("GEMINI_API_KEY")):
            if k not in keys:
                keys.append(k)

        # 3. GEMINI_API_KEY_1..N trong os.environ (sắp theo thứ tự tên)
        numbered_env_names = sorted(
            [name for name in os.environ.keys() if re.fullmatch(r"GEMINI_API_KEY_\d+", name)],
            key=lambda n: int(n.rsplit("_", 1)[1]),
        )
        for name in numbered_env_names:
            for k in _split_key_string(os.environ.get(name)):
                if k not in keys:
                    keys.append(k)

        # 4. Nếu biến môi trường không khai báo tường minh (ví dụ GEMINI_API_KEY="" để tắt offline) thì fallback Settings (.env)
        if not keys and not has_explicit_env_single and not has_explicit_env_multi and not numbered_env_names:
            settings = get_settings()
            for raw_attr in (getattr(settings, "GEMINI_API_KEYS", None), getattr(settings, "GEMINI_API_KEY", None)):
                for k in _split_key_string(raw_attr):
                    if k not in keys:
                        keys.append(k)

        if keys:
            register_runtime_secrets(keys)

        return [
            _KeyEntry(
                slot_id=f"env:{idx}",
                source="env",
                label=f"Biến môi trường #{idx}",
                api_key=k,
                fingerprint=_fingerprint(k),
                priority=1000 + idx,
            )
            for idx, k in enumerate(keys, start=1)
        ]

    def list_active_entries(self) -> List[_KeyEntry]:
        """Hợp nhất key từ DB (ưu tiên) và key từ môi trường (chống trùng theo fingerprint)."""
        env_entries = self._collect_env_entries()
        with self._lock:
            db_copy = list(self._db_entries)

        merged: List[_KeyEntry] = []
        seen: set[str] = set()
        for entry in db_copy + env_entries:
            if entry.fingerprint not in seen:
                seen.add(entry.fingerprint)
                merged.append(entry)
        return merged

    def _refresh_health_unlocked(self, fp: str, now: float) -> _SlotHealth:
        st = self._health.setdefault(fp, _SlotHealth())
        if st.status in {"cooldown", "invalid"} and st.cooldown_until <= now:
            st.status = "healthy"
            st.cooldown_until = 0.0
            if st.status == "healthy":
                st.consecutive_429 = 0
        return st

    def ordered_candidates(self) -> Tuple[List[_KeyEntry], float]:
        """Trả về (danh sách key ứng viên theo chiến lược, min_wait_sec nếu toàn bộ đang cooldown)."""
        entries = self.list_active_entries()
        if not entries:
            return [], 0.0

        cfg = self.get_settings_snapshot()
        strategy = cfg["strategy"]
        now = time.time()

        with self._lock:
            healthy: List[_KeyEntry] = []
            cooling: List[Tuple[float, _KeyEntry]] = []
            for entry in entries:
                st = self._refresh_health_unlocked(entry.fingerprint, now)
                if st.status == "healthy":
                    healthy.append(entry)
                else:
                    cooling.append((max(0.0, st.cooldown_until - now), entry))

            if healthy:
                if strategy == "round_robin":
                    start = self._rr_cursor % len(healthy)
                    self._rr_cursor = (self._rr_cursor + 1) % max(1, len(healthy))
                    ordered = healthy[start:] + healthy[:start]
                else:
                    ordered = healthy
                return ordered, 0.0

            # Toàn bộ key đều đang cooldown/invalid: sắp theo thời gian còn lại tăng dần
            cooling.sort(key=lambda pair: pair[0])
            min_wait = cooling[0][0] if cooling else 0.0
            return [entry for _, entry in cooling], min_wait

    def report_success(self, entry: _KeyEntry) -> None:
        now_iso = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
        with self._lock:
            st = self._health.setdefault(entry.fingerprint, _SlotHealth())
            st.status = "healthy"
            st.cooldown_until = 0.0
            st.consecutive_429 = 0
            st.total_requests += 1
            st.total_success += 1
            st.last_error = None
            st.last_used_at = now_iso

    def report_rate_limit(self, entry: _KeyEntry, exc: Exception) -> float:
        cfg = self.get_settings_snapshot()
        now = time.time()
        now_iso = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
        retry_after = _extract_retry_after_sec(exc)
        safe_err = mask_sensitive_text(str(exc))[:200]
        with self._lock:
            st = self._health.setdefault(entry.fingerprint, _SlotHealth())
            st.consecutive_429 += 1
            st.total_requests += 1
            st.total_errors += 1
            st.total_429 += 1
            backoff = min(cfg["max_cooldown_sec"], cfg["cooldown_sec"] * (2 ** (st.consecutive_429 - 1)))
            wait_sec = float(retry_after if retry_after is not None else backoff)
            wait_sec = min(float(cfg["max_cooldown_sec"]), max(5.0, wait_sec))
            st.status = "cooldown"
            st.cooldown_until = now + wait_sec
            st.last_error = safe_err
            st.last_used_at = now_iso
            return wait_sec

    def report_invalid(self, entry: _KeyEntry, exc: Exception) -> float:
        now = time.time()
        now_iso = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
        safe_err = mask_sensitive_text(str(exc))[:200]
        with self._lock:
            st = self._health.setdefault(entry.fingerprint, _SlotHealth())
            st.status = "invalid"
            st.cooldown_until = now + _INVALID_KEY_COOLDOWN_SEC
            st.total_requests += 1
            st.total_errors += 1
            st.last_error = safe_err
            st.last_used_at = now_iso
            return _INVALID_KEY_COOLDOWN_SEC

    def report_other_error(self, entry: _KeyEntry, exc: Exception) -> None:
        now_iso = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
        safe_err = mask_sensitive_text(str(exc))[:200]
        with self._lock:
            st = self._health.setdefault(entry.fingerprint, _SlotHealth())
            st.total_requests += 1
            st.total_errors += 1
            st.last_error = safe_err
            st.last_used_at = now_iso

    def reset_cooldown(self, fingerprint: Optional[str] = None) -> int:
        """Đặt lại trạng thái cooldown/invalid về healthy cho 1 key hoặc toàn bộ pool."""
        count = 0
        with self._lock:
            targets = [fingerprint] if fingerprint else list(self._health.keys())
            for fp in targets:
                st = self._health.get(fp)
                if st is not None:
                    st.status = "healthy"
                    st.cooldown_until = 0.0
                    st.consecutive_429 = 0
                    st.last_error = None
                    count += 1
        return count

    def get_health_for_fingerprint(self, fp: str) -> Dict[str, Any]:
        now = time.time()
        with self._lock:
            st = self._refresh_health_unlocked(fp, now)
            rem = max(0, int(round(st.cooldown_until - now))) if st.status in {"cooldown", "invalid"} else 0
            return {
                "runtime_status": st.status,
                "cooldown_remaining_sec": rem,
                "total_requests": st.total_requests,
                "total_success": st.total_success,
                "total_errors": st.total_errors,
                "total_429": st.total_429,
                "last_error": st.last_error,
                "last_used_at": st.last_used_at,
            }

    def get_status_summary(self) -> Dict[str, Any]:
        entries = self.list_active_entries()
        cfg = self.get_settings_snapshot()
        now = time.time()
        healthy_count = 0
        env_count = 0
        with self._lock:
            for e in entries:
                if e.source == "env":
                    env_count += 1
                st = self._refresh_health_unlocked(e.fingerprint, now)
                if st.status == "healthy":
                    healthy_count += 1
        return {
            "strategy": cfg["strategy"],
            "cooldown_sec": cfg["cooldown_sec"],
            "max_cooldown_sec": cfg["max_cooldown_sec"],
            "total_active_keys": len(entries),
            "healthy_keys": healthy_count,
            "env_key_count": env_count,
        }

    def reset_all_state(self) -> None:
        with self._lock:
            self._db_entries = []
            self._health = {}
            self._rr_cursor = 0
            self._strategy_override = None
            self._cooldown_override = None
            self._max_cooldown_override = None


_KEY_POOL = GeminiKeyPool()


def get_key_pool() -> GeminiKeyPool:
    """Lấy singleton GeminiKeyPool dùng chung toàn hệ thống."""
    return _KEY_POOL


def reset_key_pool() -> None:
    """Đặt lại toàn bộ trạng thái GeminiKeyPool và cache client (dùng cho test/reset)."""
    _KEY_POOL.reset_all_state()
    with _CLIENT_LOCK:
        _CLIENT_CACHE.clear()
    with _STICKY_LOCK:
        _LAST_WORKING_MODEL.clear()


def resolve_api_keys(explicit_key: Optional[str] = None) -> List[str]:
    """Trả về toàn bộ danh sách GEMINI API key khả dụng (DB + biến môi trường + .env)."""
    if explicit_key is not None:
        cleaned = explicit_key.strip()
        return [cleaned] if cleaned else []
    return [entry.api_key for entry in _KEY_POOL.list_active_entries()]


def resolve_api_key(explicit_key: Optional[str] = None) -> Optional[str]:
    """Lấy 1 GEMINI_API_KEY khả dụng (tương thích ngược với các caller kiểm tra nhanh)."""
    if explicit_key is not None:
        cleaned = explicit_key.strip()
        return cleaned or None
    candidates, _ = _KEY_POOL.ordered_candidates()
    if candidates:
        return candidates[0].api_key
    return None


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

    unique_chain: List[str] = []
    seen = set()
    for m in candidates:
        if m and m not in seen:
            seen.add(m)
            unique_chain.append(m)
    return unique_chain


def get_gemini_client(api_key: Optional[str] = None, timeout_ms: int = DEFAULT_TIMEOUT_MS) -> Any:
    """Lấy (hoặc khởi tạo 1 lần duy nhất cho mỗi key) Google GenAI Client."""
    resolved_key = resolve_api_key(api_key)
    if not resolved_key:
        return None

    cache_key = (_fingerprint(resolved_key), timeout_ms)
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
    """Khởi tạo trước Gemini Client cho các key trong pool ở luồng nền khi FastAPI khởi động."""
    if os.environ.get("PYTEST_CURRENT_TEST"):
        return
    keys = resolve_api_keys()
    if not keys:
        return

    def _bg_init() -> None:
        for k in keys[:5]:
            get_gemini_client(api_key=k)

    t = threading.Thread(target=_bg_init, name="gemini-client-warmup", daemon=True)
    t.start()


def run_with_key_pool(
    operation: Callable[[Any, str], T],
    timeout_ms: int = DEFAULT_TIMEOUT_MS,
    api_key: Optional[str] = None,
    operation_name: str = "gemini_op",
) -> T:
    """Thực thi 1 khối nghiệp vụ cần gắn chặt 1 key (ví dụ Gemini File API upload -> generate -> delete)
    và tự xoay sang key kế tiếp nếu gặp lỗi 429/401/403."""
    if api_key is not None:
        explicit = api_key.strip()
        if not explicit:
            raise RuntimeError("Gemini Client chưa được cấu hình (thiếu GEMINI_API_KEY).")
        cli = get_gemini_client(api_key=explicit, timeout_ms=timeout_ms)
        if cli is None:
            raise RuntimeError("Không thể khởi tạo Gemini Client.")
        return operation(cli, explicit)

    entries, min_wait = _KEY_POOL.ordered_candidates()
    if not entries:
        raise RuntimeError("Gemini Client chưa được cấu hình (thiếu GEMINI_API_KEY).")
    if min_wait > 0 and min_wait <= _MAX_AUTO_WAIT_SEC:
        time.sleep(min_wait)
        entries, _ = _KEY_POOL.ordered_candidates()

    last_err: Optional[Exception] = None
    total_keys = len(entries)
    for k_idx, entry in enumerate(entries, start=1):
        cli = get_gemini_client(api_key=entry.api_key, timeout_ms=timeout_ms)
        if cli is None:
            continue
        try:
            res = operation(cli, entry.api_key)
            _KEY_POOL.report_success(entry)
            return res
        except Exception as exc:
            last_err = exc
            if _is_rate_limit_error(exc):
                wait_s = _KEY_POOL.report_rate_limit(entry, exc)
                logger.warning(
                    "Gemini [%s] key#%d/%d (%s) chạm giới hạn 429 -> tạm nghỉ %.0fs và xoay key kế tiếp.",
                    operation_name,
                    k_idx,
                    total_keys,
                    entry.label,
                    wait_s,
                )
                continue
            if _is_auth_key_error(exc):
                _KEY_POOL.report_invalid(entry, exc)
                logger.error(
                    "Gemini [%s] key#%d/%d (%s) không hợp lệ (401/403) -> đánh dấu invalid và xoay key kế tiếp.",
                    operation_name,
                    k_idx,
                    total_keys,
                    entry.label,
                )
                continue
            _KEY_POOL.report_other_error(entry, exc)
            raise

    if last_err is not None:
        raise last_err
    raise RuntimeError("Không có GEMINI API key khả dụng trong pool.")


def embed_content_with_fallback(
    contents: List[str],
    models_chain: List[str],
    config: Any = None,
    timeout_ms: int = 30000,
    api_key: Optional[str] = None,
) -> Tuple[Any, str]:
    """Gọi Gemini Embedding API với quay vòng đa key (ưu tiên xoay key trên cùng model khi 429/401/403)."""
    if api_key is not None:
        cli = get_gemini_client(api_key=api_key, timeout_ms=timeout_ms)
        if cli is None:
            raise RuntimeError("Gemini Client chưa được cấu hình cho Embedding.")
        last_err: Optional[Exception] = None
        for model_name in models_chain:
            try:
                return cli.models.embed_content(model=model_name, contents=contents, config=config), model_name
            except Exception as exc:
                last_err = exc
        if last_err is not None:
            raise last_err
        raise RuntimeError("Không có model embedding khả dụng.")

    entries, min_wait = _KEY_POOL.ordered_candidates()
    if not entries:
        raise RuntimeError("Chưa cấu hình GEMINI_API_KEY cho Embedding.")
    if min_wait > 0 and min_wait <= _MAX_AUTO_WAIT_SEC:
        time.sleep(min_wait)
        entries, _ = _KEY_POOL.ordered_candidates()

    last_err = None
    for model_name in models_chain:
        for k_idx, entry in enumerate(entries, start=1):
            cli = get_gemini_client(api_key=entry.api_key, timeout_ms=timeout_ms)
            if cli is None:
                continue
            try:
                resp = cli.models.embed_content(model=model_name, contents=contents, config=config)
                _KEY_POOL.report_success(entry)
                return resp, model_name
            except Exception as exc:
                last_err = exc
                if _is_rate_limit_error(exc):
                    wait_s = _KEY_POOL.report_rate_limit(entry, exc)
                    logger.warning(
                        "Gemini embedding (%s) key#%d/%d (%s) bị 429 -> cooldown %.0fs, thử key kế tiếp.",
                        model_name,
                        k_idx,
                        len(entries),
                        entry.label,
                        wait_s,
                    )
                    continue
                if _is_auth_key_error(exc):
                    _KEY_POOL.report_invalid(entry, exc)
                    logger.error(
                        "Gemini embedding (%s) key#%d/%d (%s) lỗi 401/403 -> đánh dấu invalid, thử key kế tiếp.",
                        model_name,
                        k_idx,
                        len(entries),
                        entry.label,
                    )
                    continue
                _KEY_POOL.report_other_error(entry, exc)
                logger.warning("Gemini embedding model '%s' lỗi: %s", model_name, str(exc)[:200])
                break

    if last_err is not None:
        raise last_err
    raise RuntimeError("Không có model embedding khả dụng.")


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
    """Gọi Gemini API đồng bộ, tự động quay vòng nhiều API key (ưu tiên xoay key khỏe trên cùng model khi 429/401/403)
    và fallback qua chuỗi model + backoff khi gặp lỗi tạm thời."""
    models = get_model_chain_for_role(role, preferred_model=model_override)
    if client is None and not model_override:
        with _STICKY_LOCK:
            sticky = _LAST_WORKING_MODEL.get(role) or _LAST_WORKING_MODEL.get("_global")
        if sticky and (time.time() - sticky[1]) < _STICKY_TTL_SEC and sticky[0] in models:
            models = [sticky[0]] + [m for m in models if m != sticky[0]]

    # Nhánh 1: Caller truyền client mock/tùy chỉnh hoặc api_key cụ thể -> giữ hành vi 1 client
    if client is not None or api_key is not None:
        active_client = client if client is not None else get_gemini_client(api_key=api_key, timeout_ms=timeout_ms)
        if active_client is None:
            raise RuntimeError("Gemini Client chưa được cấu hình (thiếu GEMINI_API_KEY).")
        last_err: Optional[Exception] = None
        rounds = max(1, max_rounds)
        for round_idx in range(rounds):
            had_transient = False
            for idx, model_name in enumerate(models):
                started = time.perf_counter()
                try:
                    logger.info(
                        "Gọi Gemini [%s] với model '%s' (lựa chọn %d/%d, vòng %d/%d)...",
                        role, model_name, idx + 1, len(models), round_idx + 1, rounds,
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
                    _log_success(role, model_name, elapsed_ms, resp)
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
                        role, model_name, elapsed_ms, type(exc).__name__, str(exc)[:200],
                    )
            if not had_transient or round_idx >= rounds - 1:
                break
            backoff_sec = min(4.0, 0.5 * (2 ** round_idx))
            logger.info("Gemini [%s] gặp lỗi tạm thời trên toàn bộ chuỗi model, chờ %.1fs rồi thử lại...", role, backoff_sec)
            time.sleep(backoff_sec)
        if last_err is not None:
            raise last_err
        raise RuntimeError(f"Không có model khả dụng cho vai trò '{role}'.")

    # Nhánh 2: Sử dụng GeminiKeyPool đa key (round_robin / failover + cooldown)
    entries, min_wait = _KEY_POOL.ordered_candidates()
    if not entries:
        raise RuntimeError("Gemini Client chưa được cấu hình (thiếu GEMINI_API_KEY).")
    if min_wait > 0 and min_wait <= _MAX_AUTO_WAIT_SEC:
        time.sleep(min_wait)
        entries, _ = _KEY_POOL.ordered_candidates()

    last_err = None
    rounds = max(1, max_rounds)

    for round_idx in range(rounds):
        had_transient = False
        # Lấy thứ tự key ứng viên cho vòng hiện tại
        if round_idx > 0:
            entries, min_wait = _KEY_POOL.ordered_candidates()
            if not entries:
                break
            if min_wait > 0 and min_wait <= _MAX_AUTO_WAIT_SEC:
                time.sleep(min_wait)
                entries, _ = _KEY_POOL.ordered_candidates()

        for idx, model_name in enumerate(models):
            total_keys = len(entries)
            for k_idx, entry in enumerate(entries, start=1):
                active_client = get_gemini_client(api_key=entry.api_key, timeout_ms=timeout_ms)
                if active_client is None:
                    continue
                started = time.perf_counter()
                try:
                    logger.info(
                        "Gọi Gemini [%s] model '%s' (%d/%d) qua key#%d/%d (%s, vòng %d/%d)...",
                        role, model_name, idx + 1, len(models), k_idx, total_keys, entry.label, round_idx + 1, rounds,
                    )
                    resp = active_client.models.generate_content(
                        model=model_name,
                        contents=contents,
                        config=config,
                    )
                    elapsed_ms = round((time.perf_counter() - started) * 1000, 1)
                    _KEY_POOL.report_success(entry)
                    now = time.time()
                    with _STICKY_LOCK:
                        _LAST_WORKING_MODEL[role] = (model_name, now)
                        _LAST_WORKING_MODEL["_global"] = (model_name, now)
                    _log_success(role, model_name, elapsed_ms, resp, slot_label=entry.label)
                    return resp, model_name
                except Exception as exc:
                    elapsed_ms = round((time.perf_counter() - started) * 1000, 1)
                    last_err = exc
                    if _is_rate_limit_error(exc):
                        had_transient = True
                        wait_s = _KEY_POOL.report_rate_limit(entry, exc)
                        logger.warning(
                            "Gemini [%s] model '%s' key#%d/%d (%s) bị 429 sau %.1fms -> cooldown %.0fs, thử key kế tiếp trên cùng model.",
                            role, model_name, k_idx, total_keys, entry.label, elapsed_ms, wait_s,
                        )
                        continue
                    if _is_auth_key_error(exc):
                        _KEY_POOL.report_invalid(entry, exc)
                        logger.error(
                            "Gemini [%s] model '%s' key#%d/%d (%s) lỗi 401/403 -> đánh dấu invalid, thử key kế tiếp.",
                            role, model_name, k_idx, total_keys, entry.label,
                        )
                        continue
                    # Lỗi gắn với model/mạng (404, 503, 504, timeout, JSON...) -> chuyển sang model fallback kế tiếp
                    _KEY_POOL.report_other_error(entry, exc)
                    if _is_transient_error(exc):
                        had_transient = True
                    with _STICKY_LOCK:
                        if _LAST_WORKING_MODEL.get(role, (None,))[0] == model_name:
                            _LAST_WORKING_MODEL.pop(role, None)
                    logger.warning(
                        "Gemini [%s] model '%s' thất bại sau %.1fms (%s): %s",
                        role, model_name, elapsed_ms, type(exc).__name__, str(exc)[:200],
                    )
                    break

        if not had_transient or round_idx >= rounds - 1:
            break
        backoff_sec = min(4.0, 0.5 * (2 ** round_idx))
        logger.info("Gemini [%s] gặp lỗi tạm thời, chờ %.1fs rồi thử lại vòng kế tiếp...", role, backoff_sec)
        time.sleep(backoff_sec)

    if last_err is not None:
        raise last_err
    raise RuntimeError(f"Không có model khả dụng cho vai trò '{role}'.")


def _log_success(
    role: str,
    model_name: str,
    elapsed_ms: float,
    resp: Any,
    slot_label: Optional[str] = None,
) -> None:
    usage = getattr(resp, "usage_metadata", None)
    p_tok = getattr(usage, "prompt_token_count", None) if usage is not None else None
    c_tok = getattr(usage, "candidates_token_count", None) if usage is not None else None
    slot_suffix = f" [{slot_label}]" if slot_label else ""
    if p_tok is not None or c_tok is not None:
        logger.info(
            "Gemini [%s] (%s)%s thành công trong %.1fms (usage: input=%s, output=%s tokens).",
            role, model_name, slot_suffix, elapsed_ms, p_tok, c_tok,
        )
    else:
        logger.info("Gemini [%s] (%s)%s thành công trong %.1fms.", role, model_name, slot_suffix, elapsed_ms)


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
