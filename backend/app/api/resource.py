"""getResource (docs/07 section 2, ADR-073): a resource's metadata, served ahead of T004 for the reader (T008).

A session, or an access token with resource:read, reads a resource of its own workspace; one of another workspace or
none is the same 404 not_found. A resource in the trash reads as any other (getContent reads it too, ADR-069). The
fields are the resource's columns as the contract names them (`summary` is the model's, `description` the page's own
(ADR-081), `is_encrypted` a secret's), with its tags, categories and GitHub numbers:

- user_tags: the tags its user gave it, or a rule of theirs (assignment_source user or rule); ai_tags: those a model
  gave it, less the user's. Each by name, in the order of their normalized names (as getIngestion lists them).
- categories: the names of its categories, whoever gave them, in the same order.
- stars and metadata_fetched_at: from its GitHub repository's last sample, null when it has none.
- original_asset_id: its original (source_artifact_id: an uploaded document's file, a fetched article's WARC record)
  while that is available, for getAsset (ADR-083 point 4); null when it has none, or none available.

Not cached on the way (a private body, as getContent).
"""

from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Path, Response
from pydantic import AwareDatetime, Field
from sqlalchemy import text

from app.api import schemas
from app.auth import AuthContext, authenticated_transaction, policy
from app.errors import ApiError

router = APIRouter()

READ = policy("getResource", scopes=("resource:read",))
HEADERS = {"Cache-Control": "private, no-store"}
# A resource's fields as the contract names them (Resource), over `resources r` joined to its GitHub repository `g`;
# listResources reads the same (app.api.resource_list).
USERS = "a.assignment_source IN ('user', 'rule')"  # a tag its user gave it, or a rule of theirs
TAGS = """(SELECT a.tag_id FROM resource_tags a
           WHERE a.workspace_id = r.workspace_id AND a.resource_id = r.id AND {which})"""
COLUMNS = f"""r.id, r.type, r.title, r.source_kind, r.original_url, r.library_state, r.processing_state, r.read_state,
              r.is_favorite, r.user_note, r.ai_summary AS summary, r.page_description AS description,
              r.current_version_id, r.revision, r.created_at,
              (SELECT o.id FROM artifacts o WHERE o.workspace_id = r.workspace_id AND o.id = r.source_artifact_id
                 AND o.state = 'available') AS original_asset_id,
              r.updated_at, r.ai_policy, r.subtype, r.content_language, r.read_later_at, r.read_later_done_at,
              r.type = 'secret' AS is_encrypted, g.stars, g.metadata_fetched_at,
              COALESCE((SELECT json_agg(t.name ORDER BY t.normalized_name COLLATE "C", t.id) FROM tags t
                        WHERE t.workspace_id = r.workspace_id AND t.id IN {TAGS.format(which=USERS)}), '[]')
                AS user_tags,
              COALESCE((SELECT json_agg(t.name ORDER BY t.normalized_name COLLATE "C", t.id) FROM tags t
                        WHERE t.workspace_id = r.workspace_id AND t.id IN {TAGS.format(which=f"NOT {USERS}")}
                          AND t.id NOT IN {TAGS.format(which=USERS)}), '[]') AS ai_tags,
              COALESCE((SELECT json_agg(c.name ORDER BY c.normalized_name COLLATE "C", c.id) FROM categories c
                        WHERE c.workspace_id = r.workspace_id
                          AND c.id IN (SELECT a.category_id FROM resource_categories a
                                       WHERE a.workspace_id = r.workspace_id AND a.resource_id = r.id)), '[]')
                AS categories"""  # noqa: S608  # only the constants above are put in
FROM = """FROM resources r
          LEFT JOIN github_repositories g ON g.workspace_id = r.workspace_id AND g.resource_id = r.id"""
RESOURCE = text(f"SELECT {COLUMNS} {FROM} WHERE r.workspace_id = :ws AND r.id = :id")  # constants


class Resource(schemas.Body):
    """The contract's Resource."""

    id: UUID
    type: schemas.ResourceType
    title: str
    source_kind: Literal["manual", "extension", "api", "import", "ai_generated", "discovered", "feed"]
    original_url: Annotated[str, Field(json_schema_extra={"format": "uri"})] | None
    library_state: Literal["saved", "discovered", "archived", "deleted"]
    processing_state: Literal["queued", "processing", "ready", "partial", "needs_action", "failed"]
    read_state: Literal["unread", "reading", "read"]
    is_favorite: bool
    user_note: str
    user_tags: list[str]
    ai_tags: list[str]
    categories: list[str]
    summary: str | None
    description: Annotated[str, Field(max_length=1000)] | None
    current_version_id: UUID | None
    original_asset_id: UUID | None
    stars: Annotated[int, Field(ge=0)] | None
    metadata_fetched_at: AwareDatetime | None
    revision: Annotated[int, Field(ge=1)]
    created_at: AwareDatetime
    updated_at: AwareDatetime
    ai_policy: Literal["inherit", "disabled", "local_only", "remote_allowed"]
    subtype: schemas.SubtypeOrNone
    content_language: str | None
    read_later_at: AwareDatetime | None
    read_later_done_at: AwareDatetime | None
    is_encrypted: bool


@router.get("/api/v1/resources/{id}", operation_id="getResource")
def get_resource(
    resource_id: Annotated[schemas.Uuid, Path(alias="id")],
    ctx: Annotated[AuthContext, Depends(authenticated_transaction(READ), scope="function")],
    response: Response,
) -> Resource:
    row = ctx.conn.execute(RESOURCE, {"ws": ctx.principal.workspace_id, "id": resource_id}).one_or_none()
    if row is None:
        raise ApiError("not_found")
    response.headers.update(HEADERS)
    return Resource.model_validate(row._asdict())
