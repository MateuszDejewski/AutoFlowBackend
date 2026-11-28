#Responsible for loading and validating application settings from environment variables and .env

from pydantic import EmailStr
from pydantic_settings import BaseSettings, SettingsConfigDict

class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str
    jwt_secret_key: str
    jwt_algorithm: str = "HS256"
    access_token_expire_minutes: int = 30
    refresh_token_expire_days: int = 7
    system_admin_email: EmailStr
    system_admin_password: str
    cors_origins: list[str] = ["*"]

    workshop_timezone: str = "Europe/Warsaw"
    workshop_open_hour: int = 8
    workshop_close_hour: int = 16
    default_appointment_minutes: int = 60
    cancel_cutoff_hours: int = 24
    upload_dir: str = "uploads"
    max_photo_size_mb: int = 5

    smtp_host: str | None = None
    smtp_port: int = 587
    smtp_user: str | None = None
    smtp_password: str | None = None
    smtp_from_email: str = "noreply@autoflow.com"
    smtp_use_tls: bool = True
    firebase_credentials_path: str | None = None
    enable_scheduler: bool = True
    reminder_hour: int = 8
    inspection_reminder_days: list[int] = [14, 3]
    test_database_url: str | None = None

settings = Settings()  # type: ignore[call-arg]