from pydantic_settings import BaseSettings, SettingsConfigDict

class Settings(BaseSettings):
    database_url: str = "sqlite:///./unified_school.db"
    jwt_secret: str = "development_only_change_me"
    access_token_minutes: int = 60
    jwt_issuer: str = "unified-school"
    jwt_audience: str = "unified-school-api"
    cors_origins: str = "http://localhost:5173"
    app_env: str = "development"
    ai_provider: str = "disabled"
    ai_api_key: str = ""
    ai_model: str = "gpt-4o-mini"
    ai_base_url: str = "https://api.openai.com/v1"
    ai_timeout_seconds: int = 30
    ai_max_input_chars: int = 12000
    ai_prompt_version: str = "progress-v1"
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

settings = Settings()
