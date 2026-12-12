"""A page cleaned into blocks (T007 slice 3, ADR-056; docs/10 sections 2, 3 and 8).

Deterministic, no model; run in the parsing child (child.py). In order:

1. The tree as a browser builds it where html.parser does not: an element a browser closes when the next of its kind
   starts (`<p>a<p>b`, `<li>a<li>b`, a <dt> or <dd> in another) is moved out of the one it was parsed into, with what
   follows it. A tree nested deeper than DOM_DEPTH is refused (AST_LIMIT_EXCEEDED).
2. What is dropped: scripts, styles, frames, embedded objects, media, form controls, navigation, dialogs, elements
   marked aria-hidden, tracking pixels (an image 0 or 1 pixel wide or high), and advertising the page marks as such
   (`data-ad`, a class or id that is an advertising token). Each drop is recorded (rule, where, characters of text; no
   text), except tags that hold none of the page's content (SILENT). Content hidden by a style or the `hidden`
   attribute is kept: a page fetched without running its scripts holds its body that way (a WeChat article's, the rest
   of a "read more"). A form, a header, a footer or an aside is content when it is in the body.
3. The body: the page's <article> with the most text (link text not counted) if it holds at least half of the page's,
   else its <main> the same way, else the element whose paragraphs hold the most text, else the whole page.
4. Its content as blocks, in document order: headings, paragraphs, lists and their items, code (a <pre>, its text as
   written), images (where the page says to load them from, with alt and caption; not fetched here), quotes, dividers.
   A container's text is its own; what follows a nested block in it is a paragraph. An inline element that holds a
   block is read as a container. Whitespace is collapsed as a browser shows it, a <br> is a line break, and links,
   code, superscripts, subscripts and deletions are marks on the text (code-point offsets). A short paragraph that asks
   the reader to follow or scan (PROMO) is kept, folded. Ids are b_1, b_2, … in document order; each block's hash is
   canonical.block_hash. Past the AST's bounds (a block's text, its children, its depth, the blocks in all) the page is
   refused, AST_LIMIT_EXCEEDED, never cut short.

Tables and math are slice 4's: until then a table's parts are containers and math is text.
"""

import re
import sys
from collections import Counter
from collections.abc import Iterable, Iterator
from typing import Any, cast
from urllib.parse import urljoin, urlsplit

from bs4 import BeautifulSoup
from bs4.element import NavigableString, PageElement, PreformattedString, Tag

from app.api.schemas import moment_bound
from app.content.canonical import LIMIT, MAX_BLOCKS, Invalid, block_hash, walk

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
BLOCK_NAMES = sorted(BLOCKS)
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
LAZY = ("data-src", "data-original", "data-lazy-src", "data-actualsrc", "src")  # an image's address, first found
LANGUAGE = re.compile(r"[A-Za-z]{2,3}(-[A-Za-z0-9]{1,8})*")
CODE_LANGUAGE = re.compile(r"(?:language|lang)-([A-Za-z0-9+#.-]{1,30})")


def _collapsed(text: str) -> str:
    return SPACE.sub(" ", text).strip(" ")


def _url(base: str, value: Any, schemes: tuple[str, ...]) -> str | None:
    """`value` resolved against `base` if it is an address of one of `schemes`, not too long."""
    if not isinstance(value, str) or not value.strip():
        return None
    try:
        found = urljoin(base, value.strip())
        scheme = urlsplit(found).scheme
    except ValueError:
        return None
    return found if scheme in schemes and len(found) <= URL_MAX else None


def _bounded(soup: BeautifulSoup) -> None:
    stack: list[tuple[Tag, int]] = [(soup, 0)]
    while stack:
        node, depth = stack.pop()
        if depth > DOM_DEPTH:
            raise Invalid(LIMIT)
        stack.extend((child, depth + 1) for child in node.children if isinstance(child, Tag))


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
            steps[id(child)] = child.name if total[child.name] == 1 else f"{child.name}:nth-of-type({seen[child.name]})"
    return steps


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


def _score(tag: Tag) -> int:
    """Characters of text, less those of link text."""
    links = sum(len(_collapsed(a.get_text())) for a in tag.find_all("a"))
    return len(_collapsed(tag.get_text())) - links


def _root(soup: BeautifulSoup) -> Tag:
    """Step 3 (see the module's docstring)."""
    whole = soup.body or soup
    half = _score(whole) / 2
    mains = [found for found in (soup.find("main"), soup.find(attrs={"role": "main"})) if isinstance(found, Tag)]
    for candidates in (soup.find_all("article"), mains):
        if candidates:
            best = max(candidates, key=_score)
            if _score(best) >= half:
                return best
    scores: dict[int, tuple[float, Tag]] = {}
    for paragraph in soup.find_all(["p", "pre", "li"]):
        score = _score(paragraph)
        for parent, share in ((paragraph.parent, 1.0), (paragraph.parent.parent if paragraph.parent else None, 0.5)):
            if isinstance(parent, Tag) and not isinstance(parent, BeautifulSoup):
                scores[id(parent)] = (scores.get(id(parent), (0.0, parent))[0] + share * score, parent)
    best_scored = max(scores.values(), key=lambda pair: pair[0], default=None)
    if not best_scored or best_scored[0] <= 0:
        return whole
    root = best_scored[1]
    while root.name in PARTS and isinstance(root.parent, Tag) and not isinstance(root.parent, BeautifulSoup):
        root = root.parent  # a list, a table or a paragraph is read whole, as a block of the body
    return whole if root.name in PARTS else root


def _preorder(blocks: list[dict[str, Any]]) -> Iterator[dict[str, Any]]:
    stack = list(reversed(blocks))
    while stack:
        block = stack.pop()
        yield block
        stack.extend(reversed(block["children"]))


class _Inline:
    """Text gathered for one block: whitespace collapsed as shown, marks at code-point offsets."""

    def __init__(self, base: str) -> None:
        self.base = base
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

    def gather(self, node: PageElement) -> None:
        if isinstance(node, NavigableString):
            if not isinstance(node, PreformattedString):  # comments, CDATA, declarations: not shown
                self.add(str(node))
            return
        if not isinstance(node, Tag):
            return
        if node.name == "br":
            self.add("\n", as_is=True)
            return
        start = self.length
        for child in node.children:
            self.gather(child)
        if node.name == "a":
            href = _url(self.base, node.get("href"), ("http", "https", "mailto"))
            if href:
                self.marks.append({"type": "link", "start": start, "end": self.length, "href": href})
        elif node.name in MARKS:
            self.marks.append({"type": MARKS[node.name], "start": start, "end": self.length})

    def done(self) -> tuple[str, list[dict[str, Any]]]:
        """The text, leading and trailing spaces and line breaks left out, and its marks, each without the spaces at
        its ends, outer before inner."""
        whole = "".join(self.parts)
        lead = len(whole) - len(whole.lstrip(" \n"))
        text = whole.strip(" \n")
        marks = []
        for mark in self.marks:
            start, end = max(mark["start"] - lead, 0), min(mark["end"] - lead, len(text))
            while start < end and text[start] in " \n":
                start += 1
            while end > start and text[end - 1] in " \n":
                end -= 1
            if end > start:
                marks.append({**mark, "start": start, "end": end})
        return text, sorted(marks, key=lambda m: (m["start"], -m["end"], m["type"]))


class _Cleaner:
    def __init__(self, soup: BeautifulSoup, base: str) -> None:
        self.soup, self.base = soup, base
        self.steps = _steps(soup)
        self.count = 0
        self.removed: list[dict[str, Any]] = []
        self.more = 0
        self.skip: set[int] = set()

    def locator(self, tag: Tag) -> str:
        """Where `tag` was in the page: its path from the top, as a CSS selector; its last 2048 characters."""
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
            if tag.name not in SILENT or not why.startswith("tag:"):
                if len(self.removed) < REPORT_MAX:
                    chars = len(_collapsed(tag.get_text()))
                    self.removed.append({"rule": why, "locator": self.locator(tag), "chars": chars})
                else:
                    self.more += 1
            tag.decompose()

    def block(self, kind: str, tag: Tag, text: str = "", attrs: dict[str, Any] | None = None,
              children: list[dict[str, Any]] | None = None) -> dict[str, Any]:  # fmt: skip
        self.count += 1
        children = children or []
        if self.count > MAX_BLOCKS or len(text) > TEXT_MAX or len(children) > CHILDREN_MAX:
            raise Invalid(LIMIT)
        return {"type": kind, "text": text, "attrs": attrs or {}, "children": children,
                "origin": {"locator": self.locator(tag)}}  # fmt: skip

    def paragraph(self, inline: _Inline, where: Tag) -> list[dict[str, Any]]:
        text, marks = inline.done()
        if not text.strip():
            return []
        attrs: dict[str, Any] = {"marks": marks} if marks else {}
        if len(text) <= PROMO_MAX and PROMO.search(text):
            attrs["folded"] = True
        return [self.block("paragraph", where, text, attrs)]

    def blocks_of(self, nodes: Iterable[PageElement], where: Tag, own: _Inline | None = None) -> list[dict[str, Any]]:
        """`nodes` as blocks; inline content before the first block goes to `own` when one is given (a container's
        own text), else to a paragraph."""
        out: list[dict[str, Any]] = []
        run = own if own is not None else _Inline(self.base)
        for node in list(nodes):
            if isinstance(node, Tag) and id(node) in self.skip:
                continue
            if isinstance(node, Tag) and (node.name in BLOCKS or node.find(BLOCK_NAMES) is not None):
                if run is not own:
                    out.extend(self.paragraph(run, where))
                run = _Inline(self.base)
                out.extend(self.of(node))
            else:
                run.gather(node)
        if run is not own:
            out.extend(self.paragraph(run, where))
        return out

    def of(self, tag: Tag) -> list[dict[str, Any]]:
        if tag.name in HEADINGS:
            inline = _Inline(self.base)
            inline.gather(tag)
            text, marks = inline.done()
            attrs = {"level": HEADINGS[tag.name], **({"marks": marks} if marks else {})}
            return [self.block("heading", tag, text, attrs)] if text.strip() else []
        if tag.name in ("ul", "ol"):
            return self.list_of(tag)
        if tag.name == "li":
            return [self.item(tag)]
        if tag.name == "pre":
            return [self.code(tag)]
        if tag.name == "blockquote":
            own = _Inline(self.base)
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
        return self.blocks_of(tag.children, tag)  # a container, or an inline element that holds a block

    def item(self, li: Tag) -> dict[str, Any]:
        own = _Inline(self.base)
        children = self.blocks_of(li.children, li, own)
        text, marks = own.done()
        return self.block("list_item", li, text, {"marks": marks} if marks else {}, children)

    def list_of(self, tag: Tag) -> list[dict[str, Any]]:
        """A list; what is in it but not in an item belongs to the item before it (a list nested straight in a list,
        as pages write it), or to an item of its own when it comes first."""
        items: list[dict[str, Any]] = []
        loose: list[PageElement] = []
        for child in [*tag.children, None]:
            if child is None or (isinstance(child, Tag) and child.name == "li"):
                found = self.blocks_of(loose, tag)
                loose = []
                if found and items:
                    items[-1]["children"].extend(found)
                    if len(items[-1]["children"]) > CHILDREN_MAX:
                        raise Invalid(LIMIT)
                elif found:
                    items.append(self.block("list_item", tag, "", {}, found))
                if child is not None:
                    items.append(self.item(child))
            else:
                loose.append(child)
        if not items:
            return []
        attrs: dict[str, Any] = {"ordered": tag.name == "ol"}
        start = str(tag.get("start", "")).strip()
        if tag.name == "ol" and re.fullmatch(r"-?[0-9]{1,9}", start):
            attrs["start"] = int(start)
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
        raw = "".join(parts)
        first = pre.contents[0] if pre.contents else None
        if isinstance(first, NavigableString) and not isinstance(first, PreformattedString) and first.startswith("\n"):
            raw = raw[1:]
        attrs: dict[str, Any] = {"raw_code": raw}
        inner = pre.find("code")
        for tag in (pre, inner) if isinstance(inner, Tag) else (pre,):
            for token in _classes(tag):
                found = CODE_LANGUAGE.fullmatch(token)
                if found and "language" not in attrs:
                    attrs["language"] = found.group(1).lower()
        return self.block("code", pre, raw, attrs)

    def figure(self, figure: Tag) -> list[dict[str, Any]]:
        """A figure's content; its caption, when it shows an image, is that first image's."""
        if figure.find("img") is None:
            return self.blocks_of(figure.children, figure)
        captions = figure.find_all("figcaption")
        self.skip.update(id(caption) for caption in captions)
        out = self.blocks_of(figure.children, figure)
        caption = _collapsed(" ".join(caption.get_text() for caption in captions))
        if caption:
            first = next((block for block in _preorder(out) if block["type"] == "image"), None)
            if first is not None:
                first["attrs"]["caption"] = caption
            else:
                inline = _Inline(self.base)
                inline.add(caption)
                out.extend(self.paragraph(inline, captions[0]))
        return out

    def image(self, img: Tag) -> dict[str, Any]:
        attrs: dict[str, Any] = {
            "image_state": "missing",
            "artifact_id": None,
            "alt": _collapsed(str(img.get("alt") or "")),
        }
        source = next(filter(None, (_url(self.base, img.get(name), ("http", "https")) for name in LAZY)), None)
        if source is None:
            first = str(img.get("srcset") or img.get("data-srcset") or "").split(",")[0].split()
            source = _url(self.base, first[0], ("http", "https")) if first else None
        if source:
            attrs["src"] = source
        return self.block("image", img, "", attrs)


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


def extract(html: str, url: str) -> dict[str, Any]:
    """The page at `url` as blocks, with its title, language, author, publication time and what cleaning removed and
    folded (see the module's docstring)."""
    sys.setrecursionlimit(max(sys.getrecursionlimit(), 4 * DOM_DEPTH + 1000))  # a block per element, nested
    soup = BeautifulSoup(html, "html.parser")
    _bounded(soup)
    title_tag = next((t for t in soup.find_all("title") if t.find_parent("svg") is None), None)
    html_tag = soup.find("html")
    language = str(html_tag.get("lang") or "").strip() if isinstance(html_tag, Tag) else ""
    base_tag = soup.find("base", href=True)
    base = (_url(url, base_tag.get("href"), ("http", "https")) if isinstance(base_tag, Tag) else None) or url
    author = _meta(soup, "name", "author")
    published = _published(_meta(soup, "property", "article:published_time"))
    title = _collapsed(title_tag.get_text()) if title_tag else ""
    _unnest(soup)
    cleaner = _Cleaner(soup, base)
    cleaner.drop()
    root = _root(soup)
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
