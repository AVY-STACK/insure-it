"""Settings come from the environment only. Production refuses development secrets."""

from functools import lru_cache
from typing import Literal, Self

from pydantic import SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

DEV_SECRET = "dev-only-secret-change-me-0123456789abcdef"  # noqa: S105  # nosec B105


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="INSUREIT_", extra="ignore")

    env: Literal["local", "test", "production"] = "local"
    database_url: str = "postgresql+asyncpg://app_user@127.0.0.1:55432/insureit"
    worker_database_url: str = "postgresql+asyncpg://app_worker@127.0.0.1:55432/insureit"
    owner_database_url: str = "postgresql+asyncpg://app_owner@127.0.0.1:55432/insureit"
    app_origin: str = "http://localhost:5173"
    jwt_secret: SecretStr = SecretStr(DEV_SECRET)
    hmac_secret: SecretStr = SecretStr(DEV_SECRET)
    local_master_key: SecretStr = SecretStr(DEV_SECRET)
    kms_key_id: str = ""
    aws_region: str = "ap-south-1"
    access_token_minutes: int = 15
    refresh_token_days: int = 7
    password_max_age_days: int = 90

    @model_validator(mode="after")
    def _no_dev_secrets_in_production(self) -> Self:
        if self.env == "production":
            for name in ("jwt_secret", "hmac_secret"):
                if getattr(self, name).get_secret_value() == DEV_SECRET:
                    raise ValueError(f"{name} must be set in production")
            if not self.kms_key_id:
                raise ValueError("kms_key_id must be set in production")
            if self.aws_region != "ap-south-1":
                raise ValueError("data must stay in ap-south-1")
        return self


@lru_cache
def get_settings() -> Settings:
    return Settings()
