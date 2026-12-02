"""The slash commands (docs/31 §2, decision D05). contracts/commands.json is their only source.

The API serves it as the contract's CommandList (listCommands). Typed input is matched by the same rules as the web
app's command-core (frontend/packages/command-core), and contracts/vectors/command_match.json checks both:
- the command word (after `/`, up to the first space) is NFKC-normalised and lower-cased;
- a command matches when one of its keys (its Chinese name and its aliases) starts with that word;
- commands with a key equal to the word come first, then the others in the registry's order;
- `/` alone lists every command.
"""

import json
import re
import unicodedata
from functools import cache
from pathlib import Path
from typing import Any, TypedDict

# The registry inside the package, so a built API has it: app/contracts/commands.json is a link to the contract file,
# as app/migrations/sql/0001_initial.sql is to database/001_initial.sql (a wheel built from the tree carries the
# file itself). The app reads it as it starts (app.main), so a package without it stops there, not at a request.
REGISTRY_FILE = Path(__file__).with_name("contracts") / "commands.json"

# What separates the command word from the rest, and what is trimmed from the rest: one set, the same as command-core's
# (frontend/packages/command-core/src/commands.ts). The registry's pattern says \s, which Python and JavaScript read
# differently (U+0085 is space to Python only, U+FEFF to JavaScript only), so both read it as this set: the union.
SPACE = "".join(
    chr(c)
    for c in (
        *range(0x09, 0x0E),  # tab, line feed, vertical tab, form feed, carriage return
        *range(0x1C, 0x20),  # the four information separators: space to Python
        0x20,
        0x85,  # next line: space to Python
        0xA0,
        0x1680,
        *range(0x2000, 0x200B),
        0x2028,
        0x2029,
        0x202F,
        0x205F,
        0x3000,
        0xFEFF,  # byte order mark: space to JavaScript
    )
)

# The fields of a command the contract's Command schema has (contracts/openapi.yaml): listCommands serves these.
COMMAND_FIELDS = (
    "id",
    "name_zh",
    "name_en",
    "aliases",
    "direction",
    "mode",
    "description_zh",
    "description_en",
    "accepts_files",
)


class Parsed(TypedDict):
    command: str | None  # the command chosen: the first one the word matches
    unknown: bool  # a command word that matches none: the whole text goes on as ordinary input
    rest: str  # what follows the command word, or the whole text when no command is chosen


@cache
def registry() -> dict[str, Any]:
    loaded: dict[str, Any] = json.loads(REGISTRY_FILE.read_text(encoding="utf-8"))
    return loaded


def _spaces_as_one_set(pattern: str) -> str:
    """The registry's pattern with \\s and \\S read as SPACE and everything else. [\\s\\S] is any character either
    way, and stays as it is (inside a class, a class would nest)."""
    anything = "[\\s\\S]"
    parts = pattern.split(anything)
    return anything.join(part.replace("\\S", f"[^{SPACE}]").replace("\\s", f"[{SPACE}]") for part in parts)


def command_list() -> dict[str, Any]:
    """listCommands: the registry as the contract's CommandList."""
    reg = registry()
    commands = [{k: c[k] for k in COMMAND_FIELDS if k in c} for c in reg["commands"]]
    return {"version": reg["version"], "trigger": reg["trigger"], "commands": commands}


def keys(command: dict[str, Any]) -> list[str]:
    return [command["name_zh"], *command["aliases"]]


# The characters a command word may hold: ASCII, the full-width forms of ASCII and the CJK unified ideographs of the
# Basic Multilingual Plane. NFKC maps these the same in every Unicode version, so the API and command-core (whose
# runtimes carry different versions) agree; a word with anything else calls up no command on either side.
_REPERTOIRE = re.compile("[\\x00-\\x7f\\uff01-\\uff5e\\u4e00-\\u9fff]*")


def _normalise(word: str) -> str | None:
    if not _REPERTOIRE.fullmatch(word):
        return None
    return unicodedata.normalize("NFKC", word).lower()


def match_commands(word: str) -> list[str]:
    """The commands a command word calls up, in menu order (ids)."""
    commands = registry()["commands"]
    w = _normalise(word)
    if w is None:
        return []
    if w == "":
        return [c["id"] for c in commands]
    exact = [c["id"] for c in commands if w in keys(c)]
    prefix = [c["id"] for c in commands if c["id"] not in exact and any(k.startswith(w) for k in keys(c))]
    return exact + prefix


@cache
def _pattern() -> re.Pattern[str]:
    return re.compile(_spaces_as_one_set(registry()["parse"]["pattern"]))


def _trim(text: str) -> str:
    return text.strip(SPACE)


def parse_command(text: str) -> Parsed:
    """Submitted input: a command word that matches takes the first command it calls up, as Enter or Space would."""
    found = _pattern().match(text)
    if not found:
        return {"command": None, "unknown": False, "rest": text}
    word, rest = found.group(1), found.group(2) or ""
    if word == "":
        return {"command": None, "unknown": False, "rest": rest}
    matched = match_commands(word)
    if not matched:
        return {"command": None, "unknown": True, "rest": text}
    return {"command": matched[0], "unknown": False, "rest": _trim(rest)}
