"""A page cleaned into blocks (T007 slice 3, ADR-056; docs/10 sections 2, 3 and 8).

Deterministic, no model; run in the parsing child (child.py). In order:

1. The tree as a browser builds it where html.parser does not: an element a browser closes when the next of its kind
   starts (`<p>a<p>b`, `<li>a<li>b`, a <dt> or <dd> in another) is moved out of the one it was parsed into, with what
   follows it. A tree, so repaired, nested deeper than DOM_DEPTH is refused (AST_LIMIT_EXCEEDED).
2. What is dropped: scripts, styles, frames, embedded objects, media, form controls, navigation, dialogs, elements
   marked aria-hidden, tracking pixels (an image 0 or 1 pixel wide or high), and advertising the page marks as such
   (`data-ad`, a class or id that is an advertising token). Each drop is recorded (rule, where, characters of text; no
   text), except tags that hold none of the page's content (SILENT). Content hidden by a style or the `hidden`
   attribute is kept: a page fetched without running its scripts holds its body that way (a WeChat article's, the rest
   of a "read more"). A form, a header, a footer or an aside is content when it is in the body. In a <pre> nothing is
   dropped but what holds none of the page's content (SILENT): code is kept as written (D11).
3. The body: the page's <article> with the most text (text outside links only: an <a> with an href; all of the text of
   one in a link; no whitespace of any kind counts) if it holds at least half of the page's, else each <main> or
   role=main the same way, else the element whose paragraphs hold the most text, else (and with no text outside links in
   the page) the whole page; read from outside the outermost list, table, paragraph, quote, code or heading it is in,
   and from the nearest block, container or custom element around an inline element (unless the page names it its main).
4. Its content as blocks, in document order: headings, paragraphs, lists and their items, code (a <pre>, its text as
   written), images (where the page says to load them from, with alt and caption; not fetched here), quotes, dividers. A
   container's text is its own; what follows a nested block in it is a paragraph. A heading's text is headings of its
   level around what in it is a block but no container (an image, code…); a figure's own caption that is text alone (no
   block, no mark) is its first own image's, else it is read where it is. An inline element with a mark that holds a
   block is read as a container, its mark on the text of each block in it (a code block's too, as written); one with
   none parts no text, nor does one in a list: an item in it is the list's own (a mark on it, if it has one). A custom
   element (a hyphen in its name) is a container, outside a heading. Whitespace is collapsed as a browser shows it (none
   before or after a <br>, a line break), a CDATA section is text in XHTML only, and links, code, superscripts,
   subscripts and deletions are marks on the text (code-point offsets, the outer first). A short paragraph that asks the
   reader to follow or scan (PROMO) is kept, folded. Ids are b_1, b_2, … in document order; each block's hash is
   canonical.block_hash. Past the AST's bounds (a block's text, its children, its depth, the blocks in all) the page is
   refused, AST_LIMIT_EXCEEDED, never cut short; so is a page whose answer is past what the worker reads
   (child.SKELETON_MAX outside its strings) or the child may write (child.OUTPUT_MAX): counted from below as its blocks
   are made (a link's address resolved and counted only then, one by one, each address written once resolved once; a
   mark around many blocks is on each), refused once past, and checked whole by the child's entry.

Tables and math are slice 4's: until then a table's parts are containers and math is text.
"""

import ipaddress
import json
import re
import sys
from collections import Counter
from collections.abc import Iterable, Iterator, Sequence
from typing import Any, cast
from urllib.parse import urlsplit

from bs4 import BeautifulSoup
from bs4.element import CData, NavigableString, PageElement, PreformattedString, Tag

from app.api.schemas import moment_bound
from app.content.canonical import LIMIT, MAX_BLOCKS, Invalid, block_hash, walk
from app.content.child import OUTPUT_MAX, SKELETON_MAX, outside
from app.links import FORBIDDEN_HOST, REFERENCE, resolve

DOM_DEPTH = 1024  # elements nested in the page
CHILDREN_MAX = 10_000  # a block's children (contracts/content.schema.json)
TEXT_MAX = 200_000  # a block's text
REPORT_MAX = 1_000  # drops recorded one by one; past it, counted
TITLE_MAX = 500
AUTHOR_MAX = 200
URL_MAX = 4_096  # a link's or an image's address; a longer one is not kept
PROMO_MAX = 120  # a paragraph longer than this is no such call, whatever it says

DROPPED = frozenset({"script", "style", "noscript", "template", "title", "link", "meta", "iframe", "frame", "frameset",
                     "object", "embed", "applet", "video", "audio", "canvas", "svg", "input", "button", "select",
                     "textarea", "nav", "dialog"})  # fmt: skip
SILENT = frozenset({"script", "style", "template", "title", "link", "meta"})  # none of the page's content
HEADINGS = {f"h{n}": n for n in range(1, 7)}
CONTAINERS = frozenset({"html", "head", "body", "article", "main", "section", "div", "header", "footer", "aside",
                        "address", "center", "details", "summary", "dl", "dt", "dd", "form", "fieldset", "hgroup",
                        "picture", "p", "figcaption",
                        "table", "caption", "thead", "tbody", "tfoot", "tr", "td", "th"})  # fmt: skip
BLOCKS = CONTAINERS | HEADINGS.keys() | {"ul", "ol", "li", "pre", "blockquote", "hr", "figure", "img"}
# Blocks that are no container: one in a heading or a figure's caption is a block of its own, not their text.
OWN_BLOCKS = frozenset({"ul", "ol", "li", "pre", "blockquote", "hr", "figure", "img"})
PARTS = frozenset({"p", "ul", "ol", "li", "dl", "dt", "dd", "table", "caption", "thead", "tbody", "tfoot", "tr", "td",
                   "th", "blockquote", "pre", "figure", "figcaption"})  # fmt: skip
CLOSED_BY = {"p": {"p"}, "li": {"li"}, "dt": {"dt", "dd"}, "dd": {"dt", "dd"}}  # parent kinds the element closes
AD_TOKENS = frozenset({"ad", "ads", "advert", "adverts", "advertisement", "advertising", "adsbygoogle", "ad-slot",
                       "ad-banner", "ad-container", "ad-wrapper", "sponsor", "sponsored"})  # fmt: skip
PROMO = re.compile(
    r"关注(公众号|我们|账号)|扫码(关注|添加)|长按(识别|扫码)|二维码关注|点击(上方|下方)?(蓝字)?关注|欢迎关注"
)
MARKS = {"code": "code", "kbd": "code", "samp": "code", "tt": "code", "sup": "sup", "sub": "sub", "del": "del",
         "s": "del", "strike": "del"}  # fmt: skip
SPACE = re.compile(r"[ \t\n\f\r]+")  # ASCII whitespace, collapsed as HTML shows it (not U+00A0, not U+3000)
ANY_SPACE = re.compile(r"\s+")  # whitespace of any kind (str.isspace, as str.strip takes it): U+00A0, U+3000 too
NOT_SPACE = re.compile(r"\S")
LAZY = ("data-src", "data-original", "data-lazy-src", "data-actualsrc", "src")  # an image's address, first found
# srcset's first candidate (HTML's parse a srcset attribute): past whitespace and commas, up to whitespace
SRCSET_FIRST = re.compile(r"[\t\n\f\r ,]*([^\t\n\f\r ]+)")
START = re.compile(r"(-?)0*([0-9]{1,10})")  # a list's start: an integer, leading zeros or not
NEWLINES = ("\r\n", "\n", "\r")  # a newline as written; HTML reads each as one
LINK_SCHEMES = ("http", "https", "mailto")
NOT_THE_PAGE = ["template", "noscript", "svg", "math"]  # a <base> in one is none of the page's
TABS = re.compile(r"[\t\n\r]")  # in an address, none of it (WHATWG URL: a browser removes them)
AROUND = "".join(map(chr, range(0x21)))  # C0 controls and the space: stripped from an address's ends (WHATWG URL)
LANGUAGE = re.compile(r"[A-Za-z]{2,3}(-[A-Za-z0-9]{1,8})*")
# The least each block and each mark puts in the answer outside its strings (child.outside): their keys, as the child
# writes them (json.dumps)
BLOCK_SKELETON = cast(int, outside(json.dumps({"id": "", "type": "", "text": "", "attrs": {}, "children": [],
                                               "origin": {"locator": ""}, "content_hash": ""})))  # fmt: skip
MARK_SKELETON = cast(int, outside(json.dumps({"type": "", "start": 0, "end": 0})))
CODE_LANGUAGE = re.compile(r"(?:language|lang)-([A-Za-z0-9+#.-]{1,30})")


def _collapsed(text: str) -> str:
    return SPACE.sub(" ", text).strip(" ")


def _written(value: str) -> int:
    """How long `value` is written in the answer, without its quotes: as the child writes it (json.dumps, ASCII: a
    non-BMP character is 12 bytes)."""
    return len(json.dumps(value)) - 2


def _authority(address: str) -> str | None:
    return cast(re.Match[str], REFERENCE.match(address)).group(2)  # every string matches: each part may be absent


def _names_authority(reference: str) -> bool:
    """Whether `reference` gives the authority it resolves to (one with a scheme is taken as it is, // names one)
    rather than taking the base's."""
    found = cast(re.Match[str], REFERENCE.match(reference))
    return found.group(1) is not None or found.group(2) is not None


def _url(base: str, value: Any, schemes: tuple[str, ...]) -> str | None:
    """`value` read as a browser reads an address (its tabs and newlines removed, the C0 controls and spaces at its
    ends stripped: WHATWG URL) and resolved against `base` as RFC 3986 says (links.resolve: one with a scheme is taken
    as it is, empty path segments kept), if it is an address of one of `schemes`, not too long; an http or https one
    with a host (an IPv6 address in brackets, or a name with no space of any kind, control character, % or other
    character no host holds) and a port that is one. Its authority is the one
    it names, or the base's: none that its path alone makes (https:/.//x)."""
    if not isinstance(value, str):
        return None
    written = TABS.sub("", value).strip(AROUND)
    if not written:
        return None
    try:
        found = resolve(base, written)
        parts = urlsplit(found)
        _ = parts.port  # a port that is none (not digits, past 65535) raises
    except ValueError:
        return None
    if _authority(found) != _authority(written if _names_authority(written) else base):
        return None  # a host its path alone makes: https:/.//x, its dot segments removed, would read as one
    if parts.scheme not in schemes or len(found) > URL_MAX:
        return None
    host = parts.hostname
    if parts.scheme in ("http", "https") and (not host or not _a_host(host, parts.netloc)):
        return None
    return found


def _a_host(host: str, netloc: str) -> bool:
    """In brackets, an IPv6 address with no zone (as links.reached_host takes it: an IPvFuture, fe80::1%25eth0 is
    none); else a name with none of the characters no host holds: WHATWG's forbidden host code points
    (links.FORBIDDEN_HOST: a space, |, ^, \\, < and the rest), a control character, %, or any other space (U+00A0,
    U+3000…)."""
    if netloc.rpartition("@")[2].startswith("["):
        try:
            return ipaddress.IPv6Address(host).scope_id is None
        except ValueError:
            return False
    return host.isprintable() and not any(c in FORBIDDEN_HOST for c in host)


def _bounded(soup: BeautifulSoup) -> None:
    stack: list[tuple[Tag, int]] = [(soup, 0)]
    while stack:
        node, depth = stack.pop()
        if depth > DOM_DEPTH:
            raise Invalid(LIMIT)
        stack.extend((child, depth + 1) for child in node.children if isinstance(child, Tag))


def _pre_newlines(soup: BeautifulSoup) -> None:
    """The newline right after a <pre>'s start tag (LF, CRLF or CR) is not its text, as HTML parses it; only that one,
    before anything in the <pre> is moved or dropped."""
    for pre in soup.find_all("pre"):
        first = pre.contents[0] if pre.contents else None
        if not isinstance(first, NavigableString) or isinstance(first, PreformattedString):
            continue
        newline = next((n for n in NEWLINES if first.startswith(n)), None)
        if newline is not None:
            rest = str(first)[len(newline) :]
            if rest:
                first.replace_with(NavigableString(rest))
            else:
                first.extract()


def _unnest(soup: BeautifulSoup) -> None:
    """Step 1 (see the module's docstring)."""
    for tag in soup.find_all(list(CLOSED_BY)):
        parent = tag.parent
        while isinstance(parent, Tag) and parent.name in CLOSED_BY[tag.name]:
            parent.insert_after(*[tag, *tag.next_siblings])
            parent = tag.parent


def _steps(soup: BeautifulSoup) -> dict[int, str]:
    """Each element's step below its parent: its name, with :nth-of-type(n) when the parent has several of it."""
    steps: dict[int, str] = {}
    for parent in [soup, *soup.find_all(True)]:
        children = [child for child in parent.children if isinstance(child, Tag)]
        total, seen = Counter(child.name for child in children), Counter[str]()
        for child in children:
            seen[child.name] += 1
            name = _identifier(child.name)
            steps[id(child)] = name if total[child.name] == 1 else f"{name}:nth-of-type({seen[child.name]})"
    return steps


def _identifier(name: str) -> str:
    """A tag name as CSS reads it as an identifier (CSSOM, serialize an identifier): html.parser's may hold characters
    CSS reads otherwise (`my-card.v1`: `.` a class; `x:y`: `:` a pseudo-class). Its names begin with an ASCII letter
    and hold no NUL, so CSSOM's rules for a leading digit or hyphen and for NUL never apply."""
    out = []
    for char in name:
        if ord(char) <= 0x1F or ord(char) == 0x7F:
            out.append(f"\\{ord(char):x} ")  # a control character: its code point
        elif ord(char) >= 0x80 or char in "-_" or (char.isascii() and char.isalnum()):
            out.append(char)
        else:
            out.append(f"\\{char}")
    return "".join(out)


def _classes(tag: Tag) -> list[str]:
    classes = tag.get("class")
    return [str(c) for c in classes] if isinstance(classes, list) else str(classes or "").split()


def _tokens(tag: Tag) -> set[str]:
    return {name.lower() for name in [*_classes(tag), str(tag.get("id") or "")]}


def _why_dropped(tag: Tag) -> str | None:
    if tag.name in DROPPED:
        return f"tag:{tag.name}"
    if str(tag.get("aria-hidden", "")).strip().lower() == "true":
        return "hidden"
    if tag.has_attr("data-ad") and str(tag.get("data-ad")).strip().lower() not in ("false", "0"):
        return "advertising"
    if _tokens(tag) & AD_TOKENS:
        return "advertising"
    if tag.name == "img" and any(str(tag.get(side, "")).strip() in ("0", "1") for side in ("width", "height")):
        return "tracking_pixel"
    return None


def _is_link(tag: PageElement) -> bool:
    return isinstance(tag, Tag) and tag.name == "a" and tag.has_attr("href")


def _flows(tag: Tag) -> bool:
    """An element read in the text around it (an inline element: a span, a link, an element not known), not one that
    parts it (a block, a container, or a custom element: a hyphen in its name, a web component a page lays out)."""
    return tag.name not in BLOCKS and "-" not in tag.name


def _parts(tag: Tag) -> bool:
    """Whether `tag` parts the text around it outside a heading: a block, a container, a custom element (_flows)."""
    return not _flows(tag)


def _own(tag: Tag) -> bool:
    """Whether `tag` is a block of its own in a heading (or the heading's text): a block that is no container."""
    return tag.name in OWN_BLOCKS


def _score(tag: Tag) -> int:
    """Characters of text outside links (an <a> with an href; an anchor with none is no link), whitespace of any kind
    not counted (U+00A0, U+3000 too: how much of it shows is the page's style, and whitespace alone makes no
    paragraph); none for a `tag` in a link."""
    if any(_is_link(node) for node in (tag, *tag.parents)):
        return 0
    count = 0
    stack: list[PageElement] = [tag]
    while stack:
        node = stack.pop()
        if isinstance(node, Tag):
            if node is tag or not _is_link(node):
                stack.extend(node.contents)
        elif isinstance(node, NavigableString) and not isinstance(node, PreformattedString):
            count += len(ANY_SPACE.sub("", node))
    return count


def _root(soup: BeautifulSoup) -> Tag:
    """Step 3 (see the module's docstring): the part found, read whole from outside the outermost list, table,
    paragraph, quote, code or heading it is in, through any wrapper (an article in a quote, a main that is a <pre>, a
    quote in a <div> in a heading); an inline element (a span around paragraphs) read whole from the block or container
    around it, as its text runs on with the text around it (step 4), unless the page names it its main: then it is
    the body, in a paragraph or a heading too (closing check C-F02), not in code, read whole as written (D11)."""
    whole = soup  # the whole page, outside its <body> too, as its candidates are found in it (a browser moves what
    # follows </body> into the body)
    found = _found(soup, whole)
    if _flows(found) and found.get("role") == "main" and found.find_parent("pre") is None:
        return found
    outer: Tag | None = None
    node: PageElement | None = found
    while isinstance(node, Tag) and not isinstance(node, BeautifulSoup):
        if node.name in PARTS or node.name in HEADINGS:
            outer = node
        node = node.parent
    root = found if outer is None else outer.parent  # it is read whole, as a block of the body
    while isinstance(root, Tag) and not isinstance(root, BeautifulSoup) and _flows(root) and root.get("role") != "main":
        root = root.parent
    return root if isinstance(root, Tag) and not isinstance(root, BeautifulSoup) else whole


def _found(soup: BeautifulSoup, whole: Tag) -> Tag:
    half = _score(whole) / 2
    if not half:
        return whole  # no text outside links in the page: no part holds more of it than another
    mains = soup.find_all(lambda tag: tag.name == "main" or tag.get("role") == "main")  # each, in document order
    for candidates in (soup.find_all("article"), mains):
        if candidates:
            best = max(candidates, key=_score)
            if _score(best) >= half:
                return best
    scores: dict[int, tuple[float, Tag]] = {}
    for paragraph in soup.find_all(["p", "pre", "li"]):
        score = _score(paragraph)
        for parent, share in ((paragraph.parent, 1.0), (paragraph.parent.parent if paragraph.parent else None, 0.5)):
            if isinstance(parent, Tag):  # the page itself too: with no <body>, what is at its top is in it
                scores[id(parent)] = (scores.get(id(parent), (0.0, parent))[0] + share * score, parent)
    best_scored = max(scores.values(), key=lambda pair: pair[0], default=None)
    return best_scored[1] if best_scored and best_scored[0] > 0 else whole


def _preorder(blocks: list[dict[str, Any]]) -> Iterator[dict[str, Any]]:
    stack = list(reversed(blocks))
    while stack:
        block = stack.pop()
        yield block
        stack.extend(reversed(block["children"]))


class _Inline:
    """Text gathered for one block: whitespace collapsed as shown, marks at code-point offsets."""

    def __init__(self, base: str, around: tuple[dict[str, Any], ...] = ()) -> None:
        self.base = base
        self.around = around  # the marks of inline elements around the block this text is (a link around a card)
        self.parts: list[str] = []
        self.marks: list[dict[str, Any]] = []
        self.length = 0
        self.spaced = True  # nothing yet, or a space last: a space is not doubled

    def add(self, text: str, *, as_is: bool = False) -> None:
        if not as_is:
            text = SPACE.sub(" ", text)
            if self.spaced and text.startswith(" "):
                text = text[1:]
        if text:
            self.parts.append(text)
            self.length += len(text)
            self.spaced = text.endswith((" ", "\n"))

    def newline(self) -> None:
        """A line break (<br>): a space before it is not shown, as one after it is not (the line ends there)."""
        if self.parts and self.parts[-1].endswith(" "):
            self.parts[-1] = self.parts[-1][:-1]
            self.length -= 1
        self.add("\n", as_is=True)

    def gather(self, node: PageElement) -> None:
        if isinstance(node, NavigableString):
            if not isinstance(node, PreformattedString):  # comments, CDATA, declarations: not shown
                self.add(str(node))
            return
        if not isinstance(node, Tag):
            return
        if node.name == "br":
            self.newline()
            return
        kind = _written_mark(node)
        mark = None if kind is None else {**kind, "start": self.length}
        if mark is not None:
            self.marks.append(mark)  # before what it holds: outer before inner
        for child in node.children:
            self.gather(child)
        if mark is not None:
            mark["end"] = self.length

    def done(self) -> tuple[str, list[dict[str, Any]]]:
        """The text, leading and trailing spaces and line breaks left out, and its marks, each without the spaces at
        its ends, outer before inner; a mark over no text, or whitespace alone (U+00A0, U+3000 too), is none."""
        whole = "".join(self.parts)
        lead = len(whole) - len(whole.lstrip(" \n"))
        text = whole.strip(" \n")
        marks = [{**mark, "start": 0, "end": len(text)} for mark in self.around] if NOT_SPACE.search(text) else []
        for mark in self.marks:
            start, end = max(mark["start"] - lead, 0), min(mark["end"] - lead, len(text))
            while start < end and text[start] in " \n":
                start += 1
            while end > start and text[end - 1] in " \n":
                end -= 1
            if NOT_SPACE.search(text, start, end):
                marks.append({**mark, "start": start, "end": end})
        return text, sorted(marks, key=lambda m: (m["start"], -m["end"]))  # stable: of one range, the outer first


def _written_mark(tag: Tag) -> dict[str, Any] | None:
    """The mark an inline element puts on its text, as the page writes it: a link's address as written (`as_written`),
    resolved only once its block is made (_Cleaner.block), so a run of text holds no more addresses than the page."""
    if tag.name == "a":
        return {"type": "link", "as_written": tag.get("href")} if tag.has_attr("href") else None
    return {"type": MARKS[tag.name]} if tag.name in MARKS else None


class _Cleaner:
    def __init__(self, soup: BeautifulSoup, base: str) -> None:
        self.soup, self.base = soup, base
        self.steps = _steps(soup)
        self.count = 0
        self.removed: list[dict[str, Any]] = []
        self.more = 0
        self.skip: set[int] = set()
        self.resolved: dict[str, str | None] = {}  # each link's address as written, once resolved (None: no address)
        self.around: list[dict[str, Any]] = []  # the marks of the inline elements around the blocks being read
        self.level: int | None = None  # in a heading: its level, the level of the text read in it
        self.skeleton = self.size = 0  # the answer so far, from below: bytes outside its strings, and in its strings
        self.images: dict[int, dict[str, Any]] = {}  # each <img> read, by id: its block

    def inline(self) -> _Inline:
        return _Inline(self.base, tuple(self.around))

    def locator(self, tag: Tag) -> str:
        """Where `tag` was in the page: its path from the top, as a CSS selector; its last 2048 characters. The page
        itself (with no <body>, what is at its top is in it) is :root."""
        if tag is self.soup:
            return ":root"
        path: list[str] = []
        node: PageElement | None = tag
        while isinstance(node, Tag) and node is not self.soup:
            path.append(self.steps[id(node)])
            node = node.parent
        return " > ".join(reversed(path))[-2048:]

    def drop(self) -> None:
        """Step 2 (see the module's docstring)."""
        for tag in self.soup.find_all(True):
            if tag.decomposed:
                continue
            why = _why_dropped(tag)
            if why is None:
                continue
            if tag.name not in SILENT and tag.find_parent("pre") is not None:
                continue  # code as written (D11): in a <pre>, only what holds none of the page's content goes
            if tag.name not in SILENT or not why.startswith("tag:"):
                if len(self.removed) < REPORT_MAX:
                    chars = len(_collapsed(tag.get_text()))
                    self.removed.append({"rule": why, "locator": self.locator(tag), "chars": chars})
                    self.spend(0, (why, self.removed[-1]["locator"]))
                else:
                    self.more += 1
            tag.decompose()

    def block(self, kind: str, tag: Tag, text: str = "", attrs: dict[str, Any] | None = None,
              children: list[dict[str, Any]] | None = None) -> dict[str, Any]:  # fmt: skip
        self.count += 1
        children = children or []
        if self.count > MAX_BLOCKS or len(text) > TEXT_MAX or len(children) > CHILDREN_MAX:
            raise Invalid(LIMIT)
        locator = self.locator(tag)
        attrs = attrs or {}
        if "marks" in attrs:
            attrs["marks"] = self.marks(attrs["marks"])
            if not attrs["marks"]:
                del attrs["marks"]
        # what the block adds to the answer, from below: its keys, its strings as written (its text, where it is, its
        # attributes'); its marks' are counted as they are resolved
        strings = [v for v in attrs.values() if isinstance(v, str)]
        self.spend(BLOCK_SKELETON, [text, locator, *strings])
        return {"type": kind, "text": text, "attrs": attrs, "children": children,
                "origin": {"locator": locator}}  # fmt: skip

    def marks(self, marks: list[dict[str, Any]]) -> list[dict[str, Any]]:
        """`marks` as written: each link's address resolved (one that is none, no mark) and each mark counted as it
        is, one by one (a mark around many blocks is on each), so past the bound the page is refused before the next
        address is made (ADR-056 point 12); an address written once is resolved once (a link around many blocks)."""
        out: list[dict[str, Any]] = []
        for mark in marks:
            if "as_written" in mark:
                written = str(mark["as_written"])
                if written not in self.resolved:
                    self.resolved[written] = _url(self.base, written, LINK_SCHEMES)
                href = self.resolved[written]
                if href is None:
                    continue
                mark = {"type": "link", "href": href, "start": mark["start"], "end": mark["end"]}
            self.spend(MARK_SKELETON, (mark.get("href", ""),))
            out.append(mark)
        return out

    def spend(self, skeleton: int, strings: Iterable[str]) -> None:
        """Counts what goes into the answer, from below: past what the worker reads (SKELETON_MAX outside its strings)
        or the child may write (OUTPUT_MAX), the page is refused now, not once every block is made (ADR-056 point
        12)."""
        self.skeleton += skeleton
        self.size += sum(map(_written, strings))
        if self.skeleton > SKELETON_MAX or self.skeleton + self.size > OUTPUT_MAX:
            raise Invalid(LIMIT)

    def paragraph(self, inline: _Inline, where: Tag) -> list[dict[str, Any]]:
        """A paragraph of `inline`'s text; in a heading, a heading of its level."""
        text, marks = inline.done()
        if not text.strip():
            return []
        attrs: dict[str, Any] = {"marks": marks} if marks else {}
        if self.level is not None:
            return [self.block("heading", where, text, {"level": self.level, **attrs})]
        if len(text) <= PROMO_MAX and PROMO.search(text):
            attrs["folded"] = True
        return [self.block("paragraph", where, text, attrs)]

    def blocks_of(self, nodes: Iterable[PageElement], where: Tag, own: _Inline | None = None) -> list[dict[str, Any]]:
        """`nodes` as blocks; inline content before the first block goes to `own` when one is given (a container's
        own text), else to a paragraph. An inline element that holds a block is read as a container if it has a mark
        (its mark on each block in it), else its content is read with what is around it (so are a container and a
        custom element in a heading: its text)."""
        out: list[dict[str, Any]] = []
        run = own if own is not None else self.inline()
        # a block: outside a heading, an element that parts the text (a block, a container, a custom element, with
        # text alone too: closing check C-F01), or one that holds one; in a heading, only a block that is no
        # container is one of its own: the rest is the heading's text
        part = _own if self.level is not None else _parts
        stack = list(reversed(list(nodes)))
        while stack:
            node = stack.pop()
            if isinstance(node, Tag) and id(node) in self.skip:
                continue
            if isinstance(node, Tag) and (part(node) or node.find(part) is not None):
                if not part(node) and _written_mark(node) is None:
                    # an inline element with no mark (a container, in a heading): the text before and after the
                    # block in it runs on with the text around it
                    stack.extend(reversed(list(node.children)))
                    continue
                if run is not own:
                    out.extend(self.paragraph(run, where))
                run = self.inline()
                out.extend(self.of(node))
            else:
                run.gather(node)
        if run is not own:
            out.extend(self.paragraph(run, where))
        return out

    def of(self, tag: Tag) -> list[dict[str, Any]]:
        """`tag`'s blocks: a heading's text is a heading of its level, around any block in it that is no container (an
        image, code…), which is read as a block of its own, outside the heading."""
        level = self.level
        self.level = HEADINGS.get(tag.name, None if tag.name in OWN_BLOCKS else level)
        try:
            return self.blocks(tag)
        finally:
            self.level = level

    def blocks(self, tag: Tag) -> list[dict[str, Any]]:
        if tag.name in ("ul", "ol"):
            return self.list_of(tag)
        if tag.name == "li":
            return [self.item(tag)]
        if tag.name == "pre":
            return [self.code(tag)]
        if tag.name == "blockquote":
            own = self.inline()
            children = self.blocks_of(tag.children, tag, own)
            text, marks = own.done()
            if not text.strip() and not children:
                return []
            return [self.block("quote", tag, text, {"marks": marks} if marks else {}, children)]
        if tag.name == "hr":
            return [self.block("divider", tag)]
        if tag.name == "figure":
            return self.figure(tag)
        if tag.name == "img":
            return [self.image(tag)]
        kind = None if tag.name in BLOCKS else _written_mark(tag)  # a heading: a container of its level
        if kind is None:
            return self.blocks_of(tag.children, tag)  # a container, or an inline element that holds a block
        self.around.append(kind)  # an inline element around blocks: its mark is on each one's text
        try:
            return self.blocks_of(tag.children, tag)
        finally:
            self.around.pop()

    def item(self, li: Tag) -> dict[str, Any]:
        own = self.inline()
        children = self.blocks_of(li.children, li, own)
        text, marks = own.done()
        return self.block("list_item", li, text, {"marks": marks} if marks else {}, children)

    def list_of(
        self, tag: Tag, within: Sequence[PageElement] | None = None, outer: Sequence[Tag] = ()
    ) -> list[dict[str, Any]]:
        """A list; what is in it but not in an item belongs to the item before it (a list nested straight in a list,
        as pages write it), or to an item of its own when it comes first. An item in an inline element in it (a span
        or a link around items) is one of the list's own: the element's mark, if it has one, is on each item, and on
        what is in it but not in an item, read as a container's (step 4), where the page has it (closing check
        C-F04). What is loose is read here, not in a function of its own: a list straight in a list costs the call
        stack what an element does (closing check C-F03). `within`: only these of what is in it (what the body the
        page names its main holds, an inline element in the list: _root), read as the list's own; `outer`: the marked
        elements between the list and them, the body itself too, outermost first, whose marks are already on (review
        R2 F02, R3 F01)."""
        items: list[dict[str, Any]] = []
        loose: list[PageElement] = []
        sources = [tag, *outer]  # where what is loose is: the list, or the marked elements it is in, innermost last
        opened = len(sources)  # those opened here are closed here
        # None: the end of a marked element, or of the list (the one at the bottom)
        stack: list[PageElement | None] = [None, *reversed(list(tag.children if within is None else within))]
        while stack:
            child = stack.pop()
            item = isinstance(child, Tag) and child.name == "li"
            wrapper = isinstance(child, Tag) and _flows(child) and child.find("li") is not None
            kind = _written_mark(cast(Tag, child)) if wrapper else None
            if wrapper and kind is None:  # an element with no mark around items: as if it were not there
                stack.extend(reversed(list(cast(Tag, child).children)))
                continue
            if child is not None and not item and not wrapper:
                loose.append(child)
                continue
            # an item, a marked element's start or end, the list's end: what is loose so far is settled
            found = self.blocks_of(loose, sources[-1])
            loose.clear()
            if found and items:
                items[-1]["children"].extend(found)
                if len(items[-1]["children"]) > CHILDREN_MAX:
                    raise Invalid(LIMIT)
            elif found:
                items.append(self.block("list_item", tag, "", {}, found))
            if item:
                items.append(self.item(cast(Tag, child)))
            elif kind is not None:
                self.around.append(kind)
                sources.append(cast(Tag, child))
                stack.extend([None, *reversed(list(cast(Tag, child).children))])
            elif len(sources) > opened:
                sources.pop()
                self.around.pop()
        if not items:
            return []
        attrs: dict[str, Any] = {"ordered": tag.name == "ol"}
        start = START.fullmatch(str(tag.get("start", "")).strip()) if tag.name == "ol" else None
        if start and -(2**31) <= (value := int(start[1] + start[2])) < 2**31:
            attrs["start"] = value
        return [self.block("list", tag, "", attrs, items)]

    def code(self, pre: Tag) -> dict[str, Any]:
        """A <pre>'s text as written: its strings and line breaks, the newline right after <pre> left out as HTML
        does; the language a class on it or its <code> names (`language-x`, `lang-x`)."""
        parts = []
        for node in pre.descendants:
            if isinstance(node, Tag) and node.name == "br":
                parts.append("\n")
            elif isinstance(node, NavigableString) and not isinstance(node, PreformattedString):
                parts.append(str(node))
        raw = "".join(parts)  # the newline right after <pre> is gone already (_pre_newlines)
        attrs: dict[str, Any] = {"raw_code": raw}
        if NOT_SPACE.search(raw) and self.around:  # an inline element around the code: its mark on all of it, as
            # written; none on whitespace alone
            attrs["marks"] = [{**mark, "start": 0, "end": len(raw)} for mark in self.around]
        inner = pre.find("code")
        for tag in (pre, inner) if isinstance(inner, Tag) else (pre,):
            for token in _classes(tag):
                found = CODE_LANGUAGE.fullmatch(token)
                if found and "language" not in attrs:
                    attrs["language"] = found.group(1).lower()
        return self.block("code", pre, raw, attrs)

    def figure(self, figure: Tag) -> list[dict[str, Any]]:
        """A figure's content. Its own captions (not an inner figure's, nor one in another caption, in code or in a
        heading, whose text it is) that are text alone (no block, no mark) are its first own image's caption, read as
        text is (a <br> a line break), when it has an image that is read as one (not one in code); else, and any other
        caption, read where they are, each once."""
        own = [tag for tag in figure.find_all(["img", "figcaption"]) if tag.find_parent("figure") is figure]
        images = [tag for tag in own if tag.name == "img" and tag.find_parent("pre") is None]
        captions = [
            tag for tag in own
            if tag.name == "figcaption" and tag.find_parent(["figure", "figcaption", "pre", *HEADINGS]) is figure
            and tag.find(_parts) is None and not self.marked(tag, figure)
        ]  # fmt: skip
        if not images:
            return self.blocks_of(figure.children, figure)
        self.skip.update(id(caption) for caption in captions)
        out = self.blocks_of(figure.children, figure)
        inline = _Inline(self.base)
        for caption in captions:
            inline.add(" ")
            inline.gather(caption)
        text, _marks = inline.done()
        if text:
            self.spend(0, (text,))
            self.images[id(images[0])]["attrs"]["caption"] = text
        return out

    def marked(self, caption: Tag, figure: Tag) -> bool:
        """Whether `caption`'s text, read where it is, has a mark, as the page writes it (a link is one whatever its
        address: none is resolved to tell): of its own, of an inline element between it and `figure`, or around the
        figure; one over no text or whitespace alone is none (_Inline.done). What it says would be lost as a plain
        caption."""
        between: list[dict[str, Any]] = []
        for node in caption.parents:
            if node is figure:
                break
            kind = _written_mark(node)
            if kind is not None:
                between.insert(0, kind)  # the outer first
        probe = _Inline(self.base, (*self.around, *between))
        probe.gather(caption)
        _text, marks = probe.done()
        return bool(marks)

    def image(self, img: Tag) -> dict[str, Any]:
        attrs: dict[str, Any] = {
            "image_state": "missing",
            "artifact_id": None,
            "alt": _collapsed(str(img.get("alt") or "")),
        }
        source = next(filter(None, (_url(self.base, img.get(name), ("http", "https")) for name in LAZY)), None)
        if source is None:
            first = SRCSET_FIRST.match(str(img.get("srcset") or img.get("data-srcset") or ""))
            source = _url(self.base, first[1].rstrip(","), ("http", "https")) if first else None
        if source:
            attrs["src"] = source
        block = self.block("image", img, "", attrs)
        self.images[id(img)] = block
        return block


def _number(blocks: list[dict[str, Any]]) -> None:
    """Ids in document order (b_1, b_2, …), and each block's hash; blocks nested past the AST's depth are refused
    (canonical.walk), before any of it is written out."""
    for n, found in enumerate(walk(blocks), start=1):
        block = cast(dict[str, Any], found)
        block["id"] = f"b_{n}"
        block["content_hash"] = block_hash(block)


def _meta(soup: BeautifulSoup, key: str, value: str) -> str:
    found = soup.find("meta", attrs={key: value})
    return str(found.get("content") or "").strip() if isinstance(found, Tag) else ""


def _published(value: str) -> str | None:
    """`value` if it is an RFC 3339 date-time that exists, as ADR-054 checks one (moment_bound), else None."""
    try:
        moment_bound(value)
    except ValueError:
        return None
    return value


def extract(html: str, url: str, xhtml: bool = False) -> dict[str, Any]:
    """The page at `url` as blocks, with its title, language, author, publication time and what cleaning removed and
    folded (see the module's docstring); `xhtml`: the page is XHTML (application/xhtml+xml), read as XML reads it: a
    CDATA section is text, a <pre>'s first newline is kept."""
    sys.setrecursionlimit(max(sys.getrecursionlimit(), 4 * DOM_DEPTH + 1000))  # a block per element, nested
    soup = BeautifulSoup(html, "html.parser")
    if xhtml:  # XML: a CDATA section is text, as written (in HTML it is a comment)
        for section in [node for node in soup.descendants if isinstance(node, CData)]:
            section.replace_with(NavigableString(str(section)))
    title_tag = next((t for t in soup.find_all("title") if t.find_parent("svg") is None), None)
    html_tag = soup.find("html")
    language = str(html_tag.get("lang") or "").strip() if isinstance(html_tag, Tag) else ""
    # the first <base> with an address that is the page's: not in a template (no part of the document), a noscript
    # (text, as a browser running scripts reads it), svg or math (no HTML element there)
    base_tag = next((tag for tag in soup.find_all("base", href=True) if tag.find_parent(NOT_THE_PAGE) is None), None)
    base = (_url(url, base_tag.get("href"), ("http", "https")) if isinstance(base_tag, Tag) else None) or url
    author = _meta(soup, "name", "author")
    published = _published(_meta(soup, "property", "article:published_time"))
    title = _collapsed(title_tag.get_text()) if title_tag else ""
    if not xhtml:  # the HTML parser's rule; an XML parser keeps a <pre>'s first newline
        _pre_newlines(soup)
    _unnest(soup)
    _bounded(soup)  # as a browser builds the page: <p>x<p>y… are not nested
    cleaner = _Cleaner(soup, base)
    cleaner.drop()
    root = _root(soup)
    # the body the page names its main, an inline element in a list (around its items, or loose in it) with nothing
    # but inline elements between: read as the list's own, its items and what is not in one as the list reads them,
    # its mark on each, what is loose located at the marked element it is in, the body too (review R1 F02, R2 F01,
    # R2 F02, R3 F01)
    holder = next((node for node in root.parents if not _flows(node)), None) if _flows(root) else None
    listed = holder if holder is not None and holder.name in ("ul", "ol") else None
    between: list[Tag] = []  # the inline elements between the list and the body, innermost first
    for node in root.parents if listed is not None else ():
        if node is listed:
            break
        between.append(node)
    for node in reversed([root, *root.parents]):  # the body in a link, or a link itself: its mark is on its blocks
        kind = _written_mark(node) if node.name not in BLOCKS else None
        if kind is not None:
            cleaner.around.append(kind)
        # the body the page names its main in a heading (_root): its text is the heading's, but in a block that is no
        # container in it (a quote, a list, a figure), as _Cleaner.of reads it (review R1 F01)
        cleaner.level = HEADINGS.get(node.name, None if node.name in OWN_BLOCKS else cleaner.level)
    if listed is not None:
        marked = [node for node in reversed([root, *between]) if _written_mark(node) is not None]
        blocks = cleaner.list_of(listed, list(root.children), marked)
    else:
        blocks = cleaner.blocks_of(root.children, root)
    _number(blocks)
    if not title:
        title = next((b["text"] for b in _preorder(blocks) if b["type"] == "heading"), "") or url
    return {
        "title": title[:TITLE_MAX],
        "language": language if len(language) <= 32 and LANGUAGE.fullmatch(language) else "",
        "author": author[:AUTHOR_MAX] or None,
        "published_at": published,
        "blocks": blocks,
        "report": {
            "removed": cleaner.removed,
            "removed_more": cleaner.more,
            "folded": [b["id"] for b in _preorder(blocks) if b["attrs"].get("folded")],
        },
    }
