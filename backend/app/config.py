"""Configuration read from the JSON file named by TECHVAULT_CONFIG_FILE (docs/21 section 4).

The API and the worker read app_config.json; the one-off migrate job reads migrator_config.json.
Unknown keys are rejected so that a typo cannot silently drop a setting.
"""

import json
import os
from ipaddress import IPv4Network, IPv6Network
from pathlib import Path
from typing import Literal
from urllib.parse import urlsplit

from pydantic import BaseModel, ConfigDict, Field, IPvAnyAddress, IPvAnyNetwork, ValidationError, field_validator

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


class HostModel(BaseModel):
    """A model served on this cloud host (location=host). Workspaces may pick, enable and route these entries but
    cannot add or alter one (ADR-028 point 5): setAISettings refuses a host entry that matches none of them."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    base_url: str = Field(min_length=1, max_length=2000)
    provider_type: str = Field(min_length=1, max_length=50)
    role: Literal["generation", "embedding", "rerank"]
    model_name: str = Field(min_length=1, max_length=200)


class RecordingEndpoint(BaseModel):
    """A recording endpoint a remote entry may reach although its address is not public, for development and tests
    only (ADR-028 point 6). Exact address and port, so other services on the same address stay out of reach."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    ip: IPvAnyAddress
    port: int = Field(ge=1, le=65535)


class AppConfig(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    # Connection string for the runtime role: not a table owner, not superuser, no BYPASSRLS.
    database_url: str
    # Origin the browser sees, e.g. https://zc.example.org. Cookie-authenticated writes must come from it.
    public_origin: str
    # One-time secret for creating the first administrator; useless once a user exists.
    bootstrap_secret: str | None = Field(default=None, min_length=32, max_length=256)
    # Models deployed on this host for embedding, rerank and private generation (D14, D15, ADR-028).
    host_models: tuple[HostModel, ...] = ()
    # Where host models may be connected to: loopback and the model containers' network (ADR-028 point 6).
    host_networks: tuple[IPvAnyNetwork, ...] = (IPv4Network("127.0.0.0/8"), IPv6Network("::1/128"))
    # Recording endpoints remote entries may reach although not public. Empty in production; only for development
    # and tests (ADR-028 point 6).
    egress_test_allow: tuple[RecordingEndpoint, ...] = ()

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
        # Type and errno only: a misplaced connection string as the path would otherwise come back in the message.
        raise ConfigError(
            f"cannot read {CONFIG_ENV}: {type(exc).__name__} errno={getattr(exc, 'errno', None)}"
        ) from None
    try:
        return model.model_validate(data)
    except ValidationError as exc:
        # Field paths and error types only: the values, and validator messages that may quote them (a URL parse error
        # repeats the whole netloc), can include the database password (S-M7).
        fields = set(model.model_fields)

        def where(loc: tuple[int | str, ...]) -> str:  # a key the model does not declare is shown by a fixed label
            return str(loc[0]) if loc and loc[0] in fields else "unknown key"

        problems = "; ".join(f"{where(err['loc'])}: {err['type']}" for err in exc.errors())
        raise ConfigError(f"invalid {CONFIG_ENV}: {problems}") from None


def load_app_config() -> AppConfig:
    return load(AppConfig)


def load_migrator_config() -> MigratorConfig:
    return load(MigratorConfig)
