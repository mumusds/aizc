"""searchKnowledge, keyword mode (R037; docs/13 §3): M1's minimal search, as ADR-023 assigns it to T037.

Permission comes first: only the caller's workspace (also enforced by row security), never a deleted resource, and only
the library states asked for (saved by default). Then every word of the query must appear, case aside, in the title or
in the raw input the resource was saved from (resource_sources.raw_input); with scope=urls, only among resources with
a link, in the title, the link or the user's note instead. A secret is found by its title (its label) alone: its
snippet stays empty and its link is not shown. No model is asked. T012 widens the keyword search, T013 adds hybrid
search and T014 answers; until then hybrid runs as keyword and an answer is not given, each said in degraded_reasons.

The sources are read once per search, all of the workspace's in one pass, and only the page's snippets are cut. Pages
go by the sort keys of the last result shown (docs/07: what is saved or deleted meanwhile neither repeats nor skips a
result), in a cursor bound to the query, filters, scope, sort and caller, which expires after CURSOR_TTL. The cursor
is not signed: the configuration holds no key for it, and a forged one finds nothing the caller could not.
"""

import base64
import hashlib
import json
import re
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, Depends
from sqlalchemy import text

from app.api import schemas
from app.auth import AuthContext, Principal, authenticated_transaction, policy
from app.commands import SPACE
from app.errors import ApiError

router = APIRouter()

SEARCH = policy("searchKnowledge", scopes=("search:read",))

HYBRID_UNAVAILABLE = "hybrid_unavailable"  # mode=hybrid ran as keyword: semantic search comes with T013
ANSWER_UNAVAILABLE = "answer_unavailable"  # answer=true: answers come with T014
SNIPPET_CHARS = 160
SNIPPET_LEAD = 40  # characters of the snippet before the first word found
CURSOR_TTL = 15 * 60  # seconds a cursor serves (docs/07: a short time)
TITLE_WEIGHT = 2  # a word in the title counts twice what it does elsewhere (docs/13 §2)
HOST = r"lower(substring(r.original_url from '^[A-Za-z][A-Za-z0-9+.-]*://(?:[^/?#@]*@)?(\[[^]]*\]|[^/?#:]*)'))"

# The words, numbered, lower-cased in the database as the texts are. Only fixed expressions go into the statements;
# what the caller sent is always a bound parameter.
WORDS = "SELECT lower(w.word) AS word, w.i FROM unnest(CAST(:words AS text[])) WITH ORDINALITY w(word, i)"
# Each resource whose saved raw input holds a word, with the words it holds: one pass over the workspace's sources.
SOURCED = """SELECT s.resource_id, array_agg(DISTINCT words.i) AS found
             FROM resource_sources s JOIN words ON strpos(lower(s.raw_input), words.word) > 0
             WHERE s.workspace_id = :ws GROUP BY s.resource_id"""


def _found_in(column: str) -> str:
    """The numbers of the words a column of r holds (none for a secret's)."""
    return (
        f"CASE WHEN r.type = 'secret' THEN '{{}}'::bigint[] ELSE ARRAY(SELECT words.i FROM words"  # noqa: S608
        f" WHERE strpos(lower(coalesce({column}, '')), words.word) > 0) END"
    )


# Where words are looked for besides the title, by scope: each place's found words.
FIELDS = {
    "all": {"raw_input": "CASE WHEN r.type = 'secret' THEN '{}'::bigint[] ELSE coalesce(src.found, '{}') END"},
    "urls": {"original_url": _found_in("r.original_url"), "user_note": _found_in("r.user_note")},
}


@dataclass(frozen=True)
class Key:
    """A sort key: its expression over the ranked rows, its type in SQL, and how a cursor writes and reads it."""

    expression: str
    sql_type: str
    write: Callable[[Any], Any] = lambda value: value
    read: Callable[[Any], Any] = lambda value: value


def _number(value: Any) -> float:
    if isinstance(value, bool) or not isinstance(value, int | float):
        raise ValueError("not a number")
    return float(value)


def _whole(value: Any) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValueError("not a whole number")
    return value


def _string(value: Any) -> str:
    if not isinstance(value, str):
        raise ValueError("not a string")
    return value


CREATED = Key(
    "created_at", "timestamptz", lambda value: value.isoformat(), lambda v: datetime.fromisoformat(_string(v))
)
ID = Key("id", "uuid", str, lambda value: UUID(_string(value)))
# Every key descends and is never null, so a page goes on after the last row by one row comparison.
SORTS = {
    "relevance": (Key("rank_score", "float8", read=_number), CREATED, ID),
    "created_desc": (CREATED, ID),
    # Every project first, ranked by its stars (a project not yet sampled after those that were), then everything
    # else, newest first (docs/13 §3).
    "stars_desc": (Key("project", "int", read=_whole), Key("stars", "bigint", read=_whole), CREATED, ID),
}


def words(query: str) -> list[str]:
    """The query's words: split at space (one set with the command bar's), each once."""
    return list(dict.fromkeys(w for w in re.split(f"[{SPACE}]+", query) if w))


def _filters(given: schemas.SearchFilters) -> tuple[list[str], dict[str, Any]]:
    """The filters as conditions on r, each with its bound parameters; a filter not given restricts nothing."""
    f = given.model_fields_set
    conditions = ["r.library_state = ANY(CAST(:library_states AS text[]))"]
    params: dict[str, Any] = {"library_states": given.library_states}
    if "types" in f and given.types:
        conditions.append("r.type = ANY(CAST(:types AS text[]))")
        params["types"] = given.types
    if "subtypes" in f and given.subtypes:
        conditions.append("r.subtype = ANY(CAST(:subtypes AS text[]))")
        params["subtypes"] = given.subtypes
    if "tag_ids" in f and given.tag_ids:
        conditions.append(
            "EXISTS (SELECT 1 FROM resource_tags t WHERE t.workspace_id = r.workspace_id AND t.resource_id = r.id"
            " AND t.tag_id = ANY(CAST(:tag_ids AS uuid[])))"
        )
        params["tag_ids"] = given.tag_ids
    if "category_ids" in f and given.category_ids:
        conditions.append(
            "EXISTS (SELECT 1 FROM resource_categories c WHERE c.workspace_id = r.workspace_id"
            " AND c.resource_id = r.id AND c.category_id = ANY(CAST(:category_ids AS uuid[])))"
        )
        params["category_ids"] = given.category_ids
    if "created_after" in f:
        conditions.append("r.created_at >= :created_after")
        params["created_after"] = given.created_after
    if "created_before" in f:
        conditions.append("r.created_at < :created_before")
        params["created_before"] = given.created_before
    if "read_later" in f:
        conditions.append(
            "r.read_later_at IS NOT NULL AND r.read_later_done_at IS NULL"
            if given.read_later == "pending"
            else "r.read_later_done_at IS NOT NULL"
        )
    if "languages" in f and given.languages:
        # A language matches itself and its regional forms: zh matches zh and zh-CN.
        conditions.append(
            "EXISTS (SELECT 1 FROM unnest(CAST(:languages AS text[])) l(tag) WHERE lower(r.content_language) = l.tag"
            " OR left(lower(r.content_language), length(l.tag) + 1) = l.tag || '-')"
        )
        params["languages"] = [language.lower() for language in given.languages if "\x00" not in language]
    if "domains" in f and given.domains:
        # A domain matches its host and the hosts under it: github.com matches www.github.com.
        conditions.append(
            f"EXISTS (SELECT 1 FROM unnest(CAST(:domains AS text[])) d(name) WHERE {HOST} = d.name"  # noqa: S608  # HOST is a constant
            f" OR right({HOST}, length(d.name) + 1) = '.' || d.name)"
        )
        params["domains"] = [domain.lower().strip(".") for domain in given.domains if "\x00" not in domain]
    return conditions, params


def _statement(scope: str, sort: str, conditions: list[str], after: bool) -> Any:
    """The page: the permitted resources holding every word, ranked, after the cursor's row if there is one."""
    fields = FIELDS[scope]
    found = ", ".join(f"{expression} AS {name}_found" for name, expression in fields.items())
    hits = ", ".join(f"cardinality({name}_found) AS {name}_hits" for name in fields)
    every = " || ".join(["title_found", *(f"{name}_found" for name in fields)])
    weight = f"{TITLE_WEIGHT} * cardinality(title_found) + " + " + ".join(f"cardinality({n}_found)" for n in fields)
    keys = SORTS[sort]
    page = ""
    if after:
        row = ", ".join(f"CAST(:after{i} AS {key.sql_type})" for i, key in enumerate(keys))
        page = f"WHERE ({', '.join(key.expression for key in keys)}) < ({row})"
    sourced = f", sourced AS ({SOURCED})" if scope == "all" else ""
    joined = "LEFT JOIN sourced src ON src.resource_id = r.id" if scope == "all" else ""
    return text(
        f"""WITH words AS ({WORDS}){sourced},
            permitted AS (
              SELECT r.id, r.type, r.subtype, r.title, r.current_version_id, r.created_at,
                     CASE WHEN r.type = 'secret' THEN NULL ELSE r.original_url END AS original_url,
                     (r.type = 'project')::int AS project, coalesce(g.stars, -1) AS stars,
                     ARRAY(SELECT words.i FROM words WHERE strpos(lower(r.title), words.word) > 0) AS title_found,
                     {found}
              FROM resources r
              LEFT JOIN github_repositories g ON g.workspace_id = r.workspace_id AND g.resource_id = r.id
              {joined}
              WHERE r.workspace_id = :ws AND r.deleted_at IS NULL AND r.library_state <> 'deleted'
                AND {" AND ".join(conditions)}
            ),
            ranked AS (
              SELECT *, cardinality(title_found) AS title_hits, {hits},
                     ({weight})::float8 / (:count * ({TITLE_WEIGHT} + {len(fields)})) AS rank_score
              FROM permitted
              WHERE (SELECT count(DISTINCT i) FROM unnest({every}) i) = :count
            )
            SELECT * FROM ranked {page}
            ORDER BY {", ".join(f"{key.expression} DESC" for key in keys)}
            LIMIT :limit"""  # noqa: S608  # only the constants above are put in
    )


# The page's snippets, cut in the database. For scope all: each resource's first source holding a word (in the order
# saved), around its first word, or else its first source's start; one pass over the workspace's sources.
SOURCE_WINDOWS = text(
    f"""SELECT DISTINCT ON (s.resource_id) s.resource_id AS id, h.at IS NOT NULL AS found,
               substring(s.raw_input from greatest(coalesce(h.at, 1) - {SNIPPET_LEAD}, 1) for {SNIPPET_CHARS})
                 AS excerpt
        FROM resource_sources s
        CROSS JOIN LATERAL (
          SELECT min(p.at) AS at
          FROM unnest(CAST(:words AS text[])) w(word),
               LATERAL (SELECT strpos(lower(s.raw_input), lower(w.word)) AS at) p
          WHERE p.at > 0
        ) h
        WHERE s.workspace_id = :ws AND s.resource_id = ANY(CAST(:ids AS uuid[]))
        ORDER BY s.resource_id, h.at IS NOT NULL DESC, s.captured_at, s.id"""  # noqa: S608  # constants only
)


def _field_window(column: str, name: str) -> str:
    at = (
        f"(SELECT min(strpos(lower(coalesce({column}, '')), lower(w.word))) FROM unnest(CAST(:words AS text[])) w(word)"  # noqa: S608
        f" WHERE strpos(lower(coalesce({column}, '')), lower(w.word)) > 0)"
    )
    return (
        f"{at} IS NOT NULL AS {name}_found,"
        f" substring(coalesce({column}, '') from greatest(coalesce({at}, 1) - {SNIPPET_LEAD}, 1) for {SNIPPET_CHARS})"
        f" AS {name}_excerpt"
    )


# For scope urls: each place's window, the link's before the note's.
FIELD_WINDOWS = text(
    f"""SELECT r.id, {_field_window("r.original_url", "original_url")}, {_field_window("r.user_note", "user_note")}
        FROM resources r WHERE r.workspace_id = :ws AND r.id = ANY(CAST(:ids AS uuid[]))"""  # noqa: S608
)


def snippet(windows: list[tuple[str, bool]]) -> str:
    """The window of the first place a word was found in (it starts a little before the word), or else the start of
    the first place with any text: a resource found by its title alone shows how its text begins."""
    chosen = next((window for window, found in windows if found), None)
    if chosen is None:
        chosen = next((window for window, _ in windows if window.strip()), "")
    return " ".join(chosen.split())


def _snippets(ctx: AuthContext, scope: str, ids: list[UUID], found: list[str]) -> dict[UUID, str]:
    if not ids:
        return {}
    params = {"ws": ctx.principal.workspace_id, "ids": ids, "words": found}
    if scope == "all":
        rows = ctx.conn.execute(SOURCE_WINDOWS, params).all()
        return {row.id: snippet([(row.excerpt, row.found)]) for row in rows}
    rows = ctx.conn.execute(FIELD_WINDOWS, params).all()
    return {
        row.id: snippet(
            [(row.original_url_excerpt, row.original_url_found), (row.user_note_excerpt, row.user_note_found)]
        )
        for row in rows
    }


def _binding(body: schemas.SearchRequest, found: list[str], applied: dict[str, Any], caller: Principal) -> str:
    """What a cursor belongs to: this query, filters, scope and sort, for this caller."""
    bound = {
        "words": found,
        "filters": applied,
        "scope": body.scope,
        "sort": body.sort,
        "workspace": str(caller.workspace_id),
        "user": str(caller.user_id),
    }
    return hashlib.sha256(json.dumps(bound, sort_keys=True, ensure_ascii=False).encode("utf-8")).hexdigest()[:32]


def _cursor(keys: tuple[Key, ...], row: Any, binding: str) -> str:
    content = {
        "k": [key.write(getattr(row, key.expression)) for key in keys],
        "b": binding,
        "e": int(time.time()) + CURSOR_TTL,
    }
    return base64.urlsafe_b64encode(json.dumps(content, separators=(",", ":")).encode("ascii")).decode("ascii")


def _after(cursor: str, keys: tuple[Key, ...], binding: str) -> dict[str, Any]:
    """The cursor's row, as bound parameters: refused unless it was given for this search; expired after its time."""
    try:
        content = json.loads(base64.urlsafe_b64decode(cursor.encode("ascii")))
        values, bound, expires = content["k"], content["b"], content["e"]
        if bound != binding or not isinstance(values, list) or len(values) != len(keys):
            raise ValueError("not this search's cursor")
        row = {f"after{i}": key.read(value) for i, (key, value) in enumerate(zip(keys, values, strict=True))}
        expired = _whole(expires) < time.time()
    except (ValueError, TypeError, KeyError, UnicodeError):
        raise ApiError("invalid_request", details={"fields": ["cursor"]}) from None
    if expired:
        raise ApiError("cursor_expired")
    return row


@router.post("/api/v1/search", operation_id="searchKnowledge", response_model_exclude_unset=True)
def search(
    body: schemas.SearchRequest,
    ctx: Annotated[AuthContext, Depends(authenticated_transaction(SEARCH), scope="function")],
) -> schemas.SearchResponse:
    found = [w.lower() for w in words(body.query)]
    conditions, params = _filters(body.filters)
    applied = body.filters.model_dump(mode="json", exclude_unset=True) | {"library_states": body.filters.library_states}
    keys = SORTS[body.sort]
    binding = _binding(body, found, applied, ctx.principal)
    after = _after(body.cursor, keys, binding) if body.cursor is not None else {}
    if body.scope == "urls":
        conditions.append("r.original_url IS NOT NULL")  # /网址 looks among saved links (contracts/commands.json)
    # PostgreSQL text cannot hold U+0000: a word holding it is in no text, and a filter value holding it matches none.
    hopeless = any("\x00" in word for word in found) or any(
        values == [] for values in (params.get("languages"), params.get("domains")) if values is not None
    )
    hits: list[schemas.SearchHit] = []
    rows: Sequence[Any] = []
    if found and not hopeless:
        fields = FIELDS[body.scope]
        rows = ctx.conn.execute(
            _statement(body.scope, body.sort, conditions, bool(after)),
            {
                **params,
                **after,
                "ws": ctx.principal.workspace_id,
                "words": found,
                "count": len(found),
                "limit": body.limit + 1,
            },
        ).all()
        page = rows[: body.limit]
        snippets = _snippets(ctx, body.scope, [row.id for row in page if row.type != "secret"], found)
        for row in page:
            reasons = ["title"] if row.title_hits else []
            reasons += [name for name in fields if getattr(row, f"{name}_hits")]
            hits.append(
                schemas.SearchHit(
                    resource_id=row.id,
                    resource_type=row.type,
                    title=row.title,
                    original_url=row.original_url,
                    snippet=snippets.get(row.id, ""),
                    content_version_id=row.current_version_id,
                    block_ids=[],
                    rank_score=row.rank_score,
                    match_reasons=reasons,
                    resource_subtype=row.subtype,
                    is_encrypted=row.type == "secret",
                )
            )
    degraded = ([HYBRID_UNAVAILABLE] if body.mode == "hybrid" else []) + ([ANSWER_UNAVAILABLE] if body.answer else [])
    more = len(rows) > body.limit
    return schemas.SearchResponse(
        query=body.query,
        results=hits,
        query_interpretation=schemas.QueryInterpretation(
            explanation="", filters=schemas.SearchFilters.model_validate(applied)
        ),
        answer=None,
        degraded_reasons=degraded,
        next_cursor=_cursor(keys, rows[body.limit - 1], binding) if more else None,
    )
