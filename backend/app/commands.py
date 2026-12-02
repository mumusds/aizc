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

# In a built wheel the registry is packaged beside this module (backend/pyproject.toml); in the source tree it is the
# contract file itself. Either way the same bytes: there is no second copy to keep in step.
_PACKAGED = Path(__file__).with_name("contracts") / "commands.json"
_SOURCE = Path(__file__).resolve().parents[2] / "contracts" / "commands.json"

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
    path = _PACKAGED if _PACKAGED.exists() else _SOURCE
    loaded: dict[str, Any] = json.loads(path.read_text(encoding="utf-8"))
    return loaded


def command_list() -> dict[str, Any]:
    """listCommands: the registry as the contract's CommandList."""
    reg = registry()
    commands = [{k: c[k] for k in COMMAND_FIELDS if k in c} for c in reg["commands"]]
    return {"version": reg["version"], "trigger": reg["trigger"], "commands": commands}


def keys(command: dict[str, Any]) -> list[str]:
    return [command["name_zh"], *command["aliases"]]


def match_commands(word: str) -> list[str]:
    """The commands a command word calls up, in menu order (ids)."""
    commands = registry()["commands"]
    w = unicodedata.normalize("NFKC", word).lower()
    if w == "":
        return [c["id"] for c in commands]
    exact = [c["id"] for c in commands if w in keys(c)]
    prefix = [c["id"] for c in commands if c["id"] not in exact and any(k.startswith(w) for k in keys(c))]
    return exact + prefix


@cache
def _pattern() -> re.Pattern[str]:
    return re.compile(registry()["parse"]["pattern"])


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
    return {"command": matched[0], "unknown": False, "rest": rest.strip()}
