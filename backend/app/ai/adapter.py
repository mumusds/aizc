"""What a call sends to each role on the OpenAI-compatible interface and what it must get back (docs/12 section 2;
ADR-036 point 9), and what a reply says of what it cost (ADR-036 point 4).

A reply is read as JSON with every number that has a fraction or an exponent kept as a Decimal, so a reported cost is
the decimal the model wrote, never a binary approximation of it; NaN and infinity are not JSON and make a reply that
is not one. What a role must give back decides whether the call succeeded; the usage and its cost are optional and
read apart from it, so a reply that has them but not its output still fails, and one without them still succeeds.
"""

import json
from collections.abc import Mapping
from dataclasses import dataclass
from decimal import Decimal
from typing import Any

PATHS = {"generation": "/chat/completions", "embedding": "/embeddings", "rerank": "/rerank"}  # appended to base_url
EMBEDDING_DIMENSION = 1024  # D15; embedding_profiles.dimension
MILLION = Decimal(1_000_000)  # prices are dollars per million tokens (ADR-036 point 3)


@dataclass(frozen=True)
class Prices:
    """An entry's prices in dollars per million tokens, each None when not known (ADR-036 point 3)."""

    input: Decimal | None
    output: Decimal | None

    @property
    def known(self) -> bool:
        return self.input is not None and self.output is not None


@dataclass(frozen=True)
class Usage:
    """What a reply reports of itself, each None when it does not report it (or reports something else)."""

    cost: Decimal | None  # usage.cost: finite and not negative
    input_tokens: int | None  # usage.prompt_tokens
    output_tokens: int | None  # usage.completion_tokens; 0 for embedding and rerank, which have no output tokens


NOTHING = Usage(None, None, None)


def _no_constant(name: str) -> Any:
    raise ValueError(f"not a JSON number: {name}")


def parse(body: bytes) -> Any:
    """The reply as JSON (fractions and exponents as Decimal); None if it is not JSON."""
    try:
        return json.loads(body, parse_float=Decimal, parse_constant=_no_constant)
    except (ValueError, RecursionError):  # UnicodeDecodeError and JSONDecodeError are ValueErrors
        return None


def _number(value: Any) -> bool:
    """A finite JSON number; true and false are not numbers."""
    if isinstance(value, bool):
        return False
    return isinstance(value, int) or (isinstance(value, Decimal) and value.is_finite())


def _count(value: Any) -> int | None:
    """A token count or an index: a whole number, not negative, that a bigint column holds."""
    return value if isinstance(value, int) and not isinstance(value, bool) and 0 <= value < 2**63 else None


def _cost(value: Any) -> Decimal | None:
    """A reported cost: a finite number, not negative, of at most 40 digits between 10^-40 and 10^15 dollars; anything
    else (a number the database's numeric could not hold, say) counts as not reported."""
    if not _number(value) or value < 0:
        return None
    cost = Decimal(value)
    if cost == 0:
        return cost
    return cost if len(cost.as_tuple().digits) <= 40 and -40 <= cost.adjusted() <= 15 else None


def _first(items: Any) -> Any:
    return items[0] if isinstance(items, list) and items else None


def conforms(role: str, reply: Any) -> bool:
    """Whether a parsed reply carries what its role must give back (ADR-036 point 9)."""
    if not isinstance(reply, dict):
        return False
    if role == "generation":
        choice = _first(reply.get("choices"))
        message = choice.get("message") if isinstance(choice, dict) else None
        return isinstance(message, dict) and isinstance(message.get("content"), str)
    if role == "embedding":
        item = _first(reply.get("data"))
        vector = item.get("embedding") if isinstance(item, dict) else None
        return isinstance(vector, list) and len(vector) == EMBEDDING_DIMENSION and all(_number(v) for v in vector)
    if role == "rerank":
        results = reply.get("results")
        return (
            isinstance(results, list)
            and bool(results)
            and all(
                isinstance(r, dict) and _count(r.get("index")) is not None and _number(r.get("relevance_score"))
                for r in results
            )
        )
    return False


def usage(role: str, reply: Any) -> Usage:
    """What a parsed reply reports of its usage and cost (ADR-036 point 4)."""
    reported = reply.get("usage") if isinstance(reply, dict) else None
    if not isinstance(reported, dict):
        return NOTHING
    inputs = _count(reported.get("prompt_tokens"))
    outputs = _count(reported.get("completion_tokens"))
    if role != "generation" and "completion_tokens" not in reported and inputs is not None:
        outputs = 0  # an embedding or a rerank produces no output tokens (ADR-036 point 3)
    return Usage(_cost(reported.get("cost")), inputs, outputs)


def priced(prices: Prices, used: Usage) -> Decimal | None:
    """What a reply cost by its token counts at `prices`, exactly; None when either is not known."""
    if prices.input is None or prices.output is None or used.input_tokens is None or used.output_tokens is None:
        return None
    return (used.input_tokens * prices.input + used.output_tokens * prices.output) / MILLION


def _strings(items: Any) -> list[str]:
    return [item for item in items if isinstance(item, str)] if isinstance(items, list) else []


def texts(role: str, body: Mapping[str, Any]) -> list[str]:
    """The pieces of text a request gives a model: each message's content, each input, the query and each document."""
    if role == "generation":
        messages = body.get("messages")
        return _strings(
            [m.get("content") for m in messages if isinstance(m, dict)] if isinstance(messages, list) else []
        )
    if role == "embedding":
        given = body.get("input")
        return [given] if isinstance(given, str) else _strings(given)
    if role == "rerank":
        query = body.get("query")
        return ([query] if isinstance(query, str) else []) + _strings(body.get("documents"))
    return []
