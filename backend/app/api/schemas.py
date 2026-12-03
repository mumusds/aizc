"""Request and response bodies of the served operations, mirroring contracts/openapi.yaml.

tests/contract compares each model with its contract schema (fields, required, lengths, enums), and the API tests
validate every response body against the contract.
"""

from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID
from zoneinfo import available_timezones

from pydantic import (
    AfterValidator,
    AwareDatetime,
    BaseModel,
    BeforeValidator,
    ConfigDict,
    Field,
    StrictBool,
    StrictFloat,
    field_validator,
    model_validator,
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


BUDGET_MAX = 1_000_000


def _amount(value: float | None) -> float | None:
    """ADR-030: a daily budget is an amount of at most two decimals. JSON numbers arrive as IEEE 754 doubles (RFC 8259
    section 6), so the double must be the one nearest to such an amount; with at most 9 significant digits it then
    round-trips exactly. Negative zero is 0."""
    if value is None:
        return None
    if round(value, 2) != value:
        raise ValueError("at most two decimal places")
    return value + 0.0  # -0.0 + 0.0 is 0.0


# Strict: lax parsing would read "12" or true as a number. JSON parsing lets NaN and Infinity through, and
# PostgreSQL's numeric would store NaN despite its CHECK.
Budget = Annotated[StrictFloat | None, Field(ge=0, le=BUDGET_MAX, allow_inf_nan=False), AfterValidator(_amount)]

PRICE_MAX = 10_000


def _price(value: float | None) -> float | None:
    """ADR-036: a price, in US dollars per million tokens, has at most four decimals, read as ADR-030 reads a budget:
    the double must be the one nearest to such an amount (at most 9 significant digits, so it round-trips). -0 is 0."""
    if value is None:
        return None
    if round(value, 4) != value:
        raise ValueError("at most four decimal places")
    return value + 0.0


Price = Annotated[StrictFloat | None, Field(ge=0, le=PRICE_MAX, allow_inf_nan=False), AfterValidator(_price)]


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
    input_price: Price
    output_price: Price
    version: str = Field(pattern=r"^[0-9a-f]{64}$")  # ADR-036: the entry's fingerprint, no key in it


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
    # ADR-036: visible ASCII only, so it fits an Authorization header as it is sent
    api_key: str | None = Field(default=None, max_length=4096, pattern=r"^[!-~]*$")
    input_price: Price = None  # ADR-036: remote entries only; null is not known
    output_price: Price = None

    _text = field_validator("name", "provider_type", "base_url", "model_name", "api_key")(_no_nul)


class AISettings(Body):
    enabled: bool
    remote_content_policy: RemoteContentPolicy
    daily_budget: Budget
    embedding_dimension: Literal[1024]
    output_locale: OutputLocale
    routing: Routing
    providers: list[AIProvider] = Field(max_length=20)
    daily_spent: float = Field(ge=0)  # ADR-036: today (UTC); in flight or of unknown cost counts at its reservation
    daily_spent_unknown: bool


class AISettingsWrite(Body):
    """Replaces the settings as a whole: providers is the complete list of the workspace's model entries."""

    enabled: StrictBool
    remote_content_policy: RemoteContentPolicy
    daily_budget: Budget
    embedding_dimension: Literal[1024]
    output_locale: OutputLocale
    routing: Routing
    providers: list[AIProviderWrite] = Field(max_length=20)


# ---------------------------------------------------------------- personal preferences (R054)

Locale = Literal["zh-CN", "en"]
ResourceType = Literal["project", "article", "website", "document", "note", "image", "secret"]
PreferencePolicy = Literal["disabled", "local_only", "remote_allowed"]


# IANA names and their aliases. available_timezones() leaves out posix/ and right/; some systems still list the local
# links, which name no zone of their own.
ZONES = frozenset(available_timezones()) - {"localtime", "posixrules"}


def _iana_zone(name: str) -> str:
    if name not in ZONES:
        raise ValueError("not an IANA time zone")
    return name


def _whole_number(value: object) -> object:
    """JSON Schema's integer is a whole number however it is written (18, 18.0, 1.8e1); strings and booleans are not."""
    if isinstance(value, bool) or not isinstance(value, int | float):
        raise ValueError("a whole number is required")
    if isinstance(value, float):
        if not value.is_integer():
            raise ValueError("a whole number is required")
        return int(value)
    return value


def _secret_stays_disabled(policies: dict[ResourceType, PreferencePolicy]) -> dict[ResourceType, PreferencePolicy]:
    if policies.get("secret", "disabled") != "disabled":
        raise ValueError("secret is always disabled")
    return policies


TimeZone = Annotated[str, Field(min_length=1, max_length=64), AfterValidator(_iana_zone)]
DefaultPolicies = Annotated[dict[ResourceType, PreferencePolicy], AfterValidator(_secret_stays_disabled)]


class Appearance(Body):
    """Every key is optional; a key not given is not stored, and the interface uses its own default."""

    theme: Literal["system", "light", "dark"] = "system"
    reader_font_size: Annotated[int, Field(ge=14, le=24), BeforeValidator(_whole_number)] = 16
    list_density: Literal["comfortable", "compact"] = "comfortable"


class Preferences(Body):
    locale: Locale
    timezone: str = Field(min_length=1, max_length=64)
    auto_encrypt_weak: Literal["encrypt", "prompt"]
    short_text_enter: Literal["search", "memo"]
    live_search_guard: bool
    ai_output_locale: OutputLocale
    appearance: Appearance
    default_ai_policy: dict[ResourceType, PreferencePolicy]


class PreferencesWrite(Body):
    """A partial write: each field given replaces the stored one, a field not given is kept (at least one is given).

    The defaults below only make the fields optional; what is written is the set of fields the request gave.
    """

    locale: Locale = "zh-CN"
    timezone: TimeZone = "UTC"
    auto_encrypt_weak: Literal["encrypt", "prompt"] = "encrypt"
    short_text_enter: Literal["search", "memo"] = "search"
    live_search_guard: StrictBool = True
    ai_output_locale: OutputLocale = None
    appearance: Appearance = Field(default_factory=Appearance)
    default_ai_policy: DefaultPolicies = Field(default_factory=dict)

    @model_validator(mode="after")
    def _at_least_one(self) -> "PreferencesWrite":
        if not self.model_fields_set:
            raise ValueError("at least one preference")
        return self
