"""Application exceptions and error response formatting."""

from typing import Any, Dict, Optional
from fastapi import Request, status
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field
from app.core.logging import correlation_id_ctx, get_logger

logger = get_logger(__name__)


class ErrorDetail(BaseModel):
    """Cấu trúc lỗi chi tiết trả về qua API."""
    code: str = Field(..., description="Mã lỗi hệ thống (e.g., VALIDATION_ERROR, NOT_FOUND)")
    message: str = Field(..., description="Thông điệp thông báo lỗi dễ hiểu bằng tiếng Việt")
    details: Optional[Any] = Field(default=None, description="Chi tiết bổ sung (ví dụ danh sách trường vi phạm)")


class ErrorResponse(BaseModel):
    """Cấu trúc phản hồi lỗi chuẩn RFC/REST."""
    error: ErrorDetail
    correlation_id: Optional[str] = Field(default=None, description="Mã định danh phiên theo dõi lỗi")


ApiErrorEnvelope = ErrorResponse


class AQBBException(Exception):
    """Lớp cơ sở cho toàn bộ Exception nghiệp vụ trong AQBB."""
    def __init__(self, code: str, message: str, status_code: int = status.HTTP_400_BAD_REQUEST, details: Any = None):
        super().__init__(message)
        self.code = code
        self.message = message
        self.status_code = status_code
        self.details = details


class EntityNotFoundException(AQBBException):
    def __init__(self, entity_name: str, entity_id: str):
        super().__init__(
            code="NOT_FOUND",
            message=f"Không tìm thấy {entity_name} với mã {entity_id}",
            status_code=status.HTTP_404_NOT_FOUND,
        )


class MatrixConstraintException(AQBBException):
    def __init__(self, message: str, details: Any = None):
        super().__init__(
            code="MATRIX_CONSTRAINT_VIOLATION",
            message=message,
            status_code=getattr(status, "HTTP_422_UNPROCESSABLE_CONTENT", 422),
            details=details,
        )


class SecurityException(AQBBException):
    def __init__(self, message: str, details: Any = None):
        super().__init__(
            code="SECURITY_VIOLATION",
            message=message,
            status_code=status.HTTP_403_FORBIDDEN,
            details=details,
        )


async def aqbb_exception_handler(request: Request, exc: AQBBException) -> JSONResponse:
    """Xử lý ngoại lệ nghiệp vụ AQBB."""
    cid = correlation_id_ctx.get()
    logger.warning("Ngoại lệ nghiệp vụ AQBB: %s - %s (Chi tiết: %s)", exc.code, exc.message, exc.details)
    return JSONResponse(
        status_code=exc.status_code,
        content=ErrorResponse(
            error=ErrorDetail(code=exc.code, message=exc.message, details=exc.details),
            correlation_id=cid,
        ).model_dump(),
    )


async def generic_exception_handler(request: Request, exc: Exception) -> JSONResponse:
    """Xử lý ngoại lệ không mong muốn (500 Internal Server Error)."""
    cid = correlation_id_ctx.get()
    logger.error("Lỗi hệ thống không mong muốn: %s", str(exc), exc_info=True)
    return JSONResponse(
        status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
        content=ErrorResponse(
            error=ErrorDetail(
                code="INTERNAL_SERVER_ERROR",
                message="Đã xảy ra lỗi nội bộ hệ thống. Vui lòng liên hệ quản trị viên kèm correlation_id để kiểm tra.",
            ),
            correlation_id=cid,
        ).model_dump(),
    )

