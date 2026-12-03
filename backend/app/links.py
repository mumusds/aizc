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
from typing import Literal
from urllib.parse import quote, unquote, urlsplit, urlunsplit

Kind = Literal["project", "video", "article", "website"]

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
        host, path = (parts.hostname or "").lower(), parts.path or "/"
    except ValueError:  # an address urlsplit cannot read (a broken IPv6 host): fetched, or not, as an article
        return "article"
    if github_candidate(url):
        return "project"
    if host in ("gitee.com", "gitlab.com"):
        segments = [s for s in path.split("/") if s]
        if len(segments) >= 2 and segments[0].lower() not in FORGE_RESERVED:
            return "project"
    if any(h.search(host) and p.search(path) for h, p in VIDEO_PAGES):
        return "video"
    if path in ("", "/") and not parts.query:
        return "website"
    return "article"


# A link as typed: http(s), its scheme in any case, up to the first space or a mark that ends a sentence around it
# (the full-width comma, full stop, semicolon, enumeration comma, exclamation and question marks, parentheses,
# quotation brackets and curly quotation marks), or git@host:path/to/repo (nested groups included)
SENTENCE_MARKS = (
    "\uff0c\u3002\uff1b\u3001\uff01\uff1f\uff08\uff09\u3010\u3011\u300c\u300d\u300a\u300b\u201c\u201d\u2018\u2019"
)
LINK = re.compile(
    rf"(?i:https?)://[^\s<>\"'{SENTENCE_MARKS}]+|\bgit@[A-Za-z0-9.-]+:[A-Za-z0-9_.-]+(?:/[A-Za-z0-9_.-]+)+"
)
SCP = re.compile(r"git@([A-Za-z0-9.-]+):((?:[A-Za-z0-9_.-]+/)+[A-Za-z0-9_.-]+?)(?:\.git)?")
TRAILING = ".,;:!?'\""  # marks a sentence puts right after a link
CLOSERS = {")": "(", "]": "[", "}": "{"}  # a closer ends a link only when the link does not open it


def _end(text: str, start: int, end: int) -> int:
    """Where a link found at text[start:end] ends. Opened by a parenthesis written just before it (a Markdown link
    "[a](https://...)"), it ends at the first closing parenthesis it does not open itself (R3-05). Then the marks a
    sentence puts after a link go, but a closing bracket the link opened stays: /wiki/Function_(mathematics), or an
    IPv6 host [2001:db8::1]. One pass each, in proportion to the link (R2-03)."""
    if start and text[start - 1] == "(":
        depth = 0
        for at in range(start, end):
            if text[at] == "(":
                depth += 1
            elif text[at] == ")":
                if depth == 0:
                    end = at
                    break
                depth -= 1
    count = {c: text.count(c, start, end) for c in "()[]{}"}
    while end > start:
        last = text[end - 1]
        if last in CLOSERS and count[CLOSERS[last]] < count[last]:
            count[last] -= 1
        elif last not in TRAILING:
            break
        end -= 1
    return end


def link_spans(input_text: str) -> list[tuple[int, int]]:
    """Where each link is in the text, in the order written. The search goes on from where a link ends, so what a
    link was cut short of is read again (two Markdown links side by side are two links)."""
    spans, at = [], 0
    while (found := LINK.search(input_text, at)) is not None:
        end = _end(input_text, found.start(), found.end())
        if end > found.start():
            spans.append((found.start(), end))
        at = max(end, found.start() + 1)
    return spans


def links_in(input_text: str) -> list[str]:
    """The links in the text, in the order written, as written."""
    return [input_text[start:end] for start, end in link_spans(input_text)]


def _after_link(text: str) -> str:
    """The spaces, then the one line break, that set apart a link before this text."""
    text = text.lstrip(" \t")
    return text[2:] if text.startswith("\r\n") else text[1:] if text.startswith("\n") else text


def _before_link(text: str) -> str:
    """The spaces, then the one line break, that set apart a link after this text (from the end, in one pass: R3-07)."""
    text = text.rstrip(" \t")
    return text[:-2] if text.endswith("\r\n") else text[:-1] if text.endswith("\n") else text


def note_of(input_text: str) -> str:
    """The text without its links, everything else kept as written (indentation, line breaks, marks): what a link
    item keeps as its note (docs/02 section 2.2, "the rest as it is"). Only what set a link apart at either end of
    the text goes with it: the spaces and one line break after a link that starts the text, before one that ends it."""
    spans = link_spans(input_text)
    if not spans:
        return input_text
    kept, at = [], 0
    for start, end in spans:
        kept.append(input_text[at:start])
        at = end
    kept.append(input_text[at:])
    if not kept[0].strip():
        kept[0] = ""
        kept[1] = _after_link(kept[1])
    if not kept[-1].strip():
        kept[-1] = ""
        kept[-2] = _before_link(kept[-2])
    return "".join(kept)


# What a URI may hold as it is (RFC 3986 unreserved, reserved and %); anything else is percent-encoded as UTF-8.
URI_SAFE = "-._~:/?#[]@!$&'()*+,;=%"


def openable(link: str) -> str:
    """A link a browser can open, as a URI the search reads back (R2-06, R3-06): git@host:path/repo(.git) as
    https://host/path/repo; a host in another script as its IDNA (punycode) form; any other character outside a URI
    in the path, query or fragment percent-encoded as UTF-8, escapes already there kept. Anything urlsplit cannot
    read is kept as written."""
    found = SCP.fullmatch(link)
    if found is not None:
        host, path = found.groups()
        return f"https://{host.lower()}/{path}"
    if link.isascii():
        return link
    try:
        parts = urlsplit(link)
        host, port = parts.hostname, parts.port
        ascii_host = None if host is None else host.encode("idna").decode("ascii")
    except (ValueError, UnicodeError):
        return link
    if ascii_host is None:
        return link
    userinfo = parts.netloc.rpartition("@")[0]
    netloc = (
        (f"{quote(userinfo, safe=URI_SAFE)}@" if userinfo else "")
        + (f"[{ascii_host}]" if ":" in ascii_host else ascii_host)
        + ("" if port is None else f":{port}")
    )
    return urlunsplit(
        (parts.scheme, netloc, quote(parts.path, safe=URI_SAFE), quote(parts.query, safe=URI_SAFE),
         quote(parts.fragment, safe=URI_SAFE))
    )  # fmt: skip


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
        if _IPVFUTURE.fullmatch(host):
            pass
        else:
            try:
                ipaddress.IPv6Address(host)
            except ValueError:
                return False
    else:
        host, _, port = hostport.partition(":")
        if not _REG_NAME.fullmatch(host):
            return False
    return port == "" or (port.isascii() and port.isdigit())
