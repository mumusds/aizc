"""The fake model (ADR-036 point 10): what tests use in place of a real model, never production.

Only test code makes one and hands it to the egress (`egress.send(..., fake=...)`); no production entry point (the
`techvault` command, the API and worker processes) makes one or has a setting that would. An entry is the fake's when
its provider_type is `fake`; without a registered fake the egress refuses it (`fake_unavailable`). The egress makes
every decision for it as for any entry (switches, policy, prices, the run it records) and its last decision too. The
fake then receives the request (`receive`) while that decision's locks are held, where a real request is written,
and answers it (`answer`) once they are let go, where a real reply is read, in place of the network, with no
connection made. The egress waits for each until the call's deadline only, and takes the request (`take`) itself,
still under the locks, once it was received in time: a request not taken was not written.

It answers by fixed rules, reporting as many input tokens as the request's text has UTF-8 bytes and, for generation, as
many output tokens as its reply's: a reply longer than the request's `max_tokens` is cut to its first whole characters
within that many bytes (one character at least; none for 0), and reports no more than `max_tokens`, as a model writes no
more than it was let (an overrun is `fake-cost-<amount>`'s). It reports the cost those tokens make at the entry's prices
when both are known. By role: generation gives a fixed JSON naming the purpose, or what the test registered for that
purpose; embedding gives one 1024-number vector per input, fixed by the input's SHA-256; rerank scores the documents in
the order they came. The model name makes the exceptions:

- `fake-cost-<amount>`: reports that cost (digits, with or without a fraction, written as they are), which may be more
  than the call's ceiling (to check an overrun);
- `fake-cost-unknown`: reports neither usage nor cost;
- `fake-down`: always 503;
- `fake-flaky`: 503 the first time an entry is called, then answers;
- `fake-lost`: the request was written and its reply lost (the run's state is then `unknown`).

It records each call it took (the entry and the purpose), for tests to count.
"""

import hashlib
import json
import math
import re
import threading
import time
from collections.abc import Mapping
from dataclasses import dataclass, replace
from decimal import Decimal
from typing import Any
from uuid import UUID

from app.ai import adapter, outbound
from app.config import plain_http_url

PROVIDER_TYPE = "fake"


def address_taken(location: str, provider_type: str, address: str) -> bool:
    """Whether a stored address is one setAISettings takes for an entry at `location` with `provider_type`, so one the
    last hop sends to, and the fingerprint counts as such (ADR-036 points 6 and 10): a remote fake entry connects
    nowhere, so its only address is none (""); any other host or remote entry's is an http(s) address (plain_http_url).
    A connector entry's address is the connector's own: not asked here."""
    if location == "remote" and provider_type == PROVIDER_TYPE:
        return address == ""
    return plain_http_url(address)


STATED_COST = re.compile(r"fake-cost-(\d+(?:\.\d+)?)")


def vector(text: str) -> list[float]:
    """A unit vector of EMBEDDING_DIMENSION numbers fixed by the text's SHA-256."""
    seed = hashlib.sha256(text.encode("utf-8")).digest()
    values: list[float] = []
    for block in range(adapter.EMBEDDING_DIMENSION // 8):  # eight 32-bit numbers per SHA-256 block
        digest = hashlib.sha256(seed + block.to_bytes(4, "big")).digest()
        values.extend(int.from_bytes(digest[i : i + 4], "big") / 2**31 - 1 for i in range(0, 32, 4))
    norm = math.sqrt(sum(v * v for v in values))
    return [v / norm for v in values]


def _usage_json(fields: Mapping[str, int | Decimal]) -> str:
    """A usage object whose numbers are written exactly as given (a Decimal as its own digits, never a float)."""
    return "{" + ", ".join(f"{json.dumps(name)}: {value}" for name, value in fields.items()) + "}"


def _within_bytes(text: str, most: int) -> str:
    """The first whole characters of `text` whose UTF-8 bytes are at most `most`; its first character at least."""
    size, kept = 0, 0
    for character in text:
        size += len(character.encode("utf-8"))
        if size > most and kept:
            break
        kept += 1
    return text[:kept]


@dataclass(frozen=True)
class Request:
    """A request the fake took, with what it knew when it took it."""

    entry: UUID
    purpose: str
    role: str
    model: str
    body: Mapping[str, Any]
    prices: adapter.Prices
    first: bool = False  # the first call to its entry (fake-flaky); known once taken
    registered: str | None = None  # the generation reply registered for its purpose, if any; known once taken


class Fake:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self.calls: list[tuple[UUID, str]] = []  # (entry, purpose) of each call that reached the fake, in order
        self._replies: dict[str, str] = {}
        self._answered: set[UUID] = set()  # entries called before (fake-flaky)

    def reply_for(self, purpose: str, content: str) -> None:
        """What generation calls for `purpose` get back from now on, in place of the fixed JSON."""
        with self._lock:
            self._replies[purpose] = content

    def receive(
        self, entry: UUID, purpose: str, role: str, model: str, body: Mapping[str, Any], prices: adapter.Prices
    ) -> Request:
        """Receives a request the egress writes to a fake entry, under the last decision's locks: the part of writing
        it a test may slow down or hold up (the egress waits for it until the call's deadline only). It is not taken
        yet (`take`)."""
        return Request(entry, purpose, role, model, body, prices)

    def take(self, request: Request, end: float) -> Request:
        """Takes a request received in time: the egress calls this itself, still under the last decision's locks, so
        a request is taken while they are held or not at all. Records the call. It waits for the fake's own lock
        until `end` (the call's deadline, time.monotonic) only, and takes nothing after it: the request was then not
        written (raises Unavailable, `timed_out`)."""
        if not self._lock.acquire(timeout=max(0.0, end - time.monotonic())):
            raise outbound.Unavailable("timed_out", sent=False)
        try:
            if time.monotonic() >= end:
                raise outbound.Unavailable("timed_out", sent=False)
            self.calls.append((request.entry, request.purpose))
            first = request.entry not in self._answered
            self._answered.add(request.entry)
            registered = self._replies.get(request.purpose)
        finally:
            self._lock.release()
        return replace(request, first=first, registered=registered)

    def answer(self, request: Request) -> outbound.Reply:
        """The reply to a request taken, read once the locks are let go; raises Unavailable for `fake-lost`."""
        role, model, body = request.role, request.model, request.body
        if model == "fake-down" or (model == "fake-flaky" and request.first):
            return outbound.Reply(503, b'{"error": "the fake model is down"}')
        if model == "fake-lost":
            raise outbound.Unavailable("connection_failed", sent=True)
        reply: dict[str, Any]
        outputs = 0
        if role == "generation":
            registered = request.registered
            content = registered if registered is not None else json.dumps({"fake": True, "purpose": request.purpose})
            most = body.get("max_tokens")
            outputs = len(content.encode("utf-8"))
            if isinstance(most, int) and not isinstance(most, bool) and outputs > most >= 0:
                content = _within_bytes(content, most) if most else ""
                outputs = min(len(content.encode("utf-8")), most)
            reply = {"choices": [{"index": 0, "message": {"role": "assistant", "content": content}}]}
        elif role == "embedding":
            reply = {"data": [{"index": i, "embedding": vector(t)} for i, t in enumerate(adapter.texts(role, body))]}
        else:  # rerank: the documents keep the order they came in
            given = body.get("documents")
            documents = [d for d in given if isinstance(d, str)] if isinstance(given, list) else []
            reply = {
                "results": [{"index": i, "relevance_score": 1 - i / len(documents)} for i in range(len(documents))]
            }
        text = json.dumps(reply)
        if model == "fake-cost-unknown":
            return outbound.Reply(200, text.encode("utf-8"))
        inputs = sum(len(t.encode("utf-8")) for t in adapter.texts(role, body))
        stated = STATED_COST.fullmatch(model)
        cost = (
            Decimal(stated.group(1)) if stated else adapter.priced(request.prices, adapter.Usage(None, inputs, outputs))
        )
        fields: dict[str, int | Decimal] = {"prompt_tokens": inputs, "completion_tokens": outputs}
        if cost is not None:
            fields["cost"] = cost
        return outbound.Reply(200, (text[:-1] + ', "usage": ' + _usage_json(fields) + "}").encode("utf-8"))
