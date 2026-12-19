import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from app.core.config import settings
from app.core.http_hardening import (
    BASE_SECURITY_HEADERS,
    HSTS_HEADER,
    RequestIDMiddleware,
    SecurityHeadersMiddleware,
)
from app.database import Base, SessionLocal, engine
from app.models import models  # noqa: F401
from app.models import sso_models  # noqa: F401
from app.models import scim_models  # noqa: F401
from app.models import mfa_models  # noqa: F401
from app.modules import upgrade_models  # noqa: F401
from app.core.observability import MetricsMiddleware
from app.api.routes import (
    router,
    start_chat_backplane,
    stop_chat_backplane,
)
from app.api.sso_routes import router as sso_router
from app.api.mfa_routes import router as mfa_router
from app.api.scim_routes import (
    admin_router as scim_admin_router,
    scim_router,
)
from app.core.scim import ScimError, scim_error_response

logger = logging.getLogger(__name__)


@asynccontextmanager
async def app_lifespan(_app: FastAPI):
    await start_chat_backplane()
    try:
        yield
    finally:
        await stop_chat_backplane()


def create_app(app_env: str | None = None) -> FastAPI:
    environment = app_env or settings.app_env
    if environment == "development":
        Base.metadata.create_all(bind=engine)

    production = environment == "production"
    application = FastAPI(
        title="Unified School API",
        version="0.1.0",
        description="Multi-tenant school management and chatboard MVP",
        docs_url=None if production else "/docs",
        redoc_url=None if production else "/redoc",
        openapi_url=None if production else "/api/openapi.json",
        swagger_ui_oauth2_redirect_url="/api/docs/oauth2-redirect",
        lifespan=app_lifespan,
    )
    origins = [x.strip() for x in settings.cors_origins.split(",") if x.strip()]
    application.add_middleware(
        CORSMiddleware,
        allow_origins=origins,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=["Authorization", "Content-Type", "X-Tenant-Id", "X-Request-ID"],
        expose_headers=["X-Request-ID"],
        max_age=600,
    )
    application.add_middleware(
        SecurityHeadersMiddleware,
        enable_hsts=production,
    )
    application.add_middleware(RequestIDMiddleware)
    application.add_middleware(MetricsMiddleware)
    application.include_router(router)
    application.include_router(sso_router)
    application.include_router(scim_admin_router)
    application.include_router(scim_router)
    application.include_router(mfa_router)

    @application.exception_handler(ScimError)
    async def scim_error_handler(request: Request, exc: ScimError):
        return scim_error_response(exc)

    @application.exception_handler(Exception)
    async def unhandled_exception(request: Request, exc: Exception):
        request_id = getattr(request.state, "request_id", None)
        logger.exception("Unhandled application error (request_id=%s)", request_id)
        headers = {**BASE_SECURITY_HEADERS, "X-Request-ID": request_id or ""}
        if production:
            headers["Strict-Transport-Security"] = HSTS_HEADER
        return JSONResponse(
            status_code=500,
            content={"detail": "Internal server error", "request_id": request_id},
            headers=headers,
        )

    @application.get("/health")
    @application.get("/api/v1/health")
    def health():
        return {"status": "ok", "service": "unified-school-api"}

    @application.get("/health/ready")
    @application.get("/api/v1/health/ready")
    def readiness():
        try:
            with SessionLocal() as db:
                db.execute(text("SELECT 1"))
        except SQLAlchemyError:
            logger.exception("Readiness database check failed")
            return JSONResponse(
                status_code=503,
                content={
                    "status": "unavailable",
                    "service": "unified-school-api",
                    "database": "unavailable",
                },
            )
        return {
            "status": "ok",
            "service": "unified-school-api",
            "database": "ok",
        }

    return application


app = create_app()
