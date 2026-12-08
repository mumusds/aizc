"""A mixed input split as ADR-044 point 1 states it (T002; docs/31 section 3.1, contracts/vectors/intent_split.json),
deterministically, no model asked: its links (`links.link_spans`), its #tags, and the rest of it, the note.

- A tag is a "#" at the start of the text or after a character that is no letter, digit or underscore (Unicode \\w),
  "/", "&" or "#", outside every link (a link's fragment is no tag), then what follows up to a space (the command
  bar's, `commands.SPACE`), a "#", a mark of TAG_STOP or the start of a link; a "." or ":" it ends with is not part of
  it. One longer than TAG_MAX characters as written (its length read first: no key is made of a longer run), or whose
  key is empty or digits only (str.isdigit: an issue number, #123, #①, #❶), is no tag and stays in the text. One
  tag written again (its key: NFKC, case folded, the spaces around it dropped, as `pipeline.tag_key` reads two names as
  one) counts once, as first written; at most TAGS_MAX different ones, a new one after them stays text.
- The note is the text without its links and tags, the rest as written (`links.without`).
- Its URLs (`urls`, the intent's resource_urls, ADR-044 point 3): each link as the save opens it (`links.openable`:
  git@host:path/repo as https://host/path/repo), normalised (`links.canonical_url`), each once; one that is no http(s)
  URL then (one with credentials, say), or no absolute URI (`links.absolute_uri`: a host with a "|", say), is left
  out.

validation/reference.py's parse_intent states the same rule; both pass every case of intent_split.json.
"""

import re
import unicodedata
from dataclasses import dataclass

from app import links
from app.commands import SPACE

TAG_MAX = 80  # Hints.tags' maxLength: a tag written in the text is no longer than one a request names
TAGS_MAX = 20  # intent.schema.json's explicit_tags maxItems
# the marks that end a tag (ADR-044 point 1): these ASCII ones, then the full-width and CJK ones, and the ellipsis
TAG_STOP = ",;!?()[]{}<>\"'`" + (
    "\uff0c\u3002\u3001\uff1b\uff1a\uff01\uff1f\uff08\uff09\u3010\u3011\u300a\u300b\u3008\u3009\u300c"
    "\u300d\u300e\u300f\u201c\u201d\u2018\u2019\u2026"
)
TAG = re.compile(f"#[^#{re.escape(SPACE + TAG_STOP)}]*")  # a "#" and what it may hold: never another "#"
AFTER = re.compile(r"[\w/&#]")  # a "#" right after one of these starts no tag: a word's, a path's, an entity's


@dataclass(frozen=True)
class Split:
    tags: tuple[str, ...]  # the #tags, as first written, in the order written
    note: str


def key(name: str) -> str:
    """Two tags are one when their keys are equal (`pipeline.tag_key` is one to one on these)."""
    return unicodedata.normalize("NFKC", name).casefold().strip()


def split(text: str) -> Split:
    """The tags and the note of an input text (see the module's docstring)."""
    spans = links.link_spans(text)
    names: list[str] = []
    seen: set[str] = set()
    written: list[tuple[int, int]] = []
    bounds = [0, *(at for span in spans for at in span), len(text)]
    for begin, end in zip(bounds[::2], bounds[1::2], strict=True):  # the text before, between and after the links
        for mark in TAG.finditer(text, begin, end):  # every "#" there: none holds another
            at, stop = mark.span()
            if at > 0 and AFTER.match(text[at - 1]):
                continue
            while stop > at + 1 and text[stop - 1] in ".:":
                stop -= 1
            name = text[at + 1 : stop]
            if len(name) > TAG_MAX:
                continue
            tag = key(name)
            if not tag or tag.isdigit():  # a number: #123, #① (NFKC: 1), #❶
                continue
            if tag not in seen:
                if len(seen) == TAGS_MAX:
                    continue
                seen.add(tag)
                names.append(name)
            written.append((at, stop))
    return Split(tuple(names), links.without(text, sorted([*spans, *written])))


def urls(text: str) -> tuple[str, ...]:
    """The URLs of the links in an input text (see the module's docstring), in the order written."""
    found: dict[str, None] = {}
    for start, end in links.link_spans(text):
        try:
            url = links.canonical_url(links.openable(text[start:end]))
        except ValueError:  # no http(s) URL
            continue
        if links.absolute_uri(url):
            found.setdefault(url)
    return tuple(found)
