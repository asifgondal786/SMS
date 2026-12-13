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
    ai_action_prompt_version: str = "actions-v1"
    notification_provider: str = "disabled"
    notification_channels: str = "email"
    notification_from_email: str = "no-reply@unified-school.local"
    notification_smtp_host: str = ""
    notification_smtp_port: int = 587
    notification_smtp_username: str = ""
    notification_smtp_password: str = ""
    notification_smtp_starttls: bool = True
    notification_webhook_url: str = ""
    notification_webhook_token: str = ""
    notification_max_attempts: int = 3
    notification_retry_base_seconds: int = 30
    notification_retry_max_seconds: int = 3600
    notification_lock_seconds: int = 300
    notification_worker_token: str = ""
    notification_worker_interval_seconds: int = 30
    notification_dispatch_limit: int = 50
    attachment_max_bytes: int = 2_000_000
    attachment_max_per_complaint: int = 10
    attachment_url_ttl_seconds: int = 300
    attachment_scan_provider: str = "disabled"
    attachment_scan_host: str = "127.0.0.1"
    attachment_scan_port: int = 3310
    attachment_scan_timeout_seconds: int = 10
    attachment_scan_fail_closed: bool = True
    redis_url: str = ""
    billing_enforcement: bool = True
    billing_provider: str = "disabled"
    billing_currency: str = "USD"
    platform_admin_emails: str = ""
    email_verification_ttl_minutes: int = 1440
    password_reset_ttl_minutes: int = 30
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

settings = Settings()
