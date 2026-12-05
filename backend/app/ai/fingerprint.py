"""An AI entry's fingerprint (ADR-036 point 6, `AIProvider.version`): what a probe is confirmed for.

getAISettings shows it, testAIProvider compares the version a user confirmed with it, and the egress compares a probe
job's with it before each attempt. Each reads the entry's model identity, its stored address, and `STORED` (what
the fingerprint hashes besides), and hashes them with `version`.
"""

import hashlib
import json
from collections.abc import Mapping
from decimal import Decimal, InvalidOperation, localcontext
from typing import Any

from app.ai.adapter import EXACT
from app.ai.fake import PROVIDER_TYPE as FAKE
from app.config import plain_http_url, shown_url

MOST_STORED = 256  # characters of a stored value read as they are


def _bounded(value: str, name: str) -> str:
    """A stored text as jsonb: up to MOST_STORED characters, a JSON string of it as it is (read as that str), and none
    (NULL) as none, so a valid entry keeps its version; a longer one (only ever written around the API) as
    {"sha256": its hex digest}, worked out by the database: never read in full, still told apart from another, and
    from any short text (one spelling the digest included, R5-01)."""
    return (
        f"CASE WHEN length({value}) > {MOST_STORED}"
        f" THEN jsonb_build_object('sha256', encode(sha256(convert_to({value}, 'UTF8')), 'hex'))"
        f" ELSE to_jsonb({value}) END AS {name}"
    )


def _stored_price(alias: str, side: str) -> str:
    """A price as stored, to its last digit: a JSON number as its exact amount with no trailing zeros of its fraction
    (1.50 and 1.5, 1e2 and 100 alike, however many zeros: before it is bounded, R2-01), anything else as its JSON text;
    JSON null and a missing price are both NULL."""
    price = f"{alias}capabilities->'prices'->'{side}'"
    return (
        f"CASE WHEN jsonb_typeof({price}) = 'number' THEN trim_scale(({price})::numeric)::text"
        f" ELSE NULLIF(({price})::text, 'null') END"
    )


def stored(alias: str = "") -> str:
    """SQL over provider_configs (`alias` with its dot, if any): each price as stored (`_stored_price`) and the keyed
    digest of the key, each bounded (`_bounded`)."""
    return ", ".join((
        _bounded(_stored_price(alias, "input"), "input_price_stored"),
        _bounded(_stored_price(alias, "output"), "output_price_stored"),
        _bounded(f"{alias}capabilities->>'key_mac'", "key_digest"),
    ))  # fmt: skip


def _price(stored: str | dict[str, str] | None) -> str | dict[str, str] | None:
    """A stored price (its JSON text, or a long one's digest, `_bounded`) as version hashes it: a number as its exact
    amount, one way however it is written (1.50 and 1.5 alike: a save rewrites 1.50 as 1.5 and the egress prices them
    alike), to its last digit (read as doubles, prices stored around setAISettings could differ and hash alike; T029
    slice 4a R2-01, R3-01); any other JSON value as its text, and a digest as it is."""
    if not isinstance(stored, str):
        return stored
    try:
        amount = Decimal(stored)
    except InvalidOperation:  # a string, true, an object: never a price the egress takes
        return stored
    with localcontext(EXACT):  # normalize rounds to the context's precision: none here
        return str(amount.normalize())


def version(entry: Mapping[str, Any]) -> str:
    """ADR-036: an entry's fingerprint, what a probe is confirmed for: its model identity, its prices and the keyed
    digest of its key (key_mac), never the key, so encrypting the same key again keeps it. Any change to them is a new
    version. The address counts as getAISettings shows it, with whether the stored one (`stored_base_url`) is plain: a
    stored address that is not plain may hide a secret in what is not shown, and the last hop never sends to it, so the
    fingerprint must not hash it (R3-06). A remote fake entry's only address is none (`fake.address_taken`), which
    keeps the version it had before that rule; one with any address is marked, so it is told apart from the empty one
    (both may show as "") and from every version given before the rule (4c-3b R1-01, R2-02). A connector's address is
    the connector's own, so it does not count. The
    prices count as the amounts stored (`_price`); a stored value too long to read counts as its digest (`_bounded`)."""
    address_stored = entry["stored_base_url"]
    address = (
        ["", True] if entry["location"] == "connector" else [shown_url(address_stored), plain_http_url(address_stored)]
    )
    if entry["location"] == "remote" and entry["provider_type"] == FAKE and address_stored != "":
        address.append("fake_with_an_address")
    canonical = [
        entry["location"], entry["role"], entry["provider_type"], *address, entry["model_name"],
        None if entry["connector_id"] is None else str(entry["connector_id"]),
        _price(entry["input_price_stored"]), _price(entry["output_price_stored"]), entry["key_digest"],
    ]  # fmt: skip
    return hashlib.sha256(json.dumps(canonical, separators=(",", ":")).encode("utf-8")).hexdigest()
