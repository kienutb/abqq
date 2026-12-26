"""Application exceptions and unified ApiErrorEnvelope formatting."""

from typing import Any, Dict, Optional
from fastapi import Request, status
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field
from starlette.exceptions import HTTPException as StarletteHTTPException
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


def status_to_error_code(status_code: int) -> str:
    """Ánh xạ HTTP status code sang mã lỗi chuẩn trong API_CONTRACT.md."""
    mapping = {
        400: "BAD_REQUEST",
        401: "UNAUTHORIZED",
        403: "FORBIDDEN",
        404: "NOT_FOUND",
        405: "METHOD_NOT_ALLOWED",
        409: "CONFLICT",
        413: "FILE_TOO_LARGE",
        422: "VALIDATION_ERROR",
        429: "RATE_LIMITED",
        501: "NOT_IMPLEMENTED",
        503: "LLM_UNAVAILABLE",
    }
    return mapping.get(status_code, "INTERNAL_SERVER_ERROR" if status_code >= 500 else "HTTP_ERROR")


def build_error_envelope(
    code: str,
    message: str,
    details: Any = None,
    correlation_id: Optional[str] = None,
) -> Dict[str, Any]:
    """Tạo payload JSON chuẩn ApiErrorEnvelope."""
    cid = correlation_id if correlation_id is not None else correlation_id_ctx.get()
    return ErrorResponse(
        error=ErrorDetail(code=code, message=message, details=details),
        correlation_id=cid,
    ).model_dump()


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
        content=build_error_envelope(
            code=exc.code,
            message=exc.message,
            details=exc.details,
            correlation_id=cid,
        ),
    )


async def validation_exception_handler(request: Request, exc: RequestValidationError) -> JSONResponse:
    """Chuẩn hóa lỗi validation FastAPI/Pydantic (422) sang ApiErrorEnvelope."""
    cid = correlation_id_ctx.get()
    errors = exc.errors()
    logger.warning("Lỗi kiểm tra dữ liệu đầu vào (422): %s", errors)
    return JSONResponse(
        status_code=422,
        content=build_error_envelope(
            code="VALIDATION_ERROR",
            message="Dữ liệu đầu vào không hợp lệ.",
            details=errors,
            correlation_id=cid,
        ),
    )


async def http_exception_handler(request: Request, exc: StarletteHTTPException) -> JSONResponse:
    """Chuẩn hóa HTTPException sang ApiErrorEnvelope."""
    cid = correlation_id_ctx.get()
    detail = exc.detail
    if isinstance(detail, dict) and "error" in detail:
        return JSONResponse(status_code=exc.status_code, content=detail)

    code = status_to_error_code(exc.status_code)
    message = detail if isinstance(detail, str) else "Yêu cầu không hợp lệ."
    details = None if isinstance(detail, str) else detail
    return JSONResponse(
        status_code=exc.status_code,
        content=build_error_envelope(
            code=code,
            message=message,
            details=details,
            correlation_id=cid,
        ),
    )


async def generic_exception_handler(request: Request, exc: Exception) -> JSONResponse:
    """Xử lý ngoại lệ không mong muốn (500 Internal Server Error)."""
    if isinstance(exc, RequestValidationError):
        return await validation_exception_handler(request, exc)
    if isinstance(exc, StarletteHTTPException):
        return await http_exception_handler(request, exc)

    cid = correlation_id_ctx.get()
    logger.error("Lỗi hệ thống không mong muốn: %s", str(exc), exc_info=True)
    return JSONResponse(
        status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
        content=build_error_envelope(
            code="INTERNAL_SERVER_ERROR",
            message="Đã xảy ra lỗi nội bộ hệ thống. Vui lòng liên hệ quản trị viên kèm correlation_id để kiểm tra.",
            correlation_id=cid,
        ),
    )
