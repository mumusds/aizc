"""listResources (docs/07 section 2, ADR-081 point 4): a workspace's resources, filtered and sorted, a page at a time.
R004's, served by T039 (R039's links page lists with it) ahead of T004, which uses it as it is.

A session, or an access token with resource:read, lists the resources of its own workspace; each item is the Resource
getResource gives (resource.COLUMNS). The filters, each as the contract names it:
- type, subtype: equal;
- library_state: equal, `saved` when not given;
- tag: the resource has the tag, whoever gave it; category: the resource is in it;
- read_later: `pending`, put in Later and not done (read_later_at set, read_later_done_at not); `done`, both set;
- domain: the host of its original link is the domain or under it, as search's filters.domains (search.HOST: lower
  case, the root's dot dropped, on both sides); only a link a response may show (search.linked), and a secret's none.
The sorts: created_desc (the default), updated_desc, read_later_desc (one never put in Later last), stars_desc (its
GitHub repository's last sample, none last); a tie goes by id, newest first, so pages neither repeat nor skip one.

A page holds `limit` items (30 when not given, at most 100). next_cursor, opaque, holds the sort and the last item's
sort values and id; null on the last page. A cursor that cannot be read, or one given for another sort, is 422
invalid_request (details.fields ["cursor"]), as searchKnowledge's. Not cached on the way (private, as getResource).
"""

import base64
import json
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from typing import Annotated, Any, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Response
from sqlalchemy import TextClause, text

from app.api import resource, schemas
from app.api.search import HOST, linked
from app.auth import AuthContext, authenticated_transaction, policy
from app.errors import ApiError

router = APIRouter()

LIST = policy("listResources", scopes=("resource:read",))
Sort = Literal["created_desc", "stars_desc", "updated_desc", "read_later_desc"]


@dataclass(frozen=True)
class Key:
    """A sort key: its expression (never null, descending), its type in SQL, and how a cursor writes and reads it."""

    expression: str
    sql_type: str
    write: Callable[[Any], Any]
    read: Callable[[Any], Any]


def _moment(value: Any) -> datetime:
    if not isinstance(value, str):
        raise ValueError("not a string")
    moment = datetime.fromisoformat(value)
    if moment.tzinfo is None:
        raise ValueError("no time zone")
    return moment


def _whole(low: int, high: int) -> Callable[[Any], int]:
    def read(value: Any) -> int:
        if isinstance(value, bool) or not isinstance(value, int) or not low <= value <= high:
            raise ValueError("not a whole number in range")
        return value

    return read


def _uuid(value: Any) -> UUID:
    if not isinstance(value, str):
        raise ValueError("not a string")
    return UUID(value)


def _moment_key(expression: str) -> Key:
    return Key(expression, "timestamptz", lambda value: value.isoformat(), _moment)


ID = Key("r.id", "uuid", str, _uuid)
SORTS: dict[str, tuple[Key, ...]] = {
    "created_desc": (_moment_key("r.created_at"), ID),
    "updated_desc": (_moment_key("r.updated_at"), ID),
    # put in Later first, the latest first; then the rest (their time a constant, so the id alone orders them)
    "read_later_desc": (
        Key("(r.read_later_at IS NOT NULL)::int", "int", int, _whole(0, 1)),
        _moment_key("COALESCE(r.read_later_at, 'epoch'::timestamptz)"),
        ID,
    ),
    # stars are never negative (github_repositories' CHECK): -1 is none, after every sample
    "stars_desc": (Key("COALESCE(g.stars, -1)", "bigint", int, _whole(-1, 2**63 - 1)), ID),
}


class ResourceList(schemas.Body):
    """The contract's ResourceList."""

    items: list[resource.Resource]
    next_cursor: str | None


def _filters(
    kind: str | None,
    subtype: str | None,
    tag: UUID | None,
    category: UUID | None,
    read_later: str | None,
    domain: str | None,
) -> tuple[list[str], dict[str, Any]]:
    """The conditions the filters given add, and their bound parameters: what the caller sent is never put in."""
    conditions: list[str] = []
    params: dict[str, Any] = {}
    if kind is not None:
        conditions.append("r.type = :type")
        params["type"] = kind
    if subtype is not None:
        conditions.append("r.subtype = :subtype")
        params["subtype"] = subtype
    if tag is not None:
        conditions.append(
            "EXISTS (SELECT 1 FROM resource_tags a WHERE a.workspace_id = r.workspace_id AND a.resource_id = r.id"
            " AND a.tag_id = :tag)"
        )
        params["tag"] = tag
    if category is not None:
        conditions.append(
            "EXISTS (SELECT 1 FROM resource_categories a WHERE a.workspace_id = r.workspace_id"
            " AND a.resource_id = r.id AND a.category_id = :category)"
        )
        params["category"] = category
    if read_later == "pending":
        conditions.append("r.read_later_at IS NOT NULL AND r.read_later_done_at IS NULL")
    elif read_later == "done":
        conditions.append("r.read_later_at IS NOT NULL AND r.read_later_done_at IS NOT NULL")
    if domain is not None:
        # a domain matches its host and the hosts under it: github.com matches www.github.com
        conditions.append(
            f"r.type <> 'secret' AND {linked('r.original_url')}"  # constants only
            f" AND ({HOST} = :domain OR right({HOST}, length(:domain) + 1) = '.' || :domain)"
        )
        params["domain"] = domain.lower().strip(".")
    return conditions, params


def _statement(keys: tuple[Key, ...], conditions: list[str], after: bool) -> TextClause:
    """The page's rows, with their sort values (k0, k1, ...), one more than the page to tell whether another follows."""
    where = ["r.workspace_id = :ws", "r.library_state = :state", *conditions]
    if after:  # every key descends and is never null: the rows after the cursor's are smaller in one comparison
        values = ", ".join(f"CAST(:after{i} AS {key.sql_type})" for i, key in enumerate(keys))
        where.append(f"({', '.join(key.expression for key in keys)}) < ({values})")
    sorted_by = ", ".join(f"{key.expression} DESC" for key in keys)
    values = ", ".join(f"{key.expression} AS k{i}" for i, key in enumerate(keys))
    return text(
        f"SELECT {resource.COLUMNS}, {values} {resource.FROM}"  # constants only; values are bound
        f" WHERE {' AND '.join(where)} ORDER BY {sorted_by} LIMIT :limit"
    )


def _cursor(sort: str, keys: tuple[Key, ...], row: dict[str, Any]) -> str:
    content = {"s": sort, "k": [key.write(row[f"k{i}"]) for i, key in enumerate(keys)]}
    return base64.urlsafe_b64encode(json.dumps(content, separators=(",", ":")).encode("ascii")).decode("ascii")


def _after(cursor: str, sort: str, keys: tuple[Key, ...]) -> dict[str, Any]:
    """The cursor's row, as bound parameters: refused unless it can be read and was given for this sort."""
    try:
        content = json.loads(base64.urlsafe_b64decode(cursor.encode("ascii")))
        values = content["k"]
        if content["s"] != sort or not isinstance(values, list):
            raise ValueError("not this sort's cursor")
        # strict: as many values as the sort has keys, or ValueError
        return {f"after{i}": key.read(value) for i, (key, value) in enumerate(zip(keys, values, strict=True))}
    except (ValueError, TypeError, KeyError, UnicodeError, OverflowError, RecursionError):
        raise ApiError("invalid_request", details={"fields": ["cursor"]}) from None


@router.get("/api/v1/resources", operation_id="listResources")
def list_resources(
    ctx: Annotated[AuthContext, Depends(authenticated_transaction(LIST), scope="function")],
    response: Response,
    kind: Annotated[schemas.ResourceType | None, Query(alias="type")] = None,
    library_state: Annotated[Literal["saved", "discovered", "archived", "deleted"], Query()] = "saved",
    sort: Annotated[Sort, Query()] = "created_desc",
    cursor: Annotated[str | None, Query()] = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 30,
    tag: Annotated[schemas.Uuid | None, Query()] = None,
    category: Annotated[schemas.Uuid | None, Query()] = None,
    subtype: Annotated[Literal["memo", "snippet", "bookmark", "video"] | None, Query()] = None,
    read_later: Annotated[Literal["pending", "done"] | None, Query()] = None,
    domain: Annotated[str | None, Query(min_length=1, max_length=253)] = None,
) -> ResourceList:
    keys = SORTS[sort]
    after = _after(cursor, sort, keys) if cursor is not None else {}
    if domain is not None and "\x00" in domain:  # no link's host holds it (and PostgreSQL's text cannot)
        response.headers.update(resource.HEADERS)
        return ResourceList(items=[], next_cursor=None)
    conditions, params = _filters(kind, subtype, tag, category, read_later, domain)
    bound = {"ws": ctx.principal.workspace_id, "state": library_state, "limit": limit + 1, **params, **after}
    rows = [row._asdict() for row in ctx.conn.execute(_statement(keys, conditions, bool(after)), bound)]
    more = len(rows) > limit
    page = rows[:limit]
    response.headers.update(resource.HEADERS)
    items = [resource.Resource.model_validate({k: v for k, v in row.items() if not _sort_value(k)}) for row in page]
    return ResourceList(items=items, next_cursor=_cursor(sort, keys, page[-1]) if more else None)


def _sort_value(column: str) -> bool:
    """Whether a column is one of the sort values the statement adds (k0, k1, ...), not a field of the Resource."""
    return column[:1] == "k" and column[1:].isdigit()
