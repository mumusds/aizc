"""What keeps a body faithful from one version of it to the next (docs/10 sections 4 and 8; docs/36; ADR-054).

Code, math and table blocks are frozen wherever they sit (in a list, a quote, a table too): their type, text and
attributes may not change, but for a code block's language, which only set_code_language changes (ADR-011). A new
version keeps the old one's frozen blocks, the same ones in the same order, and its text: blocks' text joined in
document order, whitespace aside (a container holds only its own text, not its children's). As
validation/reference.py `validate_preservation`, walked within the AST's bounds (canonical.walk).
"""

import hashlib
import re
from collections.abc import Mapping, Sequence
from typing import Any

from app.content.canonical import canonical_json, walk

FROZEN = frozenset({"code", "math", "table"})
SPACE = re.compile(r"\s+")


def frozen_payload(block: Mapping[str, Any]) -> list[Any]:
    """What of a frozen block may not change: its type, its text and its attributes, a code block's language aside."""
    attrs = {key: value for key, value in block["attrs"].items() if not (block["type"] == "code" and key == "language")}
    return [block["type"], block["text"], canonical_json(attrs).decode()]


def frozen_hash(block: Mapping[str, Any]) -> str:
    return hashlib.sha256(canonical_json(frozen_payload(block))).hexdigest()


def frozen(blocks: Sequence[Any]) -> list[str]:
    """The frozen hashes of a tree's frozen blocks, in document order."""
    return [frozen_hash(block) for block in walk(blocks) if block["type"] in FROZEN]


def preserved(before: Sequence[Any], after: Sequence[Any]) -> bool:
    """Whether `after` keeps `before`'s frozen blocks and its text (see the module's docstring)."""
    old, new = list(walk(before)), list(walk(after))
    if [frozen_hash(b) for b in old if b["type"] in FROZEN] != [frozen_hash(b) for b in new if b["type"] in FROZEN]:
        return False
    return SPACE.sub("", "".join(b["text"] for b in old)) == SPACE.sub("", "".join(b["text"] for b in new))
