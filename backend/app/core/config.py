from pydantic_settings import BaseSettings, SettingsConfigDict

class Settings(BaseSettings):
    database_url: str = "sqlite:///./unified_school.db"
    jwt_secret: str = "development_only_change_me"
    access_token_minutes: int = 60
    jwt_issuer: str = "unified-school"
    jwt_audience: str = "unified-school-api"
    cors_origins: str = "http://localhost:5173"
    app_env: str = "development"
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

settings = Settings()
