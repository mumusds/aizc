"""Code made whole before a page is cleaned (T046, ADR-068; docs/36 section 3): where a page's code is, what in and
beside it is decoration, its lines and its language. As validation/reference_v2.py `normalize_code_blocks`, but for
what ADR-068 lists: a line-number column is one that says nothing but numbers and does not say it is code, found near
the code; decoration beside the code goes too, not only within it; text that no page shows (SILENT) is no code; a
language is set_code_language's.
"""

import itertools
import re
from collections.abc import Callable, Container, Iterator

from bs4.element import NavigableString, PageElement, PreformattedString, Tag

SILENT = frozenset({"script", "style", "template", "title", "link", "meta"})  # none of a page's content
# Decoration a class names (docs/36 section 3.2): line numbers, rows of them, a WeChat snippet's index.
DECOR = ("gutter", "lineno", "linenos", "line-numbers-rows", "line-number", "code-snippet__line-index",
         "hljs-ln-numbers")  # fmt: skip
LINES = frozenset({"line", "code-line", "hljs-ln-line", "cl"})  # an element that is one line (section 3.3)
LANGUAGE_CLASS = re.compile(r"(?:^|\s)(?:language|lang)-([A-Za-z0-9+#_.\-]+)")
BRUSH = re.compile(r"brush:\s*([A-Za-z0-9+#]+)")  # SyntaxHighlighter's class
# Where the classes, written out, label a language, whatever its value (one set_code_language could not set too, as a
# Markdown fence's info string `{.line-numbers}` writes it: `language-{.line-numbers}`): no decoration, nor a column.
# A class that starts one, and a `brush:` anywhere, each found on its own: the two may overlap (`language-js;brush: x`,
# review round 5 F05). A `brush:` label ends at a `;`, where the next one may start (`brush:js;brush: x`, round 6 F06).
LABELLED = (re.compile(r"(?:(?<=\s)|^)(?:language|lang)-\S*"), re.compile(r"brush:\s*[^\s;]*"))
CONTENT = frozenset({"img", "hr"})  # what a page shows with no text: no line-number column holds it (round 5 F04)
LANGUAGE = re.compile(r"[a-z0-9+#.-]{1,30}")  # set_code_language's (contracts/structure_ops.schema.json)
NUMBERS = re.compile(r"[0-9\s]*")  # all a line-number column says
NEAR = 3  # a line-number column is right beside the code or one of its 3 nearest ancestors, or one of these
Part = tuple[Tag, Tag | None, list[Tag]]  # a container, the column it is in, the columns its code takes out


def classes(tag: Tag) -> list[str]:
    found = tag.get("class")
    return [str(c) for c in found] if isinstance(found, list) else str(found or "").split()


def _named(tag: Tag) -> list[str]:
    """`tag`'s classes that may name decoration: none that labels a language, whatever it says; a class labels one
    when a label (LABELLED) found in the classes written out is in it, in part or whole (`language-x`, `lang-x`,
    `brush:x`, `brush:` and the `x` after it, `toolbar:false;brush:x`, `language-{.line-numbers}`, the `brush:` in
    `language-js;brush: x` and the `x` after it: review round 1 F05, rounds 2 to 5 F04, F06, F04 and F05). The labels,
    by where each starts, and the classes are each in order: one pass over both (review round 4 F05: each class looked
    through every label); a class is in a label that has not ended before it and starts before it ends."""
    names, joined = classes(tag), " ".join(classes(tag))
    spans = sorted(found.span() for label in LABELLED for found in label.finditer(joined))  # by where each starts
    named, start, at = [], 0, 0
    for name in names:
        end = start + len(name)
        while at < len(spans) and spans[at][1] <= start:
            at += 1  # a label that ends before this class
        if at == len(spans) or spans[at][0] >= end:
            named.append(name)
        start = end + 1
    return named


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


def _strings(tag: Tag, *, skip: str = "", dropped: Callable[[Tag], bool] | None = None) -> Iterator[str]:
    """`tag`'s text as written, in order: its strings, a <br> a line break; not what no page shows (SILENT), comments,
    CDATA or declarations; nor what is in an element named `skip` in it (an item's items), nor in one `dropped` says
    cleaning drops, but in a <pre>, `tag` too: cleaning keeps all there but what no page shows, and it is code (T046
    closing check C-F01: a hidden element's text in a <pre> of a number did not count, and the <pre> was taken for a
    column and taken out). There, with `dropped` given, step 0's decoration is left out instead (_decoration: fix unit
    round 1 F02, a copy button's text in a gutter's <pre> kept the gutter from being a column, then step 0 took the
    button out and the number left took the code beside it), and of a <pre> only what step 0 reads of it as code (read:
    its direct <code>s, its lines or its items, when it has them; fix unit round 2 F02, a hidden letter beside a
    gutter's lines kept it from being a column, step 0 read the lines alone, and their number took the code beside
    it): of the outermost <pre> only, the container step 0 reads (the tags plan asks about are in none: containers
    are the outermost), a <pre> in it its code, walked as the rest of it (fix unit round 3 F01: a <pre> in a
    line-number <pre> was read by its own two <code>s, its `x` left out, and the outer one's code `x12` was taken for a
    column), and of its items each its own text, as _item reads it (round 3 F02: each item was walked with the items
    in it, then each of those again, and a <pre> in one chose its items again: 2048 walks of the one `1` of a gutter
    12 items and <pre>s deep); and when cleaning drops `tag` itself, nothing in it is kept, so what cleaning drops is
    left out in its <pre>s too, as anywhere (fix unit round 1 F05: a hidden gutter cell's <pre> with a hidden letter
    was no column, and the code's table was kept, its gutter a blank cell)."""
    whole = dropped is not None and dropped(tag)  # cleaning drops all of it

    def kept(node: Tag, cleaned: bool) -> bool:
        if dropped is None:
            return True
        return not dropped(node) if cleaned else not _decoration(node)

    def inner(node: Tag, cleaned: bool, code: bool, items: bool) -> list[tuple[PageElement, bool, bool, bool]]:
        """`node`'s children to walk: whether cleaning's rule holds for each (not in a <pre>), whether each is in a
        <pre>, whether each is in an item step 0 reads (whose items are their own lines)."""
        if dropped is not None and node.name == "pre" and not whole and not code:
            roots, by_items = read(node, {id(found) for found in decorations(node)})
            if roots != [node]:
                return [(child, False, True, by_items) for root in roots for child in root.contents]
        pre = node.name == "pre"
        return [(child, cleaned and (not pre or whole), code or pre, items) for child in node.contents]

    stack = list(reversed(inner(tag, True, False, False)))
    while stack:
        node, cleaned, code, items = stack.pop()
        if isinstance(node, Tag):
            if node.name == "br":
                yield "\n"
            elif (
                node.name not in SILENT
                and node.name != skip
                and not (items and node.name == "li")
                and kept(node, cleaned)
            ):
                stack.extend(reversed(inner(node, cleaned, code, items)))
        elif isinstance(node, NavigableString) and not isinstance(node, PreformattedString):
            yield str(node)


def in_code_cell(tag: Tag) -> bool:
    """Whether the cell `tag` is in is classed `code`: the nearest cell, none when a table comes first (a caption's, or
    a table of its own in the cell: review round 5 F06)."""
    for parent in tag.parents:
        if parent.name in ("td", "th"):
            return "code" in classes(parent)
        if parent.name == "table":
            return False
    return False


def _coded(tag: Tag) -> bool:
    """Whether `tag` says it is code: it is classed `code`; it is a <pre> in a cell classed `code` (in_code_cell); or
    it or one of its 4 first elements the page shows labels a language (no ancestor). Such an element is no
    line-number column, whatever it says (review round 3 F02: a <pre> of JSON `42`, classed line-numbers, beside a
    gutter cell; round 4 F01: one wrapped in the cell)."""
    if "code" in classes(tag) or (tag.name == "pre" and in_code_cell(tag)):
        return True
    return any(_labelled(found) for found in [tag, *itertools.islice(_shown(tag), 4)])


def _holds_code(tag: Tag) -> bool:
    """Whether `tag` holds code: a <pre> or a cell in it the page shows (_shown: none in what holds none of its
    content, a template's, review round 7 F02) that says it is code (_coded). What holds code is no line-number column
    (review round 5 F01: what wraps the code in its cell; round 6 F02: a row of numbers with a code cell in it); a
    column of line numbers in a cell classed code, beside its code and not around it, still is one (round 6 F05: round
    5 took every element in such a cell for code)."""
    return any(_coded(found) for found in _shown(tag) if found.name in ("pre", "td", "th"))


def _numbers(tag: Tag, dropped: Callable[[Tag], bool]) -> bool:
    """Whether `tag` is a line-number column by what it says: decoration (a DECOR class) that says nothing but numbers
    once cleaned (nothing in what cleaning drops, `dropped`, counts: review round 8 F04, a hidden formula's or a
    hidden element's letter kept a gutter from being a column, and the gutter's code took the code beside it; but in
    a <pre>, where cleaning keeps it as code: closing check C-F01, _strings), does
    not say it is code (_coded) and holds none (_holds_code); read no further than that. What it shows besides its
    text is plan's to tell (an image, a rule, a formula)."""
    return (
        _decor(tag)
        and not _coded(tag)
        and all(NUMBERS.fullmatch(string) for string in _strings(tag, dropped=dropped))
        and not _holds_code(tag)
    )


def _eligible(found: Tag) -> bool:
    """Whether code in `found` is a page's: not in a formula (MathML: no HTML element there, and a formula is read
    whole, as the page wrote it, ADR-057 points 6 and 7), nor in what holds none of a page's content (SILENT: review
    round 2 F03, a <pre> in a template took the column of code the page shows)."""
    return found.find_parent("math") is None and found.find_parent(list(SILENT)) is None


def containers(root: Tag) -> list[Tag]:
    """Where code is, in document order (section 3.1): each <pre>, and each cell classed `code` with no such <pre> in
    it (a table that highlights without one; a <pre> in a template is none: review round 3 F04); only a page's
    (_eligible), and none in another (ADR-068 point 1: what is in one is its code or its decoration; review round 7
    F01, a decorative <pre> in a <pre> took a column the outer one does not, and the page failed)."""
    found = [
        tag
        for tag in root.find_all(["pre", "td"])
        if (tag.name == "pre" or ("code" in classes(tag) and not any(map(_eligible, tag.find_all("pre")))))
        and _eligible(tag)
    ]
    ids = {id(tag) for tag in found}
    return [tag for tag in found if not any(id(parent) in ids for parent in tag.parents)]


def _says(container: Tag) -> bool:
    """Whether code is left in `container` once its decoration is out: in what text() reads of it (its <code>s, its
    lines, its items or all of it, as text() picks them once the decoration is out: review round 7 F04, a label beside
    an empty line was no code, yet took the code beside it), a string that is not all whitespace (none in what no page
    shows, SILENT, nor in its decorations)."""
    out = {id(tag) for tag in decorations(container)}
    roots, items = read(container, out)
    skip = "li" if items else ""  # an item's own text, as _item reads it: each string once
    stack: list[PageElement] = [child for tag in reversed(roots) for child in reversed(tag.contents)]
    while stack:
        node = stack.pop()
        if isinstance(node, Tag):
            if id(node) not in out and node.name not in SILENT and node.name != skip:
                stack.extend(reversed(node.contents))
        elif isinstance(node, NavigableString) and not isinstance(node, PreformattedString) and node.strip():
            return True
    return False


def plan(root: Tag, dropped: Callable[[Tag], bool], formula: Callable[[Tag], bool]) -> list[Part]:
    """What each container is, told on the page as written before step 0 changes it (review round 2 F01): the
    line-number column it is in, if it is in one (one of its NEAR nearest ancestors: a <pre> of line numbers in a
    highlighter's gutter cell), and the columns its code takes out: the elements right before and after it, or one of
    its NEAR nearest ancestors, that are columns.
    - A container in a column, or one itself, takes none: it is no code that a column is beside (review round 2 F02: a
      <pre> of numbers took a table of numbers; round 3 F01: one in a gutter took code beside the gutter, and the code
      was neither read nor taken out). Nor does one with no code once its decoration is out (_says: review round 6 F03,
      an empty <pre> labelled a language took the code of numbers beside it, and nothing was read).
    - An element that shows an image or a rule cleaning keeps (CONTENT; not one in a <pre>, whose text is read, nor one
      cleaning drops, a tracking pixel) is no column (review round 5 F04: an image in a layout row `no-gutters` was
      taken out; round 6 F04: a pixel in a gutter kept the highlighter's table, an image in a <pre> took the code
      beside it).
    - Nothing across what cleaning drops (`dropped`, hidden or an advert): a container cleaning drops is in no column
      and takes none; the column it is in, or the columns beside it, are looked for no further up than an ancestor
      cleaning drops (review round 3 F03, round 4 F02: a hidden <pre> took the text around it as its column).
    - What holds none of a page's content (SILENT) is not beside anything, but for a `formula` (math a page writes as a
      TeX script, which cleaning makes a formula in its place, one it does not drop: review round 3 F05). A formula,
      or an element with one in it the page shows (a TeX script, MathML), is no column (round 4 F03); one in a <pre>
      (cleaning drops a script there as a script, ADR-057 point 6), in what holds none of a page's content, or one
      cleaning drops is none (round 5 F03: a <pre> of numbers whose script is code's took the code beside it; round 7
      F05: a hidden TeX script kept a gutter from being a column, and the gutter's code took the code beside it).
    Whether an element is a column is read once, whatever asks (review round 3 F07: a column beside many containers
    was read whole for each)."""
    told: dict[int, bool] = {}

    def numbers(tag: Tag) -> bool:
        if id(tag) not in told:
            told[id(tag)] = _numbers(tag, dropped) and not _formula(tag) and not _shows(tag)
        return told[id(tag)]

    def _shows(tag: Tag) -> bool:
        stack = [tag]
        while stack:
            found = stack.pop()
            if dropped(found):
                continue
            if found.name in CONTENT:
                return True
            if found.name != "pre" and found.name not in SILENT:
                stack.extend(child for child in found.contents if isinstance(child, Tag))
        return False

    def _formula(tag: Tag) -> bool:
        stack = [tag]
        while stack:
            found = stack.pop()
            if formula(found):  # a TeX script cleaning makes a formula of: not one it drops, hidden or an advert
                return True
            if dropped(found):
                continue  # nor what is in what cleaning drops, a hidden <math> too (review round 7 F05)
            if found.name == "math":
                return True
            if found.name != "pre" and found.name not in SILENT:
                stack.extend(child for child in found.contents if isinstance(child, Tag))
        return False

    def column(container: Tag) -> Tag | None:
        if dropped(container):
            return None
        for tag in itertools.islice(container.parents, NEAR):
            if numbers(tag):
                return tag
            if dropped(tag):
                return None  # what is above it is outside what cleaning drops
        return None

    def silent(tag: Tag) -> bool:
        return tag.name in SILENT and not formula(tag)

    def beside(container: Tag) -> list[Tag]:
        found: list[Tag] = []
        for tag in [container, *itertools.islice(container.parents, NEAR)]:
            if dropped(tag):
                break  # its neighbours are outside what cleaning drops
            for siblings in (tag.previous_siblings, tag.next_siblings):
                shown = (sibling for sibling in siblings if isinstance(sibling, Tag) and not silent(sibling))
                near = next(shown, None)
                if near is not None and numbers(near):
                    found.append(near)
        return found

    parts: list[Part] = []
    for container in containers(root):
        found = column(container)
        takes = found is None and not numbers(container) and _says(container)
        parts.append((container, found, beside(container) if takes else []))
    return parts


def language(container: Tag) -> str | None:
    """The language the page gives (section 3.5): looked for on the container, its 4 first elements the page shows
    (_shown) and its 6 nearest ancestors, in that order, each its `data-lang`, `data-language`, then a class
    `language-x`, `lang-x` or `brush: x`; the first found, lower-cased, if set_code_language could set it, else none.
    Never guessed."""
    for tag in [container, *itertools.islice(_shown(container), 4), *itertools.islice(container.parents, 6)]:
        found = _given(tag)
        if found is not None:
            return _label(found)
    return None


def _given(tag: Tag) -> str | None:
    """The language `tag` itself gives, as written: its `data-lang`, `data-language`, then a class `language-x`,
    `lang-x` or `brush: x`."""
    for name in ("data-lang", "data-language"):
        if tag.get(name):
            return str(tag[name]).strip()
    joined = " ".join(classes(tag))
    found = LANGUAGE_CLASS.search(joined) or BRUSH.search(joined)
    return found.group(1) if found else None


def _labelled(tag: Tag) -> bool:
    """Whether `tag` labels a language, whatever its value: a `data-lang` or `data-language`, an empty one too (review
    round 5 F07), or a class LABELLED."""
    joined = " ".join(classes(tag))
    return tag.has_attr("data-lang") or tag.has_attr("data-language") or any(label.search(joined) for label in LABELLED)


def _label(value: str) -> str | None:
    value = value.lower()
    return value if LANGUAGE.fullmatch(value) else None


def _decoration(tag: Tag) -> bool:
    """Whether `tag` is decoration (section 3.2): a button, an element a DECOR class or a `copy` class names."""
    return tag.name == "button" or _decor(tag) or any("copy" in name.lower() for name in _named(tag))


def decorations(container: Tag) -> list[Tag]:
    """What in `container` is decoration (_decoration), the outermost ones, in document order."""
    found: list[Tag] = []
    stack = [child for child in reversed(container.contents) if isinstance(child, Tag)]
    while stack:
        tag = stack.pop()
        if _decoration(tag):
            found.append(tag)
        else:
            stack.extend(child for child in reversed(tag.contents) if isinstance(child, Tag))
    return found


def _line(tag: Tag) -> str:
    return "".join(_strings(tag)).rstrip("\n")


def _lines_and_items(container: Tag, out: Container[int] = ()) -> tuple[list[Tag], list[Tag]]:
    """The elements of `container` the page shows, in document order, in one walk: those a LINES class names, none of
    them in another, and the <li>s; none in an element `out` names (its decorations, for _says) nor in what holds none
    of its content (SILENT). Each element's classes are read once, whether it is in a line passed down (review round 8
    F05: each line read its ancestors' classes again, and a decoration with many classes around many lines, dropped
    in the end, took time as their product)."""
    lined: list[Tag] = []
    items: list[Tag] = []
    stack: list[tuple[Tag, bool]] = [(child, False) for child in reversed(container.contents) if isinstance(child, Tag)]
    while stack:
        tag, in_line = stack.pop()
        if tag.name in SILENT or id(tag) in out:
            continue
        line = bool(LINES & set(classes(tag)))
        if line and not in_line:
            lined.append(tag)
        if tag.name == "li":
            items.append(tag)
        stack.extend((child, in_line or line) for child in reversed(tag.contents) if isinstance(child, Tag))
    return lined, items


def read(container: Tag, out: Container[int] = ()) -> tuple[list[Tag], bool]:
    """What of `container` is its code (section 3.3), none in an element `out` names (its decorations, for _says;
    none once they are taken out): the <code>s right in it when there are several (WeChat), else its outermost
    elements a LINES class names, else its <li>s (`items`: each its own text, _item), else itself."""
    codes = [tag for tag in container.find_all("code", recursive=False) if id(tag) not in out]
    lined, items = _lines_and_items(container, out)
    if len(codes) > 1:
        return codes, False
    return (lined, False) if lined else (items, True) if items else ([container], False)


def _item(tag: Tag) -> str:
    """An item's line: its text as written but for the items in it, each a line of its own (review round 7 F06: each
    item's text, those in it too, was read again for every item around it, the code many times the page's length;
    the reference reads them so)."""
    return "".join(_strings(tag, skip="li")).rstrip("\n")


def text(container: Tag) -> str:
    """The code, decoration already taken out (section 3.3, then 3.4): a line for each <code> right in the container
    when there are several (WeChat), else for each outermost element a LINES class names, else for each <li>, its own
    text (_item), else its text as written; then no-break spaces as spaces, any line ending as a line feed, no blank
    lines before the code and no space after it. Indentation and blank lines within are kept."""
    roots, items = read(container)
    lines = [_item(tag) if items else _line(tag) for tag in roots]
    code = "\n".join(lines).replace("\xa0", " ").replace("\r\n", "\n").replace("\r", "\n")
    return code.lstrip("\n").rstrip()  # linear (review round 1 F06); str.rstrip's whitespace is a pattern's \s
