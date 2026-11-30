from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from app.core.config import settings
from app.database import Base, engine
from app.models import models  # noqa: F401
from app.modules import upgrade_models  # noqa: F401
from app.api.routes import router

if settings.app_env == "development":
    Base.metadata.create_all(bind=engine)

app = FastAPI(
    title="Unified School API",
    version="0.1.0",
    description="Multi-tenant school management and chatboard MVP",
    openapi_url="/api/openapi.json",
    swagger_ui_oauth2_redirect_url="/api/docs/oauth2-redirect",
)
origins = [x.strip() for x in settings.cors_origins.split(",") if x.strip()]
app.add_middleware(CORSMiddleware, allow_origins=origins, allow_credentials=True, allow_methods=["*"], allow_headers=["*"])
app.include_router(router)

@app.get("/health")
@app.get("/api/v1/health")
def health():
    return {"status": "ok", "service": "unified-school-api"}
