"""Health check and system diagnostics endpoints."""

import importlib.util
from typing import Any, Dict
from fastapi import APIRouter, Depends, status
from sqlalchemy import text
from sqlalchemy.orm import Session
from app.core.config import get_settings
from app.core.database import get_db

router = APIRouter(tags=["Health & System"])
settings = get_settings()


@router.get("/health", status_code=status.HTTP_200_OK)
def health_check() -> Dict[str, Any]:
    """Kiểm tra trạng thái sẵn sàng cơ bản của ứng dụng."""
    return {
        "status": "healthy",
        "app": "AQBB",
        "version": "2.0.0",
        "environment": settings.APP_ENV,
        "debug": settings.DEBUG,
    }


@router.get("/api/v1/health", status_code=status.HTTP_200_OK)
def detailed_health_check(db: Session = Depends(get_db)) -> Dict[str, Any]:
    """Kiểm tra chi tiết kết nối database và các dịch vụ nền tảng."""
    db_status = "healthy"
    try:
        db.execute(text("SELECT 1"))
    except Exception as e:
        db_status = f"unhealthy: {str(e)}"

    faiss_available = importlib.util.find_spec("faiss") is not None

    return {
        "status": "healthy" if db_status == "healthy" else "degraded",
        "app": "AQBB (Assessment Question Bank Builder)",
        "version": "2.0.0",
        "environment": settings.APP_ENV,
        "components": {
            "database": db_status,
            "gemini_api_configured": bool(settings.GEMINI_API_KEY),
            "faiss_available": faiss_available,
        },
    }
