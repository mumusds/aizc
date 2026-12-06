"""Workspace AI settings: getAISettings and setAISettings (R018; ADR-028 points 2 and 5).

The settings are one ai_settings row per workspace; without the row a workspace reads the defaults, which start
nothing and send nothing out. Model entries are rows of provider_configs.

setAISettings replaces the settings as a whole: `providers` is the complete list of entries (an entry with an id
replaces that entry, one without is added, a stored entry left out is removed). An entry without an id that equals an
unclaimed stored entry in every written field keeps that entry, so repeating a PUT whose response was lost changes
nothing. The write is one transaction, queued behind other writes of the same workspace by the settings row's lock,
and refused as a whole with 422 and the offending field paths unless:

- a host entry equals one of the instance's host_models in address, adapter, role and model name;
- a connector entry has an empty base_url, the generation role and an active connector of this workspace;
- a remote entry has an http(s) base_url without credentials, query or fragment (keys go in api_key), and no
  connector;
- an id names a stored entry of this workspace, at most once;
- each routing slot is empty or names a listed entry with the role and location docs/12 section 4 allows, and a
  slot that now names another entry names one that meets the rules above today.

getAISettings shows a stored address without what could hold a key (docs/07 section 6), so an entry sent back with
its address as shown, at the same location, stands for the stored address; the rules check the address that is
stored, and saving never alters the address a run or a profile points at.

Some rules can stop holding for an entry already saved: the instance's host_models change, a connector is revoked,
and a row written around this API may hold an address it refuses. None of these must keep a workspace from saving the
rest of its settings, turning egress off included, so a stored entry is exempt from just that one rule (never from
the others) when it is kept as follows (ADR-030 point 2 for host entries):
- a host entry with the same name and identity, switched off. It adds no host entry and alters none, which is what
  ADR-028 point 5 refuses ("a new address, or the same address with another adapter, role or model"), and switched
  off it is never used (the egress sends only to enabled entries). Any change, switching it on included, is checked.
- a remote entry with the same identity, switched off: its stored address is not written anew and is never used. A
  name is not part of the model, so it may change (closing re-check C3-01).
- a connector entry bound to the same connector, not switched on. The connector's state is checked when an entry is
  bound to it or switched on; a revoked connector's token no longer authenticates (docs/34), so nothing reaches it.

An entry that AI runs or an embedding profile refer to cannot be removed (409, disable it instead), nor be turned
into another model (location, role, adapter, address, model name or connector; 409; ADR-030): each run and each
profile keeps pointing at the model it used, and a new model gets a new entry (and a new profile, docs/13). Its name
and its switch may change. Every 422 comes before any 409: the request is checked as a whole first, routing included.
Writers of a workspace's settings queue on its settings row. Only the entries that would become another model are
locked FOR UPDATE, right before their references are checked: that waits for any transaction adding a profile or a run
(its foreign key check holds FOR KEY SHARE on the entry), so a reference committed meanwhile is seen, while a request
that changes no model identity waits for none of them (R3-02). Saving other fields takes only a lock that such a
foreign key check does not wait for, and removing an entry meets its references through the foreign keys. Whoever adds
a reference must read the entry it records in the same transaction, after its own lock.
Where a remote address actually leads is checked when something is sent, not here (ADR-028 point 6).

Fake entries (provider_type fake, ADR-036 point 10) are taken only while a test registered the fake with the app
(create_app's `fake`; production registers none). A remote fake entry has no address (base_url ""), since the fake
connects nowhere; a host one must be listed in host_models, as any host entry. Without a fake registered, an entry
added or switched on as a fake, or changed into one, is refused (422 at its provider_type), and so is a routing slot
newly naming a fake entry. A stored fake entry sent back with the same name and identity, switched off, is kept as a
host entry above is, so it never stops a save, and a slot that already named it may stay (the egress refuses its
calls, fake_unavailable).

getAISettings shows the settings' revision, which every save moves on (ADR-042). A request may name it in If-Match
(docs/07, as precondition reads it); under the settings row's lock, a revision that is no longer the stored one is 412
precondition_failed and changes nothing, so a page that read the settings before another save cannot overwrite that
save unseen. Only a request with a non-empty key on an instance without a secret_key meets something first: the key's
own 422s and the 503 above, which no stored state can change. Every other 422, the key's own included when the instance
has a secret_key, and every 409 come after it. A request without If-Match is checked against nothing, as before.

A remote entry may hold an API key (ADR-036 points 1 and 2), sealed with the instance's secret_key (app.ai.keys) for
the entry's workspace, id, location, adapter and address. api_key absent or null keeps the stored key, unless the
location, adapter or address changes without a new key: then the stored key is dropped, as a key goes only to the
address it was entered for, or the entry is not remote. A non-empty key replaces it; "" deletes it. Saving never
decrypts: a key equal to the stored one (their keyed digests, key_mac, equal) keeps its ciphertext, and so the entry's
version, unless the stored ciphertext is missing, marked unreadable or no longer matches its SHA-256 (cipher_digest):
then it is sealed again, which repairs it. Only remote entries take a key; one with a key, new or kept, must have an
https address ("" deletes the key and saves the rest). The one exemption is an entry kept as stored under ADR-030
point 2 because its address is one the settings no longer take: it can only be carried as it is, with api_key null,
the last hop never sends to its address (bad_url), and so it does not stop a save, one that turns remote calls off
included (R2-02). A retried save matches keyed entries by their key_mac, and a new entry is created after every entry
of its workspace, by the clock and in (created_at, id) order alike. A request with a non-empty key on an instance
without a secret_key meets the key's own 422 rules (where it may go, its characters, https), which hold however its
entries are matched, and is then refused as a whole (503 encryption_unavailable) before anything that needs the key's
digest to tell entries apart is checked; it changes nothing. A key is never returned, logged or put in an error: the
response says only api_key_configured.
"""

import json
import math
import sys
from collections.abc import Iterable, Mapping
from datetime import UTC, datetime
from decimal import Decimal
from types import SimpleNamespace
from typing import Annotated, Any
from urllib.parse import urlsplit
from uuid import UUID

from fastapi import APIRouter, Depends
from sqlalchemy import Connection, text
from sqlalchemy.exc import IntegrityError

from app import precondition
from app.ai import fingerprint, keys, probe
from app.ai.fake import PROVIDER_TYPE as FAKE
from app.ai.fake import address_taken
from app.api import schemas
from app.auth import AuthContext, authenticated_transaction, policy
from app.config import HostModel, shown_url
from app.errors import ApiError

router = APIRouter()

GET_AI_SETTINGS = policy("getAISettings", scopes=("settings:admin",))
SET_AI_SETTINGS = policy("setAISettings", scopes=("settings:admin",))

PATH = "/api/v1/settings/ai"
FOREIGN_KEY_VIOLATION = "23503"
# Routing slot -> the role it needs and the locations it accepts (docs/12 section 4).
SLOTS: dict[str, tuple[str, frozenset[str]]] = {
    "generation_public": ("generation", frozenset({"remote", "host", "connector"})),
    "generation_private": ("generation", frozenset({"host", "connector"})),
    "embedding": ("embedding", frozenset({"host"})),
    "rerank": ("rerank", frozenset({"host"})),
}
# What a workspace without an ai_settings row reads (ADR-028 point 2).
DEFAULTS: Mapping[str, Any] = {
    "enabled": False,
    "remote_content_policy": "disabled",
    "daily_budget": None,
    "output_locale": None,
    **{f"routing_{slot}": None for slot in SLOTS},
}
IDENTITY = ("location", "role", "provider_type", "base_url", "model_name", "connector_id")  # which model it is
WRITTEN = ("name", *IDENTITY, "enabled")
WHERE_KEY_GOES = ("location", "provider_type", "base_url")  # a key is sealed for these (ADR-036 point 1)
PRICES = ("input_price", "output_price")  # ADR-036: written, not the model's identity
HostKey = tuple[str, str, str, str]  # base_url, provider_type, role, model_name
# ADR-042: the settings' revision, the settings row's updated_at in microseconds since the Unix epoch. Every save moves
# updated_at on (set_ai_settings), so a revision names one saved state of the workspace's settings; a workspace that
# never saved reads the defaults, revision 1, which no saved state has. The API gives it as a decimal string: past 2**53
# a JSON number would not come back from a browser as it was sent.
REVISION = "CAST(EXTRACT(EPOCH FROM {row}.updated_at) * 1000000 AS bigint)"
UNSAVED = 1

# ADR-036 point 6: an entry's last probe, as the write-back writes one (probe.WRITTEN_RESULT), else none: whether it
# was healthy, its version, and when it was checked, in UTC, if a Python datetime holds that (R1-01: one written in
# the year 10000 with an offset ahead of UTC may be in 9999 in UTC). Only these three are read: other keys of the
# object are not (R1-02). CASE takes its branches in order, so nothing is cast before the shape was checked.
_CHECKED_UTC = "CAST(capabilities->'probe'->>'checked_at' AS timestamptz) AT TIME ZONE 'UTC'"
PROBED = f"""CASE WHEN {probe.WRITTEN_RESULT} THEN
                 CASE WHEN extract(year FROM {_CHECKED_UTC}) BETWEEN 1 AND 9999 THEN
                     jsonb_build_object('healthy', capabilities->'probe'->'healthy', 'checked_at', {_CHECKED_UTC},
                                        'version', capabilities->'probe'->'version')
                 END
             END"""

# One statement, so the settings and the entries come from one snapshot even under READ COMMITTED.
READ_SETTINGS = f"""
    SELECT s.workspace_id IS NOT NULL AS stored, {REVISION.format(row="s")} AS revision,
           s.enabled, s.remote_content_policy, s.daily_budget, s.output_locale,
           s.routing_generation_public, s.routing_generation_private, s.routing_embedding, s.routing_rerank,
           COALESCE((SELECT json_agg(to_json(p) ORDER BY p.created_at, p.id)
                     FROM (SELECT created_at, id, name, location, role, provider_type,
                                  -- the server does not know a connector's model address (AIProvider.base_url)
                                  CASE WHEN location = 'connector' THEN '' ELSE base_url END AS base_url,
                                  model_name, connector_id, enabled,
                                  secret_ciphertext IS NOT NULL AS api_key_configured,
                                  capabilities->'prices'->'input' AS input_price,  -- ADR-036, null: not known
                                  capabilities->'prices'->'output' AS output_price,
                                  base_url AS stored_base_url,
                                  {fingerprint.stored()},  -- ADR-036: what version hashes; no key decrypted here
                                  {PROBED} AS probe
                           FROM provider_configs WHERE workspace_id = w.id) p),
                    '[]') AS providers,
           -- ADR-036: today, a UTC day, is what the workspace's runs cost: settled at their actual cost, or at their
           -- reservation while in flight or of unknown cost. Runs of host and connector entries are 0 by rule, so
           -- the sum does not depend on where an entry is now, nor on whether it still exists. Each run counts at
           -- most :most_shown, the largest amount shown (_spent_shown), so no day's sum is past what numeric holds.
           (SELECT COALESCE(sum(LEAST(COALESCE(r.actual_cost, r.reserved_cost), :most_shown)), 0) FROM ai_runs r
            WHERE r.workspace_id = w.id AND r.created_at >= day.start AND r.created_at < day.next) AS daily_spent,
           EXISTS (SELECT 1 FROM ai_runs r
                   WHERE r.workspace_id = w.id AND r.created_at >= day.start AND r.created_at < day.next
                     AND r.actual_cost IS NULL) AS daily_spent_unknown,
           -- ADR-042: a run sent with no ceiling whose cost is still unknown, which stops a budget (egress.TODAY)
           EXISTS (SELECT 1 FROM ai_runs r
                   WHERE r.workspace_id = w.id AND r.created_at >= day.start AND r.created_at < day.next
                     AND r.result -> 'ceiling_unknown' = 'true'::jsonb AND r.actual_cost IS NULL)
               AS daily_spent_unbounded
    FROM (SELECT CAST(:ws AS uuid) AS id) w
    -- the day of this statement, not of the transaction: a save that waited past midnight reads the new day (R3-07)
    CROSS JOIN (SELECT date_trunc('day', statement_timestamp(), 'UTC') AS start,
                       date_trunc('day', statement_timestamp(), 'UTC') + interval '24 hours' AS next) day
    LEFT JOIN ai_settings s ON s.workspace_id = w.id"""  # noqa: S608  # fingerprint.stored is constant SQL


def _decimal(amount: float | None) -> Decimal | None:
    """The amount itself, not a float8 (ADR-030): the shortest repr of a validated budget is its two-decimal form."""
    return None if amount is None else Decimal(repr(amount))


NOT_SHOWN = (
    "created_at",
    "base_url",
    "stored_base_url",
    "key_digest",
    "input_price_stored",
    "output_price_stored",
    "probe",
)


MOST_SHOWN = Decimal(sys.float_info.max)  # the largest double, exactly


def _spent_shown(spent: Decimal) -> float:
    """A day's spend as the response's JSON number, read as a double (ADR-030 point 1): the nearest double, except that
    an amount spent is never shown as nothing and one past the largest double is shown as that. The runs keep their
    exact costs; only what is shown is rounded."""
    shown = min(float(spent), sys.float_info.max)
    return shown if shown > 0 or spent == 0 else math.ulp(0.0)


def _probed(entry: Mapping[str, Any], version: str) -> tuple[bool | None, datetime | None]:
    """An entry's health and when it was checked, in UTC (AIProvider.healthy, last_checked_at): its last probe's
    result (PROBED), only while the version probed is the entry's own (ADR-036 point 6: changed since, it was another
    model, price or key), else null, as never probed."""
    found = entry["probe"]
    if found is None or found["version"] != version:
        return None, None
    return found["healthy"], datetime.fromisoformat(found["checked_at"]).replace(tzinfo=UTC)


def read_settings(conn: Connection, ws: UUID, hosts: Iterable[HostModel]) -> schemas.AISettings:
    row = conn.execute(text(READ_SETTINGS), {"ws": ws, "most_shown": MOST_SHOWN}).one()
    s = row._mapping if row.stored else DEFAULTS
    hosts = tuple(hosts)
    offered: set[HostKey] = {(m.base_url, m.provider_type, m.role, m.model_name) for m in hosts}
    return schemas.AISettings(
        revision=str(row.revision if row.stored else UNSAVED),
        enabled=s["enabled"],
        remote_content_policy=s["remote_content_policy"],
        daily_budget=None if s["daily_budget"] is None else float(s["daily_budget"]),
        embedding_dimension=1024,
        output_locale=s["output_locale"],
        routing=schemas.Routing(**{slot: s[f"routing_{slot}"] for slot in SLOTS}),
        providers=[_provider(e, offered) for e in row.providers],
        daily_spent=_spent_shown(row.daily_spent),
        daily_spent_unknown=row.daily_spent_unknown,
        daily_spent_unbounded=row.daily_spent_unbounded,
        host_models=[schemas.HostModelShown(**h.model_dump()) for h in hosts],
    )


def _provider(entry: Mapping[str, Any], offered: set[HostKey]) -> schemas.AIProvider:
    """An entry as getAISettings shows it; a host entry whose model the instance no longer offers is retired."""
    version = fingerprint.version(entry)
    healthy, checked = _probed(entry, version)
    return schemas.AIProvider(
        **{k: v for k, v in entry.items() if k not in NOT_SHOWN},
        base_url=shown_url(entry["base_url"]),
        version=version,
        healthy=healthy,
        last_checked_at=checked,
        # ADR-042: judged on the stored address, which the shown one may not be (shown_url)
        retired=entry["location"] == "host"
        and (entry["stored_base_url"], entry["provider_type"], entry["role"], entry["model_name"]) not in offered,
    )


def _stored_entries(conn: Connection, ws: UUID) -> dict[UUID, SimpleNamespace]:
    rows = conn.execute(
        text(
            # A connector entry has no address in the API (getAISettings reads it as ""), so it is compared as ""
            # too: an old row that still holds one is kept as GET shows it, not taken for another model (R4-01).
            """SELECT id, name, location, role, provider_type,
                      CASE WHEN location = 'connector' THEN '' ELSE base_url END AS base_url,
                      model_name, connector_id, enabled,
                      CAST(capabilities->'prices'->>'input' AS float8) AS input_price,
                      CAST(capabilities->'prices'->>'output' AS float8) AS output_price,
                      secret_ciphertext IS NOT NULL AS has_key, capabilities->>'key_mac' AS key_mac,
                      -- key material as the egress counts it: a key_mac without its ciphertext, a JSON null one too
                      capabilities->'key_mac' IS NOT NULL AS has_mac,
                      -- marked unreadable by the last hop, or no longer the ciphertext its digest was taken of
                      (capabilities ? 'key_unreadable' OR encode(sha256(secret_ciphertext), 'hex')
                          IS DISTINCT FROM capabilities->>'cipher_digest') AS key_damaged
               FROM provider_configs WHERE workspace_id = :ws ORDER BY created_at, id"""
        ),
        {"ws": ws},
    )
    return {row.id: SimpleNamespace(**row._asdict(), shown_base_url=shown_url(row.base_url)) for row in rows}


def _shown(entry: SimpleNamespace, field: str) -> Any:
    return entry.shown_base_url if field == "base_url" else getattr(entry, field)


def _as_stored(
    items: list[schemas.AIProviderWrite], stored: Mapping[UUID, SimpleNamespace], master: bytes | None
) -> list[schemas.AIProviderWrite]:
    """The entries as they would be stored. One without an id that equals an unclaimed stored entry, as getAISettings
    shows it, in every written field gets that entry's id, the earliest (created_at, id) such entry. Entries with ids
    claim theirs first, then those with a non-empty key, which also need the stored key_mac to be their key's, whether
    or not its ciphertext is still there (R2-04), then those without one (ADR-036 point 2). An address sent back as
    shown, at the same location, is the stored address (closing check C-01; re-check C2-01, C2-02), unless the entry
    becomes a fake sent with no address, which is what a remote fake has (4c-3b R1-02)."""
    claimed = {item.id for item in items if item.id is not None}
    free = [entry for entry in stored.values() if entry.id not in claimed]
    ids = [item.id for item in items]
    for keyed in (True, False):
        for i, item in enumerate(items):
            if ids[i] is not None or bool(item.api_key) != keyed:
                continue
            digest = _digest(master, item.api_key) if keyed else None
            match = next(
                (
                    e
                    for e in free
                    if all(_shown(e, f) == getattr(item, f) for f in (*WRITTEN, *PRICES))
                    # a keyed entry never comes here without a secret_key (503 first), nor with a key the rules refuse
                    and (not keyed or (digest is not None and e.key_mac == digest))
                ),
                None,
            )
            if match is not None:
                free.remove(match)
                ids[i] = match.id
    out = []
    for item, matched in zip(items, ids, strict=True):
        if matched != item.id:
            item = item.model_copy(update={"id": matched})
        entry = stored.get(item.id) if item.id is not None else None
        if entry is not None and item.location == entry.location and item.base_url == entry.shown_base_url:
            made_fake = item.provider_type == FAKE != entry.provider_type and item.base_url == ""  # 4c-3b R1-02
            item = item if made_fake else item.model_copy(update={"base_url": entry.base_url})
        out.append(item)
    return out


def _digest(master: bytes | None, api_key: str | None) -> str | None:
    """key_mac of a key that can be stored, None when it cannot (no secret_key, or a key the rules refuse)."""
    return keys.key_mac(master, api_key) if master and api_key and keys.well_formed(api_key) else None


def _key_kept(item: schemas.AIProviderWrite, stored: Mapping[UUID, Any]) -> bool:
    """Whether a stored key stays on the entry: none is given, and it goes where it was sealed for (ADR-036 point 2).
    A key_mac left without its ciphertext (a JSON null one too) counts, as the egress counts it as key material and
    sends nothing where no key may go (4c-3b R4-01)."""
    entry = stored.get(item.id) if item.id is not None else None
    return (
        item.api_key is None
        and item.location == "remote"  # a host or connector row with a key, written around the API, loses it
        and entry is not None
        and (entry.has_key or entry.has_mac)
        and _unchanged(item, stored, WHERE_KEY_GOES)
    )


def _unchanged(item: schemas.AIProviderWrite, stored: Mapping[UUID, Any], fields: tuple[str, ...] = IDENTITY) -> bool:
    entry = stored.get(item.id) if item.id is not None else None
    return entry is not None and all(getattr(item, f) == getattr(entry, f) for f in fields)


def _kept(item: schemas.AIProviderWrite, stored: Mapping[UUID, Any]) -> bool:
    """Whether a stored entry is kept as the module docstring describes: exempt from the host or connector rule."""
    entry = stored.get(item.id) if item.id is not None else None
    if entry is None:
        return False
    if item.location == "host":
        return _kept_as_host(item, stored)
    if item.location == "remote":
        return not item.enabled and item.api_key is None and _unchanged(item, stored)
    return entry.connector_id == item.connector_id and (entry.enabled or not item.enabled)


def _kept_as_host(item: schemas.AIProviderWrite, stored: Mapping[UUID, Any]) -> bool:
    """Kept as a host entry the instance dropped is (ADR-030 point 2): same name and identity, switched off."""
    return not item.enabled and item.api_key is None and _unchanged(item, stored, ("name", *IDENTITY))


def _entry_problems(
    item: schemas.AIProviderWrite, hosts: set[HostKey], connectors: Mapping[UUID, str]
) -> tuple[list[str], str | None]:
    """Sub-paths of one entry that break the location rules, and the one (if any) that breaks the host list, the
    connector's state or the remote address rule, which a kept entry is exempt from; "" stands for the whole entry."""
    if item.location == "host":
        known = (item.base_url, item.provider_type, item.role, item.model_name) in hosts
        return (["connector_id"] if item.connector_id is not None else []), (None if known else "")
    if item.location == "connector":
        state = connectors.get(item.connector_id) if item.connector_id is not None else None
        fixed = [
            field
            for field, bad in (
                ("base_url", item.base_url != ""),
                ("role", item.role != "generation"),
                ("connector_id", state is None),  # not a connector of this workspace
            )
            if bad
        ]
        return fixed, ("connector_id" if state not in (None, "active") else None)
    address = address_taken("remote", item.provider_type, item.base_url)  # a remote fake has none (ADR-036 point 10)
    return (["connector_id"] if item.connector_id is not None else []), (None if address else "base_url")


def _connector_states(
    conn: Connection,
    ws: UUID,
    items: list[schemas.AIProviderWrite],
    stored: Mapping[UUID, Any],
    routing: schemas.Routing,
    before: Mapping[str, Any],
) -> dict[UUID, str]:
    """States of the connectors the request binds. Only those whose state decides the outcome are read FOR SHARE, in id
    order (R1-01): an entry bound anew, rebound or switched on, and one a routing slot newly names. A revocation in
    flight then finishes first and its state is what is read. A binding kept as stored is read without a lock, so a
    request that changes none waits for no connector (R2-01, R4-02)."""
    bound = {item.connector_id for item in items if item.location == "connector" and item.connector_id}
    if not bound:
        return {}
    named = {getattr(routing, slot) for slot in SLOTS if getattr(routing, slot) != before[f"routing_{slot}"]}
    deciding = {
        item.connector_id
        for item in items
        if item.location == "connector" and item.connector_id and (not _kept(item, stored) or item.id in named)
    }
    query = "SELECT id, state FROM model_connectors WHERE workspace_id = :ws AND id = ANY(:ids)"
    states = {row.id: row.state for row in conn.execute(text(query), {"ws": ws, "ids": list(bound)})}
    if deciding:
        locked = conn.execute(text(query + " ORDER BY id FOR SHARE"), {"ws": ws, "ids": sorted(deciding)})
        states.update({row.id: row.state for row in locked})
    return states


def _check_entries(
    items: list[schemas.AIProviderWrite],
    stored: Mapping[UUID, Any],
    hosts: set[HostKey],
    connectors: Mapping[UUID, str],
    fake_registered: bool,
    left_out: set[int],
) -> tuple[list[str], set[UUID]]:
    """Problems as field paths, and the ids of kept entries exempt from the host, connector or fake rule they now
    break. `left_out`: the items sent without a base_url, which ADR-030 point 2 compares as null."""
    problems: list[str] = []
    stale: set[UUID] = set()
    seen: set[UUID] = set()
    for i, item in enumerate(items):
        at = f"body.providers.{i}"
        if item.id is not None:
            if item.id not in stored or item.id in seen:
                problems.append(f"{at}.id")
            seen.add(item.id)
        if item.provider_type == FAKE and not fake_registered:  # ADR-036 point 10
            if item.id is not None and i not in left_out and _kept_as_host(item, stored):  # R2-01
                stale.add(item.id)
            else:
                problems.append(f"{at}.provider_type")
        problems += [f"{at}.{field}" for field in _key_problems(item)]
        if item.location != "remote":  # ADR-036: host and connector entries are not billed
            problems += [f"{at}.{price}" for price in PRICES if getattr(item, price) is not None]
        fixed, live = _entry_problems(item, hosts, connectors)
        problems += [f"{at}.{field}" for field in fixed]
        if live is not None and item.id is not None and _kept(item, stored):
            stale.add(item.id)  # a host model the instance dropped, a revoked connector, an address it refuses
        elif live is not None:
            problems.append(f"{at}.{live}" if live else at)
        # A key goes only over HTTPS (ADR-036 point 1), whether entered now or kept, so a kept one needs an https
        # address (a remote fake has none, 4c-3b R2-03): "" deletes it and saves the rest. An entry kept as stored
        # because the settings no longer take its address (`stale`) can only be sent back as it is, api_key null
        # (ADR-036 point 2), and the last hop never sends to it (bad_url): it is not refused, so it never stops a
        # save (R2-02).
        if _key_kept(item, stored) and not _https(item) and item.id not in stale:
            problems.append(f"{at}.base_url")
    return list(dict.fromkeys(problems)), stale  # a field once, if two rules refuse it


def _key_problems(item: schemas.AIProviderWrite) -> list[str]:
    """The fields a non-empty key refuses, whatever stored entry the item is taken for: only a remote entry takes a
    key, one the key rule allows (ADR-036 point 2), and only at an https address (point 1): one the settings take for
    a remote entry of its adapter (none for a fake, 4c-3b R3-02) and whose scheme is https, so not another scheme
    (R4-01) nor a string that only looks like one (R5-01). The rest of the check refuses such an address too, whatever
    entry the item is taken for."""
    if not item.api_key:
        return []
    fields = ["api_key"] if item.location != "remote" or not keys.well_formed(item.api_key) else []
    return [*fields, "base_url"] if item.location == "remote" and not _https(item) else fields


def _https(item: schemas.AIProviderWrite) -> bool:
    """Whether the item's address is an https one a remote entry of its adapter may have (a remote fake has none)."""
    address = item.base_url
    return address_taken("remote", item.provider_type, address) and urlsplit(address).scheme == "https"


def _refuse_model_changes_of_referenced(
    conn: Connection, ws: UUID, items: list[schemas.AIProviderWrite], stored: Mapping[UUID, Any]
) -> None:
    """409 when an entry that AI runs or an embedding profile refer to would become another model (ADR-030)."""
    changed = sorted(item.id for item in items if item.id is not None and not _unchanged(item, stored))
    if not changed:
        return
    conn.execute(
        text("SELECT id FROM provider_configs WHERE workspace_id = :ws AND id = ANY(:ids) ORDER BY id FOR UPDATE"),
        {"ws": ws, "ids": changed},
    )
    referenced = conn.execute(
        text(
            """SELECT EXISTS (SELECT 1 FROM embedding_profiles
                              WHERE workspace_id = :ws AND provider_config_id = ANY(:ids))
                   OR EXISTS (SELECT 1 FROM ai_runs WHERE workspace_id = :ws AND provider_config_id = ANY(:ids))"""
        ),
        {"ws": ws, "ids": changed},
    ).scalar_one()
    if referenced:
        raise ApiError("provider_in_use", "模型条目已有使用记录或嵌入配置，不能改成别的模型，可以另加一个条目。")


def _save_entries(
    conn: Connection, ws: UUID, items: list[schemas.AIProviderWrite], stored: Mapping[UUID, Any], master: bytes | None
) -> dict[UUID, Any]:
    """Adds or replaces the listed entries, with their keys, and returns them by id."""
    saved = {}
    for item in items:
        row = conn.execute(
            text(
                # Created after every entry of the workspace, so a retried save maps its entries as the first did
                # (ADR-036 point 2): when inserted, not when the transaction began, after any a writer that took the
                # settings row first committed; and after a stored time the clock has gone back past (R2-01). The
                # settings row, held, keeps others from adding entries meanwhile.
                """INSERT INTO provider_configs(workspace_id, name, location, role, provider_type, base_url,
                                                model_name, connector_id, enabled, capabilities, created_at)
                   VALUES (:ws, :name, :location, :role, :provider_type, :base_url, :model_name, :connector_id,
                           :enabled, jsonb_build_object('prices', CAST(:prices AS jsonb)),
                           GREATEST(clock_timestamp(), (SELECT max(created_at) + interval '1 microsecond'
                                                        FROM provider_configs WHERE workspace_id = :ws)))
                   RETURNING id, role, location"""
                if item.id is None
                else """UPDATE provider_configs SET name = :name, location = :location, role = :role,
                          provider_type = :provider_type, base_url = :base_url, model_name = :model_name,
                          connector_id = :connector_id, enabled = :enabled,
                          capabilities = jsonb_set(capabilities, '{prices}', CAST(:prices AS jsonb)),
                          -- not in the API, T029 decides its fate; a non-remote entry must keep it disabled
                          remote_policy = CASE WHEN :location = 'remote' THEN remote_policy ELSE 'disabled' END
                        WHERE id = :id AND workspace_id = :ws
                        RETURNING id, role, location"""
            ),
            item.model_dump(exclude={"api_key", "input_price", "output_price"})
            | {"ws": ws, "prices": json.dumps({"input": item.input_price, "output": item.output_price})},
        ).one()
        saved[row.id] = row
        _save_key(conn, ws, row.id, item, stored, master)
    return saved


def _save_key(
    conn: Connection, ws: UUID, entry_id: UUID, item: schemas.AIProviderWrite, stored: Mapping[UUID, Any],
    master: bytes | None,
) -> None:  # fmt: skip
    """ADR-036 points 1 and 2: keeps, seals or drops the entry's key. Without a secret_key a non-empty key is not
    sealed; the request is then refused (503) and rolled back."""
    entry = stored.get(item.id) if item.id is not None else None
    if item.api_key is None:
        stays = item.location == "remote" and _unchanged(item, stored, WHERE_KEY_GOES)
        if entry is not None and not stays and (entry.has_key or entry.has_mac):
            # not for the new address, or the entry is not remote: the key goes, and so does a key_mac left without
            # its ciphertext, which the version would otherwise still count (R3-01)
            conn.execute(text(DROP_KEY), {"ws": ws, "id": entry_id})
        return  # otherwise kept as stored, a ciphertext to repair included, or none to keep
    digest = _digest(master, item.api_key)
    if master is None or not item.api_key or digest is None:
        if item.api_key == "":  # deleted
            conn.execute(text(DROP_KEY), {"ws": ws, "id": entry_id})
        return
    same = entry is not None and entry.has_key and not entry.key_damaged and entry.key_mac == digest
    if same and _unchanged(item, stored, WHERE_KEY_GOES):
        return  # the same key, readable, for the same address: its ciphertext and the version stay
    sealed = keys.seal(
        master, item.api_key, keys.associated_data(ws, entry_id, item.location, item.provider_type, item.base_url)
    )
    conn.execute(
        text(SEAL_KEY),
        {"ws": ws, "id": entry_id, "sealed": sealed, "mac": digest, "digest": keys.cipher_digest(sealed)},
    )


SEAL_KEY = """UPDATE provider_configs SET secret_ciphertext = :sealed,
                     capabilities = (capabilities - 'key_unreadable')
                                    || jsonb_build_object('key_mac', CAST(:mac AS text),
                                                          'cipher_digest', CAST(:digest AS text))
              WHERE id = :id AND workspace_id = :ws"""
DROP_KEY = """UPDATE provider_configs SET secret_ciphertext = NULL,
                     capabilities = capabilities - 'key_mac' - 'cipher_digest' - 'key_unreadable'
              WHERE id = :id AND workspace_id = :ws"""


def _routing_problems(
    routing: schemas.Routing, entries: dict[UUID, Any], before: Mapping[str, Any], stale: set[UUID]
) -> list[str]:
    problems = []
    for slot, (role, locations) in SLOTS.items():
        target = getattr(routing, slot)
        entry = entries.get(target) if target is not None else None
        if target is not None and (
            entry is None
            or entry.role != role
            or entry.location not in locations
            or (target in stale and target != before[f"routing_{slot}"])  # newly routed to a stale entry
        ):
            problems.append(f"body.routing.{slot}")
    return problems


def _remove_entries(conn: Connection, ws: UUID, ids: list[UUID]) -> None:
    # ai_runs no longer blocks the delete itself (ADR-036: it keeps its runs, their entry set to null), but until the
    # egress records each run's model identity (T029) an entry a run used is kept, as before. Locked first (FOR
    # UPDATE waits for the egress's FOR KEY SHARE), so no run is recorded between this check and the delete.
    conn.execute(
        text("SELECT 1 FROM provider_configs WHERE workspace_id = :ws AND id = ANY(:ids) ORDER BY id FOR UPDATE"),
        {"ws": ws, "ids": ids},
    )
    used = conn.execute(
        text("SELECT EXISTS (SELECT 1 FROM ai_runs WHERE workspace_id = :ws AND provider_config_id = ANY(:ids))"),
        {"ws": ws, "ids": ids},
    ).scalar_one()
    if used:
        raise ApiError("provider_in_use", "模型条目已有使用记录，不能删除，可以停用。")
    try:
        conn.execute(
            text("DELETE FROM provider_configs WHERE workspace_id = :ws AND id = ANY(:ids)"), {"ws": ws, "ids": ids}
        )
    except IntegrityError as exc:
        if getattr(exc.orig, "sqlstate", None) != FOREIGN_KEY_VIOLATION:
            raise
        raise ApiError("provider_in_use", "模型条目已有使用记录，不能删除，可以停用。") from None


@router.get(PATH, operation_id="getAISettings")
def get_ai_settings(
    ctx: Annotated[AuthContext, Depends(authenticated_transaction(GET_AI_SETTINGS), scope="function")],
) -> schemas.AISettings:
    return read_settings(ctx.conn, ctx.principal.workspace_id, ctx.config.host_models)


@router.put(PATH, operation_id="setAISettings")
def set_ai_settings(
    body: schemas.AISettingsWrite,
    ctx: Annotated[AuthContext, Depends(authenticated_transaction(SET_AI_SETTINGS), scope="function")],
    if_match: Annotated[str | None, Depends(precondition.optional_if_match)],
) -> schemas.AISettings:
    conn, ws = ctx.conn, ctx.principal.workspace_id
    master = ctx.config.master_key
    if master is None and any(item.api_key for item in body.providers):
        # ADR-036 point 1. A key's own 422s hold however the entries are matched, so they come first (R3-02); then
        # 503, before anything is matched: a keyed entry cannot be told apart from another without its digest, so
        # no 422 judged on a guess hides it (R2-03).
        early = [
            f"body.providers.{i}.{field}" for i, item in enumerate(body.providers) for field in _key_problems(item)
        ]
        if early:
            raise ApiError("invalid_request", "AI 设置不符合要求。", details={"fields": early})
        raise ApiError("encryption_unavailable")
    # Creating the row first gives concurrent writers of this workspace one row to queue on.
    created = conn.execute(
        text("INSERT INTO ai_settings(workspace_id) VALUES (:ws) ON CONFLICT DO NOTHING RETURNING true"), {"ws": ws}
    ).one_or_none()
    row = conn.execute(
        text(
            f"""SELECT routing_generation_public, routing_generation_private, routing_embedding, routing_rerank,
                      {REVISION.format(row="ai_settings")} AS revision
               FROM ai_settings WHERE workspace_id = :ws FOR UPDATE"""  # noqa: S608  # REVISION is constant SQL
        ),
        {"ws": ws},
    ).one()
    # ADR-042: a request naming another revision than the one now stored meets 412 before any rule judged on the
    # stored settings, under the row's lock; a row this request created holds the defaults, which it read as UNSAVED.
    if if_match is not None:
        precondition.require(if_match, UNSAVED if created is not None else row.revision)
    before = {k: v for k, v in row._mapping.items() if k != "revision"}
    stored = _stored_entries(conn, ws)
    items = _as_stored(body.providers, stored, master)
    hosts: set[HostKey] = {(m.base_url, m.provider_type, m.role, m.model_name) for m in ctx.config.host_models}
    connectors = _connector_states(conn, ws, items, stored, body.routing, before)
    fake_registered = ctx.request.app.state.fake is not None
    left_out = {i for i, item in enumerate(body.providers) if "base_url" not in item.model_fields_set}
    problems, stale = _check_entries(items, stored, hosts, connectors, fake_registered, left_out)
    saved: dict[UUID, Any] = {}
    if not problems:
        saved = _save_entries(conn, ws, items, stored, master)
        problems = _routing_problems(body.routing, saved, before, stale)
    if problems:
        # Raising rolls the whole transaction back, entries saved above included.
        raise ApiError("invalid_request", "AI 设置不符合要求。", details={"fields": problems})
    # Only a request that passes every 422 rule meets the 409 (ADR-030); `stored` is the snapshot read before saving.
    _refuse_model_changes_of_referenced(conn, ws, items, stored)
    conn.execute(
        text(
            """UPDATE ai_settings SET enabled = :enabled, remote_content_policy = :remote_content_policy,
                      daily_budget = :daily_budget, output_locale = :output_locale,
                      routing_generation_public = :generation_public, routing_generation_private = :generation_private,
                      routing_embedding = :embedding, routing_rerank = :rerank,
                      -- ADR-042: never the same twice, so no later save reads as the revision a client holds
                      updated_at = greatest(clock_timestamp(), updated_at + interval '1 microsecond')
               WHERE workspace_id = :ws"""
        ),
        body.model_dump(include={"enabled", "remote_content_policy", "output_locale"})
        | {"daily_budget": _decimal(body.daily_budget)}
        | body.routing.model_dump()
        | {"ws": ws},
    )
    removed = list(stored.keys() - saved.keys())
    if removed:  # after the routing update, so the settings row no longer points at them
        _remove_entries(conn, ws, removed)
    return read_settings(conn, ws, ctx.config.host_models)
