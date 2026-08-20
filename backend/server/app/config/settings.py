"""仅从环境变量读取的服务配置。"""

from __future__ import annotations

from functools import lru_cache

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """VLMForge 运行配置；所有密钥仅允许来自未提交的环境变量。"""

    model_config = SettingsConfigDict(
        env_prefix="VLMFORGE_",
        env_file=None,
        extra="ignore",
        case_sensitive=False,
    )

    app_name: str = "VLMForge"
    environment: str = "development"
    api_prefix: str = "/api/v1"
    cors_origins: list[str] = ["http://127.0.0.1:5173", "http://localhost:5173"]
    bind_host: str = "127.0.0.1"
    bind_port: int = Field(default=8000, ge=1, le=65535)

    database_url: str = "postgresql+asyncpg://vlmforge:vlmforge@postgres:5432/vlmforge"
    checkpoint_database_url: str = (
        "postgresql://vlmforge:vlmforge@postgres:5432/vlmforge?connect_timeout=5"
    )
    database_connect_timeout_seconds: float = Field(default=5, gt=0, le=30)
    database_connect_retries: int = Field(default=12, ge=1, le=60)
    database_retry_delay_seconds: float = Field(default=1, ge=0, le=30)

    redis_url: str = "redis://redis:6379/0"
    minio_endpoint: str = "minio:9000"
    minio_access_key: str = "vlmforge"
    minio_secret_key: str = "change-me"
    minio_secure: bool = False
    minio_bucket: str = "vlmforge"

    max_upload_bytes: int = Field(default=256 * 1024 * 1024, ge=1024)
    max_dataset_uncompressed_bytes: int = Field(default=1024 * 1024 * 1024, ge=1024)
    sse_heartbeat_seconds: float = Field(default=15, gt=0, le=60)
    sse_poll_seconds: float = Field(default=1, gt=0, le=10)

    log_console_enabled: bool = True
    log_console_level: str = "INFO"
    log_file_enabled: bool = True
    log_file_level: str = "INFO"
    log_file_path: str = "logs"
    log_rotation: str = "10 MB"
    log_retention: str = "7 days"

    startup_dependency_checks: bool = True

    @field_validator("minio_endpoint")
    @classmethod
    def endpoint_must_not_contain_scheme(cls, value: str) -> str:
        if "://" in value:
            raise ValueError("MINIO endpoint 只接受 host:port，不包含 URL scheme")
        return value


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()
