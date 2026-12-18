"""What a saved link is before anything is fetched (docs/09 "链接分类", docs/02 section 2.2): classify_url, every case
of contracts/vectors/url_kind.json, as validation/reference_v2.py states the rule. T060 reuses it.

- A code repository is a project: a GitHub repository (github_candidate), one written as git@host:owner/repo, or a
  gitee or gitlab path with an owner and a name that is not one of their own pages.
- A video page of a known video site is a video (D09: only its link, title and summary are kept).
- A site's root with no query is a website.
- Anything else is first fetched as an article; one whose cleaned text turns out too short becomes a website later
  (docs/09), which is the fetching task's.

canonical_url is validation/reference.py's conservative normalisation, which github_candidate stands on; T011 builds
its de-duplication on the same function.
"""

import ipaddress
import re
import string
from typing import Literal, cast
from urllib.parse import SplitResult, quote, unquote, urlsplit, urlunsplit

import idna

from app.commands import SPACE

Kind = Literal["project", "video", "article", "website"]
# RFC 3986 appendix B: a reference's scheme, authority, path, query and fragment, each None when absent
REFERENCE = re.compile(r"^(?:([^:/?#]+):)?(?://([^/?#]*))?([^?#]*)(?:\?([^#]*))?(?:#(.*))?$", re.S)

TRACKING = frozenset({"utm_source", "utm_medium", "utm_campaign", "utm_term", "utm_content", "fbclid", "gclid"})
SIGNED = frozenset({"sig", "signature", "x-amz-signature", "x-goog-signature", "sn"})
# GitHub's own pages, which are no repository's owner
GITHUB_RESERVED = frozenset(
    {
        "login", "settings", "search", "explore", "topics", "marketplace", "collections", "orgs", "users", "features",
        "about", "pricing", "sponsors",
    }
)  # fmt: skip
FORGE_RESERVED = frozenset(  # gitee's and gitlab's own pages
    {"explore", "topics", "search", "login", "users", "groups", "help", "about", "pricing", "features", "-"}
)
GIT_SCP = re.compile(r"\bgit@([A-Za-z0-9.-]+):([A-Za-z0-9_.-]+)/([A-Za-z0-9_.-]+?)(?:\.git)?(?=$|[\s,，;；])")
OWNER = re.compile(r"[A-Za-z0-9][A-Za-z0-9-]{0,38}")
REPO = re.compile(r"[A-Za-z0-9_.-]{1,100}")
# (host, path): the pages of a video site that are videos
VIDEO_PAGES = (
    (re.compile(r"(?:^|\.)youtube\.com$"), re.compile(r"^/(?:watch|shorts/|live/)")),
    (re.compile(r"^youtu\.be$"), re.compile(r"^/.+")),
    (re.compile(r"(?:^|\.)bilibili\.com$"), re.compile(r"^/video/")),
    (re.compile(r"^b23\.tv$"), re.compile(r"^/.+")),
    (re.compile(r"^v\.qq\.com$"), re.compile(r"^/x/")),
    (re.compile(r"(?:^|\.)vimeo\.com$"), re.compile(r"^/\d+")),
    (re.compile(r"(?:^|\.)douyin\.com$"), re.compile(r"^/video/")),
    (re.compile(r"(?:^|\.)tiktok\.com$"), re.compile(r"/video/")),
    (re.compile(r"(?:^|\.)ixigua\.com$"), re.compile(r"^/\d+")),
)


def canonical_url(value: str) -> str:
    """A credential-free http(s) URL, conservatively normalised: scheme and host lower-cased, the host's root dot and
    a default port dropped, tracking parameters removed unless the query looks signed. The path is not decoded and
    the rest of the query keeps its order. Raises ValueError for anything else."""
    if not value or any(ord(c) < 32 for c in value):
        raise ValueError("invalid URL")
    parts = urlsplit(value.strip())
    if parts.scheme.lower() not in {"http", "https"} or not parts.hostname:
        raise ValueError("only HTTP(S) URLs")
    if parts.username is not None or parts.password is not None:
        raise ValueError("only credential-free URLs")
    host = parts.hostname.encode("idna").decode().lower().rstrip(".")
    port = parts.port  # ValueError for a port that is not a number from 0 to 65535
    netloc = f"[{host}]" if ":" in host else host
    if port is not None and (parts.scheme.lower(), port) not in {("http", 80), ("https", 443)}:
        netloc += f":{port}"
    keys = {unquote(pair.split("=", 1)[0]).lower() for pair in parts.query.split("&")}
    query = (
        parts.query
        if keys & SIGNED
        else "&".join(p for p in parts.query.split("&") if unquote(p.split("=", 1)[0]).lower() not in TRACKING)
    )
    return urlunsplit((parts.scheme.lower(), netloc, parts.path or "/", query, parts.fragment))


def github_candidate(url: str) -> str | None:
    """The owner/name (lower-cased) of the GitHub repository a URL points into, or None."""
    try:
        parts = urlsplit(canonical_url(url))
    except ValueError:
        return None
    if parts.hostname != "github.com" or parts.port not in {None, 80, 443}:
        return None
    path = parts.path.strip("/").split("/")
    if len(path) < 2 or path[0].lower() in GITHUB_RESERVED:
        return None
    owner, repo = path[:2]
    repo = repo.removesuffix(".git")
    if not OWNER.fullmatch(owner) or not REPO.fullmatch(repo) or repo in {".", ".."}:
        return None
    return f"{owner.lower()}/{repo.lower()}"


def classify_url(url: str) -> Kind:
    """What a link is before it is fetched: project, video, website or article (url_kind.json)."""
    if GIT_SCP.search(url) or SCP.fullmatch(url):  # SCP: a nested group's repository too (R3-05)
        return "project"
    try:
        parts = urlsplit(url)
        hostname, path = parts.hostname or "", parts.path or "/"
    except ValueError:  # an address urlsplit cannot read (a broken IPv6 host): fetched, or not, as an article
        return "article"
    # the host the link is saved with (openable), as a browser reads it, without the DNS root's dot (R8-03); read
    # from hostname, lowercased: that differs from openable's only by a Greek sigma, in no host these rules name
    host = (_host(hostname) or hostname.lower()).rstrip(".")
    if github_candidate(openable(url)):  # its host as saved, its other checks as they are (R7-05)
        return "project"
    if host in ("gitee.com", "gitlab.com"):
        segments = [s for s in path.split("/") if s]
        if len(segments) >= 2 and segments[0].lower() not in FORGE_RESERVED:
            return "project"
    if _video(host, path):
        return "video"
    if path in ("", "/") and not parts.query:
        return "website"
    return "article"


def _video(host: str, path: str) -> bool:
    return any(h.search(host) and p.search(path) for h, p in VIDEO_PAGES)


def video_page(url: str) -> bool:
    """A video site's page by its host and path (url_kind.json's video rule), whatever else the link holds: classify_url
    reads a git@host:path anywhere in it (a query's, a fragment's) as a project first, but the page asked for is the
    video's all the same (D09: a video keeps its link only)."""
    try:
        parts = urlsplit(url)
        hostname, path = parts.hostname or "", parts.path or "/"
    except ValueError:  # as classify_url: an address urlsplit cannot read is no video site's
        return False
    return _video((_host(hostname) or hostname.lower()).rstrip("."), path)


# A link as typed: http(s), its scheme in any case, up to the first space (any the command bar reads as one: the
# full-width space, a no-break space; R5-01) or a mark that ends a sentence around it (the full-width comma, full
# stop, semicolon, enumeration comma, exclamation and question marks, parentheses, quotation brackets and curly
# quotation marks), or git@host:path/to/repo (nested groups included)
SENTENCE_MARKS = (
    "\uff0c\u3002\uff1b\u3001\uff01\uff1f\uff08\uff09\u3010\u3011\u300c\u300d\u300a\u300b\u201c\u201d\u2018\u2019"
)
START = re.compile(r"(?i:https?)://|\bgit@[A-Za-z0-9.-]+:")  # where a link may begin
HARD_STOPS = SPACE + '<>"'  # what no link holds, however it is marked out
HARD_STOP = re.compile(f"[{re.escape(HARD_STOPS)}]")
TARGET_MARKS = re.compile(f"[(){re.escape(HARD_STOPS)}]")  # what a Markdown target's end is looked for among
STOPS = frozenset(HARD_STOPS + SENTENCE_MARKS)  # what a link written in a sentence never holds (an apostrophe it may)
IDEOGRAPHIC_FULL_STOP = "\u3002"
# After an ideographic full stop in a host: labels (divided by more of them), then what goes on with an address (its
# path, query, fragment or port). Each full stop is then the dot between two labels, as UTS #46 reads it (R6-01,
# R7-02); else the first ends a sentence.
_LABEL = f"[^/?#:@{re.escape(HARD_STOPS + SENTENCE_MARKS)}]+"
HOST_GOES_ON = re.compile(f"{_LABEL}(?:{IDEOGRAPHIC_FULL_STOP}{_LABEL})*(?=[/?#]|:[0-9])")
# What closes a Markdown link after its destination: spaces, a title in quotation marks if any, the parenthesis
AFTER_TARGET = re.compile(r"""[ \t]*(?:(?:"[^"]*"|'[^']*')[ \t]*)?\)""")
GAP = "".join(c for c in SPACE if len(f"a{c}a".splitlines()) == 1)  # the spaces among them that break no line
BREAKS = "".join(c for c in SPACE if c not in GAP)  # the ones that do (str.splitlines's: \r, U+2028 and the rest)
SCP_PATH = re.compile(r"[A-Za-z0-9_.-]+(?:/[A-Za-z0-9_.-]+)+")  # git@host: then path/to/repo
SCP = re.compile(r"git@([A-Za-z0-9.-]+):((?:[A-Za-z0-9_.-]+/)+[A-Za-z0-9_.-]+?)(?:\.git)?")
TRAILING = ".,;:!?'"  # marks a sentence puts right after a link
CLOSERS = {")": "(", "]": "[", "}": "{"}  # a closer ends a link only when the link does not open it
# A mark just before a link that the same link closes: a parenthesis, a quote, a Markdown link's label "[https://..."
QUOTES = {"(": ")", "'": "'", "[": "]"}


def _target(text: str, at: int) -> tuple[tuple[int, int] | None, int]:
    """A Markdown link's destination that starts at `at`: where it ends and where the link closes (its parenthesis),
    or None when it does not close; with where the search stopped. In angle brackets it ends at the ">"; bare, at its
    closing parenthesis (one it opened itself does not close it), or at the space before a title or before the
    parenthesis (R7-04, re-check F1). A title in quotation marks may come before the parenthesis."""
    if text.startswith("<", at):
        stop = HARD_STOP.search(text, at + 1)
        if stop is None or stop.group() != ">":
            return None, stop.start() if stop is not None else len(text)
        after = AFTER_TARGET.match(text, stop.end())
        return ((stop.start(), after.end() - 1) if after is not None else None), stop.start()
    depth = 0
    for mark in TARGET_MARKS.finditer(text, at):
        if mark.group() == "(":
            depth += 1
        elif mark.group() != ")":  # a space, a quotation mark, an angle bracket
            after = AFTER_TARGET.match(text, mark.start()) if depth == 0 else None
            return ((mark.start(), after.end() - 1) if after is not None else None), mark.start()
        elif depth == 0:
            return (mark.start(), mark.start()), mark.start()
        else:
            depth -= 1
    return None, len(text)


def target_end(text: str, at: int) -> int | None:
    """Where a Markdown link's destination that starts at `at` ends, as the save reads it; None when it does not
    close."""
    target, _ = _target(text, at)
    return None if target is None else target[0]


def _end(text: str, start: int, scan_from: int, plain_from: int) -> tuple[int, int, tuple[int, int] | None]:
    """Where the link that starts at `start` ends, from where a Markdown target may be read again, and, when the link
    is a Markdown link's label, its target (where it ends and where the link closes), which is the link instead
    (R8-01). Scanned forward
    once from `scan_from` (after its scheme), so the whole text takes time in proportion to its length however its
    links sit (R4-04):
    - marked out, it ends where its marks say, whatever it holds in between, sentence marks of another script too
      (R6-01): a Markdown target "[a](https://...)" at its closing parenthesis, "<https://...>" at the angle bracket.
      A target left open before a space reads the links up to that space as plain ones;
    - else it ends at the first character no link holds (a space, a quotation mark, a sentence mark of another script;
      an ideographic full stop in its host only when the host goes on after it: R6-01);
    - opened by a parenthesis or an apostrophe written just before it (a quoted 'https://...'), it ends at the first
      such mark it does not open itself (R3-05, R4-03);
    - then the marks a sentence puts after a link go, but a closing bracket the link opened stays (/wiki/F_(x), an
      IPv6 host [2001:db8::1])."""
    if start >= max(2, plain_from) and text[start - 2 : start] == "](":
        target, stopped = _target(text, scan_from)
        if target is not None:
            return target[0], plain_from, None
        plain_from = stopped  # each stretch is looked through for a target's end once
    elif start and text[start - 1] == "<":
        stop = HARD_STOP.search(text, scan_from)
        if stop is not None and stop.group() == ">":
            return stop.start(), plain_from, None
    opener = text[start - 1] if start else ""
    closing = QUOTES.get(opener)
    depth, end = 0, scan_from
    authority = in_host = True  # in the authority, and in its host (not past a colon: a port or a password)
    host_goes_on = -1  # the host is read up to here, full stops and all, once for all of them (linear: R7-02)
    while end < len(text):
        c = text[end]
        if c in STOPS:
            if not (c == IDEOGRAPHIC_FULL_STOP and in_host):
                break
            if end >= host_goes_on:
                labels = HOST_GOES_ON.match(text, end + 1)
                if labels is None:
                    break
                host_goes_on = labels.end()
        if c in "/?#":
            authority = in_host = False  # a path, a query or a fragment: no host after it, "@" or not (R7-03)
        elif c == ":":
            in_host = False
        elif c == "@":
            in_host = authority  # the host after the user information
        if c == opener and closing != opener:  # one it opens itself: a parenthesis, a bracket (an IPv6 host)
            depth += 1
        elif c == closing:
            if depth == 0:
                break
            depth -= 1
        end += 1
    if opener == "[" and text.startswith("](", end) and end + 2 >= plain_from:
        # a Markdown link's label, whole (its marks are its own, not a sentence's), when its target closes; left
        # open, the label is plain text and its link is trimmed as any (closing check F1, re-check F1)
        target, stopped = _target(text, end + 2)
        if target is not None:
            return end, plain_from, target
        plain_from = stopped
    count = {c: text.count(c, start, end) for c in "()[]{}"}
    while end > start:
        last = text[end - 1]
        if last in CLOSERS and count[CLOSERS[last]] < count[last]:
            count[last] -= 1
        elif last not in TRAILING:
            break
        end -= 1
    return end, plain_from, None


def link_spans(input_text: str, limit: int | None = None) -> list[tuple[int, int]]:
    """Where each link is in the text, in the order written; at most `limit` + 1 of them when a limit is given, so a
    caller refusing more than `limit` stops looking (R4-04)."""
    spans: list[tuple[int, int]] = []
    at = plain_from = 0
    while (found := START.search(input_text, at)) is not None:
        if found.group(0).startswith("git@"):
            path = SCP_PATH.match(input_text, found.end())
            end = path.end() if path else found.start()
        else:
            end, plain_from, target = _end(input_text, found.start(), found.end(), plain_from)
            if target is not None:
                # A Markdown link's label that is a link: the link is its target, read here, and the text goes on
                # after the link's parenthesis, so a target is read once however they nest (R8-01, re-check F1, F2).
                begins = end + 2 + input_text.startswith("<", end + 2)
                scheme = START.match(input_text, begins)
                if scheme is not None and (
                    SCP.fullmatch(input_text, begins, target[0])  # git@host:path/repo, the whole of it (re-check 3)
                    if scheme.group(0).startswith("git@")
                    else target[0] > scheme.end()
                ):
                    spans.append((begins, target[0]))
                    if limit is not None and len(spans) > limit:
                        break
                at = target[1] + 1
                continue
        if end > found.end():  # something after the scheme (or git@host:)
            spans.append((found.start(), end))
            if limit is not None and len(spans) > limit:
                break
        at = max(end, found.end())
    return spans


def links_in(input_text: str, limit: int | None = None) -> list[str]:
    """The links in the text, in the order written, as written; at most `limit` + 1 when a limit is given."""
    return [input_text[start:end] for start, end in link_spans(input_text, limit)]


def _after_link(text: str) -> str:
    """The spaces, then the one line break (any of BREAKS; CR LF is one), that set apart a link before this text."""
    text = text.lstrip(GAP)
    return text[2:] if text.startswith("\r\n") else text[1:] if text[:1] and text[0] in BREAKS else text


def _before_link(text: str) -> str:
    """The spaces, then the one line break, that set apart a link after this text (from the end, in one pass: R3-07)."""
    text = text.rstrip(GAP)
    return text[:-2] if text.endswith("\r\n") else text[:-1] if text[-1:] and text[-1] in BREAKS else text


def note_of(input_text: str) -> str:
    """The text without its links, everything else kept as written (indentation, line breaks, marks): what a link
    item keeps as its note (docs/02 section 2.2, "the rest as it is"; ADR-044 takes its #tags out too, app.intent)."""
    return without(input_text, link_spans(input_text))


def without(text: str, spans: list[tuple[int, int]]) -> str:
    """The text without `spans` (in order, none overlapping), everything else kept as written. Only what set them apart
    at either end of the text goes with them (ADR-044 point 1): the spaces and one line break after the run of them
    that starts the text (nothing but spaces between them, SPACE), before the run that ends it."""
    if not spans:
        return text
    kept, at = [], 0
    for start, end in spans:
        kept.append(text[at:start])
        at = end
    kept.append(text[at:])
    written = [i for i, part in enumerate(kept) if part.strip(SPACE)]  # the command bar's spaces, U+FEFF too
    if not written:
        return ""
    first, last = written[0], written[-1]
    if first > 0:  # a run starts the text
        kept[first] = _after_link(kept[first])
    if last < len(kept) - 1:  # a run ends it
        kept[last] = _before_link(kept[last])
    return "".join(kept[first : last + 1])


# What a path, query or fragment holds as it is (RFC 3986 pchar, "/" and "?", and escapes): the rest is
# percent-encoded as UTF-8, "[" and "]" included (only a host may hold them).
URI_SAFE = "!$&'()*+,;=:@/?-._~%"
BARE_PERCENT = re.compile(r"%(?![0-9A-Fa-f]{2})")


# What no host holds once decoded (the URL standard's forbidden domain code points, besides the controls)
FORBIDDEN_HOST = frozenset(" #%/:<>?@[\\]^|\x7f")


def _written_host(parts: SplitResult) -> str | None:
    """`parts.hostname` before its str.lower, which reads a capital sigma (U+03A3) that ends a word (before a hyphen,
    or at the end of a label) as a final sigma (U+03C2), where UTS #46 maps every capital sigma to the small one
    (U+03C3): "\u039f\u03a3-model.example" is xn---model-h0e6a.example to a browser, and lowercased first it would be
    xn---model-h0ey.example, another domain. An IP literal is hostname's (no brackets)."""
    hostname = parts.hostname
    if hostname is None:
        return None
    written = parts.netloc.rpartition("@")[2]  # as urlsplit reads the host and port
    return hostname if written.startswith("[") else written.partition(":")[0]


def reached_host(link: str) -> str | None:
    """The host a browser reaches for an absolute link, as `openable` reads it and the URL standard's host parser takes
    it; None when it has none it can reach (R4-01): no host, a port out of range or not a number, in brackets anything
    but an IPv6 address without a zone (an IPvFuture, fe80::1%25eth0: R5-01), a name `ascii_host` refuses (as the
    model egress does: a host in doubt reaches nowhere), or a host that ends in a number and is no IPv4 address
    (example.123); an IPv4 address however written (0x7f.1) as its four numbers."""
    try:
        parts = urlsplit(link)
        host, _ = _written_host(parts), parts.port  # urlsplit checks the port is a number in range
    except ValueError:
        return None
    if not host:
        return None
    if parts.netloc.rpartition("@")[2].startswith("["):
        try:
            address = ipaddress.IPv6Address(host)
        except ValueError:
            return None
        return None if address.scope_id is not None else address.compressed
    reached = ascii_host(host)
    if reached is None:
        return None
    return _ipv4(reached) if _ends_in_a_number(reached) else reached


def _ends_in_a_number(host: str) -> bool:
    """The URL standard's check: the last label (past a trailing dot) is digits, or 0x and hex digits."""
    labels = host.split(".")
    if labels[-1] == "" and len(labels) > 1:
        labels.pop()
    last = labels[-1]
    if last and all(c in string.digits for c in last):
        return True
    return last[:2] == "0x" and all(c in string.hexdigits for c in last[2:])


def _ipv4(host: str) -> str | None:
    """The URL standard's IPv4 parser: up to four numbers, decimal, octal (a leading 0) or hex (0x), each but the last
    below 256 and the last filling the bytes left; as its four numbers, or None when it is no address."""
    parts = host.split(".")
    if parts[-1] == "" and len(parts) > 1:
        parts.pop()
    if len(parts) > 4:
        return None
    numbers = [_ipv4_number(part) for part in parts]
    if any(number is None for number in numbers):
        return None
    *first, last = [number for number in numbers if number is not None]
    if any(number > 255 for number in first) or last >= 256 ** (5 - len(parts)):
        return None
    address = last + sum(number * 256 ** (3 - at) for at, number in enumerate(first))
    return ".".join(str(address >> shift & 255) for shift in (24, 16, 8, 0))


def _ipv4_number(part: str) -> int | None:
    digits, radix = part, 10
    if part[:2] == "0x":
        digits, radix = part[2:], 16
    elif len(part) > 1 and part[0] == "0":
        digits, radix = part[1:], 8
    if digits == "":
        return 0 if part else None  # "0x" is zero; an empty part is none
    allowed = {10: string.digits, 8: string.octdigits, 16: string.hexdigits}[radix]
    return int(digits, radix) if all(c in allowed for c in digits) else None


def _host(host: str) -> str | None:
    """A host as a browser reaches it (the URL standard's domain to ASCII): mapped by UTS #46, non-transitionally and
    without STD3's rules (case folded, compatibility forms made plain, every dot UTS #46 reads as one a full stop, what
    it ignores dropped: a soft hyphen; R4-02, R5-02, R6-03), then each label still not ASCII punycoded (faß is
    xn--fa-hia, not fass); None when the host cannot be (a character UTS #46 refuses)."""
    try:
        # escapes first, as a browser reads a host: bü%63her is bücher (R7-01); bytes that are no UTF-8 decode to
        # U+FFFD, which UTS #46 refuses, so they are no host
        mapped = idna.uts46_remap(unquote(host), std3_rules=False)  # non-transitional, as idna has it
    except idna.IDNAError:
        return None
    if any(c in FORBIDDEN_HOST or c < " " for c in mapped):  # "/" or "@" decoded: no host, and no other (R8-02)
        return None
    labels = []
    for label in mapped.split("."):
        if label.isascii():
            labels.append(label)
            continue
        try:
            labels.append("xn--" + label.encode("punycode").decode("ascii"))
        except UnicodeError:
            return None
    return ".".join(labels)


def ascii_host(host: str) -> str | None:
    """A host name as a browser reaches it (`_host`): the one name the model egress looks up, verifies the
    certificate against and sends as Host, so an internationalized name does not reach another host (faß.example is
    xn--fa-hia.example, which Python's own IDNA codec would make fass.example; T029 R3-01). Stricter than `_host`:
    each punycoded label must also be a valid IDNA 2008 label (joiners and other characters in their context, bidi,
    code points), so a name a browser refuses, such as one with a zero-width non-joiner out of context, is no host
    here either (R5-01). An emoji name, which a browser takes, is refused too: the egress sends nowhere rather than
    somewhere unsure."""
    reached = _host(host)
    if reached is None:
        return None
    for label in reached.split("."):
        if label.startswith("xn--"):
            try:
                idna.ulabel(label)
            except (idna.IDNAError, UnicodeError):
                return None
    return reached


def _escaped(part: str) -> str:
    return quote(BARE_PERCENT.sub("%25", part), safe=URI_SAFE)


def openable(link: str) -> str:
    """A link a browser can open, as a URI the search reads back (R2-06, R3-06, R4-02): git@host:path/repo(.git) as
    https://host/path/repo; a host in another script as a browser encodes it; any character a URI does not hold as it
    is in the path, query or fragment percent-encoded as UTF-8 ("[]" in a query too), escapes already there kept, a
    lone % escaped. A link that is still no absolute URI afterwards is kept as written (the search then shows none)."""
    found = SCP.fullmatch(link)
    if found is not None:
        host, path = found.groups()
        return f"https://{host.lower()}/{path}"
    try:
        parts = urlsplit(link)
        host, port = _written_host(parts), parts.port
    except ValueError:
        return link
    if host is None:
        return link
    reached = host if ":" in host else _host(host)  # an IPv6 literal stays as it is
    if reached is None:
        return link
    userinfo = parts.netloc.rpartition("@")[0]
    netloc = (
        (f"{_escaped(userinfo)}@" if userinfo else "")
        + (f"[{reached}]" if ":" in reached else reached)
        + ("" if port is None else f":{port}")
    )
    uri = urlunsplit(
        (parts.scheme.lower(), netloc, _escaped(parts.path), _escaped(parts.query), _escaped(parts.fragment))
    )
    return uri if absolute_uri(uri) else link


# RFC 3986, section 3 and appendix A: an absolute URI, read part by part.
_SCHEME = re.compile(r"[A-Za-z][A-Za-z0-9+.-]*")
_PCT = r"%[0-9A-Fa-f]{2}"
_SUB = r"[!$&'()*+,;=]"
_UNRES = r"[A-Za-z0-9._~-]"
_PCHAR = rf"(?:{_UNRES}|{_PCT}|{_SUB}|[:@])"
_USERINFO = re.compile(rf"(?:{_UNRES}|{_PCT}|{_SUB}|:)*")
_REG_NAME = re.compile(rf"(?:{_UNRES}|{_PCT}|{_SUB})*")
_PATH = re.compile(rf"(?:{_PCHAR}|/)*")
_QUERY = re.compile(rf"(?:{_PCHAR}|[/?])*")
_IPVFUTURE = re.compile(rf"v[0-9A-Fa-f]+\.(?:{_UNRES}|{_SUB}|:)+")


def without_dots(path: str) -> str:
    """RFC 3986 section 5.2.4: remove_dot_segments, which keeps empty segments (urljoin drops them). The input buffer
    is path[i:n], read with a cursor rather than copied at each step, so a long path takes linear time."""
    out: list[str] = []
    i, n = 0, len(path)
    while i < n:
        if path.startswith("../", i, n):  # A
            i += 3
        elif path.startswith(("./", "/./"), i, n):  # A drops "./"; B makes the buffer "/" and the rest
            i += 2
        elif n - i == 2 and path.startswith("/.", i, n):  # B: the buffer becomes "/"
            n = i + 1
        elif path.startswith("/../", i, n):  # C
            i += 3
            if out:
                out.pop()
        elif n - i == 3 and path.startswith("/..", i, n):
            n = i + 1
            if out:
                out.pop()
        elif n - i <= 2 and path[i:n] in (".", ".."):  # D; the length first, so no long slice is ever made
            i = n
        else:  # E: the first segment, its leading "/" included, moves to the output
            cut = path.find("/", i + 1, n)
            cut = n if cut < 0 else cut
            out.append(path[i:cut])
            i = cut
    return "".join(out)


def resolve(base: str, reference: str) -> str:
    """`reference` resolved against `base` as RFC 3986 section 5.2.2 says, strictly: one with a scheme is no relative
    reference (`https:///x` is not completed from the base); empty path segments are kept (urljoin drops them:
    images//cover.png); the fragment is the reference's. Shared by fetch (a redirect's Location, which also takes the
    base's fragment) and the extract entry (a page's links and images)."""
    b = cast(re.Match[str], REFERENCE.match(base))  # every string matches: each part may be absent
    r = cast(re.Match[str], REFERENCE.match(reference))
    scheme, authority, path, query, fragment = r.groups()
    if scheme is None:
        scheme = b.group(1)
        if authority is None:
            authority = b.group(2)
            if path == "":  # the base's path as it is, dot segments and all
                path = b.group(3)
                query = b.group(4) if query is None else query
            else:
                if not path.startswith("/"):
                    base_path = b.group(3)
                    path = (
                        "/" if b.group(2) is not None and base_path == "" else base_path[: base_path.rfind("/") + 1]
                    ) + path
                path = without_dots(path)
        else:
            path = without_dots(path)
    else:
        path = without_dots(path)
    return (
        f"{scheme}:"
        + ("" if authority is None else f"//{authority}")
        + path
        + ("" if query is None else f"?{query}")
        + ("" if fragment is None else f"#{fragment}")
    )


def absolute_uri(value: str) -> bool:
    """Whether the value is an absolute URI by RFC 3986's grammar: a scheme, then an authority (user info, a host that
    is a registered name, an IPv4 address or a bracketed IPv6 address or IPvFuture, a port of digits) and a path, or a
    path alone (mailto:, urn:), a query and one fragment, every % an escape (R3-09)."""
    scheme, colon, rest = value.partition(":")
    if not colon or not _SCHEME.fullmatch(scheme):
        return False
    rest, hash_mark, fragment = rest.partition("#")
    if hash_mark and not _QUERY.fullmatch(fragment):
        return False
    rest, question, query = rest.partition("?")
    if question and not _QUERY.fullmatch(query):
        return False
    if not rest.startswith("//"):
        return bool(_PATH.fullmatch(rest)) and not rest.startswith("//")
    authority, slash, path = rest[2:].partition("/")
    if not _PATH.fullmatch(slash + path):
        return False
    userinfo, at, hostport = authority.rpartition("@")
    if at and not _USERINFO.fullmatch(userinfo):
        return False
    if hostport.startswith("["):
        host, bracket, port = hostport[1:].partition("]")
        if not bracket or (port and not port.startswith(":")):
            return False
        port = port[1:]
        if not _IPVFUTURE.fullmatch(host):
            # RFC 3986's IP-literal: hex digits, colons and a dotted IPv4 tail only (no zone, R4-06), then the value
            if not re.fullmatch(r"[0-9A-Fa-f:.]+", host):
                return False
            try:
                ipaddress.IPv6Address(host)
            except ValueError:
                return False
    else:
        host, _, port = hostport.partition(":")
        if not _REG_NAME.fullmatch(host):
            return False
    return port == "" or (port.isascii() and port.isdigit())
