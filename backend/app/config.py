"""Configuration read from the JSON file named by TECHVAULT_CONFIG_FILE (docs/21 section 4).

The API and the worker read app_config.json; the one-off migrate job reads migrator_config.json.
Unknown keys are rejected so that a typo cannot silently drop a setting.
"""

import base64
import binascii
import ipaddress
import json
import os
import re
import unicodedata
from ipaddress import IPv4Network, IPv6Network
from pathlib import Path
from typing import Literal
from urllib.parse import urlsplit, urlunsplit

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    IPvAnyAddress,
    IPvAnyNetwork,
    SecretStr,
    ValidationError,
    field_validator,
)

from app.logsafe import SafeMessage

CONFIG_ENV = "TECHVAULT_CONFIG_FILE"
DATABASE_SCHEMES = ("postgresql", "postgres")


class ConfigError(SafeMessage):
    pass


def _check_database_url(value: str) -> str:
    if urlsplit(value).scheme not in DATABASE_SCHEMES:
        raise ValueError("database_url must be a postgresql:// connection string")
    return value


HOST_LABEL = re.compile(r"[a-z0-9_]([a-z0-9_-]{0,61}[a-z0-9_])?")


def _host_ok(host: str) -> bool:
    """An IP literal, or a name whose labels are letters, digits, hyphens and underscores (container and service names
    use them), internationalized names taken in their ASCII form (R5-01)."""
    try:
        ipaddress.ip_address(host)
        return True
    except ValueError:
        pass
    try:
        name = host.encode("idna").decode("ascii")
    except UnicodeError:
        return False
    labels = name.lower().removesuffix(".").split(".")
    # A host that ends in a number (decimal, or 0x and hex digits) is an IPv4 address to browsers (WHATWG URL), so it
    # must be a valid one (R6-01); a name such as 0x-llm does not end in a number (R7-02).
    if labels[-1].isdigit() or re.fullmatch(r"0x[0-9a-f]*", labels[-1]):
        return False
    return len(name) <= 253 and all(HOST_LABEL.fullmatch(label) for label in labels)


URL_MAX = 2000  # AIProvider.base_url's maxLength (contracts/openapi.yaml)


def plain_http_url(url: str) -> bool:
    """An http(s) address with a host and a usable port, and nothing that could hold a secret: no credentials, query
    or fragment. Model addresses are stored and returned by getAISettings, so keys go elsewhere (docs/17 section 6).
    Whitespace and control characters are refused before parsing: urlsplit drops some of them and keeps the rest in a
    host name, while the stored text keeps them all. At most URL_MAX characters, as the contract holds an address: the
    settings, what they show, an entry's version and the last hop all take the same addresses (ADR-036)."""
    if len(url) > URL_MAX or any(c.isspace() or unicodedata.category(c) == "Cc" for c in url):  # C0, DEL, C1 (R2-02)
        return False
    try:
        parts = urlsplit(url)
        port = parts.port  # raises ValueError when not a number from 0 to 65535
    except ValueError:
        return False
    return (
        parts.scheme in ("http", "https")
        and bool(parts.hostname)
        and _host_ok(parts.hostname or "")
        and "@" not in parts.netloc  # credentials; an "@" in the path is fine
        and port != 0
        and not any(c in url for c in "?#")  # a bare "?" or "#" leaves query and fragment empty
    )


class MigratorConfig(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    database_url: str

    _database_url = field_validator("database_url")(_check_database_url)


def shown_url(url: str) -> str:
    """A stored model address as the API shows it: getAISettings never returns a key (docs/07 section 6). A plain
    address is shown as it is; otherwise user info, query and fragment, which may hold one, are dropped, and an address
    that is still not plain is shown empty (R7-01)."""
    if plain_http_url(url):
        return url
    try:
        parts = urlsplit(url)
        host, port = parts.hostname, parts.port
    except ValueError:
        return ""
    if not host:
        return ""
    netloc = (f"[{host}]" if ":" in host else host) + (f":{port}" if port is not None else "")
    rebuilt = urlunsplit((parts.scheme, netloc, parts.path, "", ""))
    return rebuilt if plain_http_url(rebuilt) else ""


class HostModel(BaseModel):
    """A model served on this cloud host (location=host). Workspaces may pick, enable and route these entries but
    cannot add or alter one (ADR-028 point 5): setAISettings refuses a host entry that matches none of them."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    base_url: str = Field(min_length=1, max_length=2000)
    provider_type: str = Field(min_length=1, max_length=50)
    role: Literal["generation", "embedding", "rerank"]
    model_name: str = Field(min_length=1, max_length=200)

    @field_validator("base_url")
    @classmethod
    def _base_url(cls, value: str) -> str:
        if not plain_http_url(value):
            raise ValueError("base_url must be http(s) without credentials, query or fragment")
        return value


class RecordingEndpoint(BaseModel):
    """A recording endpoint a remote entry (ADR-028 point 6) or the fetcher (ADR-047 point 5) may reach although its
    address is not public, for development and tests only. Exact address and port, so other services on the same
    address stay out of reach."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    ip: IPvAnyAddress
    port: int = Field(ge=1, le=65535)


# A DNS name: labels as RFC 1123 has them, with _ too (Compose names services with it, and its DNS answers for them),
# and a final root dot, which keeps the resolver's search domains off an absolute name.
LABEL = r"[A-Za-z0-9_](?:[A-Za-z0-9_-]{0,61}[A-Za-z0-9_])?"
HOST_NAME = re.compile(rf"(?=.{{1,253}}\.?\Z){LABEL}(?:\.{LABEL})*\.?")


class ProxyEndpoint(BaseModel):
    """The egress proxy the fetcher goes out through (ADR-049): a host name or IP address on the deployment's internal
    network, and its port. Its own address is not held to the public-address rules: the deployment gives it."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    host: str
    port: int = Field(ge=1, le=65535)

    @field_validator("host")
    @classmethod
    def _host(cls, value: str) -> str:
        """A host name, or an IP address without a zone: ipaddress takes any text after % as an IPv6 zone."""
        try:
            ipaddress.ip_address(value)
        except ValueError:
            if not HOST_NAME.fullmatch(value):
                raise ValueError("host must be a host name or an IP address") from None
        if "%" in value:
            raise ValueError("host must be an IP address without a zone")
        return value


def secret_key_bytes(text: str) -> bytes | None:
    """The 32 bytes of a secret_key (ADR-036 point 1): standard Base64 with its padding, 44 characters, written the
    one way Base64 writes those bytes; anything else is None."""
    try:
        raw = base64.b64decode(text, validate=True) if len(text) == 44 else b""
    except (binascii.Error, ValueError):
        return None
    return raw if len(raw) == 32 and base64.b64encode(raw).decode("ascii") == text else None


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
    # Test sites the fetcher may reach although not public, on their own port. Empty in production; only for
    # development and tests (ADR-047 point 5). Apart from egress_test_allow: neither list lets the other's through.
    fetch_test_allow: tuple[RecordingEndpoint, ...] = ()
    # The egress proxy every fetch goes out through, by CONNECT to the address the fetcher checked (ADR-049). Without
    # it the fetcher connects directly: development and tests only, as the production worker has no way out but this.
    egress_proxy: ProxyEndpoint | None = None
    # The server's encryption key for the model keys users enter (ADR-036 point 1; docs/21 section 4): 32 random
    # bytes in standard Base64. Without it no model key can be saved. Kept apart from database backups.
    secret_key: SecretStr | None = None
    # The directory that holds stored originals, pages and images (ADR-048 point 1): absolute, owned by the program's
    # user, 0700, on a volume of its own. Without it nothing can be stored.
    object_store_path: Path | None = None

    _database_url = field_validator("database_url")(_check_database_url)

    @field_validator("secret_key")
    @classmethod
    def _secret_key(cls, value: SecretStr | None) -> SecretStr | None:
        # Left out it is None; written, even as null, it must be a key: a template that wrote null by mistake is
        # found when the program starts, not when the first key cannot be saved.
        if value is None or secret_key_bytes(value.get_secret_value()) is None:
            raise ValueError("secret_key must be 32 bytes in standard Base64")  # never the value
        return value

    @field_validator("object_store_path")
    @classmethod
    def _object_store_path(cls, value: Path | None) -> Path | None:
        if value is not None and not value.is_absolute():
            raise ValueError("object_store_path must be an absolute path")
        return value

    @property
    def master_key(self) -> bytes | None:
        """The encryption key's bytes, None when there is none."""
        return None if self.secret_key is None else secret_key_bytes(self.secret_key.get_secret_value())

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
