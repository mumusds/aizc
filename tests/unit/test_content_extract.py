"""A page cleaned into blocks (T007 slice 3, ADR-056; docs/10 sections 2, 3, 5 and 8, docs/19): what is dropped and
recorded, which part is the body, the blocks its content becomes, their marks, ids and bounds. Every page cleaned here
is checked as a Canonical AST (canonical.checked)."""

from pathlib import Path
from typing import Any

import pytest

from app.content import canonical
from app.content import extract as extracting
from app.content.canonical import Invalid

FIXTURES = Path(__file__).resolve().parents[2] / "fixtures"
URL = "https://e.org/post/1"


def cleaned(html: str, url: str = URL) -> dict[str, Any]:
    found = extracting.extract(html, url)
    source = {"kind": "manual", "url": url, "author": found["author"], "published_at": found["published_at"],
              "captured_at": "2026-12-08T09:00:00Z"}  # fmt: skip
    canonical.checked({"schema_version": "1.0", "title": found["title"], "language": found["language"],
                       "source": source, "blocks": found["blocks"]})  # fmt: skip
    return found


def shape(blocks: list[dict[str, Any]]) -> list[tuple[Any, ...]]:
    return [(b["type"], b["text"], shape(b["children"])) if b["children"] else (b["type"], b["text"]) for b in blocks]


def blocks(html: str) -> list[tuple[Any, ...]]:
    return shape(cleaned(html)["blocks"])


def first(html: str) -> dict[str, Any]:
    block: dict[str, Any] = cleaned(html)["blocks"][0]
    return block


def shown(found: dict[str, Any]) -> str:
    """What a reader sees unfolded: every block's text, an image's alt and caption."""
    out = []
    for block in canonical.walk(found["blocks"]):
        if not block["attrs"].get("folded"):
            out += [block["text"], block["attrs"].get("alt", ""), block["attrs"].get("caption", "")]
    return "\n".join(part for part in out if part)


def test_the_dirty_article_fixture_is_cleaned_block_by_block() -> None:
    found = cleaned((FIXTURES / "dirty_article.html").read_text())
    assert shape(found["blocks"]) == [
        ("heading", "Agent 记忆实现"),
        ("paragraph", "本文说明记忆写入和检索的区别。Rust & Python 都可实现。"),
        ("heading", "关键代码"),
        ("code", "def save(x):\n    return x < 3 and x != 0"),  # the line end after it no code's (ADR-068)
        ("paragraph", "实现参考 memory 项目。"),
        ("image", ""),
        ("paragraph", "关注账号领取广告"),  # the footer's call to follow: kept, folded
    ]
    heading, _, _, code, link, image, promo = found["blocks"]
    assert heading["attrs"] == {"level": 1}
    assert code["attrs"] == {"raw_code": "def save(x):\n    return x < 3 and x != 0"}
    assert link["attrs"]["marks"] == [
        {"type": "link", "start": 5, "end": 14, "href": "https://github.com/example/memory/tree/main"}
    ]
    assert image["attrs"] == {"image_state": "missing", "artifact_id": None, "alt": "记忆架构图", "caption": "记忆架构",
                              "src": "https://e.org/post/architecture.png"}  # fmt: skip
    assert promo["attrs"] == {"folded": True}
    assert [b["id"] for b in found["blocks"]] == [f"b_{n}" for n in range(1, 8)]
    assert found["report"] == {
        "removed": [
            {"rule": "tag:nav", "locator": "html > body > nav", "chars": 4},
            {"rule": "advertising", "locator": "html > body > article > div", "chars": 5},
        ],
        "removed_more": 0,
        "folded": ["b_7"],
    }
    assert (found["title"], found["language"], found["author"], found["published_at"]) == (
        "结构保真测试",
        "",
        None,
        None,
    )
    assert not {"站点导航", "购买推广课", "不得执行", "ad.png"} & set(shown(found).split())


BLOG = """<html lang="en-GB"><head><title>Vectors in Postgres</title><meta name="author" content="A. Writer">
<meta property="article:published_time" content="2026-11-30T08:00:00Z"><script>track()</script></head><body>
<header><a href="/">Home</a> <a href="/about">About</a></header><nav><a href="/tags">Tags</a></nav>
<div class="layout"><main><article><h1>Vectors in Postgres</h1><p>pgvector stores embeddings next to rows.</p>
<p>It is <em>not</em> a separate database; queries stay in SQL.</p>
<pre><code class="language-sql">SELECT id FROM items ORDER BY embedding &lt;=&gt; $1 LIMIT 5;</code></pre>
<ul><li>HNSW trades memory for speed.</li><li>IVFFlat builds 10<sup>2</sup> times faster.</li></ul>
<blockquote><p>Measure recall before tuning.</p></blockquote><div class="ad-container">Buy our course</div>
<img src="/pixel.gif" width="1" height="1"></article></main>
<aside><h3>Related</h3><a href="/x">Other post</a></aside></div>
<footer>Subscribe to the newsletter</footer></body></html>"""
BLOG_GOLDEN = ["Vectors in Postgres", "pgvector stores embeddings next to rows.",
               "It is not a separate database; queries stay in SQL.",
               "SELECT id FROM items ORDER BY embedding <=> $1 LIMIT 5;", "HNSW trades memory for speed.",
               "IVFFlat builds 102 times faster.", "Measure recall before tuning."]  # fmt: skip
BLOG_NOISE = [
    "Home",
    "About",
    "Tags",
    "Buy our course",
    "Related",
    "Other post",
    "Subscribe to the newsletter",
    "track",
]
WECHAT = """<html><head><title>向量检索入门</title></head><body><div id="page-content"><h1>向量检索入门</h1>
<div id="js_content" class="rich_media_content" style="visibility: hidden; opacity: 0;">
<section><p><span>检索之前先把文本切块，每块不超过 512 个字。</span></p></section>
<section><p><img data-src="https://mmbiz.example/x/640" src="data:image/gif;base64,R0lGOD"></p></section>
<p>召回率不是<strong>越高越好</strong>，还要看延迟。</p><p><span>长按识别二维码关注我们</span></p></div>
<div id="js_pc_qr_code"><p>微信扫一扫关注该公众号</p></div></div></body></html>"""
WECHAT_GOLDEN = ["检索之前先把文本切块，每块不超过 512 个字。", "召回率不是越高越好，还要看延迟。"]
WECHAT_NOISE = ["长按识别二维码关注我们", "微信扫一扫关注该公众号"]


@pytest.mark.parametrize(
    ("html", "golden", "noise"), [(BLOG, BLOG_GOLDEN, BLOG_NOISE), (WECHAT, WECHAT_GOLDEN, WECHAT_NOISE)],
    ids=["a blog", "a WeChat article, its body hidden by a style"],
)  # fmt: skip
def test_body_retention_is_whole_and_no_noise_is_shown(html: str, golden: list[str], noise: list[str]) -> None:
    """docs/10 section 5: retention = golden characters kept / golden characters; residue = noise characters shown /
    characters shown (docs/19: retention at least 99 %, residue at most 1 %; on these samples, all and none)."""
    seen = shown(cleaned(html))
    lines = set(seen.split("\n"))
    assert sum(len(g) for g in golden if g in lines) / sum(len(g) for g in golden) == 1.0
    assert sum(len(n) for n in noise if n in seen) / len(seen) == 0.0


def test_the_blog_s_marks_code_and_metadata() -> None:
    found = cleaned(BLOG)
    assert (found["title"], found["language"], found["author"], found["published_at"]) == (
        "Vectors in Postgres", "en-GB", "A. Writer", "2026-11-30T08:00:00Z",
    )  # fmt: skip
    code = next(b for b in found["blocks"] if b["type"] == "code")
    assert code["attrs"]["language"] == "sql"
    items = next(b for b in found["blocks"] if b["type"] == "list")["children"]
    assert items[1]["attrs"]["marks"] == [{"type": "sup", "start": 17, "end": 18}]
    assert [r["rule"] for r in found["report"]["removed"]] == ["tag:nav", "advertising", "tracking_pixel"]


@pytest.mark.parametrize(
    ("html", "expected"),
    [
        # an article holding at least half the page's text, not a short one
        ("<article><p>a card</p></article><div><p>" + "body text " * 20 + "</p><p>more</p></div>",
         [("paragraph", ("body text " * 20).strip()), ("paragraph", "more")]),
        ("<div><p>sidebar</p></div><article><h2>T</h2><p>" + "x" * 40 + "</p></article>",
         [("heading", "T"), ("paragraph", "x" * 40)]),
        ("<div>chrome</div><main><p>" + "y" * 40 + "</p></main>", [("paragraph", "y" * 40)]),
        ("<div role=main><p>" + "y" * 40 + "</p></div><p>z</p>", [("paragraph", "y" * 40)]),
        # the <main> holding half the page's text, not the parent whose paragraphs hold the most
        ("<div><p>" + "s" * 30 + "</p></div><main><section><p>" + "m" * 20 + "</p></section><section><p>" + "n" * 20
         + "</p></section></main>", [("paragraph", "m" * 20), ("paragraph", "n" * 20)]),
        ("<div><p>" + "s" * 30 + "</p></div><div role=main><section><p>" + "m" * 20 + "</p></section><section><p>"
         + "n" * 20 + "</p></section></div>", [("paragraph", "m" * 20), ("paragraph", "n" * 20)]),
        # no such element: the parent whose paragraphs hold the most text, a list read whole
        ("<div><a href=/a>link link link link</a></div><div><ul><li>" + "w" * 30 + "</li></ul></div>",
         [("list", "", [("list_item", "w" * 30)])]),
        ("<ul><li>a<li>b</ul>", [("list", "", [("list_item", "a"), ("list_item", "b")])]),
        # link text is not the body's
        ("<article><p>" + "<a href=/l>a link</a> " * 9 + "</p></article><div><p>" + "v" * 30 + "</p></div>",
         [("paragraph", "v" * 30)]),
        # a parent's paragraphs count for its parent by half: sections of one body
        ("<div><section><p>" + "s" * 30 + "</p></section><section><p>" + "t" * 30 + "</p></section><section><p>"
         + "u" * 30 + "</p></section></div><div><p>" + "n" * 40 + "</p></div>",
         [("paragraph", "s" * 30), ("paragraph", "t" * 30), ("paragraph", "u" * 30)]),
        ("<h1>T</h1><div><p><a href=/a>only a link</a></p></div>", [("heading", "T"), ("paragraph", "only a link")]),
    ],
)  # fmt: skip
def test_the_body_is_the_part_of_the_page_that_holds_its_text(html: str, expected: list[Any]) -> None:
    assert blocks(html) == expected


@pytest.mark.parametrize(
    ("html", "rule"),
    [
        ("<nav>menu</nav>", "tag:nav"), ("<iframe>f</iframe>", "tag:iframe"), ("<video>v</video>", "tag:video"),
        ("<svg><text>s</text></svg>", "tag:svg"), ("<button>b</button>", "tag:button"),
        ("<noscript>n</noscript>", "tag:noscript"), ("<span aria-hidden='true'>#</span>", "hidden"),
        ("<noembed>e</noembed>", "tag:noembed"), ("<noframes>f</noframes>", "tag:noframes"),
        ("<div data-ad>buy</div>", "advertising"), ("<div class='box AdsByGoogle'>buy</div>", "advertising"),
        ("<div id=sponsored>buy</div>", "advertising"), ("<img src=/t.gif width=0>", "tracking_pixel"),
        ("<img src=/t.gif height=' 1 '>", "tracking_pixel"),
    ],
)  # fmt: skip
def test_what_is_dropped_is_recorded(html: str, rule: str) -> None:
    found = cleaned(f"<div><p>kept</p>{html}</div>")
    assert shape(found["blocks"]) == [("paragraph", "kept")]
    assert [r["rule"] for r in found["report"]["removed"]] == [rule]


@pytest.mark.parametrize("size", ["width=2", "height=' 10 '", "width=640 height=480", "width=10%"])
def test_an_image_bigger_than_a_pixel_is_kept(size: str) -> None:
    found = cleaned(f"<p>kept</p><img src=/i.png {size}>")
    assert (shape(found["blocks"]), found["report"]["removed"]) == ([("paragraph", "kept"), ("image", "")], [])


def test_tags_that_hold_none_of_the_page_s_content_are_dropped_unrecorded() -> None:
    found = cleaned("<p>kept<script>x()</script><style>p{}</style><template>t</template><link><meta></p>")
    assert (shape(found["blocks"]), found["report"]["removed"]) == ([("paragraph", "kept")], [])


@pytest.mark.parametrize(
    "control",
    [
        "<datalist id='d'>LISTED<option value='CHOSEN'>LISTED</option></datalist>",
        "<option value='CHOSEN'>LISTED</option>",
        "<optgroup label='CHOSEN'>LISTED</optgroup>",
    ],
)
def test_what_a_form_offers_is_no_body_the_text_around_it_kept(control: str) -> None:
    """ADR-084 point 6 (R2-04): a datalist, its options and the text it has for a browser with no list (an option or
    optgroup outside a select too) are dropped as a select is: none of what they offer is read; the text before and
    after them is."""
    text = shown(cleaned(f"<p>地址：{control}其余的正文</p>"))
    assert ("LISTED" in text, "CHOSEN" in text, "地址：" in text, "其余的正文" in text) == (False, False, True, True)


def test_what_a_form_s_output_shows_is_no_body_the_text_around_it_kept() -> None:
    """ADR-084 point 6 (extract review R5-01): an output shows what is worked out from what was typed in, a control's
    value: dropped as a control is (tag:output), the text before and after it kept."""
    found = cleaned("<div><p>合计：<output name='total' for='a b'>COMPUTED</output>其余的正文</p></div>")
    text = shown(found)
    assert ("COMPUTED" in text, "合计：" in text, "其余的正文" in text) == (False, True, True)
    assert [r["rule"] for r in found["report"]["removed"]] == ["tag:output"]


@pytest.mark.parametrize(
    "html",
    [
        "<div style='display: none'>hidden by a style</div>", "<div style='visibility:hidden'>hidden by a style</div>",
        "<div hidden>hidden by a style</div>", "<div data-ad='false'>hidden by a style</div>",
        "<div class='header-ad-free'>hidden by a style</div>", "<form><p>hidden by a style</p><input></form>",
        "<img src=/i.png width=10><p>hidden by a style</p>",
    ],
)  # fmt: skip
def test_what_may_be_the_body_is_kept(html: str) -> None:
    assert "hidden by a style" in shown(cleaned(html))


def test_past_its_bound_the_record_counts_drops() -> None:
    found = cleaned("<p>kept</p>" + "<nav>n</nav>" * (extracting.REPORT_MAX + 3))
    assert (len(found["report"]["removed"]), found["report"]["removed_more"]) == (extracting.REPORT_MAX, 3)


@pytest.mark.parametrize(
    ("html", "text", "marks"),
    [
        ("<p>  a \n\t b  <b> c </b> </p>", "a b c", []),
        ("<p>a<br>  b<br></p>", "a\nb", []),
        ("<p>见 <a href='/x?y=1'> 链接 </a>。</p>", "见 链接 。", [{"type": "link", "start": 2, "end": 4,
                                                             "href": "https://e.org/x?y=1"}]),
        ("<p><a href='javascript:go()'>x</a><a href='mailto:a@e.org'>m</a></p>", "xm",
         [{"type": "link", "start": 1, "end": 2, "href": "mailto:a@e.org"}]),
        ("<p><a href='/a'><code>f()</code> 用法</a></p>", "f() 用法",
         [{"type": "link", "start": 0, "end": 6, "href": "https://e.org/a"}, {"type": "code", "start": 0, "end": 3}]),
        # marks over the same text: the code innermost, the link or the deletion around it (re-check RC-01)
        ("<p><a href='/a'><code>f()</code></a></p>", "f()",
         [{"type": "link", "start": 0, "end": 3, "href": "https://e.org/a"}, {"type": "code", "start": 0, "end": 3}]),
        ("<p><code><del>x</del></code><sup><code>y</code></sup></p>", "xy",
         [{"type": "del", "start": 0, "end": 1}, {"type": "code", "start": 0, "end": 1},
          {"type": "sup", "start": 1, "end": 2}, {"type": "code", "start": 1, "end": 2}]),
        ("<p>H<sub>2</sub>O，价格<del>100</del><s>9</s></p>", "H2O，价格1009",
         [{"type": "sub", "start": 1, "end": 2}, {"type": "del", "start": 6, "end": 9},
          {"type": "del", "start": 9, "end": 10}]),
        ("<p>a<!-- note -->b&amp;c&nbsp;</p>", "ab&c\xa0", []),
        ("<p><a href='/x'></a>a<kbd> </kbd></p>", "a", []),
        ("<p><br> <a href='/a'>x</a></p>", "x", [{"type": "link", "start": 0, "end": 1, "href": "https://e.org/a"}]),
        ("<p>a<code> x</code></p>", "a x", [{"type": "code", "start": 2, "end": 3}]),
        ("<p><kbd>K</kbd>+<samp>S</samp><tt>T</tt><strike>D</strike></p>", "K+STD",
         [{"type": "code", "start": 0, "end": 1}, {"type": "code", "start": 2, "end": 3},
          {"type": "code", "start": 3, "end": 4}, {"type": "del", "start": 4, "end": 5}]),
    ],
)  # fmt: skip
def test_text_is_collapsed_as_shown_and_marked(html: str, text: str, marks: list[Any]) -> None:
    block = first(html)
    assert (block["text"], block["attrs"].get("marks", [])) == (text, marks)


def test_u_0000_is_left_out_as_a_browser_leaves_it_out_of_a_page_s_body() -> None:
    found = cleaned("<title>a\x00b</title><p>x\x00y <a href='/q\x00'>l</a></p><pre>p\x00q</pre>")
    assert (found["title"], shape(found["blocks"])) == ("ab", [("paragraph", "xy l"), ("code", "pq")])
    assert found["blocks"][0]["attrs"]["marks"][0]["href"] == "https://e.org/q"


def test_links_resolve_against_the_page_s_base_and_a_long_address_is_not_kept() -> None:
    marks = first("<base href='https://cdn.e.org/b/'><p><a href=c>c</a></p>")["attrs"]["marks"]
    assert marks[0]["href"] == "https://cdn.e.org/b/c"
    long = "https://e.org/" + "x" * extracting.URL_MAX
    assert "marks" not in first(f"<p><a href='{long}'>c</a></p>")["attrs"]


@pytest.mark.parametrize(
    ("html", "expected"),
    [
        ("<p>a<p>b<p>c", [("paragraph", "a"), ("paragraph", "b"), ("paragraph", "c")]),
        ("<p>a<div>b</div>c</p>", [("paragraph", "a"), ("paragraph", "b"), ("paragraph", "c")]),
        ("<p>&nbsp;</p><p> </p><p>x</p>", [("paragraph", "x")]),
        ("<h2>  </h2><h3>A <a href=/a>b</a></h3>", [("heading", "A b")]),
        ("<blockquote>said<p>more</p></blockquote>", [("quote", "said", [("paragraph", "more")])]),
        ("<blockquote> </blockquote><hr>", [("divider", "")]),
        ("<dl><dt>term<dd>meaning<dt>next</dl>",
         [("paragraph", "term"), ("paragraph", "meaning"), ("paragraph", "next")]),
        ("<div>text <span>in <img src=/i.png> it</span> after</div>",
         [("paragraph", "text"), ("paragraph", "in"), ("image", ""), ("paragraph", "it"), ("paragraph", "after")]),
    ],
)  # fmt: skip
def test_blocks_follow_the_page_s_structure(html: str, expected: list[Any]) -> None:
    assert blocks(html) == expected


@pytest.mark.parametrize(("tag", "level"), [("h1", 1), ("h2", 2), ("h4", 4), ("h6", 6)])
def test_a_heading_keeps_its_level_and_marks(tag: str, level: int) -> None:
    heading = first(f"<{tag}>Use <code>f()</code></{tag}>")
    assert (heading["type"], heading["text"]) == ("heading", "Use f()")
    assert heading["attrs"] == {"level": level, "marks": [{"type": "code", "start": 4, "end": 7}]}


@pytest.mark.parametrize(
    ("html", "expected", "attrs"),
    [
        ("<ol start=3><li>a<li>b <b>c</b><ol><li>d</ol></ol>",
         [("list", "", [("list_item", "a"), ("list_item", "b c", [("list", "", [("list_item", "d")])])])],
         {"ordered": True, "start": 3}),
        ("<ul><li>a</li><ul><li>b</li></ul>c</ul>",  # a list straight in a list: the item before it's
         [("list", "", [("list_item", "a", [("list", "", [("list_item", "b")]), ("paragraph", "c")])])],
         {"ordered": False}),
        ("<ol start=x>lead<li>a</ol>", [("list", "", [("list_item", "", [("paragraph", "lead")]), ("list_item", "a")])],
         {"ordered": True}),
        ("<ul> </ul><p>x</p>", [("paragraph", "x")], None),
        ("<ul><li>a<li>b</li>c</ul>", [("list", "", [("list_item", "a"), ("list_item", "b", [("paragraph", "c")])])],
         {"ordered": False}),
        ("<ol start=-2><li>a</ol>", [("list", "", [("list_item", "a")])], {"ordered": True, "start": -2}),
        ("<ul start=2><li>a</ul>", [("list", "", [("list_item", "a")])], {"ordered": False}),
        ("<ol start='٣'><li>a</ol>", [("list", "", [("list_item", "a")])], {"ordered": True}),  # no ASCII digit
    ],
)  # fmt: skip
def test_lists_keep_their_items_and_what_pages_put_between_them(
    html: str, expected: list[Any], attrs: dict[str, Any] | None
) -> None:
    found = cleaned(html)["blocks"]
    assert shape(found) == expected
    if attrs is not None:
        assert found[0]["attrs"] == attrs


@pytest.mark.parametrize(
    ("html", "raw", "language"),
    [
        ("<pre>\n  a &lt; b\n\n</pre>", "  a < b", None),  # blank lines before it, space after it: no code's
        ("<pre><code>\nx</code></pre>", "x", None),
        ("<pre class='lang-Rust'>a<br>b<!-- c --><span> d</span></pre>", "a\nb d", "rust"),
        ("<pre class='x language-ts'><code class='language-js'>t</code></pre>", "t", "ts"),
        ("<pre><code class='language-c++'>c 关注我们</code></pre>", "c 关注我们", "c++"),
        ("<pre><code class='language-a_b'>t</code></pre>", "t", None),
    ],
)  # fmt: skip
def test_code_is_kept_as_written(html: str, raw: str, language: str | None) -> None:
    block = first(html)
    assert (block["type"], block["text"], block["attrs"]) == (
        "code", raw, {"raw_code": raw, **({"language": language} if language else {})},
    )  # fmt: skip


@pytest.mark.parametrize(
    ("html", "src"),
    [
        ("<img data-src='/a.png' src='data:image/gif;base64,AA'>", "https://e.org/a.png"),
        ("<img data-original='https://c.e.org/o.jpg' src='/thumb.jpg'>", "https://c.e.org/o.jpg"),
        ("<img src='data:image/png;base64,AA' srcset='/s.png 1x, /m.png 2x'>", "https://e.org/s.png"),
        ("<img src='ftp://e.org/a.png'>", None),
        ("<a href='/big'><img src='i.png' alt=' an  alt '></a>", "https://e.org/post/i.png"),
    ],
)  # fmt: skip
def test_an_image_is_where_the_page_loads_it_from(html: str, src: str | None) -> None:
    block = first(html)
    assert block["type"] == "image"
    assert block["attrs"].get("src") == src
    assert block["attrs"]["image_state"] == "missing" and block["attrs"]["artifact_id"] is None


def test_an_image_s_alt_is_collapsed() -> None:
    assert first("<img src=/a.png alt=' an \n alt '>")["attrs"]["alt"] == "an alt"


def test_a_figure_s_caption_is_its_first_image_s() -> None:
    found = cleaned("<figure><div><img src=/a.png><img src=/b.png></div><figcaption>图 <b>1</b></figcaption></figure>")
    assert [b["attrs"].get("caption") for b in found["blocks"]] == ["图 1", None]
    assert blocks("<figure><pre>x</pre><figcaption>清单 1</figcaption></figure>") == [
        ("code", "x"), ("paragraph", "清单 1"),
    ]  # fmt: skip
    assert blocks("<figure><figcaption>清单 2</figcaption><pre>y</pre></figure>") == [
        ("paragraph", "清单 2"), ("code", "y"),
    ]  # fmt: skip
    assert blocks("<figure><h4><img src=/a.png></h4><figcaption>图 2</figcaption></figure>") == [
        ("paragraph", "图 2"),
    ]  # fmt: skip


@pytest.mark.parametrize(
    ("text", "folded"),
    [("扫码关注，领取资料", True), ("点击上方蓝字关注", True), ("欢迎关注" + "长" * (extracting.PROMO_MAX - 4), True),
     ("欢迎关注" + "长" * (extracting.PROMO_MAX - 3), False), ("关注点在召回率", False)],
)  # fmt: skip
def test_a_short_call_to_follow_is_folded_not_dropped(text: str, folded: bool) -> None:
    found = cleaned(f"<p>{text}</p>")
    assert (found["blocks"][0]["text"], bool(found["blocks"][0]["attrs"].get("folded"))) == (text, folded)
    assert found["report"]["folded"] == (["b_1"] if folded else [])


@pytest.mark.parametrize(
    ("html", "locators"),
    [("<p>a<p>b", ["p:nth-of-type(1)", "p:nth-of-type(2)"]), ("<dl><dt>t<dd>m<dt>u</dl>",
      ["dl > dt:nth-of-type(1)", "dl > dd", "dl > dt:nth-of-type(2)"])],
)  # fmt: skip
def test_implicitly_ended_elements_are_where_a_browser_puts_them(html: str, locators: list[str]) -> None:
    assert [b["origin"]["locator"] for b in cleaned(html)["blocks"]] == locators


def test_ids_are_in_document_order_and_locators_name_the_page_as_it_was() -> None:
    found = cleaned("<div><p>a</p><p class=ad>x</p><ul><li>b<ol><li>c</ol></ul><p>d</p></div>")
    assert [(b["id"], b["text"], b["origin"]["locator"]) for b in canonical.walk(found["blocks"])] == [
        ("b_1", "a", "div > p:nth-of-type(1)"),
        ("b_2", "", "div > ul"),
        ("b_3", "b", "div > ul > li"),
        ("b_4", "", "div > ul > li > ol"),
        ("b_5", "c", "div > ul > li > ol > li"),
        ("b_6", "d", "div > p:nth-of-type(3)"),  # the dropped paragraph still counted
    ]
    assert extracting.extract("<p>a</p>", URL) == extracting.extract("<p>a</p>", URL)


@pytest.mark.parametrize(
    ("html", "title"),
    [
        ("<title> A \n B </title><h1>H</h1>", "A B"),
        ("<svg><title>icon</title></svg><h2>Heading</h2><h1>Later</h1>", "Heading"),
        ("<blockquote><p>q</p><h3>Quoted</h3></blockquote><h2>Own</h2>", "Quoted"),  # first in document order
        ("<p>no heading</p>", URL),
        ("<title>" + "t" * 600 + "</title>", "t" * 500),
    ],
)  # fmt: skip
def test_the_title_is_the_page_s_then_its_first_heading_then_its_address(html: str, title: str) -> None:
    assert cleaned(html)["title"] == title


@pytest.mark.parametrize(
    ("head", "language", "author", "published"),
    [
        ("<html lang='zh-Hans-CN'><meta name=author content=' 作者 '>", "zh-Hans-CN", "作者", None),
        ("<html lang='not a tag'><meta name=author content=''>", "", None, None),
        ("<meta name=author content='" + "a" * 300 + "'>", "", "a" * extracting.AUTHOR_MAX, None),
        ("<meta property='article:published_time' content='2026-02-30T00:00:00Z'>", "", None, None),
        ("<meta property='article:published_time' content='2026-12-01'>", "", None, None),
        ("<meta property='article:published_time' content='2026-12-01T08:00:00+08:00'>", "", None,
         "2026-12-01T08:00:00+08:00"),
    ],
)  # fmt: skip
def test_language_author_and_publication_time_are_kept_only_when_well_formed(
    head: str, language: str, author: str | None, published: str | None
) -> None:
    found = cleaned(head + "<p>x</p>")
    assert (found["language"], found["author"], found["published_at"]) == (language, author, published)


LONG = "简" * (extracting.DESCRIPTION_MAX + 1)


@pytest.mark.parametrize(
    ("head", "description"),
    [
        ("<meta name=description content=' 一页\n\t的   简介 '>", "一页 的 简介"),
        ("<meta property='og:description' content='社交的'><meta name=description content='自己的'>", "自己的"),
        ("<meta name=description content=' \n '><meta property='og:description' content='社交的'>", "社交的"),
        ("<meta property='og:description' content='只有社交的'>", "只有社交的"),
        ("<meta name=description content='" + "简" * extracting.DESCRIPTION_MAX + "'>",
         "简" * extracting.DESCRIPTION_MAX),
        ("<meta name=description content='" + LONG + "'>", "简" * (extracting.DESCRIPTION_MAX - 1) + "…"),
        ("<meta name=description content=''><meta property='og:description' content='  '>", None),
        ("<meta name=keywords content='不是简介'>", None),
    ],
    ids=["collapsed", "description first", "empty passed over", "og only", "at the bound", "past it", "empty", "none"],
)  # fmt: skip
def test_the_page_s_own_description_is_its_meta_description_then_og_description(
    head: str, description: str | None
) -> None:
    """ADR-081 point 1: whitespace collapsed and trimmed, an empty one passed over, a longer one cut to 999 and an
    ellipsis; the page's body is not looked at for it."""
    found = cleaned(f"<html><head>{head}</head><body><p>正文不是简介</p></body></html>")
    assert found["description"] == description


def limited(html: str) -> None:
    with pytest.raises(Invalid) as caught:
        extracting.extract(html, URL)
    assert caught.value.code == "AST_LIMIT_EXCEEDED"


def test_a_page_nested_past_its_bound_is_refused_not_cut_short() -> None:
    depth = extracting.DOM_DEPTH
    assert shown(cleaned("<div>" * (depth - 1) + "<p>deep</p>")) == "deep"
    limited("<div>" * depth + "<p>deep</p>")


def test_blocks_nested_past_the_ast_s_depth_are_refused_not_cut_short() -> None:
    at = "<blockquote>" * (canonical.MAX_DEPTH + 1) + "deep"
    assert shown(cleaned(at)) == "deep"
    limited("<blockquote>" * (canonical.MAX_DEPTH + 2) + "deep")
    limited("<blockquote>" * (extracting.DOM_DEPTH - 1) + "deep")  # read whole first, deeper than Python's own bound


@pytest.mark.parametrize(
    "html",
    [
        "<p>x</p>" * (canonical.MAX_BLOCKS + 1),
        "<p>" + "x" * (extracting.TEXT_MAX + 1) + "</p>",
        "<ul>" + "<li>x</li>" * (extracting.CHILDREN_MAX + 1) + "</ul>",
        "<ul><li>x</li>" + "<p>y</p>" * (extracting.CHILDREN_MAX + 1) + "</ul>",  # past it by what follows an item
    ],
    ids=["blocks", "text", "items", "loose children"],
)
def test_a_page_past_the_ast_s_bounds_is_refused(html: str) -> None:
    limited(html)


def test_a_page_past_the_block_bound_is_refused_as_it_is_read(monkeypatch: pytest.MonkeyPatch) -> None:
    """The blocks past the bound are never made: a page of many small paragraphs is not built whole in the child's
    memory before it is counted (the numbering, which counts them too, is never reached)."""

    def numbered(blocks: Any) -> Any:
        raise AssertionError("every block was made")

    monkeypatch.setattr(extracting, "walk", numbered)
    limited("<p>x</p>" * (canonical.MAX_BLOCKS + 1))


def test_a_page_at_the_ast_s_bounds_is_cleaned_whole() -> None:
    assert len(cleaned("<p>x</p>" * canonical.MAX_BLOCKS)["blocks"]) == canonical.MAX_BLOCKS
    assert len(first("<p>" + "x" * extracting.TEXT_MAX + "</p>")["text"]) == extracting.TEXT_MAX
    assert len(first("<ul>" + "<li>x</li>" * extracting.CHILDREN_MAX + "</ul>")["children"]) == extracting.CHILDREN_MAX
