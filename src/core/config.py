#Responsible for loading the configuration settings from the .env file and providing them as a Settings object that can be used throughout the application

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

settings = Settings() # type: ignore[call-arg]