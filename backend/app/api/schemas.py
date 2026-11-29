"""Request and response bodies of the auth and token operations, mirroring contracts/openapi.yaml.

tests/contract compares each model with its contract schema (fields, required, lengths, enums), and the API tests
validate every response body against the contract.
"""

from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, field_validator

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
