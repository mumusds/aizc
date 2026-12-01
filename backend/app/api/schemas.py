"""Request and response bodies of the served operations, mirroring contracts/openapi.yaml.

tests/contract compares each model with its contract schema (fields, required, lengths, enums), and the API tests
validate every response body against the contract.
"""

from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID

from pydantic import (
    AfterValidator,
    AwareDatetime,
    BaseModel,
    ConfigDict,
    Field,
    StrictBool,
    StrictFloat,
    field_validator,
)

Scope = Literal[
    "ingest:write",
    "resource:read",
    "resource:write",
    "resource:delete",
    "search:read",
    "jobs:read",
    "export:write",
    "settings:admin",
    "vault:read",
    "vault:write",
    "reminder:read",
    "reminder:write",
    "import:write",
    "usage:read",
]


class Body(BaseModel):
    model_config = ConfigDict(extra="forbid")


class BootstrapRequest(Body):
    bootstrap_secret: str = Field(min_length=32, max_length=256)
    username: str = Field(min_length=1, max_length=100)
    password: str = Field(min_length=12, max_length=1000)


class LoginRequest(Body):
    username: str = Field(min_length=1, max_length=100)
    password: str = Field(min_length=1, max_length=1000)


class PasswordChange(Body):
    current_password: str = Field(min_length=1, max_length=1000)
    new_password: str = Field(min_length=12, max_length=1000)


class TokenRequest(Body):
    name: str = Field(min_length=1, max_length=100)
    scopes: list[Scope] = Field(min_length=1, max_length=14, json_schema_extra={"uniqueItems": True})
    expires_at: AwareDatetime

    @field_validator("scopes")
    @classmethod
    def _unique(cls, scopes: list[Scope]) -> list[Scope]:
        if len(set(scopes)) != len(scopes):
            raise ValueError("scopes must not repeat")
        return scopes


class User(Body):
    id: UUID
    username: str
    workspace_id: UUID
    csrf_token: str
    email: str | None
    display_name: str | None
    locale: Literal["zh-CN", "en"]
    is_admin: bool
    vault_configured: bool


class OK(Body):
    ok: Literal[True]


class Session(Body):
    id: UUID
    current: bool
    client: str
    created_at: datetime
    last_seen_at: datetime
    expires_at: datetime


class SessionList(Body):
    items: list[Session]


class TokenInfo(Body):
    id: UUID
    name: str
    scopes: list[Scope]
    expires_at: datetime
    revoked: bool


class TokenCreated(Body):
    token: str
    info: TokenInfo


class Tokens(Body):
    items: list[TokenInfo]


Location = Literal["remote", "host", "connector"]
ModelRole = Literal["generation", "embedding", "rerank"]
RemoteContentPolicy = Literal["disabled", "public_only", "explicit_per_resource"]
# The contract writes this as type [string, null] with null among the enum values.
OutputLocale = Annotated[Literal["zh-CN", "en", None], Field(json_schema_extra={"type": ["string", "null"]})]


def _stored_exactly(value: float | None) -> float | None:
    """PostgreSQL turns a float8 parameter into numeric with 15 significant digits, so a budget with more would come
    back changed: refuse it instead (RFC 8259 section 9 lets an implementation limit the precision of numbers)."""
    if value is not None and float(f"{value:.15g}") != value:
        raise ValueError("at most 15 significant digits")
    return value


# Strict: lax parsing would read "12" or true as a number. JSON parsing lets NaN and Infinity through, and
# PostgreSQL's numeric would store NaN despite CHECK (>= 0).
Budget = Annotated[StrictFloat | None, Field(ge=0, allow_inf_nan=False), AfterValidator(_stored_exactly)]


class Routing(Body):
    generation_public: UUID | None
    generation_private: UUID | None
    embedding: UUID | None
    rerank: UUID | None


class AIProvider(Body):
    id: UUID
    name: str = Field(min_length=1, max_length=100)
    location: Location
    role: ModelRole
    provider_type: str = Field(min_length=1, max_length=50)
    base_url: str = Field(min_length=0, max_length=2000)
    model_name: str = Field(min_length=1, max_length=200)
    connector_id: UUID | None
    enabled: bool
    api_key_configured: bool
    healthy: bool | None
    last_checked_at: datetime | None


def _no_nul(value: str | None) -> str | None:
    """PostgreSQL text cannot hold U+0000: refuse it as a field error rather than fail in the database."""
    if value is not None and "\x00" in value:
        raise ValueError("U+0000 is not allowed")
    return value


class AIProviderWrite(Body):
    id: UUID | None = None  # absent: a new entry; present: an entry of this workspace to replace
    name: str = Field(min_length=1, max_length=100)
    location: Location
    role: ModelRole
    provider_type: str = Field(min_length=1, max_length=50)
    base_url: str = Field(default="", min_length=0, max_length=2000)
    model_name: str = Field(min_length=1, max_length=200)
    connector_id: UUID | None = None
    enabled: StrictBool  # strict here and below: lax parsing would read "yes" or 1 as true
    api_key: str | None = None

    _text = field_validator("name", "provider_type", "base_url", "model_name", "api_key")(_no_nul)


class AISettings(Body):
    enabled: bool
    remote_content_policy: RemoteContentPolicy
    daily_budget: Budget
    embedding_dimension: Literal[1024]
    output_locale: OutputLocale
    routing: Routing
    providers: list[AIProvider] = Field(max_length=20)


class AISettingsWrite(Body):
    """Replaces the settings as a whole: providers is the complete list of the workspace's model entries."""

    enabled: StrictBool
    remote_content_policy: RemoteContentPolicy
    daily_budget: Budget
    embedding_dimension: Literal[1024]
    output_locale: OutputLocale
    routing: Routing
    providers: list[AIProviderWrite] = Field(max_length=20)
