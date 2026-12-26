"""Authentication routes (v2 contract stub for Wave 0; implemented in Wave 1)."""

from typing import Dict
from fastapi import APIRouter, status
from app.core.errors import AQBBException
from app.schemas.user import AuthMeResponse, AuthTokenResponse, LoginRequest

router = APIRouter(prefix="/api/v1/auth", tags=["Authentication"])


def _not_implemented() -> AQBBException:
    return AQBBException(
        code="NOT_IMPLEMENTED",
        message="Tính năng xác thực v2 đang được hoàn thiện ở Wave 1.",
        status_code=status.HTTP_501_NOT_IMPLEMENTED,
    )


@router.post("/login", response_model=AuthTokenResponse, status_code=status.HTTP_200_OK)
def login_endpoint(req: LoginRequest) -> AuthTokenResponse:
    """Đăng nhập tài khoản (Cookie HttpOnly + Bearer JWT + CSRF token)."""
    raise _not_implemented()


@router.post("/logout", status_code=status.HTTP_200_OK)
def logout_endpoint() -> Dict[str, str]:
    """Đăng xuất phiên hiện tại."""
    raise _not_implemented()


@router.get("/me", response_model=AuthMeResponse, status_code=status.HTTP_200_OK)
def auth_me_endpoint() -> AuthMeResponse:
    """Lấy thông tin người dùng hiện tại và CSRF token."""
    raise _not_implemented()
