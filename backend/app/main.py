from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from app.core.config import settings
from app.database import Base, engine
from app.models import models  # noqa: F401
from app.modules import upgrade_models  # noqa: F401
from app.api.routes import router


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
    )
    origins = [x.strip() for x in settings.cors_origins.split(",") if x.strip()]
    application.add_middleware(
        CORSMiddleware,
        allow_origins=origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    application.include_router(router)

    @application.get("/health")
    @application.get("/api/v1/health")
    def health():
        return {"status": "ok", "service": "unified-school-api"}

    return application


app = create_app()
