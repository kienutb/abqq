"""API middlewares for correlation ID tracking and performance logging."""

import time
import uuid
from starlette.middleware.base import BaseHTTPMiddleware, RequestResponseEndpoint
from starlette.requests import Request
from starlette.responses import Response
from app.core.logging import correlation_id_ctx, get_logger

logger = get_logger(__name__)


class CorrelationIdMiddleware(BaseHTTPMiddleware):
    """Gán correlation ID cho mỗi HTTP request để theo dõi vết luồng xử lý."""
    async def dispatch(self, request: Request, call_next: RequestResponseEndpoint) -> Response:
        # Lấy correlation_id từ header nếu client gửi lên, nếu không tự sinh UUID
        cid = request.headers.get("X-Correlation-ID") or str(uuid.uuid4())
        token = correlation_id_ctx.set(cid)
        
        start_time = time.perf_counter()
        try:
            response = await call_next(request)
            process_time_ms = (time.perf_counter() - start_time) * 1000
            
            # Đính kèm correlation_id và thời gian xử lý vào response header
            response.headers["X-Correlation-ID"] = cid
            response.headers["X-Process-Time-Ms"] = f"{process_time_ms:.2f}"
            
            logger.info("%s %s -> %s (%.2f ms)", request.method, request.url.path, response.status_code, process_time_ms)
            return response
        finally:
            correlation_id_ctx.reset(token)

