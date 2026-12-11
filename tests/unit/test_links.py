"""What a saved link is before anything is fetched (docs/09, docs/02 section 2.2): every case of
contracts/vectors/url_kind.json, and the reference implementation agreeing on more inputs."""

import json
import time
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
        ("HTTPS://GitHub.com/Owner/Repo 看", ["HTTPS://GitHub.com/Owner/Repo"], "看"),  # the scheme in capitals
        ("请存\u201chttps://github.com/o/r\u201d吧", ["https://github.com/o/r"], "请存\u201c\u201d吧"),  # curly quotes
        ("    缩进\nhttps://e.org", ["https://e.org"], "    缩进"),  # the line break before a closing link goes
        ("段落\n\nhttps://e.org", ["https://e.org"], "段落\n"),  # only that one: the blank line above stays
        (
            "[甲](https://a.example),[乙](https://b.example)",
            ["https://a.example", "https://b.example"],
            "[甲](),[乙]()",
        ),
        ("git@gitlab.com:g/sub/repo.git x", ["git@gitlab.com:g/sub/repo.git"], "x"),
        ("https://docs.example/O'Reilly 书", ["https://docs.example/O'Reilly"], "书"),  # an apostrophe inside
        ("见 'https://e.org/x' 好", ["https://e.org/x"], "见 '' 好"),  # quoted: the quote that opened it ends it
        ("见'https://e.org/x'好", ["https://e.org/x"], "见''好"),  # with nothing between the quote and the words
        ("https://", [], "https://"),  # a scheme alone is no link
        ("https://e.org\n  第二行\n", ["https://e.org"], "  第二行\n"),  # the one after an opening link, only it
        # any space the command bar reads as one ends a link (R5-01): full-width, no-break, narrow no-break, ideographic
        ("https://a.com/x\u3000https://b.com/y", ["https://a.com/x", "https://b.com/y"], ""),  # as with " "
        ("https://a.com/x\u00a0备注", ["https://a.com/x"], "备注"),  # what set the link apart goes with it
        ("备注\u202fhttps://a.com/x", ["https://a.com/x"], "备注"),
        ("甲\u2003https://a.com/x\ufeff乙", ["https://a.com/x"], "甲\u2003\ufeff乙"),  # inside the text: kept
        # marked out, a link ends where its marks say, sentence marks of another script inside it (R6-01)
        ("<https://例子\u3002测试/x>", ["https://例子\u3002测试/x"], "<>"),
        ("<https://e.org/a.>", ["https://e.org/a."], "<>"),
        (
            "[影片](https://zh.wikipedia.org/wiki/阿凡达（电影）)",
            ["https://zh.wikipedia.org/wiki/阿凡达（电影）"],
            "[影片]()",
        ),
        ("[a](https://e.org/x\u3002后面 没有括号", ["https://e.org/x"], "[a](\u3002后面 没有括号"),  # left open: plain
        ("<https://e.org/a b>", ["https://e.org/a"], "< b>"),  # no angle bracket before the space: plain
        ("[f](https://e.org/wiki/F_(x)) 看", ["https://e.org/wiki/F_(x)"], "[f]() 看"),  # a parenthesis it opened
        ('[a](https://e.org/x "标题")', ["https://e.org/x"], '[a]( "标题")'),  # a title after the target
        # an ideographic full stop in a host divides labels when the address goes on after the next one (R6-01)
        ("https://例子\u3002测试/x 看", ["https://例子\u3002测试/x"], "看"),
        ("https://例子\u3002测试:8080/x", ["https://例子\u3002测试:8080/x"], ""),
        ("https://u@例子\u3002测试/x", ["https://u@例子\u3002测试/x"], ""),
        ("看 https://e.org\u3002下一句", ["https://e.org"], "看 \u3002下一句"),  # else it ends the sentence
        ("https://例子\u3002测试", ["https://例子"], "\u3002测试"),
        ("https://a.com:8080\u3002b/c", ["https://a.com:8080"], "\u3002b/c"),  # past the host
        ("https://a\u3002https://b.com", ["https://a", "https://b.com"], "\u3002"),
        # every full stop of a host that goes on, however many (R7-02); "@" in a path opens no host again (R7-03)
        ("https://www\u3002youtube\u3002com/watch?v=abc", ["https://www\u3002youtube\u3002com/watch?v=abc"], ""),
        ("https://a\u3002b\u3002c", ["https://a"], "\u3002b\u3002c"),
        ("https://example.com/@alice\u3002另见/docs", ["https://example.com/@alice"], "\u3002另见/docs"),
        # a Markdown target before a title ends at the space, whatever marks it holds (R7-04)
        (
            '[影片](https://zh.wikipedia.org/wiki/阿凡达（电影） "标题")',
            ["https://zh.wikipedia.org/wiki/阿凡达（电影）"],
            '[影片]( "标题")',
        ),
        ("[a](https://e.org/x\u3002y 'z')", ["https://e.org/x\u3002y"], "[a]( 'z')"),
        ('[a](https://e.org/x(y\u3002z "t")', ["https://e.org/x(y"], '[a](\u3002z "t")'),  # left open: plain
        # a Markdown link's label that is a link: the target is the one link (R8-01); in brackets, a link ends at "]"
        (
            "[https://github.com/owner/repo](https://github.com/owner/repo)",
            ["https://github.com/owner/repo"],
            "[https://github.com/owner/repo]()",
        ),
        (
            "[https://example.org/Yahoo!](https://example.org/Yahoo!)",  # the label's own mark (closing check F1)
            ["https://example.org/Yahoo!"],
            "[https://example.org/Yahoo!]()",
        ),
        ("[https://example.org.](待补", ["https://example.org"], "[.](待补"),  # target left open: plain
        # a label's target in angle brackets, or with a space before its parenthesis (re-check 2 F1)
        ("[https://l.example](<https://t.example>)", ["https://t.example"], "[https://l.example](<>)"),
        ("[https://l.example](https://t.example )", ["https://t.example"], "[https://l.example]( )"),
        ("[https://a](https://b/[https://c](https://d))", ["https://b/[https://c](https://d)"], "[https://a]()"),
        (
            "[https://github.com/owner/repo](git@github.com:owner/repo.git)",  # a git target (re-check 3)
            ["git@github.com:owner/repo.git"],
            "[https://github.com/owner/repo]()",
        ),
        ("[https://a.example](git@host:not a repo)", ["https://a.example"], "[](git@host:not a repo)"),  # no target
        ("[https://a.example](git@host:o)", [], "[https://a.example](git@host:o)"),  # a target that is no repo
        ("见 [链接 https://a.com] 好", ["https://a.com"], "见 [链接 ] 好"),
        ("[http://[::1]/x] y", ["http://[::1]/x"], "[] y"),  # a bracket it opens itself stays
    ],
)
def test_links_are_found_where_written_and_the_rest_is_kept_as_it_is(text: str, found: list[str], note: str) -> None:
    assert links.links_in(text) == found
    assert links.note_of(text) == note


def test_an_address_urlsplit_cannot_read_is_an_article() -> None:
    assert links.classify_url("http://[2001:db8::1/x") == "article"


@pytest.mark.parametrize(
    ("link", "opened"),
    [
        ("git@github.com:owner/repo.git", "https://github.com/owner/repo"),
        ("git@GitLab.com:group/project", "https://gitlab.com/group/project"),
        ("https://e.org/a", "https://e.org/a"),
    ],
)
def test_a_git_address_opens_as_https(link: str, opened: str) -> None:
    assert links.openable(link) == opened


def test_trimming_a_long_run_of_closers_takes_linear_time() -> None:
    """R2-03: one pass from the end, brackets counted once. 200,000 closers trim in well under a second."""
    link = "https://e.org/a" + ")" * 200_000
    started = time.perf_counter()
    assert links.links_in(link) == ["https://e.org/a"]
    assert time.perf_counter() - started < 1.0


@pytest.mark.parametrize(
    ("value", "uri"),
    [
        ("https://e.org/a?b=1#c", True),
        ("mailto:a@b.org", True),
        ("urn:isbn:0451450523", True),
        ("https://[2001:db8::1]:443/x", True),
        ("https://[v1.fe80::a+en1]/x", True),
        ("https://example.org/%GG", False),
        ("https://example.org:abc/item", False),
        ("https://[not]/x", False),
        ("https://e.org/x#a#b", False),
        ("https://e.org/a b", False),
        ("/relative", False),
        ("1http://e.org", False),
        ("https://[fe80::1%25eth0]/", False),  # RFC 3986 has no zone in an IP-literal
        ("https://[fe80::1%printer room]/", False),
    ],
)
def test_an_absolute_uri_is_read_by_rfc_3986_s_grammar(value: str, uri: bool) -> None:
    assert links.absolute_uri(value) is uri


@pytest.mark.parametrize(
    ("link", "opened"),
    [
        (
            "https://例子.测试/中文手册?q=值#片",
            "https://xn--fsqu00a.xn--0zwm56d/%E4%B8%AD%E6%96%87%E6%89%8B%E5%86%8C?q=%E5%80%BC#%E7%89%87",
        ),
        ("https://e.org/%E4%B8%AD/中", "https://e.org/%E4%B8%AD/%E4%B8%AD"),  # escapes already there are kept
        ("git@gitlab.com:g/sub/repo.git", "https://gitlab.com/g/sub/repo"),
        ("https://faß.example/", "https://xn--fa-hia.example/"),  # non-transitional, as browsers
        # a capital sigma is the small one (U+03C3) as UTS #46 maps it, even where str.lower would make it the final
        # one (U+03C2) instead (T029 slice 3 round 4 follow-up)
        ("https://ΟΣ-model.example/", "https://xn---model-h0e6a.example/"),
        ("https://u@ΟΣ-model.example:8443/x", "https://u@xn---model-h0e6a.example:8443/x"),
        ("https://ΣΑΣ.123.example/", "https://xn--mxa9ab.123.example/"),  # str.lower looks past the dot to "1"
        ("https://ος-model.example/", "https://xn---model-h0ey.example/"),  # a final sigma written stays one
        ("https://u@[2001:DB8::A]:8080/a b", "https://u@[2001:db8::a]:8080/a%20b"),  # an IP literal as hostname has it
        ("https://例子\uff0e测试/x", "https://xn--fsqu00a.xn--0zwm56d/x"),  # a full-width dot divides labels (R5-02)
        ("https://例子\uff61测试/x", "https://xn--fsqu00a.xn--0zwm56d/x"),  # a half-width ideographic one too
        ("https://\uff45\uff58\uff0e\uff4f\uff52\uff47/", "https://ex.org/"),  # full-width letters and dot
        ("https://例子\u3002测试/x", "https://xn--fsqu00a.xn--0zwm56d/x"),  # the ideographic full stop too
        ("https://co\u00adoperate.example/", "https://cooperate.example/"),  # what UTS #46 ignores goes (R6-03)
        ("https://a\u200bb.example/", "https://ab.example/"),
        ("https://bü%63her.example/", "https://xn--bcher-kva.example/"),  # a host's escapes read first (R7-01)
        ("https://e%78ample.com/", "https://example.com/"),
        ("https://b%ff.example/", "https://b%ff.example/"),  # bytes that are no UTF-8: no host, kept as written
        ("https://docs.example%2Farchive/item", "https://docs.example%2Farchive/item"),  # "/" decoded: no host (R8-02)
        ("https://a%40b.example/x", "https://a%40b.example/x"),
        ("https://\uff25\uff38\uff21\uff2d\uff30\uff2c\uff25.com/", "https://example.com/"),  # full-width, NFKC
        ("https://e.org/s?tag[]=1", "https://e.org/s?tag%5B%5D=1"),
        ("https://e.org/100%", "https://e.org/100%25"),  # a lone % escaped
        ("https://e.org/x y", "https://e.org/x%20y"),
    ],
)
def test_a_link_in_another_script_opens_as_a_uri(link: str, opened: str) -> None:
    assert links.openable(link) == opened


@pytest.mark.parametrize(
    ("uri", "written"),
    [
        ("https://example.org/%E4%B8%AD%E6%96%87%E6%89%8B%E5%86%8C", "https://example.org/中文手册"),
        ("https://example.org/a?q=%e4%b8%ad#%E6%96%87", "https://example.org/a?q=中#文"),  # query, fragment, lower case
        ("https://example.org/%E4%B8%AD%2F%20%25", "https://example.org/中%2F%20%25"),  # ASCII's escapes kept
        ("https://example.org/%E4%B8", "https://example.org/%E4%B8"),  # no whole character: kept
        ("https://example.org/%FF%E4%B8%AD", "https://example.org/%FF中"),  # no UTF-8 byte, then a character
        ("https://example.org/%E2%80%8F%EE%80%80", "https://example.org/%E2%80%8F%EE%80%80"),  # bidi, private: kept
        ("https://example.org/%EF%B7%90%F3%A0%80%81", "https://example.org/%EF%B7%90%F3%A0%80%81"),  # U+FDD0, U+E0001
        ("https://example.org/%C2%A0%F0%9F%98%80", "https://example.org/%C2%A0😀"),  # a space kept: save review R1-01
        ("https://%E4%B8%AD.example/%E4%B8%AD", "https://%E4%B8%AD.example/中"),  # the authority as it is
        ("https://example.org/plain", "https://example.org/plain"),
    ],
)
def test_a_uri_is_written_as_its_iri(uri: str, written: str) -> None:
    """RFC 3987 section 3.2 (ADR-084 point 3, R3-01): what a browser percent-encodes, written as characters again in the
    path, query and fragment; an escape of an ASCII character, of no whole UTF-8 character, or of a character an IRI
    does not hold (a bidirectional mark, a private use one), or of a space (save review R1-01) kept as written."""
    assert links.iri(uri) == written


@pytest.mark.parametrize(
    ("uri", "written"),
    [
        ("https://e.org/story%C2%A0", "https://e.org/story%C2%A0"),  # a no-break space
        ("https://e.org/a?q=x%E3%80%80", "https://e.org/a?q=x%E3%80%80"),  # an ideographic space
        ("https://e.org/%E4%B8%AD%E3%80%80%E6%96%87", "https://e.org/中%E3%80%80文"),
        ("https://e.org/a%E2%80%A8b", "https://e.org/a%E2%80%A8b"),  # a line separator
    ],
)
def test_an_escaped_space_stays_escaped_in_the_iri(uri: str, written: str) -> None:
    """ADR-084 point 3 (save review R1-01): a space-like character an IRI may hold stays escaped: normalising a link
    drops one at its end as written, and its IRI would be another page's link."""
    assert links.iri(uri) == written


def test_a_note_with_a_long_run_of_spaces_before_a_closing_link_is_trimmed_in_linear_time() -> None:
    text = "开头" + " " * 200_000 + "正文 https://e.org"
    started = time.perf_counter()
    assert links.note_of(text) == "开头" + " " * 200_000 + "正文"
    assert time.perf_counter() - started < 1.0


def test_counting_links_stops_one_past_the_limit() -> None:
    text = " ".join(f"https://e.org/{i}" for i in range(5000))
    assert len(links.links_in(text, 200)) == 201
    assert len(links.links_in(text)) == 5000


@pytest.mark.parametrize(
    ("url", "kind"),
    [
        ("https://www.youtube\uff0ecom/watch?v=abc", "video"),
        ("https://gitee\uff0ecom/group/project", "project"),
        ("https://git\u00adhub.com/o/r", "project"),
        ("https://WWW.YOUTUBE.COM/watch?v=abc", "video"),
        ("https://\u1d4dithub.com/o/r", "project"),  # a modifier letter g: github.com once mapped (R7-05)
        ("https://www\u3002youtube\u3002com/watch?v=abc", "video"),
        ("https://bü%63her.example/", "website"),
        ("https://www.youtube.com./watch?v=abc", "video"),  # the DNS root's dot (R8-03)
        ("https://gitlab.com./group/project", "project"),
    ],
)
def test_a_link_is_classified_by_the_host_it_is_saved_with(url: str, kind: str) -> None:
    """The host the rules read is the one openable saves, as a browser reads it (R6-02)."""
    assert links.classify_url(url) == kind


@pytest.mark.parametrize(
    "text",
    [
        "](https://a\u3002" * 50_000,  # Markdown targets left open, no space anywhere
        "<https://a\u3002" * 50_000,
        ("https://a\u3002" + "b" * 1000 + "\u3002") * 500,  # long labels after ideographic full stops
        "https://" + "a\u3002" * 200_000 + "a/x",  # one host of 200,000 labels that goes on (R7-02)
        '](https://a "' * 50_000,  # titles left open
        "[https://a](" * 50_000,  # labels whose targets are left open (re-check F1)
        "[https://a](" * 20_000 + ")" * 20_000,  # labels whose targets close, nested (re-check 2 F2)
        """](https://a "](https://b '""" * 25_000,
    ],
)
def test_marked_out_links_and_host_dots_are_found_in_linear_time(text: str) -> None:
    started = time.perf_counter()
    links.links_in(text)
    assert time.perf_counter() - started < 1.0


@pytest.mark.parametrize(
    "link",
    [
        "[https://example.org/Yahoo!](https://example.org/Yahoo!)",  # closing check F1
        "[https://l.example](<https://t.example>)",  # re-check 2 F1
        "[https://l.example](https://t.example )",
    ],
)
def test_markdown_links_whose_labels_are_links_count_once(link: str) -> None:
    text = " ".join(link for _ in range(101))
    assert len(links.links_in(text, 200)) == 101  # a batch within the limit stays within it
