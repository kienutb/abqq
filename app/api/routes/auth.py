"""Authentication routes: login, logout, and current session inspection."""

from typing import Dict
from fastapi import APIRouter, Depends, Request, Response, status
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.database import get_db
from app.core.security import (
    CSRF_COOKIE_NAME,
    SESSION_COOKIE_NAME,
    create_access_token,
    generate_csrf_token,
    get_current_user,
)
from app.models.user import UserModel
from app.schemas.user import AuthMeResponse, AuthTokenResponse, LoginRequest
from app.services.auth.service import authenticate_user, user_model_to_schema

router = APIRouter(prefix="/api/v1/auth", tags=["Authentication"])


@router.post("/login", response_model=AuthTokenResponse, status_code=status.HTTP_200_OK)
def login_endpoint(
    req: LoginRequest,
    response: Response,
    db: Session = Depends(get_db),
) -> AuthTokenResponse:
    """Đăng nhập tài khoản (Cookie HttpOnly aqbb_session + aqbb_csrf + Bearer JWT)."""
    settings = get_settings()
    user = authenticate_user(req.username, req.password, db)
    access_token = create_access_token(user)
    csrf_token = generate_csrf_token()
    max_age = max(60, int(settings.ACCESS_TOKEN_EXPIRE_MINUTES) * 60)

    response.set_cookie(
        key=SESSION_COOKIE_NAME,
        value=access_token,
        httponly=True,
        samesite="lax",
        secure=bool(settings.COOKIE_SECURE),
        path="/",
        max_age=max_age,
    )
    response.set_cookie(
        key=CSRF_COOKIE_NAME,
        value=csrf_token,
        httponly=False,
        samesite="lax",
        secure=bool(settings.COOKIE_SECURE),
        path="/",
        max_age=max_age,
    )

    return AuthTokenResponse(
        user=user_model_to_schema(user),
        access_token=access_token,
        csrf_token=csrf_token,
    )


@router.post("/logout", status_code=status.HTTP_200_OK)
def logout_endpoint(
    response: Response,
    current_user: UserModel = Depends(get_current_user),
) -> Dict[str, str]:
    """Đăng xuất phiên hiện tại và xóa cookie xác thực."""
    response.delete_cookie(key=SESSION_COOKIE_NAME, path="/")
    response.delete_cookie(key=CSRF_COOKIE_NAME, path="/")
    return {"status": "logged_out"}


@router.get("/me", response_model=AuthMeResponse, status_code=status.HTTP_200_OK)
def auth_me_endpoint(
    request: Request,
    response: Response,
    current_user: UserModel = Depends(get_current_user),
) -> AuthMeResponse:
    """Lấy thông tin người dùng hiện tại và CSRF token."""
    settings = get_settings()
    csrf_token = (request.cookies.get(CSRF_COOKIE_NAME) or "").strip()
    if not csrf_token:
        csrf_token = generate_csrf_token()
        response.set_cookie(
            key=CSRF_COOKIE_NAME,
            value=csrf_token,
            httponly=False,
            samesite="lax",
            secure=bool(settings.COOKIE_SECURE),
            path="/",
            max_age=max(60, int(settings.ACCESS_TOKEN_EXPIRE_MINUTES) * 60),
        )
    return AuthMeResponse(
        user=user_model_to_schema(current_user),
        csrf_token=csrf_token,
    )
