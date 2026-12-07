"""If-Match on replace and delete (docs/07 section 4): a write names the revision it read; any other revision is 412.

The value is the resource's revision as the API returns it, as an entity tag ("3", RFC 9110) or bare (3), with only
spaces or tabs around it. `*`, weak tags (W/"3"), lists and anything else never match: each would let a write
through without naming what it read. A header sent more than once is a list (RFC 9110 section 5.3), so the routes
read it with `if_match`, which sees every line, not with a plain header parameter, which sees one.

A caller reads the revision under the row lock it updates with, checks it here, and raises the revision in the same
transaction; of two writes that name the same revision, the second then reads the new one and gets 412.
"""

import re

from fastapi import Request

from app.errors import ApiError

_REVISION = re.compile(r'"([1-9][0-9]{0,18})"|([1-9][0-9]{0,18})')  # revision is a positive bigint


def named_revision(if_match: str) -> int | None:
    """The revision an If-Match value names, or None when it names none."""
    found = _REVISION.fullmatch(if_match.strip(" \t"))  # HTTP's optional whitespace, nothing else
    if found is None:
        return None
    return int(found.group(1) or found.group(2))


def require(if_match: str, current: int) -> None:
    """412 precondition_failed unless If-Match names `current`."""
    if named_revision(if_match) != current:
        raise ApiError("precondition_failed")


def if_match(request: Request) -> str:
    """Dependency: the If-Match header, every line joined as HTTP joins repeated fields; missing or empty is a 422."""
    lines = request.headers.getlist("if-match")
    if lines in ([], [""]):  # the contract's minLength 1
        raise ApiError("invalid_request", details={"fields": ["header.if-match"]})
    return ", ".join(lines)


def optional_if_match(request: Request) -> str | None:
    """Dependency for a write that may name the revision it read (setAISettings, ADR-042): None when the header is
    absent, which checks nothing; otherwise as `if_match`."""
    return if_match(request) if request.headers.getlist("if-match") else None
