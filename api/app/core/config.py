"""Settings come from the environment only. Production refuses development secrets."""

from functools import lru_cache
from typing import Literal, Self

from pydantic import SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy.engine import make_url

MIN_SECRET_BYTES = 32
_TLS_MODES = frozenset({"require", "verify-ca", "verify-full"})  # the only ones asyncpg accepts
DEV_SECRET = "dev-only-secret-change-me-0123456789abcdef"  # noqa: S105  # nosec B105


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="INSUREIT_", extra="ignore")

    env: Literal["local", "test", "production"]  # no default: an unset environment must fail, not fall open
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
    mail_from: str = "Insure-IT <no-reply@insure-it.local>"
    smtp_host: str = "127.0.0.1"
    smtp_port: int = 1025
    smtp_user: str = ""
    smtp_password: SecretStr = SecretStr("")
    smtp_starttls: bool = False
    mail_backend: Literal["smtp", "ses"] = "smtp"  # production: ses, through the task role (D-023)
    mail_domain: str = "insure-it.local"
    ses_configuration_set: str = ""
    ses_inbound_enabled: bool = False
    inbound_mail_bucket: str = ""
    sqs_inbound_queue_url: str = ""
    mailbox_secret_prefix: str = ""
    local_scheduler_enabled: bool = False
    api_origin: str = "http://localhost:8000"
    s3_bucket_files: str = "insureit-files"
    s3_endpoint_url: str = ""  # set only for MinIO or the test stand-in; empty means real AWS
    s3_public_endpoint_url: str = ""  # the address a browser can reach (pre-signed URLs use it locally)
    sqs_endpoint_url: str = ""
    sqs_jobs_queue_url: str = ""
    sqs_mail_events_queue_url: str = ""
    clamav_host: str = "127.0.0.1"
    clamav_port: int = 3310
    google_client_id: str = ""
    google_client_secret: SecretStr = SecretStr("")
    microsoft_client_id: str = ""
    microsoft_client_secret: SecretStr = SecretStr("")

    @model_validator(mode="after")
    def _production_is_strict(self) -> Self:
        if self.env != "production":
            return self
        secrets = {n: getattr(self, n).get_secret_value() for n in ("jwt_secret", "hmac_secret")}
        for name, value in secrets.items():
            if value == DEV_SECRET or len(value.encode()) < MIN_SECRET_BYTES:
                raise ValueError(f"{name} must be a strong secret of at least {MIN_SECRET_BYTES} bytes")
        if len(set(secrets.values())) != len(secrets):
            raise ValueError("jwt_secret and hmac_secret must differ")
        if not self.kms_key_id:
            raise ValueError("kms_key_id must be set in production")
        if self.aws_region != "ap-south-1":
            raise ValueError("data must stay in ap-south-1")
        if not self.app_origin.startswith("https://"):
            raise ValueError("app_origin must be https in production")
        return self

    def require_tls(self, *names: str) -> None:
        """Production only. Called for the database URLs this process actually connects with, so the API
        does not need the owner URL at all. asyncpg takes `ssl=` only; any other spelling is refused."""
        if self.env != "production":
            return
        for name in names:
            query = make_url(getattr(self, name)).query
            if str(query.get("ssl", "")) not in _TLS_MODES:
                raise ValueError(f"{name} must set ssl=require, verify-ca or verify-full")


@lru_cache
def get_settings() -> Settings:
    return Settings()
