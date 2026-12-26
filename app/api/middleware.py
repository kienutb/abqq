"""API middlewares for correlation ID tracking, performance logging, and error envelope normalization."""

import json
import time
import uuid
from starlette.middleware.base import BaseHTTPMiddleware, RequestResponseEndpoint
from starlette.requests import Request
from starlette.responses import JSONResponse, Response
from app.core.errors import build_error_envelope, status_to_error_code
from app.core.logging import correlation_id_ctx, get_logger

logger = get_logger(__name__)


class CorrelationIdMiddleware(BaseHTTPMiddleware):
    """Gán correlation ID cho mỗi HTTP request và chuẩn hóa Error Envelope cho /api/*."""

    async def dispatch(self, request: Request, call_next: RequestResponseEndpoint) -> Response:
        cid = request.headers.get("X-Correlation-ID") or str(uuid.uuid4())
        token = correlation_id_ctx.set(cid)

        start_time = time.perf_counter()
        try:
            response = await call_next(request)
            process_time_ms = (time.perf_counter() - start_time) * 1000

            # Chuẩn hóa lỗi mặc định của FastAPI/Starlette ({"detail": ...}) sang ApiErrorEnvelope
            if request.url.path.startswith("/api/") and response.status_code >= 400:
                content_type = (response.headers.get("content-type") or "").lower()
                if "application/json" in content_type:
                    body_bytes = b""
                    async for chunk in response.body_iterator:
                        body_bytes += chunk
                    try:
                        parsed = json.loads(body_bytes.decode("utf-8"))
                    except Exception:
                        parsed = None

                    if isinstance(parsed, dict) and "error" not in parsed and "detail" in parsed:
                        detail = parsed.get("detail")
                        code = "VALIDATION_ERROR" if response.status_code == 422 else status_to_error_code(response.status_code)
                        if response.status_code == 422:
                            message = "Dữ liệu đầu vào không hợp lệ."
                            details = detail
                        elif isinstance(detail, str):
                            message = detail
                            details = None
                        else:
                            message = "Yêu cầu không hợp lệ."
                            details = detail

                        normalized = JSONResponse(
                            status_code=response.status_code,
                            content=build_error_envelope(
                                code=code,
                                message=message,
                                details=details,
                                correlation_id=cid,
                            ),
                        )
                        normalized.headers["X-Correlation-ID"] = cid
                        normalized.headers["X-Process-Time-Ms"] = f"{process_time_ms:.2f}"
                        logger.info(
                            "%s %s -> %s (%.2f ms)",
                            request.method,
                            request.url.path,
                            normalized.status_code,
                            process_time_ms,
                        )
                        return normalized

                    # Tái tạo response nếu đã đọc body_iterator
                    new_headers = {
                        k: v for k, v in response.headers.items() if k.lower() != "content-length"
                    }
                    rebuilt = Response(
                        content=body_bytes,
                        status_code=response.status_code,
                        headers=new_headers,
                        media_type=response.media_type,
                    )
                    rebuilt.headers["X-Correlation-ID"] = cid
                    rebuilt.headers["X-Process-Time-Ms"] = f"{process_time_ms:.2f}"
                    logger.info(
                        "%s %s -> %s (%.2f ms)",
                        request.method,
                        request.url.path,
                        rebuilt.status_code,
                        process_time_ms,
                    )
                    return rebuilt

            response.headers["X-Correlation-ID"] = cid
            response.headers["X-Process-Time-Ms"] = f"{process_time_ms:.2f}"
            logger.info("%s %s -> %s (%.2f ms)", request.method, request.url.path, response.status_code, process_time_ms)
            return response
        finally:
            correlation_id_ctx.reset(token)
