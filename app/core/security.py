"""Authentication, Argon2 password hashing, JWT HS256, CSRF, and RBAC dependencies."""

from datetime import datetime, timedelta, timezone
import secrets
from typing import Any, Callable, Dict, Optional, Tuple

import jwt
from fastapi import Depends, Request
from pwdlib import PasswordHash
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.core.database import get_db
from app.core.errors import AQBBException
from app.models.user import CourseMemberModel, UserModel

DEFAULT_DEV_SECRET_KEY = "dev-only-change-in-production-aqbb-secret-key"
SESSION_COOKIE_NAME = "aqbb_session"
CSRF_COOKIE_NAME = "aqbb_csrf"
CSRF_HEADER_NAME = "X-CSRF-Token"
CSRF_EXEMPT_PATHS = {"/api/v1/auth/login", "/api/v1/auth/logout"}
STATE_CHANGING_METHODS = {"POST", "PUT", "PATCH", "DELETE"}

_password_hasher = PasswordHash.recommended()


def validate_production_security(settings: Optional[Settings] = None) -> None:
    """Chặn khởi động/chạy ở APP_ENV=production nếu SECRET_KEY yếu hoặc dùng mặc định dev."""
    cfg = settings or get_settings()
    env_name = (cfg.APP_ENV or "").strip().lower()
    if env_name == "production":
        secret = (cfg.SECRET_KEY or "").strip()
        if not secret or secret == DEFAULT_DEV_SECRET_KEY or len(secret) < 32:
            raise RuntimeError(
                "Cấu hình bảo mật không hợp lệ: SECRET_KEY yếu hoặc đang dùng giá trị mặc định dev khi APP_ENV=production."
            )


# Kiểm tra ngay khi nạp module bảo mật
validate_production_security()


def hash_password(plain_password: str) -> str:
    """Băm mật khẩu bằng Argon2 (pwdlib)."""
    return _password_hasher.hash(plain_password)


def verify_password(plain_password: str, password_hash: str) -> bool:
    """Kiểm tra mật khẩu Argon2."""
    if not plain_password or not password_hash:
        return False
    try:
        return _password_hasher.verify(plain_password, password_hash)
    except Exception:
        return False


def create_access_token(user: UserModel, expires_minutes: Optional[int] = None) -> str:
    """Tạo JWT HS256 cho người dùng."""
    settings = get_settings()
    validate_production_security(settings)
    ttl = expires_minutes if expires_minutes is not None else settings.ACCESS_TOKEN_EXPIRE_MINUTES
    now = datetime.now(timezone.utc)
    exp = now + timedelta(minutes=max(1, ttl))
    payload: Dict[str, Any] = {
        "sub": str(user.id),
        "username": user.username,
        "role": user.role,
        "iat": int(now.timestamp()),
        "exp": int(exp.timestamp()),
    }
    return jwt.encode(payload, settings.SECRET_KEY, algorithm="HS256")


def decode_access_token(token: str) -> Dict[str, Any]:
    """Giải mã và xác thực JWT HS256."""
    settings = get_settings()
    validate_production_security(settings)
    try:
        payload = jwt.decode(token, settings.SECRET_KEY, algorithms=["HS256"])
        if not isinstance(payload, dict) or not payload.get("sub"):
            raise AQBBException(
                code="UNAUTHORIZED",
                message="Token xác thực không hợp lệ.",
                status_code=401,
            )
        return payload
    except jwt.ExpiredSignatureError as exc:
        raise AQBBException(
            code="UNAUTHORIZED",
            message="Phiên đăng nhập đã hết hạn, vui lòng đăng nhập lại.",
            status_code=401,
        ) from exc
    except jwt.PyJWTError as exc:
        raise AQBBException(
            code="UNAUTHORIZED",
            message="Token xác thực không hợp lệ.",
            status_code=401,
        ) from exc


def generate_csrf_token() -> str:
    """Sinh CSRF token ngẫu nhiên an toàn."""
    return secrets.token_urlsafe(32)


def _extract_token_and_transport(request: Request) -> Tuple[Optional[str], Optional[str]]:
    """Ưu tiên Bearer token (miễn CSRF), sau đó fallback sang HttpOnly cookie aqbb_session."""
    auth_header = (request.headers.get("Authorization") or "").strip()
    if auth_header:
        parts = auth_header.split(" ", 1)
        if len(parts) == 2 and parts[0].lower() == "bearer" and parts[1].strip():
            return parts[1].strip(), "bearer"
        raise AQBBException(
            code="UNAUTHORIZED",
            message="Header Authorization không đúng định dạng Bearer token.",
            status_code=401,
        )

    cookie_token = (request.cookies.get(SESSION_COOKIE_NAME) or "").strip()
    if cookie_token:
        return cookie_token, "cookie"

    return None, None


def _verify_csrf_for_cookie(request: Request) -> None:
    """Kiểm tra X-CSRF-Token khớp cookie aqbb_csrf đối với request ghi xác thực qua cookie."""
    method = (request.method or "GET").upper()
    path = request.url.path
    if method not in STATE_CHANGING_METHODS or path in CSRF_EXEMPT_PATHS:
        return

    cookie_csrf = (request.cookies.get(CSRF_COOKIE_NAME) or "").strip()
    header_csrf = (request.headers.get(CSRF_HEADER_NAME) or "").strip()
    if not cookie_csrf or not header_csrf or not secrets.compare_digest(cookie_csrf, header_csrf):
        raise AQBBException(
            code="CSRF_INVALID",
            message="CSRF token không hợp lệ hoặc bị thiếu.",
            status_code=403,
        )


def get_current_user(request: Request, db: Session = Depends(get_db)) -> UserModel:
    """Dependency xác thực người dùng hiện tại qua Bearer JWT hoặc HttpOnly cookie (+ CSRF)."""
    cached_user = getattr(request.state, "current_user", None)
    if cached_user is not None:
        return cached_user

    token, transport = _extract_token_and_transport(request)
    if not token:
        raise AQBBException(
            code="UNAUTHORIZED",
            message="Yêu cầu đăng nhập để truy cập tài nguyên này.",
            status_code=401,
        )

    if transport == "cookie":
        _verify_csrf_for_cookie(request)

    payload = decode_access_token(token)
    try:
        user_id = int(payload["sub"])
    except (ValueError, TypeError) as exc:
        raise AQBBException(
            code="UNAUTHORIZED",
            message="Thông tin định danh trong token không hợp lệ.",
            status_code=401,
        ) from exc

    user = db.query(UserModel).filter_by(id=user_id).first()
    if not user or not user.is_active:
        raise AQBBException(
            code="UNAUTHORIZED",
            message="Tài khoản không tồn tại hoặc đã bị vô hiệu hóa.",
            status_code=401,
        )

    request.state.current_user = user
    request.state.auth_transport = transport
    return user


def get_actor_identifier(request: Optional[Request] = None, user: Optional[UserModel] = None) -> str:
    """Lấy username của người dùng đang đăng nhập để ghi AuditLogModel."""
    if user is not None:
        return user.username
    if request is not None:
        state_user = getattr(request.state, "current_user", None)
        if state_user is not None:
            return state_user.username
    return "system"


def require_roles(*allowed_roles: str) -> Callable[..., UserModel]:
    """Dependency kiểm tra vai trò hệ thống (giang_vien, hoi_dong, admin)."""
    allowed = set(allowed_roles)

    def _dependency(current_user: UserModel = Depends(get_current_user)) -> UserModel:
        if current_user.role not in allowed:
            raise AQBBException(
                code="FORBIDDEN",
                message="Bạn không có quyền thực hiện thao tác này.",
                status_code=403,
            )
        return current_user

    return _dependency


def require_course_role(
    *allowed_system_roles: str,
    allowed_course_roles: Optional[Tuple[str, ...]] = None,
) -> Callable[..., UserModel]:
    """Dependency kiểm tra vai trò hệ thống và phân công học phần (admin luôn có toàn quyền)."""
    sys_allowed = set(allowed_system_roles) if allowed_system_roles else {"giang_vien", "hoi_dong", "admin"}
    course_allowed = set(allowed_course_roles) if allowed_course_roles else None

    def _dependency(
        course_id: int,
        request: Request,
        current_user: UserModel = Depends(get_current_user),
        db: Session = Depends(get_db),
    ) -> UserModel:
        if current_user.role == "admin":
            request.state.my_course_roles = ["admin"]
            return current_user

        if current_user.role not in sys_allowed:
            raise AQBBException(
                code="FORBIDDEN",
                message="Vai trò tài khoản của bạn không được phép truy cập chức năng này.",
                status_code=403,
            )

        memberships = (
            db.query(CourseMemberModel)
            .filter_by(course_id=course_id, user_id=current_user.id)
            .all()
        )
        if not memberships:
            raise AQBBException(
                code="FORBIDDEN",
                message="Bạn chưa được phân công tham gia học phần này.",
                status_code=403,
            )

        roles_in_course = [m.course_role for m in memberships]
        if course_allowed is not None and not any(r in course_allowed for r in roles_in_course):
            raise AQBBException(
                code="FORBIDDEN",
                message="Vai trò của bạn trong học phần này không đủ quyền thực hiện thao tác.",
                status_code=403,
            )

        request.state.my_course_roles = roles_in_course
        return current_user

    return _dependency
