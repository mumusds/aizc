"""What a call sends to each role on the OpenAI-compatible interface and what it must get back (docs/12 section 2;
ADR-036 point 9), and what a reply says of what it cost (ADR-036 point 4).

A reply is read as JSON with every number kept as a Decimal, so a reported cost is the decimal the model wrote, never a
binary approximation of it, and 4.0 is the same whole number as 4; NaN and infinity are not JSON and make a reply that
is not one. A number no Decimal can hold (an exponent past its range) is read as not a number, so only the field it
is in counts as missing, never the whole reply. What a role must give back decides whether the call succeeded; the
usage and its cost are optional and read apart from it, so a reply that has them but not its output still fails, and
one without them still succeeds.
"""

import json
from collections.abc import Mapping
from dataclasses import dataclass
from decimal import MAX_EMAX, MAX_PREC, MIN_EMIN, Context, Decimal, localcontext
from typing import Any

PATHS = {"generation": "/chat/completions", "embedding": "/embeddings", "rerank": "/rerank"}  # appended to base_url
EMBEDDING_DIMENSION = 1024  # D15; embedding_profiles.dimension
# What PostgreSQL's numeric (ai_runs.actual_cost) holds: at most this many digits before the point and after it.
NUMERIC_WHOLE_DIGITS, NUMERIC_FRACTION_DIGITS = 131072, 16383
# pgvector's vector (embedding_profiles, 1024 dimensions) holds single-precision floats: a number this large or more
# in size rounds to infinity, which it refuses (half a unit in the last place above the largest float).
VECTOR_LIMIT = 2**128 - 2**103
EXACT = Context(prec=MAX_PREC, Emax=MAX_EMAX, Emin=MIN_EMIN)  # sums and products of Decimals with no rounding
# ADR-036 point 3: input tokens a server may add to what a request sends, for each message or input and for each call
PER_PIECE_TOKENS, PER_CALL_TOKENS = 16, 1024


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

    cost: Decimal | None  # usage.cost: an amount (see `amount`)
    input_tokens: int | None  # usage.prompt_tokens
    output_tokens: int | None  # usage.completion_tokens; 0 for embedding and rerank, which have no output tokens


NOTHING = Usage(None, None, None)


def _no_constant(name: str) -> Any:
    raise ValueError(f"not a JSON number: {name}")


class _Unreadable:
    """A JSON number no Decimal can hold: not a number to any check."""

    def __repr__(self) -> str:
        return "<unreadable number>"


UNREADABLE = _Unreadable()


def _decimal(literal: str) -> Decimal | _Unreadable:
    try:
        return Decimal(literal)  # exact: a string becomes a Decimal with no rounding
    except ArithmeticError:  # decimal.InvalidOperation: an exponent past what a Decimal holds
        return UNREADABLE


def parse(body: bytes) -> Any:
    """The reply as JSON, every number a Decimal (or UNREADABLE); None if it is not JSON in UTF-8 (RFC 8259 section
    8.1). The bytes are decoded strictly first: json.loads would let encoded surrogates through."""
    try:
        return json.loads(body.decode("utf-8"), parse_int=_decimal, parse_float=_decimal, parse_constant=_no_constant)
    except (ValueError, RecursionError):  # UnicodeDecodeError and JSONDecodeError are ValueErrors
        return None


def _text(value: Any) -> bool:
    """A string that UTF-8 can carry: none of JSON's escaped lone surrogates (\\ud800, say)."""
    if not isinstance(value, str):
        return False
    try:
        value.encode("utf-8")
    except UnicodeEncodeError:
        return False
    return True


def _number(value: Any) -> bool:
    """A finite JSON number; true and false are not numbers."""
    if isinstance(value, bool):
        return False
    return isinstance(value, int) or (isinstance(value, Decimal) and value.is_finite())


def _count(value: Any) -> int | None:
    """A token count or an index: a whole number (4 and 4.0 alike), not negative, that a bigint column holds."""
    if not _number(value) or not 0 <= value < 2**63:
        return None
    whole = int(value)  # exact, as the value is below 2**63
    return whole if whole == value else None


def amount(value: Decimal) -> Decimal | None:
    """`value` as an amount of dollars the database's numeric holds to its last digit (zeros that end its fraction
    dropped, as they do not change it); None if the numeric cannot hold it."""
    sign, digits, exponent = value.as_tuple()
    if not isinstance(exponent, int):  # NaN or infinity
        return None
    if value == 0:
        return Decimal(0)
    zeros = 0
    while zeros < min(len(digits) - 1, -exponent) and digits[-1 - zeros] == 0:
        zeros += 1
    exponent += zeros
    whole = max(0, value.adjusted() + 1)
    if -exponent > NUMERIC_FRACTION_DIGITS or whole > NUMERIC_WHOLE_DIGITS:
        return None
    return Decimal((sign, digits[: len(digits) - zeros], exponent))


def _cost(value: Any) -> Decimal | None:
    """A reported cost: a finite number, not negative, that is an amount (`amount`); anything else counts as not
    reported."""
    if not _number(value) or value < 0:
        return None
    return amount(Decimal(value))


def _first(items: Any) -> Any:
    return items[0] if isinstance(items, list) and items else None


def conforms(role: str, reply: Any, request: Mapping[str, Any]) -> bool:
    """Whether a parsed reply carries what its role must give back (ADR-036 point 9) for `request`, the body sent:
    a rerank result's index names one of the documents it sent."""
    if not isinstance(reply, dict):
        return False
    if role == "generation":
        choice = _first(reply.get("choices"))
        message = choice.get("message") if isinstance(choice, dict) else None
        return isinstance(message, dict) and _text(message.get("content"))
    if role == "embedding":
        item = _first(reply.get("data"))
        vector = item.get("embedding") if isinstance(item, dict) else None
        return (
            isinstance(vector, list)
            and len(vector) == EMBEDDING_DIMENSION
            # each one a float the column holds (compared as written: abs() would round a Decimal to 28 digits)
            and all(_number(v) and -VECTOR_LIMIT < v < VECTOR_LIMIT for v in vector)
        )
    if role == "rerank":
        results = reply.get("results")
        sent = request.get("documents")
        documents = len(sent) if isinstance(sent, list) else 0

        def names_a_document(index: int | None) -> bool:
            return index is not None and index < documents

        return (
            isinstance(results, list)
            and bool(results)
            and all(
                isinstance(r, dict) and names_a_document(_count(r.get("index"))) and _number(r.get("relevance_score"))
                for r in results
            )
        )
    return False


def usage(role: str, reply: Any) -> Usage:
    """What a parsed reply reports of its usage and cost (ADR-036 point 4). An embedding or a rerank writes no output
    tokens (ADR-036 point 3): a reply of one that does not give a count of them, whatever else it gives, wrote 0."""
    if not isinstance(reply, dict):
        return NOTHING
    reported = reply.get("usage")
    fields = reported if isinstance(reported, dict) else {}
    outputs = _count(fields.get("completion_tokens"))
    if role != "generation" and outputs is None:
        outputs = 0
    return Usage(_cost(fields.get("cost")), _count(fields.get("prompt_tokens")), outputs)


def priced(prices: Prices, used: Usage) -> Decimal | None:
    """What a reply cost by its token counts at `prices` (dollars per million tokens), exactly; None when either is
    not known, or the result is not an amount (`amount`)."""
    if prices.input is None or prices.output is None or used.input_tokens is None or used.output_tokens is None:
        return None
    with localcontext(EXACT):
        return amount((used.input_tokens * prices.input + used.output_tokens * prices.output).scaleb(-6))


def _strings(items: Any) -> list[str]:
    return [item for item in items if isinstance(item, str)] if isinstance(items, list) else []


def _content(content: Any) -> list[str]:
    """A message's text: its content when that is a string, else the `text` of each of its parts that has one."""
    if isinstance(content, str):
        return [content]
    parts = content if isinstance(content, list) else []
    return _strings([p.get("text") for p in parts if isinstance(p, dict)])


def encoded(body: Mapping[str, Any]) -> bytes:
    """The body as the last hop writes it: JSON in UTF-8."""
    return json.dumps(body, ensure_ascii=False).encode("utf-8")


def _whole(value: Any) -> bool:
    """A whole JSON number, not negative, that a bigint holds (true and false are not numbers)."""
    return isinstance(value, int) and not isinstance(value, bool) and 0 <= value < 2**63


def _one_candidate(value: Any) -> bool:
    return value is None or (isinstance(value, int) and not isinstance(value, bool) and value == 1)


def bounded(role: str, body: Mapping[str, Any]) -> bool:
    """Whether a request's cost ceiling (`ceiling`) bounds what it can cost (ADR-036 point 3). A generation request
    asks for one candidate (`n` and `best_of` left out or 1), says the most tokens it may write (`max_tokens`, and
    `max_completion_tokens` if it gives that too, each a whole number) and sends no message part other than text,
    as an image or a sound costs tokens its bytes do not bound."""
    if role != "generation":
        return True
    messages = body.get("messages")
    contents = [m.get("content") for m in messages if isinstance(m, dict)] if isinstance(messages, list) else []
    parts = [part for content in contents if isinstance(content, list) for part in content]
    return (
        _one_candidate(body.get("n"))
        and _one_candidate(body.get("best_of"))
        and _whole(body.get("max_tokens"))
        and ("max_completion_tokens" not in body or _whole(body["max_completion_tokens"]))
        and all(isinstance(part, dict) and part.get("type") == "text" for part in parts)
    )


def _pieces(role: str, body: Mapping[str, Any]) -> int:
    """How many messages (generation) or inputs (the input of an embedding; the query and each document of a rerank)
    a request sends; a list counts by its length."""

    def count(value: Any) -> int:
        return len(value) if isinstance(value, list) else 0 if value is None else 1

    if role == "generation":
        return count(body.get("messages"))
    if role == "embedding":
        return count(body.get("input"))
    return count(body.get("query")) + count(body.get("documents"))


def ceiling(role: str, body: Mapping[str, Any], prices: Prices) -> Decimal | None:
    """The most a request `bounded` lets through can cost at `prices` (ADR-036 point 3), exactly; None when a price is
    not known, or the result is not an amount (`amount`: only prices stored other than by setAISettings, which takes
    none above 10,000 or with more than four decimals, make one). Its input tokens are at most the bytes it sends, as
    a token is at least a byte and every piece of text it gives the model is among them (so are a generation's tools
    or response format, which the server turns into tokens too), plus 16 for each message or input and 1,024 for the
    call; its output tokens at most what it says it may write (generation; an embedding or a rerank writes none)."""
    if prices.input is None or prices.output is None:
        return None
    inputs = len(encoded(body)) + PER_PIECE_TOKENS * _pieces(role, body) + PER_CALL_TOKENS
    outputs = 0
    if role == "generation":
        outputs = max(body["max_tokens"], body.get("max_completion_tokens") or 0)
    with localcontext(EXACT):
        return amount((inputs * prices.input + outputs * prices.output).scaleb(-6))


def texts(role: str, body: Mapping[str, Any]) -> list[str]:
    """The pieces of text a request gives a model: each message's content (a string, or the text of its parts),
    each input, the query and each document."""
    if role == "generation":
        messages = body.get("messages")
        listed = messages if isinstance(messages, list) else []
        return [text for m in listed if isinstance(m, dict) for text in _content(m.get("content"))]
    if role == "embedding":
        given = body.get("input")
        return [given] if isinstance(given, str) else _strings(given)
    if role == "rerank":
        query = body.get("query")
        return ([query] if isinstance(query, str) else []) + _strings(body.get("documents"))
    return []
