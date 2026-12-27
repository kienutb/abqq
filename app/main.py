"""Main application factory for AQBB Backend."""

from contextlib import asynccontextmanager
from pathlib import Path
from fastapi import FastAPI, HTTPException
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.openapi.utils import get_openapi
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse, JSONResponse
from pydantic.json_schema import models_json_schema
from starlette.exceptions import HTTPException as StarletteHTTPException
from app.api.middleware import CorrelationIdMiddleware
from app.api.router import api_router
from app.core.config import get_settings
from app.core.database import init_db
from app.core.errors import (
    AQBBException,
    aqbb_exception_handler,
    generic_exception_handler,
    http_exception_handler,
    validation_exception_handler,
)
from app.core.llm_client import warmup_gemini_client
from app.core.logging import setup_logging, get_logger

settings = get_settings()
setup_logging(settings.LOG_LEVEL)
logger = get_logger("app.main")


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Quản lý vòng đời khởi động và kết thúc của ứng dụng."""
    logger.info("Đang khởi tạo ứng dụng AQBB Backend...")
    
    # Khởi tạo các thư mục lưu trữ dữ liệu
    Path(settings.DATA_DIR).mkdir(parents=True, exist_ok=True)
    Path(settings.UPLOAD_DIR).mkdir(parents=True, exist_ok=True)
    Path(settings.BANKS_DIR).mkdir(parents=True, exist_ok=True)
    
    # Khởi tạo bảng dữ liệu (cho môi trường dev)
    init_db()
    logger.info("Khởi tạo cấu trúc Database thành công.")

    # Nạp danh sách Gemini API key đã mã hóa và cấu hình quay vòng từ DB vào pool runtime
    try:
        from app.core.database import SessionLocal
        from app.services.llm_keys.service import sync_pool_from_db

        db_init = SessionLocal()
        try:
            sync_pool_from_db(db_init)
        finally:
            db_init.close()
    except Exception as exc:
        logger.warning("Không thể đồng bộ GeminiKeyPool từ DB khi khởi động: %s", str(exc)[:150])

    warmup_gemini_client()

    yield
    logger.info("Đang đóng ứng dụng AQBB Backend.")


def create_app() -> FastAPI:
    """Tạo và cấu hình ứng dụng FastAPI."""
    app = FastAPI(
        title="AQBB — Assessment Question Bank Builder API",
        description="API phục vụ xây dựng ngân hàng câu hỏi thi theo QĐ-1059 và chuẩn BM-NHCHT-01..04",
        version="2.0.0",
        lifespan=lifespan,
    )

    # CORS Middleware
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origin_list,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    # Correlation ID Middleware
    app.add_middleware(CorrelationIdMiddleware)

    # Exception Handlers
    app.add_exception_handler(AQBBException, aqbb_exception_handler)
    app.add_exception_handler(RequestValidationError, validation_exception_handler)
    app.add_exception_handler(StarletteHTTPException, http_exception_handler)
    app.add_exception_handler(Exception, generic_exception_handler)

    # Mount API Routes
    app.include_router(api_router)

    # Mount React SPA (frontend/dist — Wave 4, thay thế hoàn toàn static/index.html)
    frontend_dist = (Path(__file__).resolve().parent.parent / "frontend" / "dist").resolve()
    assets_dir = frontend_dist / "assets"
    if assets_dir.exists():
        app.mount("/assets", StaticFiles(directory=str(assets_dir)), name="frontend-assets")

    reserved_prefixes = ("api", "docs", "redoc", "openapi.json", "health")

    def _serve_spa_index():
        index_file = frontend_dist / "index.html"
        if index_file.is_file():
            return FileResponse(index_file)
        return JSONResponse(
            status_code=503,
            content={
                "error": {
                    "code": "FRONTEND_NOT_BUILT",
                    "message": "Giao diện React chưa được build (frontend/dist/index.html). Vui lòng chạy 'npm --prefix frontend run build'.",
                    "details": None,
                },
                "correlation_id": None,
            },
        )

    @app.api_route("/", methods=["GET", "HEAD"], include_in_schema=False)
    async def serve_spa_root():
        return _serve_spa_index()

    @app.api_route("/{full_path:path}", methods=["GET", "HEAD"], include_in_schema=False)
    async def serve_spa_fallback(full_path: str):
        first_segment = full_path.split("/", 1)[0].lower()
        if first_segment in reserved_prefixes:
            raise HTTPException(status_code=404, detail="Không tìm thấy đường dẫn yêu cầu.")
        if full_path:
            candidate = (frontend_dist / full_path).resolve()
            if frontend_dist in candidate.parents and candidate.is_file():
                return FileResponse(candidate)
        return _serve_spa_index()

    def custom_openapi():
        if app.openapi_schema:
            return app.openapi_schema
        schema = get_openapi(
            title=app.title,
            version=app.version,
            description=app.description,
            routes=app.routes,
        )
        from app.core.errors import ErrorResponse
        from app.schemas.acceptance import ExportVerifyResponse, N13CheckItem
        from app.schemas.council import CouncilPerson
        from app.schemas.matrix import Matrix, MatrixRow, RejectMatrixRequest

        _, extra_defs = models_json_schema(
            [
                (ErrorResponse, "serialization"),
                (CouncilPerson, "serialization"),
                (ExportVerifyResponse, "serialization"),
                (N13CheckItem, "serialization"),
                (Matrix, "serialization"),
                (MatrixRow, "serialization"),
                (RejectMatrixRequest, "serialization"),
            ],
            ref_template="#/components/schemas/{model}",
        )
        comp_schemas = schema.setdefault("components", {}).setdefault("schemas", {})
        for name, definition in extra_defs.get("$defs", {}).items():
            comp_schemas.setdefault(name, definition)
        if "ErrorResponse" in comp_schemas:
            comp_schemas.setdefault("ApiErrorEnvelope", comp_schemas["ErrorResponse"])
        app.openapi_schema = schema
        return app.openapi_schema

    app.openapi = custom_openapi

    return app


app = create_app()


if __name__ == "__main__":
    import uvicorn
    uvicorn.run("app.main:app", host=settings.APP_HOST, port=settings.APP_PORT, reload=settings.DEBUG)

