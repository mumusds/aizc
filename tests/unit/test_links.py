"""What a saved link is before anything is fetched (docs/09, docs/02 section 2.2): every case of
contracts/vectors/url_kind.json, and the reference implementation agreeing on more inputs."""

import json
from typing import Any

import pytest
from conftest import ROOT

from app import links

WIKI = "https://en.wikipedia.org/wiki/Function_(mathematics)"
CASES: list[dict[str, Any]] = json.loads((ROOT / "contracts/vectors/url_kind.json").read_text("utf-8"))["cases"]


@pytest.mark.parametrize("case", CASES, ids=lambda case: case["url"])
def test_the_kind_is_the_vector_s(case: dict[str, Any]) -> None:
    assert links.classify_url(case["url"]) == case["kind"]


@pytest.mark.parametrize(
    ("url", "kind"),
    [
        ("https://GitHub.com/Owner/Repo.git", "project"),  # case and .git aside
        ("https://github.com/owner", "article"),  # an owner alone is a profile page, fetched as an article
        ("https://github.com/login/oauth", "article"),  # GitHub's own page
        ("https://github.com/-owner/repo", "article"),  # no owner name starts with a hyphen
        ("https://github.com:8443/owner/repo", "article"),  # another port is another service
        ("https://user:pw@github.com/owner/repo", "article"),  # credentials: not a canonical URL
        ("https://gitlab.com/explore/projects", "article"),  # gitlab's own page
        ("https://gitee.com/owner", "article"),
        ("https://m.youtube.com/shorts/abc", "video"),
        ("https://www.youtube.com/channel/abc", "article"),  # a channel page is no video
        ("https://vimeo.com/123456", "video"),
        ("https://www.tiktok.com/@user/video/1", "video"),
        ("http://example.com", "website"),
        ("https://example.com/#top", "website"),  # a fragment is the same page
        ("see git@gitee.com:owner/repo.git, then", "project"),
    ],
)
def test_more_links_as_the_rule_reads_them(url: str, kind: str) -> None:
    assert links.classify_url(url) == kind


@pytest.mark.parametrize(
    ("url", "canonical"),
    [
        ("HTTPS://Example.COM.:443/a?utm_source=x&b=1", "https://example.com/a?b=1"),
        ("http://example.com:80", "http://example.com/"),
        ("https://example.com:8443/x", "https://example.com:8443/x"),
        ("https://example.com/a?b=1&sig=abc&utm_source=x", "https://example.com/a?b=1&sig=abc&utm_source=x"),  # signed
        ("https://例子.测试/路径", "https://xn--fsqu00a.xn--0zwm56d/路径"),  # IDNA host, the path as it is
    ],
)
def test_a_link_is_normalised_conservatively(url: str, canonical: str) -> None:
    assert links.canonical_url(url) == canonical


@pytest.mark.parametrize(
    "url", ["ftp://example.com/", "https://u:p@example.com/", "https://example.com:99999/", "", "https://e.com/\x01"]
)
def test_what_is_no_credential_free_http_url_is_refused(url: str) -> None:
    with pytest.raises(ValueError):
        links.canonical_url(url)


@pytest.mark.parametrize(
    ("text", "found", "note"),
    [
        ("ai 编程 https://github.com/xxx/xxx", ["https://github.com/xxx/xxx"], "ai 编程"),
        (
            f"see {WIKI}.",
            [WIKI],
            "see .",
        ),
        ("ip http://[2001:db8::1]/v1, ok", ["http://[2001:db8::1]/v1"], "ip , ok"),
        ("(see https://e.org/a) then", ["https://e.org/a"], "(see ) then"),  # a closer the link did not open
        ("（https://example.com/a），好", ["https://example.com/a"], "（），好"),
        ("x https://e.org/a?b=1&c=2#top! y", ["https://e.org/a?b=1&c=2#top"], "x ! y"),
        ("第一行\n  https://e.org/x\n第三行", ["https://e.org/x"], "第一行\n  \n第三行"),
        ("git@github.com:o/r.git, then https://e.org", ["git@github.com:o/r.git", "https://e.org"], ", then"),
        ("no link here", [], "no link here"),
    ],
)
def test_links_are_found_where_written_and_the_rest_is_kept_as_it_is(text: str, found: list[str], note: str) -> None:
    assert links.links_in(text) == found
    assert links.note_of(text) == note


def test_an_address_urlsplit_cannot_read_is_an_article() -> None:
    assert links.classify_url("http://[2001:db8::1/x") == "article"
