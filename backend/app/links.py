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

import re
from typing import Literal
from urllib.parse import unquote, urlsplit, urlunsplit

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
    if GIT_SCP.search(url):
        return "project"
    parts = urlsplit(url)
    host, path = (parts.hostname or "").lower(), parts.path or "/"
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
