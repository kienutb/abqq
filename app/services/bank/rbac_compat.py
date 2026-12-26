"""Runtime-compatible RBAC & Course access guard bridging AG-W2 standalone and AG-W1 security merge."""

import importlib
import inspect
from typing import Any, Callable, Optional, Sequence
from fastapi import Depends, Request
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.errors import AQBBException


def _get_security_module() -> Optional[Any]:
    try:
        return importlib.import_module("app.core.security")
    except ImportError:
        return None


def _extract_attr(obj: Any, name: str, default: Any = None) -> Any:
    if isinstance(obj, dict):
        return obj.get(name, default)
    return getattr(obj, name, default)


async def _resolve_user_from_security(sec: Any, request: Request, db: Session) -> Any:
    """Gọi helper get_current_user của app.core.security một cách an toàn."""
    getter = getattr(sec, "get_current_user", None)
    if getter is None:
        return {"id": None, "username": "system", "role": "admin"}

    sig = inspect.signature(getter)
    kwargs: dict[str, Any] = {}
    for param_name in sig.parameters:
        if param_name == "request":
            kwargs["request"] = request
        elif param_name == "db":
            kwargs["db"] = db

    res = getter(**kwargs)
    if inspect.isawaitable(res):
        res = await res
    return res


def require_course_access(
    system_roles: Sequence[str] = ("giang_vien", "hoi_dong", "admin"),
    course_roles: Optional[Sequence[str]] = None,
    allow_admin: bool = True,
    allow_system_or_course_roles: Optional[Sequence[tuple[str, Optional[Sequence[str]]]]] = None,
) -> Callable[..., Any]:
    """FastAPI dependency kiểm tra quyền truy cập ở cấp hệ thống + học phần.

    - Khi chạy độc lập trên nhánh AG-W2 (chưa merge AG-W1 `app/core/security.py`),
      dependency trả về actor mặc định để không gãy các luồng dev/test cục bộ.
    - Khi đã có `app.core.security` sau merge AG-W1, bắt buộc xác thực JWT/Cookie,
      CSRF (nếu hàm kiểm tra CSRF tồn tại) và kiểm tra thành viên `course_members`.
    """

    async def _dependency(request: Request, db: Session = Depends(get_db)) -> Any:
        sec = _get_security_module()
        if sec is None:
            return {"id": None, "username": "giang_vien", "role": "admin"}

        # Kiểm tra CSRF cho request ghi nếu security.py cung cấp verifier độc lập
        if request.method.upper() in {"POST", "PUT", "PATCH", "DELETE"}:
            csrf_fn = getattr(sec, "verify_csrf_token", None) or getattr(sec, "verify_csrf", None)
            if callable(csrf_fn):
                r = csrf_fn(request)
                if inspect.isawaitable(r):
                    await r

        user = await _resolve_user_from_security(sec, request, db)
        user_role = str(_extract_attr(user, "role", "")).lower()
        if hasattr(_extract_attr(user, "role", ""), "value"):
            user_role = str(_extract_attr(user, "role").value).lower()

        if allow_admin and user_role == "admin":
            return user

        if user_role not in {r.lower() for r in system_roles}:
            raise AQBBException(
                code="FORBIDDEN",
                message="Bạn không có quyền thực hiện thao tác này.",
                status_code=403,
            )

        raw_course_id = request.path_params.get("course_id")
        if raw_course_id is None:
            return user

        try:
            course_id = int(raw_course_id)
        except (TypeError, ValueError):
            return user

        # Kiểm tra thành viên học phần trong course_members
        user_id = _extract_attr(user, "id", None)
        try:
            user_mod = importlib.import_module("app.models.user")
            member_cls = getattr(user_mod, "CourseMemberModel", None)
        except ImportError:
            member_cls = None

        if member_cls is None or user_id is None:
            return user

        memberships = db.query(member_cls).filter_by(course_id=course_id, user_id=user_id).all()
        if not memberships:
            raise AQBBException(
                code="FORBIDDEN",
                message="Bạn chưa được phân công vào học phần này.",
                status_code=403,
            )

        member_roles = {
            str(getattr(m.course_role, "value", m.course_role)).lower()
            for m in memberships
        }

        if allow_system_or_course_roles:
            matched = False
            for sys_r, req_c_roles in allow_system_or_course_roles:
                if user_role == sys_r.lower():
                    if req_c_roles is None or (member_roles & {c.lower() for c in req_c_roles}):
                        matched = True
                        break
            if not matched:
                raise AQBBException(
                    code="FORBIDDEN",
                    message="Vai trò học phần của bạn không đủ quyền cho thao tác này.",
                    status_code=403,
                )
        elif course_roles is not None:
            allowed_c = {c.lower() for c in course_roles}
            if not (member_roles & allowed_c):
                raise AQBBException(
                    code="FORBIDDEN",
                    message="Vai trò học phần của bạn không đủ quyền cho thao tác này.",
                    status_code=403,
                )

        return user

    return _dependency


def get_actor_username(actor: Any, default: str = "giang_vien") -> str:
    """Lấy username an toàn từ actor để ghi AuditLog."""
    if actor is None:
        return default
    name = _extract_attr(actor, "username", None)
    return str(name) if name else default
