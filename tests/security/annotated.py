"""An annotation set up for the stages that make a version current (T027, ADR-078 point 3): each of them moves the
resource's annotations to the version it makes current, in the same transaction (app.annotating.relocate)."""

import json
from typing import Any

from test_ingestions_api import Saver


def waiting_elsewhere(saver: Saver, resource: Any, quote: str) -> Any:
    """An annotation of the resource quoting `quote`, anchored on a version of it that is not its current one (one
    paragraph, the quote in it), and waiting for its user (needs_action): its id."""
    document = {"blocks": [{"id": "b_old", "type": "paragraph", "text": f"旧的：{quote}", "attrs": {}, "children": [],
                            "origin": {"locator": "body"}, "content_hash": "0" * 64}]}  # fmt: skip
    with saver.db.admin() as su:
        row = su.execute(
            """WITH version AS (
                 INSERT INTO content_versions(workspace_id, resource_id, canonical_ast, content_hash, source_hash,
                                              parser_version, pipeline_version, status, author_kind)
                 SELECT workspace_id, id, %s::jsonb, md5(random()::text) || md5(random()::text), repeat('e', 64),
                        'edit/1', 'user/1', 'validated', 'user'
                 FROM resources WHERE id = %s RETURNING workspace_id, resource_id, id)
               INSERT INTO annotations(workspace_id, resource_id, version_id, block_id, quote, prefix, anchor_state)
               SELECT workspace_id, resource_id, id, 'b_old', %s, '旧的：', 'needs_action' FROM version RETURNING id""",
            (json.dumps(document, ensure_ascii=False), resource, quote),
        ).fetchone()
    assert row is not None
    return row[0]


def anchored_on(saver: Saver, annotation: Any) -> tuple[Any, str]:
    """The version the annotation is anchored on, and its state."""
    ((version, state),) = saver.rows("SELECT version_id, anchor_state FROM annotations WHERE id = %s", annotation)
    return version, state
