"""Configuration read from the JSON file named by TECHVAULT_CONFIG_FILE (docs/21 section 4).

The API and the worker read app_config.json; the one-off migrate job reads migrator_config.json.
Unknown keys are rejected so that a typo cannot silently drop a setting.
"""

import json
import os
from pathlib import Path
from urllib.parse import urlsplit

from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator

from app.logsafe import SafeMessage

CONFIG_ENV = "TECHVAULT_CONFIG_FILE"
DATABASE_SCHEMES = ("postgresql", "postgres")


class ConfigError(SafeMessage):
    pass


def _check_database_url(value: str) -> str:
    if urlsplit(value).scheme not in DATABASE_SCHEMES:
        raise ValueError("database_url must be a postgresql:// connection string")
    return value


class MigratorConfig(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    database_url: str

    _database_url = field_validator("database_url")(_check_database_url)


class AppConfig(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    # Connection string for the runtime role: not a table owner, not superuser, no BYPASSRLS.
    database_url: str
    # Origin the browser sees, e.g. https://zc.example.org. Cookie-authenticated writes must come from it.
    public_origin: str
    # One-time secret for creating the first administrator; useless once a user exists.
    bootstrap_secret: str | None = Field(default=None, min_length=32, max_length=256)

    _database_url = field_validator("database_url")(_check_database_url)

    @field_validator("public_origin")
    @classmethod
    def _origin(cls, value: str) -> str:
        parts = urlsplit(value)
        if parts.scheme not in ("http", "https") or not parts.netloc or parts.path or parts.query or parts.fragment:
            raise ValueError("public_origin must look like https://host[:port] with nothing after it")
        return f"{parts.scheme}://{parts.netloc}".lower()


def load[T: BaseModel](model: type[T]) -> T:
    path = os.environ.get(CONFIG_ENV)
    if not path:
        raise ConfigError(f"{CONFIG_ENV} is not set")
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise ConfigError(f"cannot read {CONFIG_ENV}: {exc}") from exc
    try:
        return model.model_validate(data)
    except ValidationError as exc:
        # Field paths and error types only: the values, and validator messages that may quote them (a URL parse error
        # repeats the whole netloc), can include the database password (S-M7).
        problems = "; ".join(f"{'.'.join(str(part) for part in err['loc'])}: {err['type']}" for err in exc.errors())
        raise ConfigError(f"invalid {CONFIG_ENV}: {problems}") from None


def load_app_config() -> AppConfig:
    return load(AppConfig)


def load_migrator_config() -> MigratorConfig:
    return load(MigratorConfig)
