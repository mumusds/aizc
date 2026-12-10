"""Request and response bodies of the served operations, mirroring contracts/openapi.yaml.

tests/contract compares each model with its contract schema (fields, required, lengths, enums), and the API tests
validate every response body against the contract.
"""

import re
from datetime import datetime
from typing import Annotated, Any, Literal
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

from app import links, uploads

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

# ADR-036 point 6: what a probe and its retries may spend, in dollars, read as ADR-030 reads a budget.
MaxCost = Annotated[StrictFloat, Field(ge=0, le=1, allow_inf_nan=False), AfterValidator(_amount)]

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


# OpenAPI's uuid is the hyphenated form; Pydantic alone would also take 32 bare hex digits, braces or a urn: prefix.
UUID_FORM = re.compile(r"[0-9A-Fa-f]{8}-[0-9A-Fa-f]{4}-[0-9A-Fa-f]{4}-[0-9A-Fa-f]{4}-[0-9A-Fa-f]{12}")


def _hyphenated(value: object) -> object:
    if not isinstance(value, str) or not UUID_FORM.fullmatch(value):
        raise ValueError("a hyphenated UUID is required")
    return value


Uuid = Annotated[UUID, BeforeValidator(_hyphenated)]


class Routing(Body):
    generation_public: UUID | None
    generation_private: UUID | None
    embedding: UUID | None
    rerank: UUID | None


class RoutingWrite(Routing):
    """The routing a write names: its ids in OpenAPI's form only, so a malformed one is the body's own 422 (ADR-042)."""

    generation_public: Uuid | None
    generation_private: Uuid | None
    embedding: Uuid | None
    rerank: Uuid | None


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
    retired: bool  # ADR-042: a host entry the instance's host_models no longer offer, judged on its stored address


def _no_nul(value: str | None) -> str | None:
    """PostgreSQL text cannot hold U+0000: refuse it as a field error rather than fail in the database."""
    if value is not None and "\x00" in value:
        raise ValueError("U+0000 is not allowed")
    return value


class AIProviderWrite(Body):
    id: Uuid | None = None  # absent: a new entry; present: an entry of this workspace to replace
    name: str = Field(min_length=1, max_length=100)
    location: Location
    role: ModelRole
    provider_type: str = Field(min_length=1, max_length=50)
    base_url: str = Field(default="", min_length=0, max_length=2000)
    model_name: str = Field(min_length=1, max_length=200)
    connector_id: Uuid | None = None
    enabled: StrictBool  # strict here and below: lax parsing would read "yes" or 1 as true
    # ADR-036: visible ASCII only, so it fits an Authorization header as it is sent
    api_key: str | None = Field(default=None, max_length=4096, pattern=r"^[!-~]*$")
    input_price: Price = None  # ADR-036: remote entries only; null is not known
    output_price: Price = None

    _text = field_validator("name", "provider_type", "base_url", "model_name", "api_key")(_no_nul)


class HostModelShown(Body):
    """One of the instance's host_models, as a workspace may pick it (ADR-042): its addresses are plain http(s) ones,
    which the configuration takes only without user info, query or fragment, so they are shown as they are."""

    base_url: str = Field(min_length=1, max_length=2000)
    provider_type: str = Field(min_length=1, max_length=50)
    role: ModelRole
    model_name: str = Field(min_length=1, max_length=200)


class AISettings(Body):
    # ADR-042: moves on every save; If-Match of setAISettings names it. A decimal string: a JSON number past 2**53 would
    # not come back from a browser as it was sent.
    revision: str = Field(pattern=r"^[1-9][0-9]{0,18}$")
    enabled: bool
    remote_content_policy: RemoteContentPolicy
    daily_budget: Budget
    embedding_dimension: Literal[1024]
    output_locale: OutputLocale
    routing: Routing
    providers: list[AIProvider] = Field(max_length=20)
    daily_spent: float = Field(ge=0)  # ADR-036: today (UTC); in flight or of unknown cost counts at its reservation
    daily_spent_unknown: bool
    daily_spent_unbounded: bool  # ADR-042: a run sent with no ceiling still costs an unknown amount (spend_unknown)
    host_models: list[HostModelShown]  # ADR-042: the instance's, in its order; a host entry matching none is retired


class AISettingsWrite(Body):
    """Replaces the settings as a whole: providers is the complete list of the workspace's model entries."""

    enabled: StrictBool
    remote_content_policy: RemoteContentPolicy
    daily_budget: Budget
    embedding_dimension: Literal[1024]
    output_locale: OutputLocale
    routing: RoutingWrite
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


# searchKnowledge (docs/07, docs/13). A filter that is not given restricts nothing; the defaults below only make the
# fields optional (the contract has no null for them), and the search reads which fields the request set.
NOT_GIVEN: Any = None  # the default of an optional field the contract does not let be null
LibraryState = Literal["saved", "discovered", "archived"]
Subtype = Literal["memo", "snippet", "bookmark", "video"]
Limit = Annotated[int, Field(ge=1, le=100), BeforeValidator(_whole_number)]


def _saved_only() -> list[LibraryState]:
    return ["saved"]  # deleted is never searched; discovered and archived only when asked for (docs/13 §3)


# OpenAPI's date-time is RFC 3339's: a string with a time zone (Pydantic alone would also take a number, Unix time).
# It stays the string the caller sent, so it is echoed as sent; the search compares with moment_bound's instant.
RFC3339 = re.compile(
    r"([0-9]{4}-[0-9]{2}-[0-9]{2}[Tt][0-9]{2}:[0-9]{2}:[0-9]{2})(\.[0-9]+)?([Zz]|[+-](?:[01][0-9]|2[0-3]):[0-5][0-9])"
)


# The UTC days that ended with a leap second (IERS); there has been none since.
LEAP_SECOND_DAYS = frozenset(
    {
        "1972-06-30", "1972-12-31", "1973-12-31", "1974-12-31", "1975-12-31", "1976-12-31", "1977-12-31",
        "1978-12-31", "1979-12-31", "1981-06-30", "1982-06-30", "1983-06-30", "1985-06-30", "1987-12-31",
        "1989-12-31", "1990-12-31", "1992-06-30", "1993-06-30", "1994-06-30", "1995-12-31", "1997-06-30",
        "1998-12-31", "2005-12-31", "2008-12-31", "2012-06-30", "2015-06-30", "2016-12-31",
    }
)  # fmt: skip


def _days_from_civil(year: int, month: int, day: int) -> int:
    """Days from 1970-01-01 to a date of the proleptic Gregorian calendar, any year (0000 included, as RFC 3339's
    grammar allows; Python's dates start at 0001)."""
    year -= month <= 2
    era, of_era = divmod(year, 400)
    of_year = (153 * (month + (-3 if month > 2 else 9)) + 2) // 5 + day - 1
    return era * 146097 + of_era * 365 + of_era // 4 - of_era // 100 + of_year - 719468


def _civil_from_days(days: int) -> tuple[int, int, int]:
    """The date that many days from 1970-01-01, any year (the inverse of _days_from_civil)."""
    era, of_era = divmod(days + 719468, 146097)
    year_of_era = (of_era - of_era // 1460 + of_era // 36524 - of_era // 146096) // 365
    of_year = of_era - (365 * year_of_era + year_of_era // 4 - year_of_era // 100)
    shifted = (5 * of_year + 2) // 153
    month = shifted + (3 if shifted < 10 else -9)
    return year_of_era + era * 400 + (month <= 2), month, of_year - (153 * shifted + 2) // 5 + 1


def _month_days(year: int, month: int) -> int:
    leap = year % 4 == 0 and (year % 100 != 0 or year % 400 == 0)
    return 29 if month == 2 and leap else (30 if month in (4, 6, 9, 11) else 28 if month == 2 else 31)


def moment_bound(value: str) -> tuple[str, bool]:
    """The instant to the microsecond PostgreSQL keeps, in UTC, as PostgreSQL reads it (a year before 1 is written
    BC, one past 9999 in five digits: every RFC 3339 date-time, year 0000 and offsets past either end included), and
    whether the value goes on past it (12:00:00.0000001): then a bound lies just after that microsecond, which the
    search compares accordingly, as at full precision."""
    found = RFC3339.fullmatch(value)
    if not found:
        raise ValueError("an RFC 3339 date-time is required")
    base, fraction, zone = found.groups()
    year, month, day = int(base[0:4]), int(base[5:7]), int(base[8:10])
    hour, minute, second = int(base[11:13]), int(base[14:16]), int(base[17:19])
    if not (1 <= month <= 12 and 1 <= day <= _month_days(year, month) and hour <= 23 and minute <= 59 and second <= 60):
        raise ValueError("no such date-time")
    offset = 0 if zone in "Zz" else (-1 if zone[0] == "-" else 1) * (int(zone[1:3]) * 3600 + int(zone[4:6]) * 60)
    digits = (fraction or ".")[1:]
    micro, past = int((digits + "000000")[:6]), bool(digits[6:].strip("0"))
    seconds = _days_from_civil(year, month, day) * 86400 + hour * 3600 + minute * 60 + second - offset
    days, of_day = divmod(seconds, 86400)
    if second == 60:
        # A leap second lies after the last microsecond of 23:59:59 UTC and before the next day: whatever its fraction,
        # a bound there sits just past that microsecond. Only the leap seconds there were.
        days, of_day = divmod(days * 86400 + of_day - 1, 86400)
        leap_year, leap_month, leap_day = _civil_from_days(days)
        if of_day != 86399 or f"{leap_year:04d}-{leap_month:02d}-{leap_day:02d}" not in LEAP_SECOND_DAYS:
            raise ValueError("no leap second then")
        micro, past = 999_999, True
    year, month, day = _civil_from_days(days)
    hours, rest = divmod(of_day, 3600)
    era = f"{year:04d}" if year > 0 else f"{1 - year:04d}"  # PostgreSQL has no year 0: the year before 1 is 1 BC
    moment = f"{era}-{month:02d}-{day:02d} {hours:02d}:{rest // 60:02d}:{rest % 60:02d}.{micro:06d}+00"
    return moment + ("" if year > 0 else " BC"), past


def _rfc3339(value: str) -> str:
    moment_bound(value)  # well formed, and a moment that exists
    return value


DateTime = Annotated[str, Field(json_schema_extra={"format": "date-time"}), AfterValidator(_rfc3339)]


class SearchFilters(Body):
    library_states: list[LibraryState] = Field(default_factory=_saved_only, min_length=1, max_length=3)
    types: list[ResourceType] = Field(default=NOT_GIVEN, max_length=7)
    tag_ids: list[Uuid] = Field(default=NOT_GIVEN, max_length=20)
    category_ids: list[Uuid] = Field(default=NOT_GIVEN, max_length=10)
    created_after: DateTime = Field(default=NOT_GIVEN)
    created_before: DateTime = Field(default=NOT_GIVEN)
    subtypes: list[Subtype] = Field(default=NOT_GIVEN, max_length=4)
    read_later: Literal["pending", "done"] = Field(default=NOT_GIVEN)
    languages: list[Annotated[str, Field(min_length=2, max_length=35)]] = Field(default=NOT_GIVEN, max_length=5)
    domains: list[Annotated[str, Field(min_length=1, max_length=253)]] = Field(default=NOT_GIVEN, max_length=20)


class SearchRequest(Body):
    query: str = Field(min_length=1, max_length=4000)
    filters: SearchFilters = Field(default_factory=SearchFilters)
    mode: Literal["keyword", "hybrid"] = "hybrid"
    answer: StrictBool = False
    answer_sources: Literal["all", "remote_allowed_only"] = "all"
    limit: Limit = 10
    cursor: Annotated[str, Field(max_length=4000)] | None = None
    scope: Literal["all", "urls"] = "all"
    sort: Literal["relevance", "created_desc", "stars_desc"] = "relevance"
    locale: Locale = Field(default=NOT_GIVEN)


SubtypeOrNone = Annotated[
    Literal["memo", "snippet", "bookmark", "video", None], Field(json_schema_extra={"type": ["string", "null"]})
]


class SearchHit(Body):
    resource_id: UUID
    resource_type: ResourceType
    title: str
    original_url: Annotated[str, Field(json_schema_extra={"format": "uri"})] | None
    snippet: str
    content_version_id: UUID | None
    block_ids: list[str]
    rank_score: float
    match_reasons: list[str]
    resource_subtype: SubtypeOrNone
    is_encrypted: bool


class Citation(Body):
    resource_id: UUID
    version_id: UUID
    block_id: str
    quote: str = Field(min_length=1, max_length=2000)
    display_label: str


class SearchAnswer(Body):
    """answered has a citation at least; no_evidence and vault_only have none (the contract's if/then/else)."""

    status: Literal["answered", "no_evidence", "vault_only"]
    text: str
    citations: list[Citation]

    @model_validator(mode="after")
    def _citations_follow_status(self) -> "SearchAnswer":
        if (self.status == "answered") != bool(self.citations):
            raise ValueError("answered needs a citation; no_evidence and vault_only take none")
        return self


class QueryInterpretation(Body):
    explanation: str
    filters: SearchFilters


class SearchResponse(Body):
    query: str
    results: list[SearchHit]
    query_interpretation: QueryInterpretation
    answer: SearchAnswer | None
    degraded_reasons: list[str]
    next_cursor: str | None


# ---------------------------------------------------------------- saving (createIngestion, getIngestion; R001)


def _absolute_uri(value: str | None) -> str | None:
    """OpenAPI's format: uri, an absolute URI by RFC 3986's grammar (app.links.absolute_uri; R2-08, R3-09)."""
    if value is not None and not links.absolute_uri(value):
        raise ValueError("an absolute URI is required")
    return value


INPUT_TEXT_MAX = 2 * 1024 * 1024  # IngestionRequest.input_text's maxLength, in characters: 2 MiB (docs/09 section 5)
SUBTYPE_OF = {"memo": "note", "snippet": "note", "bookmark": "website", "video": "website"}


class Hints(Body):
    tags: list[Annotated[str, Field(min_length=1, max_length=80), AfterValidator(_no_nul)]] = Field(
        default_factory=list, max_length=20
    )
    note: str | None = Field(default=None, max_length=20000)

    _text = field_validator("note")(_no_nul)  # jsonb cannot hold U+0000 (R2-09)
    category_ids: list[Uuid] = Field(default_factory=list, max_length=10)
    type_hint: Literal["project", "article", "website", "document", "note", "image"] = Field(default=NOT_GIVEN)
    subtype: Literal["memo", "snippet", "bookmark", "video"] = Field(default=NOT_GIVEN)


class IngestionOptions(Body):
    discovery_policy: Literal["suggest", "save", "none"] = "suggest"
    archive_policy: Literal["clean_and_raw", "link_only"] = "clean_and_raw"
    ai_policy: Literal["inherit", "disabled", "local_only", "remote_allowed"] = "inherit"
    read_later: StrictBool = False
    link_extract: Literal["none", "any", "github"] = "none"
    fetch_content: StrictBool = True


class GeneratedContent(Body):
    title: str = Field(min_length=1, max_length=500)
    markdown: str = Field(min_length=1, max_length=1_500_000)
    producer: str | None = Field(default=None, max_length=200)
    source_resource_ids: list[Uuid] = Field(default_factory=list, max_length=100)

    _text = field_validator("title", "markdown", "producer")(_no_nul)  # the contract's pattern (ADR-039)


class IngestionRequest(Body):
    """The contract's anyOf and allOf as a check after the fields: something to save (text that is not empty, at least
    one asset, or generated content), and generated content only as ai_generated. The rest of the condition on
    generated content (one article: nothing that splits it, keeps only its address or names another type, no assets)
    is the route's, which names each field at fault (app.api.ingestions; ADR-039)."""

    input_text: str = Field(default=NOT_GIVEN, max_length=INPUT_TEXT_MAX)
    asset_ids: list[Uuid] = Field(default=NOT_GIVEN, max_length=20)
    source_kind: Literal["manual", "extension", "api", "import", "ai_generated"]
    source_url: Annotated[str | None, AfterValidator(_absolute_uri)] = Field(
        default=None, json_schema_extra={"format": "uri"}
    )
    hints: Hints = Field(default_factory=Hints)
    options: IngestionOptions = Field(default_factory=IngestionOptions)
    generated_content: GeneratedContent = Field(default=NOT_GIVEN)
    command: Literal[
        "open_source", "web", "document", "memo", "remind", "later", "encrypt", "import", "search", "ask", "urls",
        "top", "recent", "discover", "review",
    ] = Field(default=NOT_GIVEN)  # fmt: skip
    client: Literal["web", "extension", "cli", "api", "mcp"] = Field(default=NOT_GIVEN)

    _text = field_validator("input_text")(_no_nul)

    @model_validator(mode="after")
    def _something_to_save(self) -> "IngestionRequest":
        given = self.model_fields_set
        if not (("input_text" in given and self.input_text) or ("asset_ids" in given and self.asset_ids)) and (
            "generated_content" not in given
        ):
            raise ValueError("input_text, asset_ids or generated_content is required")
        if "generated_content" in given and self.source_kind != "ai_generated":
            raise ValueError("generated_content comes as source_kind ai_generated")
        return self


class IngestionReceipt(Body):
    ingestion_id: UUID
    job_id: UUID
    status: Literal["accepted"]
    status_url: str


class IngestionItem(Body):
    id: UUID
    status: Literal["queued", "processing", "succeeded", "duplicate", "needs_action", "failed", "cancelled"]
    resource_id: UUID | None
    warnings: list[str]
    # The contract writes this as type [string, null] with null among the enum values (as OutputLocale).
    # The type and subtype of the item's resource: the resource's once made, before that the worker's own (ADR-037).
    resource_type: Annotated[
        Literal["project", "article", "website", "document", "note", "image", "secret", None],
        Field(json_schema_extra={"type": ["string", "null"]}),
    ]
    resource_subtype: Annotated[
        Literal["memo", "snippet", "bookmark", "video", None], Field(json_schema_extra={"type": ["string", "null"]})
    ]
    title: Annotated[str | None, Field(min_length=1, max_length=500)]  # browser sessions only (ADR-037)
    link: str | None  # its link as written in the input (ADR-082): None for text, and for a token
    # its resource's user tags (ADR-044): None before it has a resource, and for a token
    tags: list[Annotated[str, Field(min_length=1, max_length=80)]] | None

    @model_validator(mode="after")
    def _no_tags_before_a_resource(self) -> "IngestionItem":
        if self.resource_id is None and self.tags is not None:  # the contract's if/then (ADR-044 point 2)
            raise ValueError("an item without a resource has no tags")
        return self


class IngestionPreviewItem(Body):
    """An item a save would make now (ADR-082): repeated when an earlier item of the request has its link's identity;
    else existing when the identity has a resource in the workspace; else new. The resource it would be merged into,
    and that resource's type, subtype and title; else the worker's own, as an item shows them before it is made."""

    status: Literal["new", "existing", "repeated"]
    resource_id: UUID | None
    resource_type: Annotated[
        Literal["project", "article", "website", "document", "note", "image", "secret", None],
        Field(json_schema_extra={"type": ["string", "null"]}),
    ]
    resource_subtype: Annotated[
        Literal["memo", "snippet", "bookmark", "video", None], Field(json_schema_extra={"type": ["string", "null"]})
    ]
    title: Annotated[str | None, Field(min_length=1, max_length=500)]  # browser sessions only, as IngestionItem's

    @model_validator(mode="after")
    def _resource_as_its_status_says(self) -> "IngestionPreviewItem":
        if (self.status == "new" and self.resource_id is not None) or (
            self.status == "existing" and self.resource_id is None
        ):
            raise ValueError("a new item has no resource, an existing one has one")  # the contract's if/then
        return self


class IngestionPreview(Body):
    items: list[IngestionPreviewItem] = Field(max_length=200)


class IngestionStatus(Body):
    id: UUID
    status: Literal["accepted", "processing", "completed", "partial", "failed", "cancelled"]
    items: list[IngestionItem]
    total: int = Field(ge=0)


# ---------------------------------------------------------------- jobs (getJob, retryJob; R019, ADR-040)


class Job(Body):
    id: UUID
    state: Literal["queued", "running", "retry_wait", "succeeded", "failed", "cancelled", "blocked"]
    stage: str
    attempt: int = Field(ge=0)
    max_attempts: int = Field(ge=1)
    error_code: str | None
    updated_at: datetime


def _json_true(value: object) -> object:
    """JSON Schema's const: true is the JSON literal true; lax parsing would also read 1 and 1.0 as it."""
    if value is not True:
        raise ValueError("true is required")
    return value


class TestProviderRequest(Body):
    """testAIProvider's body (ADR-036 point 6)."""

    __test__ = False  # not a pytest test class, whatever imports it

    allow_billable: Annotated[Literal[True], BeforeValidator(_json_true)]
    max_cost: MaxCost
    provider_id: Uuid
    provider_version: str = Field(pattern=r"^[0-9a-f]{64}$")


class JobReceipt(Body):
    job_id: UUID
    status_url: str


class RefreshRequest(Body):
    target: Literal["metadata", "content", "ai", "index"]


class AnnotationWrite(Body):
    """An annotation's anchor, note and colour as written (T027, ADR-078), and as read back under `anchor`."""

    version_id: Uuid
    block_id: str
    quote: str = Field(max_length=20000)
    prefix: str = Field("", max_length=1000)
    suffix: str = Field("", max_length=1000)
    note: str = Field(max_length=20000)
    color: Literal["yellow", "green", "blue", "pink", "none"] = "yellow"


class Annotation(Body):
    id: UUID
    resource_id: UUID
    anchor: AnnotationWrite
    anchor_state: Literal["exact", "relocated", "needs_action"]
    revision: int = Field(ge=1)


class Annotations(Body):
    items: list[Annotation]


class VersionInfo(Body):
    id: UUID
    created_at: AwareDatetime
    parser_version: str
    content_hash: str
    is_current: bool


class Versions(Body):
    items: list[VersionInfo]


class Asset(Body):
    """An uploaded file (uploadAsset, ADR-083 point 1): staged until a save takes it."""

    id: UUID
    size_bytes: Annotated[int, Field(ge=0, le=uploads.FILE_MAX_BYTES)]
    media_type: str
    purpose: Literal["upload", "capture"]  # what uploadAsset takes, all the contract lists (R5-05, ADR-084)
