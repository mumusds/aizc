"""Code made whole before a page is cleaned (T046, ADR-068; docs/36 section 3): where a page's code is, what in and
beside it is decoration, its lines and its language. As validation/reference_v2.py `normalize_code_blocks`, but for
what ADR-068 lists: a line-number column is one that says nothing but numbers, found near the code; decoration beside
the code goes too, not only within it; text that no page shows (SILENT) is no code; a language is set_code_language's.
"""

import itertools
import re
from collections.abc import Iterator

from bs4.element import NavigableString, PageElement, PreformattedString, Tag

SILENT = frozenset({"script", "style", "template", "title", "link", "meta"})  # none of a page's content
# A form's controls: what they hold was typed in or chosen, a value, not the page's text; code is made whole before
# cleaning drops them, so it reads none of it (ADR-084 point 6, R1-02)
# an output shows what is worked out from what was typed in, a control's value (extract review R5-01)
CONTROLS = frozenset({"button", "datalist", "input", "optgroup", "option", "output", "select", "textarea"})
# What the page does not show as text, which cleaning drops too (app.content.extract.DROPPED): code made whole before
# it, its text then in their place, reads none of it either: SILENT, what a control holds, a frame's, an object's or a
# medium's fallback (noembed's and noframes' too, R3-05), a graphic's, a dialog's (ADR-084 point 6, extract review
# R2-02). Navigation is shown: cleaning
# drops it as such, but not in code, which it never reaches into (ADR-068).
UNREAD = SILENT | CONTROLS | frozenset({"noscript", "iframe", "frame", "frameset", "noframes", "object", "embed",
                                        "noembed", "applet", "video", "audio", "canvas", "svg", "dialog"})  # fmt: skip
# Decoration a class names (docs/36 section 3.2): line numbers, rows of them, a WeChat snippet's index.
DECOR = ("gutter", "lineno", "linenos", "line-numbers-rows", "line-number", "code-snippet__line-index",
         "hljs-ln-numbers")  # fmt: skip
LINES = frozenset({"line", "code-line", "hljs-ln-line", "cl"})  # an element that is one line (section 3.3)
LANGUAGE_CLASS = re.compile(r"(?:^|\s)(?:language|lang)-([A-Za-z0-9+#_.\-]+)")
BRUSH = re.compile(r"brush:\s*([A-Za-z0-9+#]+)")  # SyntaxHighlighter's class
LANGUAGE = re.compile(r"[a-z0-9+#.-]{1,30}")  # set_code_language's (contracts/structure_ops.schema.json)
NUMBERS = re.compile(r"[0-9\s]*")  # all a line-number column says
NEAR = 3  # a line-number column is right beside the code or one of its 3 nearest ancestors, or one of these
EDGES = re.compile(r"^\n+|\s+\Z")  # blank lines before the code, any space after it (section 3.4)


def classes(tag: Tag) -> list[str]:
    found = tag.get("class")
    return [str(c) for c in found] if isinstance(found, list) else str(found or "").split()


def _decor(tag: Tag) -> bool:
    return any(word in name for name in classes(tag) for word in DECOR)


def _strings(tag: Tag) -> Iterator[str]:
    """`tag`'s text as written, in order: its strings, a <br> a line break; nothing cleaning drops (UNREAD), comments,
    CDATA or declarations."""
    stack: list[PageElement] = list(reversed(tag.contents))
    while stack:
        node = stack.pop()
        if isinstance(node, Tag):
            if node.name == "br":
                yield "\n"
            elif node.name not in UNREAD:
                stack.extend(reversed(node.contents))
        elif isinstance(node, NavigableString) and not isinstance(node, PreformattedString):
            yield str(node)


def _numbers(tag: Tag) -> bool:
    """Whether `tag` is a line-number column: decoration that says nothing but numbers (read no further than that)."""
    return _decor(tag) and all(NUMBERS.fullmatch(string) for string in _strings(tag))


def containers(root: Tag) -> list[Tag]:
    """Where code is, in document order (section 3.1): each <pre>, and each cell classed `code` with no <pre> in it (a
    table that highlights without one)."""
    return [
        found
        for found in root.find_all(["pre", "td"])
        if found.name == "pre" or ("code" in classes(found) and found.find("pre") is None)
    ]


def column(container: Tag) -> Tag | None:
    """The line-number column `container` is in, if it is in one: one of its NEAR nearest ancestors (a <pre> of line
    numbers in a highlighter's gutter cell)."""
    return next((tag for tag in itertools.islice(container.parents, NEAR) if _numbers(tag)), None)


def columns(container: Tag) -> list[Tag]:
    """The line-number columns beside `container`: the elements right before and after it, or one of its NEAR
    nearest ancestors, that are."""
    found: list[Tag] = []
    for tag in [container, *itertools.islice(container.parents, NEAR)]:
        for siblings in (tag.previous_siblings, tag.next_siblings):
            beside = next((sibling for sibling in siblings if isinstance(sibling, Tag)), None)
            if beside is not None and _numbers(beside):
                found.append(beside)
    return found


def language(container: Tag) -> str | None:
    """The language the page gives (section 3.5): looked for on the container, its 4 first elements and its 6 nearest
    ancestors, in that order, each its `data-lang`, `data-language`, then a class `language-x`, `lang-x` or
    `brush: x`; the first found, lower-cased, if set_code_language could set it, else none. Never guessed."""
    for tag in [container, *container.find_all(True, limit=4), *itertools.islice(container.parents, 6)]:
        for name in ("data-lang", "data-language"):
            if tag.get(name):
                return _label(str(tag[name]).strip())
        joined = " ".join(classes(tag))
        found = LANGUAGE_CLASS.search(joined) or BRUSH.search(joined)
        if found:
            return _label(found.group(1))
    return None


def _label(value: str) -> str | None:
    value = value.lower()
    return value if LANGUAGE.fullmatch(value) else None


def decorations(container: Tag) -> list[Tag]:
    """What in `container` is decoration (section 3.2): a button, an element a DECOR class or a `copy` class names;
    the outermost ones, in document order."""
    found: list[Tag] = []
    stack = [child for child in reversed(container.contents) if isinstance(child, Tag)]
    while stack:
        tag = stack.pop()
        if tag.name == "button" or _decor(tag) or any("copy" in name.lower() for name in classes(tag)):
            found.append(tag)
        else:
            stack.extend(child for child in reversed(tag.contents) if isinstance(child, Tag))
    return found


def _line(tag: Tag) -> str:
    return "".join(_strings(tag)).rstrip("\n")


def _top_lines(container: Tag) -> list[Tag]:
    """The elements of `container` a LINES class names, none of them in another."""
    found: list[Tag] = []
    for tag in container.find_all(True):
        if LINES & set(classes(tag)) and not any(LINES & set(classes(above)) for above in _between(tag, container)):
            found.append(tag)
    return found


def _between(tag: Tag, container: Tag) -> Iterator[Tag]:
    for above in tag.parents:
        if above is container:
            return
        yield above


def _shown(tag: Tag, container: Tag) -> bool:
    """Whether a line picked from all of `container` is text cleaning keeps: neither it nor an element between it and
    the container is one cleaning drops (UNREAD), as _strings reads from the top (ADR-084 point 6, extract review
    R1-01, R2-02)."""
    return all(each.name not in UNREAD for each in (tag, *_between(tag, container)))


def text(container: Tag) -> str:
    """The code, decoration already taken out (section 3.3, then 3.4): a line for each <code> right in the container
    when there are several (WeChat), else for each outermost element a LINES class names, else for each <li> (neither
    one cleaning drops, nor in one: _shown), else its text as written; then no-break spaces as spaces, any line ending
    as a line feed, no blank lines before the code and no space after it. Indentation and blank lines within are
    kept."""
    codes = container.find_all("code", recursive=False)
    lined = [tag for tag in _top_lines(container) if _shown(tag, container)]
    items = [tag for tag in container.find_all("li") if _shown(tag, container)]
    if len(codes) > 1:
        lines = [_line(tag) for tag in codes]
    elif lined:
        lines = [_line(tag) for tag in lined]
    elif items:
        lines = [_line(tag) for tag in items]
    else:
        lines = [_line(container)]
    code = "\n".join(lines).replace("\xa0", " ").replace("\r\n", "\n").replace("\r", "\n")
    return EDGES.sub("", code)
