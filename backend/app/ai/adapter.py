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
from typing import Any, TypeGuard

PATHS = {"generation": "/chat/completions", "embedding": "/embeddings", "rerank": "/rerank"}  # appended to base_url
EMBEDDING_DIMENSION = 1024  # D15; embedding_profiles.dimension
# What PostgreSQL's numeric (ai_runs.actual_cost) holds: at most this many digits before the point and after it.
NUMERIC_WHOLE_DIGITS, NUMERIC_FRACTION_DIGITS = 131072, 16383
# pgvector's vector (embedding_profiles, 1024 dimensions) holds single-precision floats: a number this large or more
# in size rounds to infinity, which it refuses (half a unit in the last place above the largest float).
VECTOR_LIMIT = 2**128 - 2**103
EXACT = Context(prec=MAX_PREC, Emax=MAX_EMAX, Emin=MIN_EMIN)  # sums and products of Decimals with no rounding
# ADR-036 point 3: input tokens a server may add to the text a request sends, for each message and for each call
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


# What a generation request sent to a remote entry may hold (ADR-036 point 3): only what costs no more than the text it
# gives the model and the tokens it may write, so its ceiling bounds it. Anything else (a search, an audio part or
# reference, a priced service tier or cache, a tool the server runs) is refused before it is sent (`bad_payload`); so
# is `user`, as a request carries no one's identity (docs/12 section 4).
GENERATION_FIELDS = frozenset(
    {
        "model", "messages", "max_tokens", "max_completion_tokens", "n", "best_of", "temperature", "top_p", "stop",
        "seed", "presence_penalty", "frequency_penalty", "response_format", "tools", "tool_choice",
    }
)  # fmt: skip
MESSAGE_FIELDS = frozenset({"role", "content", "name"})
# A message's role is one of these, a word the server's template knows (within the 16 tokens a message is allowed);
# none takes other text. `tool` is not among them: a message that answers a tool call carries its id.
ROLES = frozenset({"system", "developer", "user", "assistant"})
TEXT_PART_FIELDS = frozenset({"type", "text"})
TOOL_FIELDS = frozenset({"type", "function"})
FUNCTION_FIELDS = frozenset({"name", "description", "parameters", "strict"})  # parameters: a schema, given as text
RESPONSE_FORMATS = frozenset({"text", "json_object", "json_schema"})
RESPONSE_FORMAT_FIELDS = frozenset({"type", "json_schema"})
JSON_SCHEMA_FIELDS = frozenset({"name", "description", "schema", "strict"})  # schema: given as text
TOOL_CHOICES = frozenset({"none", "auto", "required"})
SAMPLING_NUMBERS = ("temperature", "top_p", "presence_penalty", "frequency_penalty")


def _whole(value: Any) -> TypeGuard[int]:
    """A whole JSON number, not negative, that a bigint holds (true and false are not numbers)."""
    return isinstance(value, int) and not isinstance(value, bool) and 0 <= value < 2**63


def _request_number(value: Any) -> bool:
    """A number in a request body (copied by `json.loads`: int or float; true and false are not numbers)."""
    return isinstance(value, int | float) and not isinstance(value, bool)


def _stop(value: Any) -> bool:
    """A stop sequence, or a list of them: text only."""
    return isinstance(value, str) or (isinstance(value, list) and all(isinstance(s, str) for s in value))


def _sampling(body: Mapping[str, Any]) -> bool:
    """How to sample, each as it may be when given: SAMPLING_NUMBERS numbers, `seed` a whole number, `stop` text
    (`_stop`); null is not left out. Nothing else rides in them to the server."""
    seed = body.get("seed")
    return (
        all(field not in body or _request_number(body[field]) for field in SAMPLING_NUMBERS)
        and ("seed" not in body or (isinstance(seed, int) and not isinstance(seed, bool)))
        and ("stop" not in body or _stop(body["stop"]))
    )


def _one_candidate(body: Mapping[str, Any], field: str) -> bool:
    """`field` left out, or 1: written as anything else (null included), it is not one candidate."""
    value = body.get(field)
    return field not in body or (isinstance(value, int) and not isinstance(value, bool) and value == 1)


def _text_part(part: Any) -> bool:
    return (
        isinstance(part, dict)
        and part.keys() <= TEXT_PART_FIELDS
        and part.get("type") == "text"
        and isinstance(part.get("text"), str)
    )


def _message(message: Any) -> bool:
    """A message of text only: its role one of ROLES, its content a string or a list of text parts, its name (if any)
    a string."""
    if not isinstance(message, dict) or not message.keys() <= MESSAGE_FIELDS:
        return False
    role, content = message.get("role"), message.get("content")
    if not (isinstance(role, str) and role in ROLES):
        return False
    return (isinstance(content, str) or (isinstance(content, list) and all(_text_part(p) for p in content))) and (
        "name" not in message or isinstance(message["name"], str)
    )


def _named_function(value: Any, fields: frozenset[str]) -> bool:
    """A function or a schema with nothing beside `fields`, its name a string; when given, its description a string,
    its strictness true or false and its parameters or schema an object, so none carries anything else."""
    if not (isinstance(value, dict) and value.keys() <= fields and isinstance(value.get("name"), str)):
        return False
    return (
        ("description" not in value or isinstance(value["description"], str))
        and ("strict" not in value or isinstance(value["strict"], bool))
        and all(field not in value or isinstance(value[field], dict) for field in ("parameters", "schema"))
    )


def _function_tool(tool: Any) -> bool:
    """A function the model may call, described as text: nothing beside its name, description, parameters and
    strictness, on it or around it."""
    return (
        isinstance(tool, dict)
        and tool.keys() <= TOOL_FIELDS
        and tool.get("type") == "function"
        and _named_function(tool.get("function"), FUNCTION_FIELDS)
    )


def _response_format(value: Any) -> bool:
    """Text, a JSON object, or JSON to a schema given as text."""
    if not isinstance(value, dict) or not value.keys() <= RESPONSE_FORMAT_FIELDS:
        return False
    kind, schema = value.get("type"), value.get("json_schema")
    if kind == "json_schema":
        return _named_function(schema, JSON_SCHEMA_FIELDS)
    return isinstance(kind, str) and kind in RESPONSE_FORMATS and "json_schema" not in value


def _tool_choice(value: Any) -> bool:
    """none, auto, required, or one function by its name."""
    if isinstance(value, str):
        return value in TOOL_CHOICES
    return (
        isinstance(value, dict)
        and value.keys() == TOOL_FIELDS
        and value.get("type") == "function"
        and _named_function(value.get("function"), frozenset({"name"}))
    )


def _output_bound(body: Mapping[str, Any]) -> bool:
    """`max_tokens` a whole number; `max_completion_tokens`, if given, a whole number no larger."""
    most, other = body.get("max_tokens"), body.get("max_completion_tokens")
    return _whole(most) and ("max_completion_tokens" not in body or (_whole(other) and other <= most))


def bounded(role: str, body: Mapping[str, Any]) -> bool:
    """Whether a request's cost ceiling (`ceiling`) bounds what it can cost (ADR-036 point 3). Only a generation has
    one (a remote entry only generates: policy.refusal); it holds nothing but GENERATION_FIELDS, its messages are text
    (`_message`), its tools functions (`_function_tool`), its response format, tool choice and sampling as they may be
    (`_sampling`), it asks for one candidate (`n` and `best_of` left out or 1) and says the most tokens it may write
    (`max_tokens`, a whole number, the bound of the whole request: a `max_completion_tokens` it may give too is a whole
    number no larger)."""
    if role != "generation":
        return False
    messages, tools = body.get("messages"), body.get("tools")
    return (
        body.keys() <= GENERATION_FIELDS
        and isinstance(messages, list)
        and all(_message(m) for m in messages)
        and ("tools" not in body or (isinstance(tools, list) and all(_function_tool(t) for t in tools)))
        and ("response_format" not in body or _response_format(body["response_format"]))
        and ("tool_choice" not in body or _tool_choice(body["tool_choice"]))
        and _sampling(body)
        and _one_candidate(body, "n")
        and _one_candidate(body, "best_of")
        and _output_bound(body)
    )


def _utf8(value: str) -> int:
    return len(value.encode("utf-8"))


def _json_bytes(value: Any) -> int:
    """The bytes (UTF-8) of `value` written as compact JSON, as `json.dumps(value, ensure_ascii=False,
    separators=(",", ":"))` writes it: braces, brackets, commas, colons, quotes and escapes included. Walked with a
    stack of its own, not by recursion: a value nested as deep as JSON copies it is counted, not cut short by Python's
    recursion limit."""
    total, pending = 0, [value]
    while pending:
        item = pending.pop()
        if isinstance(item, dict):  # {}, a comma between members, each key and its colon
            total += 2 + max(len(item) - 1, 0) + sum(_utf8(json.dumps(key, ensure_ascii=False)) + 1 for key in item)
            pending.extend(item.values())
        elif isinstance(item, list):  # [], a comma between items
            total += 2 + max(len(item) - 1, 0)
            pending.extend(item)
        else:  # a string (quoted and escaped), a number, true, false or null
            total += _utf8(json.dumps(item, ensure_ascii=False))
    return total


def sent_bytes(body: Mapping[str, Any]) -> int:
    """The bytes (UTF-8) of all the text a generation request `bounded` lets through sends (ADR-036 point 3): each
    message's content and name, the name of the function its tool choice names and its stop sequences, as text; its
    tools and response format as compact JSON (`_json_bytes`), as a server's template gives a schema to the model as
    JSON text, its braces, brackets, quotes and commas text the model reads."""
    messages, choice, stop = body["messages"], body.get("tool_choice"), body.get("stop", [])
    named = (
        [m["name"] for m in messages if "name" in m]
        + ([choice["function"]["name"]] if isinstance(choice, dict) else [])
        + ([stop] if isinstance(stop, str) else stop)
    )
    return (
        sum(_utf8(text) for text in texts("generation", body) + named)
        + (_json_bytes(body["tools"]) if "tools" in body else 0)
        + (_json_bytes(body["response_format"]) if "response_format" in body else 0)
    )


def ceiling(body: Mapping[str, Any], prices: Prices) -> Decimal | None:
    """The most a generation request `bounded` lets through can cost at `prices` (ADR-036 point 3), exactly; None when
    a price is not known, or the result is not an amount (`amount`: only prices stored other than by setAISettings,
    which takes none above 10,000 or with more than four decimals, make one). Its input tokens are at most the bytes
    of the text it gives the model (`sent_bytes`), as a token is at least a byte, plus 16 for each message and 1,024
    for the call; its output tokens at most `max_tokens`."""
    if prices.input is None or prices.output is None:
        return None
    inputs = sent_bytes(body) + PER_PIECE_TOKENS * len(body["messages"]) + PER_CALL_TOKENS
    outputs = body["max_tokens"]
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
