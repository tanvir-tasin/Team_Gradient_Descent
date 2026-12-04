"""Runtime settings. Every value comes from the environment; nothing secret has a default."""

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy.engine import URL


def _default_data_pack_dir() -> Path:
    """The repository copy when running from a checkout, the mounted copy in a container."""
    checkout = Path(__file__).resolve().parents[2] / "Data_Pack"
    return checkout if checkout.is_dir() else Path("/data/Data_Pack")


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    app_version: str = "0.1.0"
    policy_version: str = "1.0.0"
    environment: str = "dev"
    log_level: str = "INFO"

    postgres_host: str = "localhost"
    postgres_port: int = 5432
    postgres_user: str = "nrw"
    postgres_password: SecretStr = SecretStr("")
    postgres_db: str = "nrw"
    db_connect_timeout_s: int = 3
    db_pool_size: int = 5

    intelligence_url: str = "http://intelligence:8001"
    intelligence_mode: Literal["service", "inprocess"] = "service"
    intelligence_timeout_s: float = 3.0
    prometheus_url: str = "http://prometheus:9090"

    demo_mode: bool = False

    jwt_secret: SecretStr = SecretStr("")
    access_token_ttl_min: int = 60
    login_rate_limit: str = "10/minute"
    coordinator_password: SecretStr = SecretStr("")
    crew_lead_password: SecretStr = SecretStr("")
    analyst_password: SecretStr = SecretStr("")
    admin_password: SecretStr = SecretStr("")
    grafana_db_password: SecretStr = SecretStr("")
    data_pack_dir: Path = _default_data_pack_dir()
    max_upload_bytes: int = 5 * 1024 * 1024
    max_upload_rows: int = 50_000
    max_request_bytes: int = 6 * 1024 * 1024
    cors_origins: str = ""  # comma-separated list of allowed origins

    @property
    def database_url(self) -> URL:
        return URL.create(
            "postgresql+psycopg",
            username=self.postgres_user,
            password=self.postgres_password.get_secret_value(),
            host=self.postgres_host,
            port=self.postgres_port,
            database=self.postgres_db,
        )

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()
