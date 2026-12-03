"""searchKnowledge, keyword mode (R037; docs/13 §3): M1's minimal search, as ADR-023 assigns it to T037.

Permission comes first: only the caller's workspace (also enforced by row security), never a deleted resource, and only
the library states asked for (saved by default). Then every word of the query must appear, case aside, in the title or
in the raw input the resource was saved from (resource_sources.raw_input); with scope=urls, in the title, the original
link or the user's note instead. A secret is found by its title (its label) alone, and its snippet stays empty. No model
is asked. T012 widens the keyword search, T013 adds hybrid search and T014 answers; until then hybrid runs as keyword
and an answer is not given, each said in degraded_reasons.
"""

import re
from typing import Annotated, Any

from fastapi import APIRouter, Depends
from sqlalchemy import text

from app.api import schemas
from app.auth import AuthContext, authenticated_transaction, policy
from app.commands import SPACE
from app.errors import ApiError

router = APIRouter()

SEARCH = policy("searchKnowledge", scopes=("search:read",))

HYBRID_UNAVAILABLE = "hybrid_unavailable"  # mode=hybrid ran as keyword: semantic search comes with T013
ANSWER_UNAVAILABLE = "answer_unavailable"  # answer=true: answers come with T014
SNIPPET_CHARS = 160
SNIPPET_LEAD = 40  # characters of the snippet before the first word found
WORDS = "unnest(CAST(:words AS text[])) w(word)"
CURSOR = re.compile("[1-9][0-9]{0,5}")  # an offset into the ordered results, as next_cursor gave it

# Where each word is looked for, by scope; a secret's is its title alone. The texts are lower-cased as the words are.
# Only these fixed expressions go into the statement; what the caller sent is always a bound parameter.
RAW_INPUT = """(SELECT string_agg(s.raw_input, E'\\n' ORDER BY s.captured_at, s.id) FROM resource_sources s
               WHERE s.workspace_id = r.workspace_id AND s.resource_id = r.id)"""
FIELDS = {
    "all": {"raw_input": RAW_INPUT},
    "urls": {"original_url": "r.original_url", "user_note": "r.user_note"},
}
TITLE_WEIGHT = 2  # a word in the title counts twice what it does elsewhere (docs/13 §2)
HOST = r"lower(substring(r.original_url from '^[A-Za-z][A-Za-z0-9+.-]*://(?:[^/?#@]*@)?(\[[^]]*\]|[^/?#:]*)'))"
ORDER = {
    "relevance": "rank_score DESC, r.created_at DESC, r.id DESC",
    "created_desc": "r.created_at DESC, r.id DESC",
    # Stars only rank projects; everything else follows, newest first (docs/13 §3).
    "stars_desc": "(r.type = 'project' AND g.stars IS NOT NULL) DESC, g.stars DESC NULLS LAST,"
    " r.created_at DESC, r.id DESC",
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
        params["languages"] = [language.lower() for language in given.languages]
    if "domains" in f and given.domains:
        # A domain matches its host and the hosts under it: github.com matches www.github.com.
        conditions.append(
            f"EXISTS (SELECT 1 FROM unnest(CAST(:domains AS text[])) d(name) WHERE {HOST} = d.name"  # noqa: S608  # HOST is a constant
            f" OR right({HOST}, length(d.name) + 1) = '.' || d.name)"
        )
        params["domains"] = [domain.lower().strip(".") for domain in given.domains]
    return conditions, params


def _statement(scope: str, sort: str, conditions: list[str]) -> Any:
    """Each field's text (empty for a secret), how many words it holds and where the first one is; the row matches
    when every word is in the title or a field. Only a window of each text leaves the database, for the snippet."""
    fields = FIELDS[scope]
    texts = ", ".join(
        f"CASE WHEN r.type = 'secret' THEN '' ELSE coalesce({expr}, '') END AS {name}" for name, expr in fields.items()
    )
    found = ", ".join(
        f"(SELECT count(*) FROM {WORDS} WHERE strpos(lower(t.{name}), lower(w.word)) > 0) AS {name}_hits, "  # noqa: S608
        f"(SELECT min(strpos(lower(t.{name}), lower(w.word))) FROM {WORDS}"
        f" WHERE strpos(lower(t.{name}), lower(w.word)) > 0) AS {name}_at"
        for name in fields
    )
    windows = ", ".join(
        f"substring(t.{name} from greatest(coalesce(m.{name}_at, 1) - {SNIPPET_LEAD}, 1) for {SNIPPET_CHARS})"
        f" AS {name}_window"
        for name in fields
    )
    anywhere = " OR ".join(
        ["strpos(lower(r.title), lower(w.word)) > 0"] + [f"strpos(lower(t.{n}), lower(w.word)) > 0" for n in fields]
    )
    weight = f"{TITLE_WEIGHT} * m.title_hits + " + " + ".join(f"m.{name}_hits" for name in fields)
    return text(
        f"""SELECT r.id, r.type, r.subtype, r.title, r.original_url, r.current_version_id, m.*, {windows},
                  ({weight})::float8 / (:count * ({TITLE_WEIGHT} + {len(fields)})) AS rank_score
            FROM resources r
            LEFT JOIN github_repositories g ON g.workspace_id = r.workspace_id AND g.resource_id = r.id
            CROSS JOIN LATERAL (SELECT {texts}) t
            CROSS JOIN LATERAL (
              SELECT (SELECT count(*) FROM {WORDS} WHERE strpos(lower(r.title), lower(w.word)) > 0) AS title_hits,
                     {found}
            ) m
            WHERE r.workspace_id = :ws AND r.deleted_at IS NULL AND r.library_state <> 'deleted'
              AND {" AND ".join(conditions)}
              AND NOT EXISTS (SELECT 1 FROM {WORDS} WHERE NOT ({anywhere}))
            ORDER BY {ORDER[sort]}
            LIMIT :limit OFFSET :offset"""  # noqa: S608  # only the constants above are put in
    )


def snippet(windows: list[tuple[str, bool]]) -> str:
    """The window of the first field a word was found in (it starts a little before the word), or else the start of
    the first field with any text: a resource found by its title alone shows how its text begins."""
    chosen = next((window for window, found in windows if found), None)
    if chosen is None:
        chosen = next((window for window, _ in windows if window.strip()), "")
    return " ".join(chosen.split())


@router.post("/api/v1/search", operation_id="searchKnowledge", response_model_exclude_unset=True)
def search(
    body: schemas.SearchRequest,
    ctx: Annotated[AuthContext, Depends(authenticated_transaction(SEARCH), scope="function")],
) -> schemas.SearchResponse:
    offset = 0
    if body.cursor is not None:
        if not CURSOR.fullmatch(body.cursor):
            raise ApiError("invalid_request", details={"fields": ["cursor"]})
        offset = int(body.cursor)
    found = [w.lower() for w in words(body.query)]
    conditions, params = _filters(body.filters)
    hits: list[schemas.SearchHit] = []
    more = False
    if found:
        fields = FIELDS[body.scope]
        rows = ctx.conn.execute(
            _statement(body.scope, body.sort, conditions),
            {
                **params,
                "ws": ctx.principal.workspace_id,
                "words": found,
                "count": len(found),
                "limit": body.limit + 1,
                "offset": offset,
            },
        ).all()
        more = len(rows) > body.limit
        for row in rows[: body.limit]:
            secret = row.type == "secret"
            reasons = ["title"] if row.title_hits else []
            reasons += [name for name in fields if getattr(row, f"{name}_hits")]
            hits.append(
                schemas.SearchHit(
                    resource_id=row.id,
                    resource_type=row.type,
                    title=row.title,
                    original_url=row.original_url,
                    snippet=""
                    if secret
                    else snippet([(getattr(row, f"{n}_window"), bool(getattr(row, f"{n}_hits"))) for n in fields]),
                    content_version_id=row.current_version_id,
                    block_ids=[],
                    rank_score=row.rank_score,
                    match_reasons=reasons,
                    resource_subtype=row.subtype,
                    is_encrypted=secret,
                )
            )
    degraded = ([HYBRID_UNAVAILABLE] if body.mode == "hybrid" else []) + ([ANSWER_UNAVAILABLE] if body.answer else [])
    applied = body.filters.model_dump(exclude_unset=True) | {"library_states": body.filters.library_states}
    return schemas.SearchResponse(
        query=body.query,
        results=hits,
        query_interpretation=schemas.QueryInterpretation(
            explanation="", filters=schemas.SearchFilters.model_validate(applied)
        ),
        answer=None,
        degraded_reasons=degraded,
        next_cursor=str(offset + body.limit) if more else None,
    )
