"""Effective ai_policy and the egress decision (docs/12 section 3; ADR-028 points 3 and 4), on the live database as
the runtime role inside a workspace context, the way the egress reads them.

The recording-endpoint acceptance of ADR-028 point 7 runs through the egress itself, which comes with the next slice
of T018; this file pins the rules one by one.
"""

import json
import secrets
import uuid
from collections.abc import Callable, Iterator
from typing import Any

import pytest
from conftest import Account, LiveDatabase
from sqlalchemy import Engine, event

from app.ai.policy import (
    FACTORY_DEFAULTS,
    Effective,
    ResourceNotFound,
    effective_policies,
    instance_allows_remote,
    refusal,
    slot,
)
from app.config import AppConfig
from app.db import create_db_engine, set_context
from app.security.passwords import hash_password

TYPES = tuple(FACTORY_DEFAULTS)


@pytest.fixture
def engine(live_config: AppConfig) -> Iterator[Engine]:
    engine = create_db_engine(live_config.database_url, pool_size=2)
    yield engine
    engine.dispose()


def add_member(live_db: LiveDatabase, account: Account) -> uuid.UUID:
    """Another user with the member role in the account's workspace."""
    with live_db.admin() as su:
        row = su.execute(
            "INSERT INTO users(username, password_hash) VALUES (%s, %s) RETURNING id",
            (f"member-{uuid.uuid4().hex[:8]}", hash_password(secrets.token_urlsafe(18))),
        ).fetchone()
        assert row is not None
        su.execute("INSERT INTO memberships VALUES (%s, %s, 'member')", (account.workspace_id, row[0]))
    return uuid.UUID(str(row[0]))


def prefer(live_db: LiveDatabase, workspace_id: uuid.UUID, user_id: uuid.UUID, **by_type: Any) -> None:
    with live_db.admin() as su:
        su.execute(
            "INSERT INTO user_settings(workspace_id, user_id, default_ai_policy) VALUES (%s, %s, %s)"
            " ON CONFLICT (workspace_id, user_id) DO UPDATE SET default_ai_policy = EXCLUDED.default_ai_policy",
            (workspace_id, user_id, json.dumps(by_type)),
        )


def add_resource(live_db: LiveDatabase, account: Account, kind: str, ai_policy: str = "inherit") -> uuid.UUID:
    with live_db.admin() as su:
        row = su.execute(
            "INSERT INTO resources(workspace_id, type, title, source_kind, ai_policy)"
            " VALUES (%s, %s, 'synthetic', 'manual', %s) RETURNING id",
            (account.workspace_id, kind, "disabled" if kind == "secret" else ai_policy),
        ).fetchone()
    assert row is not None
    return uuid.UUID(str(row[0]))


def effective(engine: Engine, account: Account, *ids: uuid.UUID) -> dict[uuid.UUID, Effective]:
    with engine.begin() as conn:
        set_context(conn, workspace_id=account.workspace_id, user_id=account.user_id)
        return effective_policies(conn, account.workspace_id, ids)


def test_factory_defaults_apply_when_nobody_set_a_preference(
    engine: Engine, make_account: Callable[..., Account], live_db: LiveDatabase
) -> None:
    account = make_account()
    ids = {kind: add_resource(live_db, account, kind) for kind in TYPES}
    got = effective(engine, account, *ids.values())
    assert {kind: got[i].policy for kind, i in ids.items()} == FACTORY_DEFAULTS
    assert [kind for kind, i in ids.items() if got[i].explicit] == ["secret"]
    assert [kind for kind, i in ids.items() if got[i].secret] == ["secret"]


def test_the_resource_setting_wins_over_preferences_and_defaults(
    engine: Engine, make_account: Callable[..., Account], live_db: LiveDatabase
) -> None:
    account = make_account()
    prefer(live_db, account.workspace_id, account.user_id, note="disabled", article="disabled")
    note = add_resource(live_db, account, "note", "remote_allowed")
    article = add_resource(live_db, account, "article", "local_only")
    got = effective(engine, account, note, article)
    assert got[note] == Effective("remote_allowed", explicit=True, secret=False)
    assert got[article] == Effective("local_only", explicit=True, secret=False)
    # R4-01: what the user set explicitly is not consent to send out unless it says remote_allowed
    for mode in ("public_only", "explicit_per_resource"):
        assert decide([got[note]], "remote", mode=mode) is None
        assert decide([got[article]], "remote", mode=mode) == "policy_forbids_remote"


@pytest.mark.parametrize(("own", "reason"), [("local_only", "policy_forbids_remote"), ("disabled", "policy_disabled")])
def test_a_resource_setting_stricter_than_the_default_is_kept(
    own: str, reason: str, engine: Engine, make_account: Callable[..., Account], live_db: LiveDatabase
) -> None:
    """R5-01: nobody set a preference, so an article defaults to remote_allowed; the user tightened this one, and the
    tighter setting stands: a resolver that took the looser of the two would let it out under public_only."""
    account = make_account()
    article = add_resource(live_db, account, "article", own)
    got = effective(engine, account, article)[article]
    assert got == Effective(own, explicit=True, secret=False)  # type: ignore[arg-type]
    assert decide([got], "remote", mode="public_only") == reason


def test_an_inherited_policy_is_the_strictest_preference_of_all_members(
    engine: Engine, make_account: Callable[..., Account], live_db: LiveDatabase
) -> None:
    account = make_account()
    member = add_member(live_db, account)
    article, document, image = (add_resource(live_db, account, kind) for kind in ("article", "document", "image"))
    before = effective(engine, account, article)[article]
    assert before == Effective("remote_allowed", explicit=False, secret=False)
    # Only the owner loosens documents: the member, without any preference row, counts with the factory local_only.
    prefer(live_db, account.workspace_id, account.user_id, document="remote_allowed", image="local_only")
    assert effective(engine, account, document)[document].policy == "local_only"
    # Only the member tightens articles: the owner's own call sees it too. Images: disabled beats local_only.
    prefer(live_db, account.workspace_id, member, article="local_only", image="disabled")
    got = effective(engine, account, article, document, image)
    assert [got[i].policy for i in (article, document, image)] == ["local_only", "local_only", "disabled"]
    # Control: once every member loosens documents, the inherited value follows.
    prefer(live_db, account.workspace_id, member, article="local_only", image="disabled", document="remote_allowed")
    loosened = effective(engine, account, document)[document]
    assert loosened.policy == "remote_allowed"
    # Preferences are not consent for one resource: explicit_per_resource keeps the document in.
    assert decide([loosened], "remote", mode="public_only") is None
    assert decide([loosened], "remote", mode="explicit_per_resource") == "policy_forbids_remote"


@pytest.mark.parametrize("value", ["everywhere", None, [], {}, ["remote_allowed"], 1])
def test_a_preference_value_other_than_a_policy_counts_as_disabled(
    value: Any, engine: Engine, make_account: Callable[..., Account], live_db: LiveDatabase
) -> None:
    account = make_account()
    prefer(live_db, account.workspace_id, account.user_id, article=value)
    article = add_resource(live_db, account, "article")
    assert effective(engine, account, article)[article].policy == "disabled"


def test_a_call_with_a_resource_the_workspace_does_not_have_is_refused_whole(
    engine: Engine, make_account: Callable[..., Account], live_db: LiveDatabase
) -> None:
    owner, other = make_account(), make_account()
    theirs = add_resource(live_db, other, "article")
    mine = add_resource(live_db, owner, "article")
    assert set(effective(engine, owner, mine)) == {mine}
    for ids in ((mine, theirs), (theirs,), (mine, uuid.uuid4())):
        with pytest.raises(ResourceNotFound):
            effective(engine, owner, *ids)


def test_resources_and_preferences_are_read_by_one_statement(
    engine: Engine, make_account: Callable[..., Account], live_db: LiveDatabase
) -> None:
    """One statement reads one snapshot: a resource tightened and then a preference loosened by others in between
    two reads could otherwise combine into a policy that never held."""
    account = make_account()
    article = add_resource(live_db, account, "article")
    seen: list[str] = []

    def record(_conn: Any, _cursor: Any, statement: str, *_: Any) -> None:
        if "resources" in statement or "user_settings" in statement:
            seen.append(statement)

    event.listen(engine, "before_cursor_execute", record)
    try:
        effective(engine, account, article)
    finally:
        event.remove(engine, "before_cursor_execute", record)
    assert len(seen) == 1


@pytest.mark.parametrize(("stored", "expected"), [(None, False), (False, False), (True, True), ("true", False)])
def test_remote_providers_are_allowed_only_once_the_instance_says_so(
    stored: Any, expected: bool, engine: Engine, live_db: LiveDatabase
) -> None:
    with live_db.admin() as su:
        su.execute("DELETE FROM instance_settings WHERE key = 'allow_remote_providers'")
        if stored is not None:
            su.execute(
                "INSERT INTO instance_settings(key, value) VALUES ('allow_remote_providers', %s)", (json.dumps(stored),)
            )
    try:
        with engine.begin() as conn:
            assert instance_allows_remote(conn) is expected
    finally:
        with live_db.admin() as su:
            su.execute("DELETE FROM instance_settings WHERE key = 'allow_remote_providers'")


EXPLICIT = Effective("remote_allowed", explicit=True, secret=False)
INHERITED = Effective("remote_allowed", explicit=False, secret=False)
LOCAL = Effective("local_only", explicit=False, secret=False)
EXPLICIT_LOCAL = Effective("local_only", explicit=True, secret=False)
DISABLED = Effective("disabled", explicit=True, secret=False)
SECRET = Effective("disabled", explicit=True, secret=True)


def decide(contents: list[Effective], location: str, role: str = "generation", **switches: Any) -> str | None:
    return refusal(
        contents,
        location=location,
        role=role,
        remote_content_policy=switches.get("mode", "public_only"),
        remote_providers_allowed=switches.get("instance", True),
        workspace_enabled=switches.get("enabled", True),
        entry_enabled=switches.get("entry", True),
    )


@pytest.mark.parametrize(
    ("mode", "contents", "expected"),
    [
        ("public_only", [EXPLICIT, INHERITED], None),
        ("explicit_per_resource", [EXPLICIT], None),
        ("explicit_per_resource", [EXPLICIT, INHERITED], "policy_forbids_remote"),  # a default is not consent
        ("public_only", [EXPLICIT, LOCAL], "policy_forbids_remote"),
        ("public_only", [EXPLICIT_LOCAL], "policy_forbids_remote"),  # R4-01: explicit is not remote_allowed
        ("explicit_per_resource", [EXPLICIT_LOCAL], "policy_forbids_remote"),
        ("disabled", [EXPLICIT], "workspace_remote_disabled"),
        ("public_only", [EXPLICIT, DISABLED], "policy_disabled"),
    ],
)
def test_what_may_go_to_a_remote_model(mode: str, contents: list[Effective], expected: str | None) -> None:
    """Every resource of the call counts, wherever it stands in the list (R6-01)."""
    assert decide(contents, "remote", mode=mode) == expected
    assert decide(contents[::-1], "remote", mode=mode) == expected


@pytest.mark.parametrize("mode", ["public_only", "explicit_per_resource"])
def test_the_instance_switch_overrides_every_workspace(mode: str) -> None:
    assert decide([EXPLICIT], "remote", mode=mode, instance=False) == "instance_remote_disabled"


@pytest.mark.parametrize("location", ["host", "connector"])
def test_local_generation_takes_local_only_content_but_never_disabled_content(location: str) -> None:
    assert decide([EXPLICIT, INHERITED, LOCAL], location, mode="disabled", instance=False) is None
    assert decide([LOCAL, DISABLED], location) == "policy_disabled"
    assert decide([SECRET], location) == "policy_disabled"


@pytest.mark.parametrize("role", ["embedding", "rerank"])
def test_embedding_and_rerank_stay_on_this_host_and_skip_secrets(role: str) -> None:
    assert decide([LOCAL, DISABLED], "host", role, mode="disabled", instance=False) is None
    assert decide([SECRET], "host", role) == "secret"
    assert decide([EXPLICIT], "remote", role) == "location_not_allowed"
    assert decide([EXPLICIT], "connector", role) == "location_not_allowed"


@pytest.mark.parametrize("location", ["remote", "host", "connector"])
def test_a_workspace_with_ai_switched_off_starts_no_generation_anywhere(location: str) -> None:
    """ADR-028 point 3 (R3-01): enabled=false stops every generation call, remote, host and connector alike; the same
    call goes through when only that switch is on."""
    assert decide([EXPLICIT], location) is None
    assert decide([EXPLICIT], location, enabled=False) == "workspace_ai_disabled"


@pytest.mark.parametrize("role", ["embedding", "rerank"])
def test_embedding_and_rerank_on_this_host_go_on_while_generation_is_off(role: str) -> None:
    assert decide([LOCAL, DISABLED], "host", role, enabled=False) is None


@pytest.mark.parametrize(
    ("location", "role"),
    [
        ("remote", "generation"),
        ("host", "generation"),
        ("connector", "generation"),
        ("host", "embedding"),
        ("host", "rerank"),
    ],
)
def test_a_switched_off_model_entry_receives_nothing(location: str, role: str) -> None:
    """ADR-028 point 6: the target entry's own enabled is part of the decision, for every role."""
    assert decide([EXPLICIT], location, role) is None
    assert decide([EXPLICIT], location, role, entry=False) == "entry_disabled"


def test_the_global_switches_come_before_the_resource_setting() -> None:
    """docs/12 section 3 (R3-02): the global switches > secret > the resource's own ai_policy, so a call refused by a
    switch says so even when the content is disabled too."""
    assert decide([DISABLED], "remote", instance=False) == "instance_remote_disabled"
    assert decide([DISABLED], "remote", mode="disabled") == "workspace_remote_disabled"
    assert decide([SECRET], "remote", mode="disabled") == "workspace_remote_disabled"
    assert decide([DISABLED], "remote") == "policy_disabled"


@pytest.mark.parametrize(
    ("contents", "switches", "expected"),
    [
        ([EXPLICIT, INHERITED], {}, "generation_public"),
        ([], {}, "generation_public"),
        ([EXPLICIT], {"mode": "explicit_per_resource"}, "generation_public"),
        ([EXPLICIT, INHERITED], {"mode": "explicit_per_resource"}, "generation_private"),  # a default is not consent
        ([EXPLICIT], {"mode": "disabled"}, "generation_private"),
        ([EXPLICIT], {"instance": False}, "generation_private"),
        ([], {"instance": False}, "generation_private"),
        ([EXPLICIT, LOCAL], {}, "generation_private"),
        ([EXPLICIT_LOCAL], {}, "generation_private"),
        ([EXPLICIT, DISABLED], {}, None),
        ([LOCAL, SECRET], {"mode": "disabled", "instance": False}, None),
    ],
)
def test_the_routing_slot_is_the_effective_policy_with_the_switches_first(
    contents: list[Effective], switches: dict[str, Any], expected: str | None
) -> None:
    """docs/12 sections 3 and 4 (T053): generation_public takes content that may go to a remote model now; content a
    switch keeps here, or remote_allowed only by a default under explicit_per_resource, counts as local_only and
    belongs to generation_private; disabled content has no slot. Whatever the content's order (R6-01)."""
    for ordered in (contents, contents[::-1]):
        got = slot(
            ordered, remote_content_policy=switches.get("mode", "public_only"),
            remote_providers_allowed=switches.get("instance", True),
        )  # fmt: skip
        assert got == expected
        if expected == "generation_public":
            assert decide(ordered, "remote", **switches) is None
        elif expected == "generation_private":
            assert decide(ordered, "remote", **switches) is not None and decide(ordered, "host", **switches) is None
