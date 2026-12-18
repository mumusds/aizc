"""searchKnowledge, keyword mode (R037; docs/13 §3): M1's minimal search, as ADR-023 assigns it to T037.

Permission comes first: only the caller's workspace (also enforced by row security), never a deleted resource, and only
the library states asked for (saved by default). Then every word of the query must appear, case aside, in the title or
in the raw input the resource was saved from (resource_sources.raw_input); with scope=urls, only among resources with
a link, in the title, the link (each word as written, or escaped as the link holds it: ADR-059) or the user's note
instead. A secret is found by its title (its label) alone: its snippet stays empty and its link is not shown. No model
is asked. T012 widens the keyword search, T013 adds hybrid search and T014 answers; until then hybrid runs as keyword
and an answer is not given, each said in degraded_reasons.

The sources are read once per search, all of the workspace's in one pass, and only the page's snippets are cut. Pages
go by the sort keys of the last result shown (docs/07: what is saved or deleted meanwhile neither repeats nor skips a
result), in a cursor bound to the query, filters, scope, sort and caller, which expires after CURSOR_TTL. The cursor
is not signed: the configuration holds no key for it, and a forged one finds nothing the caller could not.
"""

import base64
import hashlib
import json
import math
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
# docs/07: pages that go by a value which can change meanwhile (stars sampled anew, a resource's text edited) may repeat
# or skip a result; a paged answer in such an order says so.
PAGE_ORDER_MAY_SHIFT = "page_order_may_shift"
SHIFTING = frozenset({"relevance", "stars_desc"})
TITLE_WEIGHT = 2  # a word in the title counts twice what it does elsewhere (docs/13 §2)
# A link's host, lower-cased and without the root's dot (docs.example.com. is docs.example.com), as filters are.
HOST = (
    r"rtrim(lower(substring(r.original_url from '^[A-Za-z][A-Za-z0-9+.-]*://(?:[^/?#@]*@)?(\[[^]]*\]|[^/?#:]*)')), '.')"
)

# The words, numbered, lower-cased in the database as the texts are. Only fixed expressions go into the statements;
# what the caller sent is always a bound parameter.
# The words, lower-cased by the database as the texts are, each once (Go and go are one word), numbered in order; and
# each as a pattern of the link that holds it (links.openable), to match the link lower-cased, one per way the word was
# written: a letter or digit of ASCII as it is (lower-cased); a character a URI holds as it is, as it is (in brackets: a
# pattern's own characters are none); a [ or ] as it is (an IPv6 host's) or escaped; a # as it is or %23 (the first in a
# link starts its fragment), one after a # in the word %23 alone; a ? as it is, or none where it may be the empty query
# a link leaves out (the word's first ? and no # before it; in the link a # starting the fragment right after it, and
# no ? before); a % that starts no escape as %25, as the link writes it, or as an escape's start (the word may end
# within one; any % a link holds starts one); and any other character the UTF-8 escape of it as written, of its lower
# case or of its upper case, a case that is a letter of ASCII also as it is (the link keeps the case it was written in,
# and some lower cases lose a character: the Kelvin sign's is k). So an article's link is still found by the words in
# its path once its title is no longer the link (ADR-059). The pattern repeats nothing but the look back from a # a ?
# may be left out before (a link holds one # as it is at most): it takes time linear in the link.
_ESCAPED = "regexp_replace(encode(convert_to({c}, 'UTF8'), 'hex'), '(..)', '%\\1', 'g')"
_LETTER = f"""CASE WHEN t.c ~ '[A-Za-z0-9]' THEN lower(t.c)
                    WHEN t.c = '[' THEN '(?:[[]|%5b)'
                    WHEN t.c = ']' THEN '(?:[]]|%5d)'
                    WHEN t.c = '#' THEN CASE WHEN strpos(left(w.word, t.k - 1), '#') > 0 THEN '%23' ELSE '(?:#|%23)' END
                    WHEN t.c = '?' THEN CASE WHEN substr(w.word, t.k + 1, 1) = '#' AND left(w.word, t.k - 1) !~ '[?#]'
                                             THEN '(?:[?]|(?=#)(?<=^[^?]*))' ELSE '[?]' END
                    WHEN t.c ~ '[._~!$&''()*+,;=:@/-]' THEN '[' || t.c || ']'
                    WHEN t.c = '%' THEN CASE WHEN substr(w.word, t.k + 1, 2) ~ '^[0-9A-Fa-f]{{2}}$' THEN '%'
                                             ELSE '(?:%25|%)' END
                    ELSE (SELECT '(?:' || string_agg(DISTINCT e.y, '|') || ')'
                          FROM (SELECT {_ESCAPED.format(c="x")} AS y FROM unnest(ARRAY[t.c, lower(t.c), upper(t.c)]) x
                                UNION ALL
                                SELECT lower(x) FROM unnest(ARRAY[lower(t.c), upper(t.c)]) x
                                WHERE x ~ '^[A-Za-z0-9]$') e)
               END"""  # noqa: S608
WORDS = f"""SELECT d.word, row_number() OVER (ORDER BY min(d.n)) AS i,
                  '(?:' || string_agg(DISTINCT d.escaped, '|') || ')' AS escaped
           FROM (SELECT lower(w.word) AS word, w.n,
                        (SELECT string_agg({_LETTER}, '' ORDER BY t.k)
                         FROM (SELECT s.c, CAST(s.k AS integer) AS k
                               FROM regexp_split_to_table(w.word, '') WITH ORDINALITY s(c, k)) t) AS escaped
                 FROM unnest(CAST(:words AS text[])) WITH ORDINALITY w(word, n)) d
           GROUP BY d.word"""  # noqa: S608
COUNT = "(SELECT count(*) FROM words)"
# A link the response may show: absolute, a scheme and something after it (OpenAPI's uri); anything else is no link.
# A link the response may show, and scope=urls may find: a URI by RFC 3986's grammar (scheme, then an authority with a
# numeric port and a path, or a path; a query; one fragment), in its own characters with valid percent escapes.
_CHAR = r"[A-Za-z0-9._~!$&''()*+,;=-]|%[0-9A-Fa-f]{2}"  # unreserved, sub-delims, percent escapes ('' is one ')
_PCHAR = rf"(?:{_CHAR}|[:@])"
_AUTHORITY = rf"(?:(?:{_CHAR}|:)*@)?(?:\[[0-9A-Za-z:._~!$&''()*+,;=-]+\]|(?:{_CHAR})*)(?::[0-9]*)?"
_URI = (
    rf"^[A-Za-z][A-Za-z0-9+.-]*:(?://{_AUTHORITY}(?:/{_PCHAR}*)*|/?(?:{_PCHAR}+(?:/{_PCHAR}*)*)?)"
    rf"(?:\?(?:{_PCHAR}|[/?])*)?(?:#(?:{_PCHAR}|[/?])*)?$"
)
# A host in brackets is an IPv6 address (PostgreSQL's inet says, family 6, no prefix) or an IPvFuture.
_BRACKETED = r"substring({link} from '^[A-Za-z][A-Za-z0-9+.-]*://(?:[^/?#@]*@)?\[([^]]*)\]')"
_IP_LITERAL = (
    "CASE WHEN {inner} IS NULL THEN true"
    " WHEN {inner} ~* '^v[0-9a-f]+\\.[A-Za-z0-9._~!$&''()*+,;=:-]+$' THEN true"
    " WHEN strpos({inner}, '/') = 0 AND pg_input_is_valid({inner}, 'inet') THEN family(CAST({inner} AS inet)) = 6"
    " ELSE false END"
)


def linked(link: str) -> str:
    """SQL that holds when a link column is a URI the response may show: RFC 3986's grammar, a bracketed host an IP
    literal. The same test chooses what scope=urls finds, what a domain filter reads, and what a hit shows."""
    inner = _BRACKETED.format(link=link)
    return f"({link} ~ '{_URI}' AND {_IP_LITERAL.format(inner=inner)})"


def _found_in(column: str) -> str:
    """The numbers of the words a column holds."""
    return f"ARRAY(SELECT words.i FROM words WHERE strpos(lower(coalesce({column}, '')), words.word) > 0)"  # noqa: S608


def _found_in_link(column: str) -> str:
    """The numbers of the words a link column holds, as written or escaped as the link holds them (WORDS)."""
    lowered = f"lower(coalesce({column}, ''))"
    return (
        f"ARRAY(SELECT words.i FROM words"  # noqa: S608
        f" WHERE strpos({lowered}, words.word) > 0 OR {lowered} ~ words.escaped)"
    )


# Where words are looked for besides the title, by scope; never in a secret, whose label alone is searched (its
# sources are not read, and scope=urls leaves secrets out).
FIELDS = {
    "all": {"raw_input": "coalesce(src.found, '{}')"},
    "urls": {"original_url": _found_in_link("p.original_url"), "user_note": _found_in("p.user_note")},
}


def _excerpt(column: str, name: str, *, link: bool = False) -> str:
    """A window of a column of the page's rows, around the first word in it, or its start: `name_seen` says which. In a
    link (`link`), a word is found as _found_in_link finds it, as written or escaped, the earlier of the two."""
    lowered = f"lower(coalesce({column}, ''))"
    found = f"SELECT strpos({lowered}, words.word) AS at"
    if link:
        found += f" UNION ALL SELECT regexp_instr({lowered}, words.escaped)"
    at = f"(SELECT min(x.at) FROM words, LATERAL ({found}) x WHERE x.at > 0)"  # noqa: S608
    return (
        f"{at} IS NOT NULL AS {name}_seen, substring(coalesce({column}, '')"
        f" from greatest(coalesce({at}, 1) - {SNIPPET_LEAD}, 1) for {SNIPPET_CHARS}) AS {name}_excerpt"
    )


# The page's snippets, cut in the same statement (one snapshot). For scope all: each resource's first source holding a
# word (in the order saved), around its first word, or else its first source's start, in one pass over the sources.
WINDOWS = {  # only the constants above are put in
    # The first source holding a word (in the order saved), or else the first source: from the one read of them.
    "all": """SELECT DISTINCT ON (m.resource_id) m.resource_id AS id, m.raw_input_seen, m.raw_input_excerpt
              FROM matched m JOIN page ON page.id = m.resource_id
              ORDER BY m.resource_id, m.raw_input_seen DESC, m.captured_at, m.id""",
    "urls": f"""SELECT page.id, {_excerpt("page.original_url", "original_url", link=True)},
                       {_excerpt("page.user_note", "user_note")}
                FROM page WHERE page.type <> 'secret'""",  # noqa: S608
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
    number = float(value)  # an integer too large for a float raises OverflowError
    if not math.isfinite(number):
        raise ValueError("not a finite number")
    return number


def _whole(value: Any, low: int = 0, high: int = 2**63 - 1) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or not low <= value <= high:
        raise ValueError("not a whole number in range")
    return value


def _moment(value: Any) -> datetime:
    moment = datetime.fromisoformat(_string(value))
    if moment.tzinfo is None:
        raise ValueError("no time zone")
    return moment


def _string(value: Any) -> str:
    if not isinstance(value, str):
        raise ValueError("not a string")
    return value


CREATED = Key("created_at", "timestamptz", lambda value: value.isoformat(), _moment)
ID = Key("id", "uuid", str, lambda value: UUID(_string(value)))
# Every key descends and is never null, so a page goes on after the last row by one row comparison.
SORTS = {
    "relevance": (Key("rank_score", "float8", read=_number), CREATED, ID),
    "created_desc": (CREATED, ID),
    # Every project first, ranked by its stars (a project not yet sampled after those that were), then everything
    # else, newest first (docs/13 §3).
    "stars_desc": (
        Key("project", "int", read=lambda value: _whole(value, 0, 1)),
        Key("stars", "bigint", read=lambda value: _whole(value, -1)),  # -1: not sampled
        CREATED,
        ID,
    ),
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
        moment, past = schemas.moment_bound(given.created_after)  # past the microsecond: after it
        bound = "CAST(:created_after AS timestamptz)"  # the UTC text PostgreSQL reads exactly, in any year
        conditions.append(f"r.created_at > {bound}" if past else f"r.created_at >= {bound}")
        params["created_after"] = moment
    if "created_before" in f:
        moment, past = schemas.moment_bound(given.created_before)  # past the microsecond: that one is before it
        bound = "CAST(:created_before AS timestamptz)"
        conditions.append(f"r.created_at <= {bound}" if past else f"r.created_at < {bound}")
        params["created_before"] = moment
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
        # A secret's link is not shown, so no domain finds it.
        conditions.append(
            f"r.type <> 'secret' AND {linked('r.original_url')}"  # noqa: S608  # a link the hit may show
            f" AND EXISTS (SELECT 1 FROM unnest(CAST(:domains AS text[])) d(name)"
            f" WHERE {HOST} = d.name OR right({HOST}, length(d.name) + 1) = '.' || d.name)"  # HOST is a constant
        )
        params["domains"] = [domain.lower().strip(".") for domain in given.domains if "\x00" not in domain]
    return conditions, params


def _statement(scope: str, sort: str, conditions: list[str], after: bool) -> Any:
    """One statement, one snapshot: the permitted resources first (and only their sources read), then those holding
    every word, ranked, the page after the cursor's row if there is one, and the page's snippets."""
    fields = FIELDS[scope]
    places = ", ".join(f"{expression} AS {name}_found" for name, expression in fields.items())
    hits = ", ".join(f"cardinality({name}_found) AS {name}_hits" for name in fields)
    every = " || ".join(["title_found", *(f"{name}_found" for name in fields)])
    weight = f"{TITLE_WEIGHT} * cardinality(title_found) + " + " + ".join(f"cardinality({n}_found)" for n in fields)
    keys = SORTS[sort]
    order = ", ".join(f"{key.expression} DESC" for key in keys)
    later = ""
    if after:
        row = ", ".join(f"CAST(:after{i} AS {key.sql_type})" for i, key in enumerate(keys))
        later = f"WHERE ({', '.join(key.expression for key in keys)}) < ({row})"
    sourced = ""
    joined = ""
    if scope == "all":
        # The sources of the permitted resources that are no secret, read once and kept: the words each holds, and
        # its snippet's window, are worked out on these rows only (in the select list, after the join), and both
        # the ranking and the page's snippets take them from here.
        # Each source's text is lower-cased once and each word looked for once; the words it holds and its first
        # word's place both come from those places.
        sourced = f"""matched AS MATERIALIZED (
              SELECT a.resource_id, a.captured_at, a.id, h.found, h.at IS NOT NULL AS raw_input_seen,
                     substring(a.raw_input from greatest(coalesce(h.at, 1) - {SNIPPET_LEAD}, 1) for {SNIPPET_CHARS})
                       AS raw_input_excerpt
              FROM (
                SELECT s.resource_id, s.captured_at, s.id, s.raw_input, lower(s.raw_input) AS lowered  -- once each
                FROM resource_sources s JOIN permitted p ON p.id = s.resource_id AND p.type <> 'secret'
                WHERE s.workspace_id = :ws
                OFFSET 0  -- joined first: only these sources are lowered and looked through
              ) a
              CROSS JOIN LATERAL (
                SELECT coalesce(array_agg(x.i) FILTER (WHERE x.at > 0), '{{}}') AS found,
                       min(x.at) FILTER (WHERE x.at > 0) AS at
                FROM (SELECT words.i, strpos(a.lowered, words.word) AS at FROM words OFFSET 0) x  -- once per word
              ) h
            ),
            sourced AS (
              SELECT m.resource_id, array_agg(DISTINCT i) AS found FROM matched m, unnest(m.found) i
              GROUP BY m.resource_id
            ),"""  # noqa: S608
        joined = "LEFT JOIN sourced src ON src.resource_id = p.id"
    shown = ", ".join(f"w.{name}_seen, w.{name}_excerpt, page.{name}_hits" for name in fields)
    return text(
        f"""WITH words AS ({WORDS}),
            permitted AS (
              SELECT r.id, r.type, r.subtype, r.title, r.current_version_id, r.created_at, r.original_url,
                     r.user_note, (r.type = 'project')::int AS project, coalesce(g.stars, -1) AS stars
              FROM resources r
              LEFT JOIN github_repositories g
                ON g.workspace_id = r.workspace_id AND g.resource_id = r.id AND r.type = 'project'
              WHERE r.workspace_id = :ws AND r.deleted_at IS NULL AND r.library_state <> 'deleted'
                AND {" AND ".join(conditions)}
              OFFSET 0  -- kept whole: the filters choose these rows before any text is looked through for the words
            ),
            {sourced}
            placed AS (
              SELECT p.*, ARRAY(SELECT words.i FROM words WHERE strpos(lower(p.title), words.word) > 0) AS title_found,
                     {places}
              FROM permitted p {joined}
            ),
            ranked AS (
              SELECT *, cardinality(title_found) AS title_hits, {hits},
                     ({weight})::float8 / ({COUNT} * ({TITLE_WEIGHT} + {len(fields)})) AS rank_score
              FROM placed
              WHERE (SELECT count(DISTINCT i) FROM unnest({every}) i) = {COUNT}
            ),
            page AS (SELECT * FROM ranked {later} ORDER BY {order} LIMIT :limit),
            w AS ({WINDOWS[scope]})
            SELECT page.id, page.type, page.subtype, page.title, page.current_version_id, page.created_at,
                   page.project, page.stars, page.rank_score, page.title_hits, {shown},
                   CASE WHEN page.type <> 'secret' AND {linked("page.original_url")} THEN page.original_url END
                     AS original_url
            FROM page LEFT JOIN w ON w.id = page.id
            ORDER BY {order}"""  # noqa: S608  # only the constants above are put in
    )


def snippet(windows: list[tuple[str, bool]]) -> str:
    """The window of the first place a word was found in (it starts a little before the word), or else the start of
    the first place with any text: a resource found by its title alone shows how its text begins."""
    chosen = next((window for window, found in windows if found), None)
    if chosen is None:
        chosen = next((window for window, _ in windows if window.strip()), "")
    return " ".join(chosen.split())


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
    except (ValueError, TypeError, KeyError, UnicodeError, OverflowError, RecursionError):
        raise ApiError("invalid_request", details={"fields": ["cursor"]}) from None
    if expired:
        raise ApiError("cursor_expired")
    return row


@router.post("/api/v1/search", operation_id="searchKnowledge", response_model_exclude_unset=True)
def search(
    body: schemas.SearchRequest,
    ctx: Annotated[AuthContext, Depends(authenticated_transaction(SEARCH), scope="function")],
) -> schemas.SearchResponse:
    found = words(body.query)  # the database lower-cases them, as it does the texts
    conditions, params = _filters(body.filters)
    applied = body.filters.model_dump(mode="json", exclude_unset=True) | {"library_states": body.filters.library_states}
    keys = SORTS[body.sort]
    binding = _binding(body, found, applied, ctx.principal)
    after = _after(body.cursor, keys, binding) if body.cursor is not None else {}
    if body.scope == "urls":
        # /网址 looks among saved links (contracts/commands.json); a secret's link is not shown, so it is not one.
        conditions.append(f"{linked('r.original_url')} AND r.type <> 'secret'")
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
                "limit": body.limit + 1,
            },
        ).all()
        page = rows[: body.limit]
        for row in page:
            reasons = ["title"] if row.title_hits else []
            reasons += [name for name in fields if getattr(row, f"{name}_hits")]
            hits.append(
                schemas.SearchHit(
                    resource_id=row.id,
                    resource_type=row.type,
                    title=row.title,
                    original_url=row.original_url,
                    snippet=""
                    if row.type == "secret"
                    else snippet(
                        [(getattr(row, f"{n}_excerpt") or "", bool(getattr(row, f"{n}_seen"))) for n in fields]
                    ),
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
    if body.sort in SHIFTING and (more or body.cursor is not None):
        degraded.append(PAGE_ORDER_MAY_SHIFT)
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
