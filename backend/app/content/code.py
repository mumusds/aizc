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
# Decoration a class names (docs/36 section 3.2): line numbers, rows of them, a WeChat snippet's index.
DECOR = ("gutter", "lineno", "linenos", "line-numbers-rows", "line-number", "code-snippet__line-index",
         "hljs-ln-numbers")  # fmt: skip
LINES = frozenset({"line", "code-line", "hljs-ln-line", "cl"})  # an element that is one line (section 3.3)
LANGUAGE_CLASS = re.compile(r"(?:^|\s)(?:language|lang)-([A-Za-z0-9+#_.\-]+)")
BRUSH = re.compile(r"brush:\s*([A-Za-z0-9+#]+)")  # SyntaxHighlighter's class
LANGUAGE = re.compile(r"[a-z0-9+#.-]{1,30}")  # set_code_language's (contracts/structure_ops.schema.json)
NUMBERS = re.compile(r"[0-9\s]*")  # all a line-number column says
NEAR = 3  # a line-number column is right beside the code or one of its 3 nearest ancestors, or one of these
LABEL = re.compile(r"(?:language-|lang-|brush:)")  # a class that labels the code's language: no decoration


def classes(tag: Tag) -> list[str]:
    found = tag.get("class")
    return [str(c) for c in found] if isinstance(found, list) else str(found or "").split()


def _named(tag: Tag) -> list[str]:
    """`tag`'s classes that may name decoration: not one that labels a language, whatever it says (`language-x`,
    `lang-x`, `brush:x`, or `x` after `brush:`: review round 1 F05, round 2 F04)."""
    names = classes(tag)
    return [name for i, name in enumerate(names) if not LABEL.match(name) and (i == 0 or names[i - 1] != "brush:")]


def _decor(tag: Tag) -> bool:
    return any(word in name for name in _named(tag) for word in DECOR)


def _shown(container: Tag) -> Iterator[Tag]:
    """The elements in `container` a page shows, in document order: none that holds none of its content (SILENT), nor
    any in one (review round 1 F04: the reference removes scripts and styles first)."""
    stack = [child for child in reversed(container.contents) if isinstance(child, Tag)]
    while stack:
        tag = stack.pop()
        if tag.name not in SILENT:
            yield tag
            stack.extend(child for child in reversed(tag.contents) if isinstance(child, Tag))


def _strings(tag: Tag) -> Iterator[str]:
    """`tag`'s text as written, in order: its strings, a <br> a line break; not what no page shows (SILENT), comments,
    CDATA or declarations."""
    stack: list[PageElement] = list(reversed(tag.contents))
    while stack:
        node = stack.pop()
        if isinstance(node, Tag):
            if node.name == "br":
                yield "\n"
            elif node.name not in SILENT:
                stack.extend(reversed(node.contents))
        elif isinstance(node, NavigableString) and not isinstance(node, PreformattedString):
            yield str(node)


def _numbers(tag: Tag) -> bool:
    """Whether `tag` is a line-number column: decoration that says nothing but numbers (read no further than that)."""
    return _decor(tag) and all(NUMBERS.fullmatch(string) for string in _strings(tag))


def containers(root: Tag) -> list[Tag]:
    """Where code is, in document order (section 3.1): each <pre>, and each cell classed `code` with no <pre> in it (a
    table that highlights without one); none in a formula (MathML: no HTML element there, and a formula is read whole,
    as the page wrote it, ADR-057 points 6 and 7), nor in what holds none of a page's content (SILENT: review round 2
    F03, a <pre> in a template took the column of code the page shows)."""
    return [
        found
        for found in root.find_all(["pre", "td"])
        if (found.name == "pre" or ("code" in classes(found) and found.find("pre") is None))
        and found.find_parent("math") is None
        and found.find_parent(list(SILENT)) is None
    ]


def column(container: Tag) -> Tag | None:
    """The line-number column `container` is in, if it is in one: one of its NEAR nearest ancestors (a <pre> of line
    numbers in a highlighter's gutter cell)."""
    return next((tag for tag in itertools.islice(container.parents, NEAR) if _numbers(tag)), None)


def columns(container: Tag) -> list[Tag]:
    """The line-number columns beside `container`: the elements right before and after it, or one of its NEAR
    nearest ancestors, that are; what holds none of a page's content (SILENT) is not beside anything (review round 2
    F03: the reference removes scripts and styles first)."""
    found: list[Tag] = []
    for tag in [container, *itertools.islice(container.parents, NEAR)]:
        for siblings in (tag.previous_siblings, tag.next_siblings):
            shown = (sibling for sibling in siblings if isinstance(sibling, Tag) and sibling.name not in SILENT)
            beside = next(shown, None)
            if beside is not None and _numbers(beside):
                found.append(beside)
    return found


def claimed(container: Tag) -> list[Tag]:
    """The line-number columns `container`'s code takes out (columns), told on the page as written; none when it says
    nothing but numbers itself: a column beside code takes no column of its own (review round 2 F02: it took a table
    of numbers), and two side by side, with no code, are both read."""
    return [] if _numbers(container) else columns(container)


def language(container: Tag) -> str | None:
    """The language the page gives (section 3.5): looked for on the container, its 4 first elements the page shows
    (_shown) and its 6 nearest ancestors, in that order, each its `data-lang`, `data-language`, then a class
    `language-x`, `lang-x` or `brush: x`; the first found, lower-cased, if set_code_language could set it, else none.
    Never guessed."""
    for tag in [container, *itertools.islice(_shown(container), 4), *itertools.islice(container.parents, 6)]:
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
        if tag.name == "button" or _decor(tag) or any("copy" in name.lower() for name in _named(tag)):
            found.append(tag)
        else:
            stack.extend(child for child in reversed(tag.contents) if isinstance(child, Tag))
    return found


def _line(tag: Tag) -> str:
    return "".join(_strings(tag)).rstrip("\n")


def _top_lines(container: Tag) -> list[Tag]:
    """The elements of `container` the page shows that a LINES class names, none of them in another."""
    found: list[Tag] = []
    for tag in _shown(container):
        if LINES & set(classes(tag)) and not any(LINES & set(classes(above)) for above in _between(tag, container)):
            found.append(tag)
    return found


def _between(tag: Tag, container: Tag) -> Iterator[Tag]:
    for above in tag.parents:
        if above is container:
            return
        yield above


def text(container: Tag) -> str:
    """The code, decoration already taken out (section 3.3, then 3.4): a line for each <code> right in the container
    when there are several (WeChat), else for each outermost element a LINES class names, else for each <li>, else
    its text as written; then no-break spaces as spaces, any line ending as a line feed, no blank lines before the code
    and no space after it. Indentation and blank lines within are kept."""
    codes = container.find_all("code", recursive=False)
    lined = _top_lines(container)
    items = [tag for tag in _shown(container) if tag.name == "li"]
    if len(codes) > 1:
        lines = [_line(tag) for tag in codes]
    elif lined:
        lines = [_line(tag) for tag in lined]
    elif items:
        lines = [_line(tag) for tag in items]
    else:
        lines = [_line(container)]
    code = "\n".join(lines).replace("\xa0", " ").replace("\r\n", "\n").replace("\r", "\n")
    return code.lstrip("\n").rstrip()  # linear (review round 1 F06); str.rstrip's whitespace is a pattern's \s
