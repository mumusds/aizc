"""A page cleaned into blocks (T007 slice 3, ADR-056; docs/10 sections 2, 3, 5 and 8, docs/19): what is dropped and
recorded, which part is the body, the blocks its content becomes, their marks, ids and bounds. Every page cleaned here
is checked as a Canonical AST (canonical.checked)."""

import copy
import json
from pathlib import Path
from typing import Any

import pytest

from app import links
from app.content import canonical
from app.content import extract as extracting
from app.content.canonical import Invalid

FIXTURES = Path(__file__).resolve().parents[2] / "fixtures"
URL = "https://e.org/post/1"
# The bounds as ADR-056 (points 2, 4, 7, 10, 11, 12) and docs/10 section 8 write them, not as extract.py names them
# (R1-F12)
DOM_DEPTH = 1024
REPORT_MAX = 1000
URL_MAX = 4096
PROMO_MAX = 120
AUTHOR_MAX = 200
TITLE_MAX = 500
TEXT_MAX = 200_000
CHILDREN_MAX = 10_000
MAX_BLOCKS = 20_000
MAX_DEPTH = 32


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
BLOG_BLOCKS = [("heading", "Vectors in Postgres"), ("paragraph", "pgvector stores embeddings next to rows."),
               ("paragraph", "It is not a separate database; queries stay in SQL."),
               ("code", "SELECT id FROM items ORDER BY embedding <=> $1 LIMIT 5;"), ("list", ""),
               ("list_item", "HNSW trades memory for speed."), ("list_item", "IVFFlat builds 102 times faster."),
               ("quote", ""), ("paragraph", "Measure recall before tuning.")]  # fmt: skip
BLOG_GOLDEN = [text for _, text in BLOG_BLOCKS if text]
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
WECHAT_BLOCKS = [("paragraph", "检索之前先把文本切块，每块不超过 512 个字。"), ("image", ""),
                 ("src", "https://mmbiz.example/x/640"), ("paragraph", "召回率不是越高越好，还要看延迟。")]  # fmt: skip
WECHAT_GOLDEN = [text for kind, text in WECHAT_BLOCKS if kind != "src" and text]
WECHAT_NOISE = ["长按识别二维码关注我们", "微信扫一扫关注该公众号"]


def visible(found: dict[str, Any] | list[dict[str, Any]]) -> list[tuple[str, str]]:
    """What a reader sees unfolded, block by block in document order: every block's type and its own text, empty too
    (a list, a divider, an image); after an image, its address, alt and caption, those it has (review R1 F03)."""
    out: list[tuple[str, str]] = []
    for block in canonical.walk(found["blocks"] if isinstance(found, dict) else found):
        if block["attrs"].get("folded"):
            continue
        out.append((block["type"], block["text"]))
        if block["type"] == "image":
            out += [(key, block["attrs"][key]) for key in ("src", "alt", "caption") if block["attrs"].get(key)]
    return out


def texts(seen: list[tuple[str, str]]) -> list[str]:
    """What of it is read as text: every block's own text (an image's too), an image's alt and caption."""
    return [text for kind, text in seen if kind != "src" and text]


@pytest.mark.parametrize(
    ("html", "expected"),
    [(BLOG, BLOG_BLOCKS), (WECHAT, WECHAT_BLOCKS)],
    ids=["a blog", "a WeChat article, its body hidden by a style"],
)  # fmt: skip
def test_body_retention_is_whole_and_no_noise_is_shown(html: str, expected: list[tuple[str, str]]) -> None:
    """docs/10 section 5: retention = golden characters kept / golden characters; residue = noise characters shown /
    characters shown (docs/19: retention at least 99 %, residue at most 1 %; on these samples, all and none). Block by
    block in document order, what is shown is the golden blocks and nothing else: each one's type and text, each image
    where it is (R8-F03; block boundaries and images in place, closing check C-F05)."""
    seen = visible(cleaned(html))
    golden, shown_texts = texts(expected), texts(seen)
    assert sum(len(g) for g in golden if g in shown_texts) / sum(len(g) for g in golden) == 1.0
    assert residue(golden, shown_texts) == 0.0
    assert seen == expected


def _squeezed(text: str) -> str:
    return "".join(text.split())  # whitespace of any kind (U+00A0, U+3000 too) left out


def residue(golden: list[str], seen: list[str]) -> float:
    """Noise characters shown / characters shown (docs/10 section 5), whitespace not counted: the blocks `seen` read
    on one after another, a character shown is noise when the golden text, matched to them in order, does not account
    for it, whatever noise it is: the characters shown less the most the golden text accounts for (_accounted). Golden
    text split over blocks, or with something shown between its parts, is the golden text's; a noise split, shown in
    part or twice counts each character shown; with all the golden text shown (retention, checked with it) the count
    is what is shown besides it (R8-F03, closing check C-F05; review R1 F04, R2 F03, R3 F02, R4 F01)."""
    joined = "".join(map(_squeezed, seen))
    if not joined:  # nothing shown but whitespace (a code block of spaces, an image with no text): no noise (R5 F01)
        return 0.0
    return (len(joined) - _accounted("".join(map(_squeezed, golden)), joined)) / len(joined)


def _accounted(golden: str, shown: str) -> int:
    """The most characters of `shown` the golden text accounts for, matched in order: the length of their longest
    common subsequence (review R4 F01: difflib matches greedily, not the most, and took golden text for noise)."""
    best = [0] * (len(shown) + 1)  # best[j]: for the golden text read so far and shown[:j]
    for char in golden:
        diagonal = 0  # best[j - 1] before this character of the golden text
        for j, seen in enumerate(shown, 1):
            above = best[j]
            best[j] = diagonal + 1 if char == seen else max(above, best[j - 1])
            diagonal = above
    return best[-1]


@pytest.mark.parametrize(
    ("html", "golden", "added", "count"),
    [(BLOG, BLOG_GOLDEN, ["Buy our\ncourse"], 12), (BLOG, BLOG_GOLDEN, ["Buy our"], 6),
     (BLOG, BLOG_GOLDEN, ["Buy", "our course"], 12), (BLOG, BLOG_GOLDEN, ["Ho\nme"], 4),
     (WECHAT, WECHAT_GOLDEN, ["长按识别二维码\n关注我们"], 11),
     (WECHAT, WECHAT_GOLDEN, ["长按识别"], 4), (WECHAT, WECHAT_GOLDEN, ["长按\n识别"], 4),
     (WECHAT, WECHAT_GOLDEN, ["长按", "识别"], 4), (BLOG, BLOG_GOLDEN, ["Home", "Home"], 8)],
    ids=["a blog's, split", "a blog's, in part", "a blog's, over two blocks", "a blog's, 4 split in a block",
         "a WeChat article's, split", "a WeChat article's, in part", "a WeChat article's, 4 split in a block",
         "a WeChat article's, 4 over two blocks", "a blog's, shown twice"],
)  # fmt: skip
def test_the_residue_counts_noise_split_over_lines_or_blocks_or_cut_short(
    html: str, golden: list[str], added: list[str], count: int
) -> None:
    """The residue the test above checks finds noise shown split over lines or blocks, or only in part (R8-F03,
    closing check C-F05): with none shown on the page, what is added is all of it."""
    seen = texts(visible(cleaned(html)))
    assert residue(golden, seen) == 0.0
    assert residue(golden, [*seen, *added]) == count / sum(len(_squeezed(text)) for text in [*seen, *added])


@pytest.mark.parametrize(
    ("html", "golden", "noise"),
    [(BLOG, BLOG_GOLDEN, BLOG_NOISE), (WECHAT, WECHAT_GOLDEN, WECHAT_NOISE)],
    ids=["a blog", "a WeChat article"],
)  # fmt: skip
def test_the_residue_counts_each_noise_wherever_it_is_shown(html: str, golden: list[str], noise: list[str]) -> None:
    """Review R3 F02: each of the sample's noises shown as a block of its own at each place among the blocks (before
    the first and after the last too) counts all its characters, none of them taken for the golden text's."""
    seen = texts(visible(cleaned(html)))
    for each in noise:
        for at in range(len(seen) + 1):
            shown = [*seen[:at], each, *seen[at:]]
            assert residue(golden, shown) == len(_squeezed(each)) / sum(map(len, map(_squeezed, shown))), (each, at)


def test_the_check_by_blocks_sees_blocks_made_wrong() -> None:
    """Blocks made wrong from the WeChat sample's, read through the same visible() (closing check C-F05, review R1
    F03): the image moved to the end, the two paragraphs merged into one with a line break, a divider added, noise in
    the image's own text. The block-by-block check sees each; the lines shown and the images alone see none of the
    first three; the residue sees the noise."""
    blocks = cleaned(WECHAT)["blocks"]
    assert [(b["type"], b["attrs"].get("folded")) for b in blocks] == [
        ("paragraph", None), ("image", None), ("paragraph", None), ("paragraph", True)
    ]  # fmt: skip
    assert visible(blocks) == WECHAT_BLOCKS
    first, image, second, promotion = copy.deepcopy(blocks)
    merged = {**copy.deepcopy(first), "text": f"{first['text']}\n{second['text']}"}
    divider = {**copy.deepcopy(second), "type": "divider", "text": "", "attrs": {}}
    noisy = {**copy.deepcopy(image), "text": "长按识别二维码关注我们"}
    unseen = [[first, second, image, promotion], [merged, image, promotion], [first, image, divider, second, promotion]]
    for wrong in [*unseen, [first, noisy, second, promotion]]:
        assert visible(wrong) != WECHAT_BLOCKS
    for wrong in unseen:
        walked = [b for b in canonical.walk(wrong) if not b["attrs"].get("folded")]
        lines = [line for b in walked if b["type"] != "image" for line in b["text"].split("\n") if line]
        images = [b["attrs"]["src"] for b in walked if b["type"] == "image"]
        assert (lines, images) == (WECHAT_GOLDEN, [image["attrs"]["src"]])
    assert residue(WECHAT_GOLDEN, texts(visible([first, noisy, second, promotion]))) > 0


def test_the_residue_does_not_count_the_golden_text_split_over_blocks() -> None:
    # review R1 F04: the blog's third paragraph shown as two blocks, split between "separate" and "database": nothing
    # is noise, though "separatedatabase" holds "ated" of "Related"; review R2 F03: split with a noise shown between
    # its parts, only the noise is
    seen = texts(visible(cleaned(BLOG)))
    at = seen.index("It is not a separate database; queries stay in SQL.")
    split = [*seen[:at], "It is not a separate", "database; queries stay in SQL.", *seen[at + 1 :]]
    assert residue(BLOG_GOLDEN, split) == 0.0
    noisy = [*seen[:at], "It is", "Home", "not a separate database; queries stay in SQL.", *seen[at + 1 :]]
    assert residue(BLOG_GOLDEN, noisy) == 4 / sum(len(_squeezed(text)) for text in noisy)
    # review R4 F01: noise shown at three places in a paragraph, parts of it the paragraph's letters ("Rela", "t",
    # "ed" in "querie[Rela]s [t]st[ed]ay"): only the noise is, 7 of 225; and as small, 4 of 9
    parted = ["It is not a separate database; querie", "Rela", "s ", "t", "st", "ed", "ay in SQL."]
    assert residue(BLOG_GOLDEN, [*seen[:at], *parted, *seen[at + 1 :]]) == 7 / 225
    assert residue(["10000"], ["10", "Home", "000"]) == 4 / 9
    # the golden text shown only in part: a character shown accounts for one of the golden text, once, 4 of 6
    assert residue(["10000"], ["10", "Home"]) == 4 / 6
    # review R5 F02: in order: "a" shown after "bc" is not the golden text's (it comes before them there), 1 of 3; and
    # nothing shown but whitespace is no noise (R5 F01)
    assert residue(["abcde"], ["bc", "a"]) == 1 / 3
    assert residue(["正文"], ["\u3000", " \n"]) == residue(["正文"], []) == 0.0


@pytest.mark.parametrize("gap", [1, 2], ids=["each character after the next", "every other"])
def test_the_residue_counts_a_noise_spread_inside_the_golden_text(gap: int) -> None:
    # review R4 F01: each of the blog's noises shown a character at a time inside its golden text (shown as one
    # block), a character after every `gap` of it, from every 11th place where it fits: only the noise is, though its
    # letters are the golden text's too
    whole = "".join(map(_squeezed, BLOG_GOLDEN))
    for each in map(_squeezed, BLOG_NOISE):
        for start in range(0, len(whole) - gap * (len(each) - 1) + 1, 11):  # the last character still in it (R5 F04)
            at = [start + gap * k for k in range(len(each))]
            parts = [whole[i:j] + char for i, j, char in zip([0, *at[:-1]], at, each, strict=True)]
            shown = ["".join(parts) + whole[at[-1] :]]
            assert residue(BLOG_GOLDEN, shown) == len(each) / (len(whole) + len(each)), (each, start)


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
        # an anchor with no href is no link: its text is the body's (R1-F02)
        ("<article><p><a id='section'>" + "完整的文章正文" * 5 + "</a></p></article><div><p>侧栏</p></div>",
         [("paragraph", "完整的文章正文" * 5)]),
        # a link in a link is counted once: the article holds half the page's text (R1-F02)
        ("<article><p>" + "正文" * 15 + "<a href=/o>外外外外<a href=/i>" + "内层链接" * 3 + "</a></a></p></article>"
         "<div><p>" + "侧栏" * 15 + "</p></div>", [("paragraph", "正文" * 15 + "外外外外" + "内层链接" * 3)]),
        # every <main> and role=main is weighed, not the first only (R1-F06)
        ("<main hidden>旧</main><main><h1>标题</h1><section><p>实际正文内容</p></section></main>",
         [("heading", "标题"), ("paragraph", "实际正文内容")]),
        ("<div role=main>旧</div><div role=main><h1>标题</h1><section><p>实际正文内容</p></section></div>",
         [("heading", "标题"), ("paragraph", "实际正文内容")]),
        # the paragraphs' parent inside a quote or a list, through a wrapper: the container outside it (R1-F03)
        ("<blockquote><div><p>" + "一段很长的引用文字" * 4 + "</p></div></blockquote><p>尾注</p>",
         [("quote", "", [("paragraph", "一段很长的引用文字" * 4)]), ("paragraph", "尾注")]),
        ("<ul><li><div><p>" + "列表里的长文字" * 4 + "</p></div></li></ul><p>尾注</p>",
         [("list", "", [("list_item", "", [("paragraph", "列表里的长文字" * 4)])]), ("paragraph", "尾注")]),
        ("<dl><dd><section><p>" + "定义里的长文字" * 4 + "</p></section></dd></dl><p>尾注</p>",
         [("paragraph", "定义里的长文字" * 4), ("paragraph", "尾注")]),
        # a part of the page inside a link is link text, as the whole page counts it (R2-F01)
        ("<a href='/other'><article><p>" + "推荐文章的摘要" * 3 + "</p></article></a><main><p>" + "真正的正文" * 6
         + "</p></main>", [("paragraph", "真正的正文" * 6)]),
        ("<a href='/other'><main><p>" + "推荐文章的摘要" * 3 + "</p></main></a><div><p>" + "真正的正文" * 6
         + "</p></div>", [("paragraph", "真正的正文" * 6)]),
        ("<div><a href='/other'><p>" + "推荐文章的摘要" * 6 + "</p></a></div><div><p>" + "真正的正文" * 6
         + "</p></div>", [("paragraph", "真正的正文" * 6)]),
        # an article or a main inside a quote or a list, or one that is code: read whole, from outside it (R2-F02)
        ("<blockquote><article><p>" + "被引用的原话很长" * 4 + "</p></article></blockquote><p>作者的反驳</p>",
         [("quote", "", [("paragraph", "被引用的原话很长" * 4)]), ("paragraph", "作者的反驳")]),
        ("<ul><li><main><p>" + "列表里的长文字" * 4 + "</p></main></li></ul><p>尾注</p>",
         [("list", "", [("list_item", "", [("paragraph", "列表里的长文字" * 4)])]), ("paragraph", "尾注")]),
        ("<pre role=main>a\n    b</pre>", [("code", "a\n    b")]),
        # the spaces between and inside links are no body text either (R3-F01)
        ("<article><a href='/a'>A </a><a href='/b'>B </a><a href='/c'>C </a><a href='/d'>D</a></article>"
         "<main>正文</main>", [("paragraph", "正文")]),
        ("<article><p>" + "<a href='/r'> 推荐 </a> " * 8 + "</p></article><main><p>正文内容</p></main>",
         [("paragraph", "正文内容")]),
        # with no <body>, the page itself holds what is at its top (R3-F02)
        ("<p>这是整页里最长的正文段落</p><aside><p>侧栏</p></aside>",
         [("paragraph", "这是整页里最长的正文段落"), ("paragraph", "侧栏")]),
        # a comment is no text (point 7): it gives a part no score
        ("<article><!--" + "注释" * 20 + "--><p>短</p></article><main><p>正文内容在这里</p></main>",
         [("paragraph", "正文内容在这里")]),
        ("<body><p>这是整页里最长的正文段落</p><aside><p>侧栏</p></aside></body>",
         [("paragraph", "这是整页里最长的正文段落"), ("paragraph", "侧栏")]),
        # the space between two links is link text, amid text too: for an article, a main, a paragraph's parent (R4-F01)
        ("<article>甲<a href='/x'>X</a> <a href='/y'>Y</a>乙</article><main>正文页</main>", [("paragraph", "正文页")]),
        ("<main>甲<a href='/x'>X</a> <a href='/y'>Y</a>乙</main><main>正文页</main>", [("paragraph", "正文页")]),
        ("<div><p>甲<a href='/x'>X</a> <a href='/y'>Y</a>乙</p></div><div><p>正文页</p></div>",
         [("paragraph", "正文页")]),
        # no whitespace counts, as shown or not: a run of spaces in a part's text is none (round 4's mutants)
        ("<article><p>甲" + " " * 40 + "乙</p></article><main><p>正文内容很长</p></main>",
         [("paragraph", "正文内容很长")]),
        # a part of whitespace alone (U+00A0, U+3000 too, which are not collapsed) holds no text; nor do such spaces
        # alone between two links (R5-F01)
        ("<article><p>\u00a0</p></article><main><a href='/r'>正文</a><img src='/i'></main>",
         [("paragraph", "正文"), ("image", "")]),
        ("<article>甲<a href='/x'>X</a>\u3000<a href='/y'>Y</a>乙</article><main>正文页</main>",
         [("paragraph", "正文页")]),
        ("<article>甲<a href='/x'>X</a>\u00a0<a href='/y'>Y</a>乙</article><main>正文页</main>",
         [("paragraph", "正文页")]),
        # nor does it beside text: paragraphs of U+00A0 or U+3000 alone, no paragraph, give their part none (R6-F01)
        ("<article><p>短</p><p>\u00a0</p><p>\u00a0</p></article><main>正文页</main>", [("paragraph", "正文页")]),
        ("<article><p>短</p><p>\u3000</p><p>\u3000</p></article><main>正文页</main>", [("paragraph", "正文页")]),
        ("<article><p>甲 乙 丙</p></article><main>正文页文</main>", [("paragraph", "正文页文")]),
        # half of the whole page's text, outside its <body> too, where its candidates are found (R7-F01)
        ("<body><main>正文内容</main></body><article>短文</article>", [("paragraph", "正文内容")]),
        # the body found, or read whole from outside a block, is no inline element: the nearest block or container
        # around it, as an inline element parts no text (R8-F01); a custom element (a name with a hyphen) is one
        ("<div>不<span>建议<blockquote><p>示例</p></blockquote>这样</span>做</div>",
         [("paragraph", "不建议"), ("quote", "", [("paragraph", "示例")]), ("paragraph", "这样做")]),
        ("<div>不<del>建议<blockquote><p>示例</p></blockquote>这样</del>做</div>",
         [("paragraph", "不"), ("paragraph", "建议"), ("quote", "", [("paragraph", "示例")]), ("paragraph", "这样"),
          ("paragraph", "做")]),
        ("<div>前<span><p>" + "正文段落" * 3 + "</p><p>" + "第二段" * 3 + "</p></span>后</div>",
         [("paragraph", "前"), ("paragraph", "正文段落" * 3), ("paragraph", "第二段" * 3), ("paragraph", "后")]),
        ("<div>不<span><b>建议<blockquote><p>示例</p></blockquote>这样</b></span>做</div>",  # out of each of them
         [("paragraph", "不建议"), ("quote", "", [("paragraph", "示例")]), ("paragraph", "这样做")]),
        ("<div>旁<my-post><p>" + "正文段落" * 3 + "</p><p>" + "第二段" * 3 + "</p></my-post>注</div>",
         [("paragraph", "正文段落" * 3), ("paragraph", "第二段" * 3)]),
        # an inline element the page names its main is the body as the page names it, not what is around it
        ("<div>旁注<span role=main><p>" + "正文段落" * 3 + "</p><p>" + "第二段" * 3 + "</p></span>尾注</div>",
         [("paragraph", "正文段落" * 3), ("paragraph", "第二段" * 3)]),
        # in the body, a custom element parts the text around it as a container does; in a heading, it is its text
        ("<article><div>前<my-card>卡<p>片片片片</p>注</my-card>后</div></article>",
         [("paragraph", "前"), ("paragraph", "卡"), ("paragraph", "片片片片"), ("paragraph", "注"),
          ("paragraph", "后")]),
        ("<h1>如何<my-x>使用<img src='/i.png'>新的</my-x>接口</h1>",
         [("heading", "如何使用"), ("image", ""), ("heading", "新的接口")]),
        ("<h1>如何<my-x>使用</my-x>接口</h1>", [("heading", "如何使用接口")]),
        # one the page names its main inside a paragraph, in an inline element or not: still the body, alone
        # (closing check C-F02)
        ("<div>旁注<del><p><span role=main>正文内容很长</span></p></del>尾注</div>", [("paragraph", "正文内容很长")]),
        ("<div>旁注<span><p><span role=main>正文内容很长</span></p></span>尾注</div>", [("paragraph", "正文内容很长")]),
        ("<div>旁注<p><b role=main>正文内容很长</b></p>尾注</div>", [("paragraph", "正文内容很长")]),
        # in a heading, the heading's text; in code, not: the code is read whole, as written (D11)
        ("<div>旁注<h2><span role=main>正文内容很长</span></h2>尾注</div>", [("heading", "正文内容很长")]),
        ("<div>旁注<pre><span role=main>正文  内容很长</span></pre>尾注</div>",
         [("paragraph", "旁注"), ("code", "正文  内容很长"), ("paragraph", "尾注")]),
        # in a quote, a list or a figure in a heading: not the heading's (a block that is no container in a heading is
        # read outside it), a custom element in it a container (review R1 F01)
        ("<h2>题<blockquote><p><span role=main>正文<follow-card>长按识别二维码关注我们</follow-card>结论内容</span></p>"
         "</blockquote></h2>",
         [("paragraph", "正文"), ("paragraph", "长按识别二维码关注我们"), ("paragraph", "结论内容")]),
        ("<h2>题<ul><li><span role=main>正文内容很长</span></li></ul></h2>", [("paragraph", "正文内容很长")]),
        ("<h2>题<figure><figcaption><span role=main>正文内容很长</span></figcaption></figure></h2>",
         [("paragraph", "正文内容很长")]),
        # a table in a heading as slice 4 reads one: one that holds data is a block of its own, outside the heading;
        # one that lays out the page is containers, the heading's text (the S3 fix carried onto slice 4)
        ("<div>旁注<h2><table><tr><td>甲</td><td><span role=main>正文内容很长很长很长</span></td></tr><tr><td>1</td>"
         "<td>2</td></tr></table></h2>尾注</div>", [("paragraph", "正文内容很长很长很长")]),
        ("<div>旁注<h2><table role=presentation><tr><td><span role=main>正文内容很长</span></td></tr></table></h2>尾注"
         "</div>", [("heading", "正文内容很长")]),
        # text between two links is the part's, as text before and after them is
        ("<article><p><a href='/a'>甲</a>这里是正文的文字<a href='/b'>乙</a></p></article><main><p>短</p></main>",
         [("paragraph", "甲这里是正文的文字乙")]),
        # no text outside links in the whole page: the whole page is its body, not a part with none (R4-F04)
        ("<article></article><main><p><a href='/a'>正文</a></p><img src='/x'></main>",
         [("paragraph", "正文"), ("image", "")]),
        ("<article><p><a href='/a'>甲</a></p></article><p><a href='/b'>乙</a></p>",
         [("paragraph", "甲"), ("paragraph", "乙")]),
        ("<main><img src='/x'></main><img src='/y'>", [("image", ""), ("image", "")]),
        ("<article></article><article><img src='/a'></article><p><a href='/b'>乙</a></p>",
         [("image", ""), ("paragraph", "乙")]),
    ],
)  # fmt: skip
def test_the_body_is_the_part_of_the_page_that_holds_its_text(html: str, expected: list[Any]) -> None:
    assert blocks(html) == expected


def test_a_main_the_page_names_inside_a_paragraph_keeps_the_marks_around_it() -> None:
    # closing check C-F02: the body is the inline element; the deletion around it is still on its text
    found = cleaned("<div>旁注<del><p><span role=main>正文内容很长</span></p></del>尾注</div>")["blocks"]
    assert [(b["type"], b["text"], b["attrs"].get("marks")) for b in found] == [
        ("paragraph", "正文内容很长", [{"type": "del", "start": 0, "end": 6}])
    ]


@pytest.mark.parametrize("level", [2, 3])
def test_a_main_the_page_names_in_a_heading_is_a_heading_of_its_level(level: int) -> None:
    # review R1 F01: the heading's level, not any
    found = cleaned(f"<div>旁注<h{level}><span role=main>正文内容很长</span></h{level}>尾注</div>")["blocks"]
    assert [(b["type"], b["text"], b["attrs"]) for b in found] == [("heading", "正文内容很长", {"level": level})]


def test_a_main_the_page_names_around_a_list_s_items_is_read_as_the_list_s_own() -> None:
    # review R1 F02: an inline element around items is the list's own, the page's main or not: the list it is in
    # (ordered, its start), its items, what is not in one the item's before it, its mark on each
    found = cleaned("<ol start=7><del role=main><li>甲</li>注<li>乙</li></del></ol>")["blocks"]
    assert shape(found) == [("list", "", [("list_item", "甲", [("paragraph", "注")]), ("list_item", "乙")])]
    assert found[0]["attrs"] == {"ordered": True, "start": 7}
    deleted = [{"type": "del", "start": 0, "end": 1}]
    assert [b["attrs"].get("marks") for b in canonical.walk(found)] == [None, deleted, deleted, deleted]
    plain = cleaned("<ul><span role=main><li>甲</li>注<li>乙</li></span></ul>")["blocks"]
    assert shape(plain) == [("list", "", [("list_item", "甲", [("paragraph", "注")]), ("list_item", "乙")])]
    assert plain[0]["attrs"] == {"ordered": False}
    # the list's items outside it are not the body's
    among = cleaned("<ul><li>前</li><del role=main><li>甲</li>注<li>乙</li></del><li>后</li></ul>")["blocks"]
    assert shape(among) == [("list", "", [("list_item", "甲", [("paragraph", "注")]), ("list_item", "乙")])]
    # review R2 F04: loose in the list, holding no item, it is the list's too: an item of its own, its mark on it
    loose = cleaned("<ol start=7><li>前</li><del role=main>独立正文</del><li>后</li></ol>")["blocks"]
    assert shape(loose) == [("list", "", [("list_item", "", [("paragraph", "独立正文")])])]
    assert loose[0]["attrs"] == {"ordered": True, "start": 7}
    whole = [{"type": "del", "start": 0, "end": 4}]
    assert [b["attrs"].get("marks") for b in canonical.walk(loose)] == [None, None, whole]
    # review R3 F01: located at the main, the marked element it is in, as what is loose among items in it is
    assert [b["origin"]["locator"] for b in canonical.walk(loose)][2] == "ol > del"


def test_a_main_the_page_names_in_a_container_in_a_list_is_read_alone() -> None:
    # review R2 F01: a block, container or custom element between the list and the main: the main is not the list's
    # (as in an item), read alone, no list around it
    for html in ["<ol start=7><li>前</li><my-card><span role=main>正文内容</span></my-card><li>后</li></ol>",
                 "<ol start=7><li>前</li><div><span role=main>正文内容</span></div><li>后</li></ol>",
                 "<ol start=7><li>前</li><li><span role=main>正文内容</span></li><li>后</li></ol>"]:  # fmt: skip
        assert blocks(html) == [("paragraph", "正文内容")], html


def test_a_main_in_a_marked_element_in_a_list_keeps_where_what_is_loose_is() -> None:
    # review R2 F02: the main an unmarked element in a marked one in the list: what is not in an item is located at
    # the marked element, as when the page names that element its main
    def where(html: str) -> list[tuple[str, str, list[str]]]:
        return [(b["text"], b["origin"]["locator"], [m["type"] for m in b["attrs"].get("marks", [])])
                for b in canonical.walk(cleaned(html)["blocks"]) if b["type"] == "paragraph"]  # fmt: skip

    inner = where("<ol start=7><del><span role=main><li>甲</li>注<li>乙</li></span></del></ol>")
    assert inner == [("注", "ol > del", ["del"])]
    assert inner == where("<ol start=7><del role=main><span><li>甲</li>注<li>乙</li></span></del></ol>")
    # review R4 F02: two marked elements, the outer first: located at both, in the page's order, both marks on it
    assert where("<ol start=7><del><sub role=main><li>甲</li>注<li>乙</li></sub></del></ol>") == [
        ("注", "ol > del > sub", ["del", "sub"])
    ]
    assert where("<ol start=7><li>前</li><del><sub role=main>独立正文</sub></del><li>后</li></ol>") == [
        ("独立正文", "ol > del > sub", ["del", "sub"])
    ]
    # review R5 F03: the main unmarked, two marked elements outside it: located at the nearest, both marks on it
    assert where("<ol start=7><li>前</li><del><sub><span role=main>独立正文</span></sub></del><li>后</li></ol>") == [
        ("独立正文", "ol > del > sub", ["del", "sub"])
    ]


@pytest.mark.parametrize(
    "around", ["{}", "<span>{}</span>", "<span><b>{}</b></span>"], ids=["alone", "in a span", "in a span and a b"]
)
def test_a_custom_element_with_text_alone_is_a_container_and_a_promotion_in_it_is_folded(around: str) -> None:
    # closing check C-F01: outside a heading a custom element parts the text around it, though it holds no block, in
    # inline elements with no mark or not; only the promotion in it is folded, the body around it is shown
    card = "<follow-card>长按识别二维码关注我们</follow-card>"
    found = cleaned("<article>正文内容" + around.format(card) + "结论内容</article>")
    assert shape(found["blocks"]) == [
        ("paragraph", "正文内容"), ("paragraph", "长按识别二维码关注我们"), ("paragraph", "结论内容")
    ]  # fmt: skip
    assert shown(found) == "正文内容\n结论内容"


@pytest.mark.parametrize(
    ("html", "rule"),
    [
        ("<nav>menu</nav>", "tag:nav"), ("<iframe>f</iframe>", "tag:iframe"), ("<video>v</video>", "tag:video"),
        ("<svg><text>s</text></svg>", "tag:svg"), ("<button>b</button>", "tag:button"),
        ("<noscript>n</noscript>", "tag:noscript"), ("<span aria-hidden='true'>#</span>", "hidden"),
        ("<div data-ad>buy</div>", "advertising"), ("<div class='box AdsByGoogle'>buy</div>", "advertising"),
        ("<div id=sponsored>buy</div>", "advertising"), ("<img src=/t.gif width=0>", "tracking_pixel"),
        ("<img src=/t.gif height=' 1 '>", "tracking_pixel"),
    ],
)  # fmt: skip
def test_what_is_dropped_is_recorded(html: str, rule: str) -> None:
    found = cleaned(f"<div><p>kept</p>{html}</div>")
    assert shape(found["blocks"]) == [("paragraph", "kept")]
    assert [r["rule"] for r in found["report"]["removed"]] == [rule]


# ADR-056 point 3, each tag as it names it; the six of them that hold none of the page's content are not recorded
RECORDED_TAGS = ["noscript", "iframe", "frame", "frameset", "object", "embed", "applet", "video", "audio", "canvas",
                 "svg", "input", "button", "select", "textarea", "nav", "dialog"]  # fmt: skip
SILENT_TAGS = ["script", "style", "template", "title", "link", "meta"]
AD_WORDS = ["ad", "ads", "advert", "adverts", "advertisement", "advertising", "adsbygoogle", "ad-slot", "ad-banner",
            "ad-container", "ad-wrapper", "sponsor", "sponsored"]  # fmt: skip


@pytest.mark.parametrize("tag", RECORDED_TAGS + SILENT_TAGS)
def test_each_tag_point_3_names_is_dropped(tag: str) -> None:
    """Each of them, its content too (R1-F13)."""
    void = tag in ("input", "embed", "frame", "link", "meta")  # no content of their own
    found = cleaned(f"<div><p>kept</p><{tag} data-x=1>" + ("" if void else f"gone</{tag}>") + "</div>")
    assert shape(found["blocks"]) == [("paragraph", "kept")]
    chars = 0 if void else 4
    assert found["report"]["removed"] == ([{"rule": f"tag:{tag}", "locator": f"div > {tag}", "chars": chars}]
                                          if tag in RECORDED_TAGS else [])  # fmt: skip


@pytest.mark.parametrize("word", AD_WORDS)
@pytest.mark.parametrize("where", ["class", "id"])
def test_each_advertising_word_drops_what_it_marks(word: str, where: str) -> None:
    found = cleaned(f"<div><p>kept</p><div {where}='{word.upper()}'>buy</div></div>")
    assert (shape(found["blocks"]), [r["rule"] for r in found["report"]["removed"]]) == (
        [("paragraph", "kept")], ["advertising"]
    )  # fmt: skip


@pytest.mark.parametrize("size", ["width=2", "height=' 10 '", "width=640 height=480", "width=10%"])
def test_an_image_bigger_than_a_pixel_is_kept(size: str) -> None:
    found = cleaned(f"<p>kept</p><img src=/i.png {size}>")
    assert (shape(found["blocks"]), found["report"]["removed"]) == ([("paragraph", "kept"), ("image", "")], [])


def test_tags_that_hold_none_of_the_page_s_content_are_dropped_unrecorded() -> None:
    found = cleaned("<p>kept<script>x()</script><style>p{}</style><template>t</template><link><meta></p>")
    assert (shape(found["blocks"]), found["report"]["removed"]) == ([("paragraph", "kept")], [])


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
    found = cleaned("<p>kept</p>" + "<nav>n</nav>" * (REPORT_MAX + 3))
    assert (len(found["report"]["removed"]), found["report"]["removed_more"]) == (REPORT_MAX, 3)


@pytest.mark.parametrize(
    ("html", "text", "marks"),
    [
        ("<p>  a \n\t b  <b> c </b> </p>", "a b c", []),
        ("<p>a<br>  b<br></p>", "a\nb", []),
        # nor one before it: a line ends there (R7-F05)
        ("<p>甲 <br><sup>乙</sup></p>", "甲\n乙", [{"type": "sup", "start": 2, "end": 3}]),
        ("<p><sup>甲 </sup><br> 乙</p>", "甲\n乙", [{"type": "sup", "start": 0, "end": 1}]),
        ("<p>见 <a href='/x?y=1'> 链接 </a>。</p>", "见 链接 。", [{"type": "link", "start": 2, "end": 4,
                                                             "href": "https://e.org/x?y=1"}]),
        ("<p><a href='javascript:go()'>x</a><a href='mailto:a@e.org'>m</a></p>", "xm",
         [{"type": "link", "start": 1, "end": 2, "href": "mailto:a@e.org"}]),
        ("<p><a href='/a'><code>f()</code> 用法</a></p>", "f() 用法",
         [{"type": "link", "start": 0, "end": 6, "href": "https://e.org/a"}, {"type": "code", "start": 0, "end": 3}]),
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


def test_u_0000_is_u_fffd_as_the_html_tokenizer_writes_it() -> None:
    """R3-F03: replaced before parsing, not left out: the page is tokenized as it was written (ADR-058 point 4)."""
    found = cleaned("<title>a\x00b</title><p>x\x00y <a href='/q\x00'>l</a></p><pre>p\x00q</pre>")
    assert (found["title"], shape(found["blocks"])) == ("a\ufffdb", [("paragraph", "x\ufffdy l"), ("code", "p\ufffdq")])
    assert found["blocks"][0]["attrs"]["marks"][0]["href"] == "https://e.org/q\ufffd"  # as other non-ASCII is kept


@pytest.mark.parametrize(
    ("html", "expected"),
    [
        ("<pre>a<\x00b>c</pre>", [("code", "a<\ufffdb>c")]),  # no tag made: the code as written
        ("<p>x<scr\x00ipt>正文</scr\x00ipt>y</p>", [("paragraph", "x正文y")]),  # no script made: its text is the page's
        ("<pre>\x00\nx</pre>", [("code", "\ufffd\nx")]),  # the newline not the first after <pre>: kept
        ("<p>&am\x00p;</p>", [("paragraph", "&am\ufffdp;")]),  # no character reference made
    ],
    ids=["a tag", "a script", "a newline after pre", "a reference"],
)
def test_u_0000_makes_no_new_token(html: str, expected: list[tuple[Any, ...]]) -> None:
    found = cleaned(html)
    assert shape(found["blocks"]) == expected
    code = [block for block in found["blocks"] if block["type"] == "code"]
    assert [block["attrs"]["raw_code"] for block in code] == [block["text"] for block in code]


@pytest.mark.parametrize(
    ("html", "expected"),
    [
        # a link around an image: its text is still a link (R1-F05)
        ("<p>参见<a href='/manual'>手册<img src='/icon.png'></a></p>",
         [("paragraph", "参见", []), ("paragraph", "手册", [{"type": "link", "start": 0, "end": 2,
                                                          "href": "https://e.org/manual"}]), ("image", "", [])]),
        # a link around a heading and a paragraph (a card)
        ("<a href='/post'><h2>标题</h2><p>摘<code>要</code></p></a>",
         [("heading", "标题", [{"type": "link", "start": 0, "end": 2, "href": "https://e.org/post"}]),
          ("paragraph", "摘要", [{"type": "link", "start": 0, "end": 2, "href": "https://e.org/post"},
                                 {"type": "code", "start": 1, "end": 2}])]),
        # the body in an inline element with a mark, as the block found is no inline element: the mark on each of
        # its blocks
        ("<del><div><p>甲甲甲</p><p>乙乙乙</p></div></del><p>短</p>",
         [("paragraph", "甲甲甲", [{"type": "del", "start": 0, "end": 3}]),
          ("paragraph", "乙乙乙", [{"type": "del", "start": 0, "end": 3}])]),
        # a deletion across an image, in a link
        ("<p><a href='/a'><del>旧<img src=/i.png>价</del></a></p>",
         [("paragraph", "旧", [{"type": "link", "start": 0, "end": 1, "href": "https://e.org/a"},
                               {"type": "del", "start": 0, "end": 1}]), ("image", "", []),
          ("paragraph", "价", [{"type": "link", "start": 0, "end": 1, "href": "https://e.org/a"},
                               {"type": "del", "start": 0, "end": 1}])]),
        # marks of one range: the outer first, whichever it is (R1-F07); offsets in code points
        ("<p><a href='/a'><code>\U0001f600</code></a></p>",
         [("paragraph", "\U0001f600", [{"type": "link", "start": 0, "end": 1, "href": "https://e.org/a"},
                                         {"type": "code", "start": 0, "end": 1}])]),
        ("<p><code><a href='/a'>\U0001f600</a></code></p>",
         [("paragraph", "\U0001f600", [{"type": "code", "start": 0, "end": 1},
                                         {"type": "link", "start": 0, "end": 1, "href": "https://e.org/a"}])]),
        ("<p><sup><del>x</del></sup><del><sup>y</sup></del></p>",
         [("paragraph", "xy", [{"type": "sup", "start": 0, "end": 1}, {"type": "del", "start": 0, "end": 1},
                               {"type": "del", "start": 1, "end": 2}, {"type": "sup", "start": 1, "end": 2}])]),
    ],
)  # fmt: skip
def test_marks_hold_across_the_blocks_they_wrap_outer_first(html: str, expected: list[Any]) -> None:
    found = cleaned(html)["blocks"]
    assert [(b["type"], b["text"], b["attrs"].get("marks", [])) for b in found] == expected


@pytest.mark.parametrize(
    ("html", "mark"),
    [
        ("<a href='/x'><blockquote>\u00a0<p>引文</p></blockquote></a>",
         {"type": "link", "href": "https://e.org/x", "start": 0, "end": 2}),
        ("<del><blockquote>\u3000<p>引文</p></blockquote></del>", {"type": "del", "start": 0, "end": 2}),
    ],
    ids=["link, U+00A0", "deletion, U+3000"],
)  # fmt: skip
def test_a_mark_around_blocks_is_not_on_whitespace_alone(html: str, mark: dict[str, Any]) -> None:
    """A mark around a quote whose own text is whitespace alone is not on that text, as no mark is on whitespace alone
    (point 7); it is on the quote's paragraph (round 6's mutants)."""
    quote = first(html)
    assert (quote["type"], "marks" in quote["attrs"]) == ("quote", False)
    assert quote["children"][0]["attrs"]["marks"] == [mark]


def test_marks_around_code_hold_across_its_text_as_written() -> None:
    """A deletion or a link around a <pre>: on the code's whole text, in code points, the code as written (R2-F03)."""
    assert first("<del><pre>old_api()</pre></del>")["attrs"] == {
        "raw_code": "old_api()", "marks": [{"type": "del", "start": 0, "end": 9}],
    }  # fmt: skip
    raw = "  if \U0001f600:\n    f()"
    code = first(f"<a href='/x'><del><pre>{raw}</pre></del></a>")
    assert (code["type"], code["text"], code["attrs"]["raw_code"]) == ("code", raw, raw)
    assert code["attrs"]["marks"] == [
        {"type": "link", "href": "https://e.org/x", "start": 0, "end": 15}, {"type": "del", "start": 0, "end": 15},
    ]  # fmt: skip
    assert "marks" not in first("<del><pre></pre></del><p>x</p>")["attrs"]
    # nor one of whitespace alone (U+00A0, U+3000 too): no mark is on whitespace alone (R7-F02)
    for space in ("\u00a0", "\u3000", "  \n "):
        assert "marks" not in first(f"<a href='/x'><del><pre>{space}</pre></del></a><p>x</p>")["attrs"]


@pytest.mark.parametrize(
    "href",
    ["http://:80/x", "https://e.org:bad/x", "https://e.org:99999/x", "http:///x", "https://[::1/x",
     # of the page's own scheme, written with no host: not completed from the page's address (R2-F07)
     "https:///x", "https://", "https:", "https:x", "HTTPS:///x", "///x", "https:// /x", "https://a b/x",
     "https://%20/x"],
)  # fmt: skip
def test_a_link_to_no_host_or_port_is_no_link(href: str) -> None:
    """An http or https address needs a host of its own and a port that is a port (R1-F08)."""
    assert "marks" not in first(f"<p><a href='{href}'>t</a></p>")["attrs"]


@pytest.mark.parametrize(
    "href", ["https://a\u3000b/x", "https://a\u00a0b/x", "https://e.org\u2028/x", "https://a\x7fb/x"]
)
def test_a_host_with_any_space_or_control_character_is_no_host(href: str) -> None:
    """Whitespace of any kind, a control character: no host has one (R3-F04)."""
    assert "marks" not in first(f"<p><a href='{href}'>t</a></p>")["attrs"]


@pytest.mark.parametrize(
    ("href", "found"),
    [("https://a\tb/x", "https://ab/x"), ("https://e.org:8\n0/x", "https://e.org:80/x"),
     ("https://e.org/a\r\n  b", "https://e.org/a  b"), ("\x01 https://e.org/x \x02", "https://e.org/x")],
)  # fmt: skip
def test_tabs_and_newlines_in_an_address_are_none_of_it(href: str, found: str) -> None:
    """As a browser reads an address (WHATWG URL): its tabs and newlines removed, C0 controls and spaces around it
    stripped; then it is checked, and kept as so read (R3-F04)."""
    assert first(f"<p><a href='{href}'>t</a></p>")["attrs"]["marks"][0]["href"] == found


@pytest.mark.parametrize(
    ("base", "href", "found"),
    [
        ("", "images//cover.png", "https://e.org/post/images//cover.png"),
        ("<base href='https://e.org/a//b/c'>", "d", "https://e.org/a//b/d"),
        ("<base href='https://e.org/a//b/c'>", "../x", "https://e.org/a//x"),
        ("<base href='HTTPS://CDN.e.org/B/'>", "c", "HTTPS://CDN.e.org/B/c"),
        ("", "#part", "https://e.org/post/1#part"),
        ("", "https://e.org/a/./b/../c", "https://e.org/a/c"),
        ("<base href='https://cdn.e.org'>", "c", "https://cdn.e.org/c"),
    ],
)
def test_an_address_resolves_as_rfc_3986_says_empty_segments_kept(base: str, href: str, found: str) -> None:
    """RFC 3986 section 5.2: empty path segments are kept (urljoin drops them), dot segments removed (R3-F05)."""
    assert first(f"{base}<p><a href='{href}'>t</a></p>")["attrs"]["marks"][0]["href"] == found
    assert first(f"{base}<img src='{href}.png'>")["attrs"]["src"] == f"{found}.png"


@pytest.mark.parametrize("href", ["https:/.//cdn.example/x", "https:/a/..//cdn.example/x", "http:/.//cdn.example/x"])
def test_an_address_whose_path_alone_would_make_a_host_is_none(href: str) -> None:
    """An address with a scheme and no host of its own gets none from its path: with its dot segments removed, its
    path would begin with //, read again as a host (R4-F05). Not a link, an image's next address, or the page's base."""
    assert "marks" not in first(f"<p><a href='{href}'>t</a></p>")["attrs"]
    assert first(f"<img data-src='{href}.png' src='/a.png'>")["attrs"]["src"] == "https://e.org/a.png"
    assert (
        first(f"<base href='{href}/'><p><a href='y'>t</a></p>")["attrs"]["marks"][0]["href"] == "https://e.org/post/y"
    )


@pytest.mark.parametrize("host", ["bad|host", "a^b", "a<b", "a>b", "a\\b", "a[b", "a]b"])
def test_a_host_with_a_character_no_host_has_is_none(host: str) -> None:
    """The characters no host may hold (WHATWG's forbidden host code points, links.FORBIDDEN_HOST): no link, the next
    address of an image, no base (R5-F04)."""
    href = f"https://{host}/x"
    assert "marks" not in first(f'<p><a href="{href}">t</a></p>')["attrs"]
    assert first(f"<img data-src=\"{href}.png\" src='/a.png'>")["attrs"]["src"] == "https://e.org/a.png"
    found = first(f"<base href=\"{href}/\"><p><a href='y'>t</a></p>")
    assert found["attrs"]["marks"][0]["href"] == "https://e.org/post/y"


def test_http_addresses_are_kept_as_https_ones_are() -> None:
    """Links, images and the base: http as https (ADR-056 points 7 and 9), on an http page too (R8-F04)."""
    page = "http://e.org/post/1"
    found = extracting.extract(
        "<p><a href='x'>t</a><a href='http://o.org/y'>u</a></p><img src='i.png'><img data-src='http://c.org/j.png'>",
        page,
    )["blocks"]
    assert [m["href"] for m in found[0]["attrs"]["marks"]] == ["http://e.org/post/x", "http://o.org/y"]
    assert [b["attrs"]["src"] for b in found[1:]] == ["http://e.org/post/i.png", "http://c.org/j.png"]
    based = extracting.extract("<base href='http://cdn.e.org/a/'><p><a href='x'>t</a></p><img src='i.png'>", URL)
    assert based["blocks"][0]["attrs"]["marks"][0]["href"] == "http://cdn.e.org/a/x"
    assert based["blocks"][1]["attrs"]["src"] == "http://cdn.e.org/a/i.png"


def test_an_ipv6_host_in_brackets_is_one() -> None:
    assert first("<p><a href='https://[2001:db8::1]:8080/x'>t</a></p>")["attrs"]["marks"][0]["href"] == (
        "https://[2001:db8::1]:8080/x"
    )


@pytest.mark.parametrize("host", ["[v1.example]", "[fe80::1%25eth0]", "[fe80::1%bad space]"])
def test_brackets_hold_an_ipv6_address_with_no_zone_or_no_host(host: str) -> None:
    """In brackets, an IPv6 address alone (as links.reached_host takes it): an IPvFuture, an address with a zone is no
    host: no link, the next address of an image, no base (R6-F02)."""
    href = f"https://{host}/x"
    assert "marks" not in first(f'<p><a href="{href}">t</a></p>')["attrs"]
    assert first(f"<img data-src=\"{href}.png\" src='/a.png'>")["attrs"]["src"] == "https://e.org/a.png"
    found = first(f"<base href=\"{href}/\"><p><a href='y'>t</a></p>")
    assert found["attrs"]["marks"][0]["href"] == "https://e.org/post/y"


@pytest.mark.parametrize("holder", ["template", "noscript", "svg", "math"])
def test_a_base_that_is_not_the_page_s_is_none(holder: str) -> None:
    """The page's base is its first <base> with an address that is in the page: not in a template (no part of the
    document), a noscript (text, as a browser running scripts reads it), svg or math (no HTML element) (R4-F07)."""
    fake = f"<{holder}><base href='https://unused.example/'></{holder}>"
    found = first(f"{fake}<base href='https://cdn.example/'><p><a href='x'>t</a></p>")
    assert found["attrs"]["marks"][0]["href"] == "https://cdn.example/x"
    assert first(f"{fake}<p><a href='x'>t</a></p>")["attrs"]["marks"][0]["href"] == "https://e.org/post/x"


def test_cdata_is_text_in_xhtml_only() -> None:
    """In XHTML (XML), a CDATA section is text: code in one is read as written; in HTML it is a comment (R4-F08)."""
    html = "<pre><![CDATA[if (a < b) f();]]></pre><p>正<![CDATA[文]]><!-- 注释 --></p>"
    found = extracting.extract(html, URL, xhtml=True)["blocks"]
    assert [(b["type"], b["text"]) for b in found] == [("code", "if (a < b) f();"), ("paragraph", "正文")]
    assert found[0]["attrs"]["raw_code"] == "if (a < b) f();"
    assert "if (a" not in json.dumps(extracting.extract(html, URL), ensure_ascii=False)
    # a <pre>'s first newline, which only the HTML parser drops, is a blank line before the code in XML: no code's
    # either way (ADR-068 point 1)
    assert extracting.extract("<pre>\nx</pre>", URL, xhtml=True)["blocks"][0]["attrs"]["raw_code"] == "x"
    assert extracting.extract("<pre>\nx</pre>", URL)["blocks"][0]["attrs"]["raw_code"] == "x"


@pytest.mark.parametrize("blank", ["", " ", "\t\n", "\x01 "])
def test_a_blank_address_is_none_not_the_page(blank: str) -> None:
    """Nothing left once read (tabs and newlines removed, the ends stripped): no address, not the page itself; a lazy
    image's empty placeholder gives way to its src."""
    assert first(f"<img data-src='{blank}' src='/a.png'>")["attrs"]["src"] == "https://e.org/a.png"
    assert "marks" not in first(f"<p><a href='{blank}'>t</a></p>")["attrs"]


def test_an_image_address_with_no_host_of_its_own_gives_way_to_the_next() -> None:
    found = first("<img data-src='https:///lazy.png' data-original='//' src='https://cdn.e.org/a.png'>")
    assert found["attrs"]["src"] == "https://cdn.e.org/a.png"


def test_links_resolve_against_the_page_s_base_and_a_long_address_is_not_kept() -> None:
    marks = first("<base href='https://cdn.e.org/b/'><p><a href=c>c</a></p>")["attrs"]["marks"]
    assert marks[0]["href"] == "https://cdn.e.org/b/c"
    at_bound = "https://e.org/" + "x" * (URL_MAX - len("https://e.org/"))
    assert first(f"<p><a href='{at_bound}'>c</a></p>")["attrs"]["marks"][0]["href"] == at_bound
    long = "https://e.org/" + "x" * URL_MAX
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
        # an inline element with no mark around an image parts no text: what is before and after the image runs on
        # with the text around it (R7-F03)
        ("<div>text <span>in <img src=/i.png> it</span> after</div>",
         [("paragraph", "text in"), ("image", ""), ("paragraph", "it after")]),
    ],
)  # fmt: skip
def test_blocks_follow_the_page_s_structure(html: str, expected: list[Any]) -> None:
    assert blocks(html) == expected


@pytest.mark.parametrize(("tag", "level"), [("h1", 1), ("h2", 2), ("h4", 4), ("h6", 6)])
def test_a_heading_keeps_its_level_and_marks(tag: str, level: int) -> None:
    heading = first(f"<{tag}>Use <code>f()</code></{tag}>")
    assert (heading["type"], heading["text"]) == ("heading", "Use f()")
    assert heading["attrs"] == {"level": level, "marks": [{"type": "code", "start": 4, "end": 7}]}


ONE_ITEM = [("list", "", [("list_item", "a")])]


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
        # an item in an inline element with no mark is the list's own, as one straight in it (R8-F02)
        ("<ol><li>甲</li><span><li>乙</li></span><li>丙</li></ol>",
         [("list", "", [("list_item", "甲"), ("list_item", "乙"), ("list_item", "丙")])], {"ordered": True}),
        ("<ol><span><li>甲</li></span><li>乙</li></ol>", [("list", "", [("list_item", "甲"), ("list_item", "乙")])],
         {"ordered": True}),
        ("<ul><li>甲</li><span>注<li>乙</li></span></ul>",
         [("list", "", [("list_item", "甲", [("paragraph", "注")]), ("list_item", "乙")])], {"ordered": False}),
        # one with no item in it is text as any is: no paragraph of its own, a <br> a line break
        ("<ul><li>甲</li>注<del>删</del>后<br>尾</ul>",
         [("list", "", [("list_item", "甲", [("paragraph", "注删后\n尾")])])], {"ordered": False}),
        ("<ul><a href='/1'><li>一</li></a><a href='/2'><li>二</li></a></ul>",
         [("list", "", [("list_item", "一"), ("list_item", "二")])], {"ordered": False}),
        # a custom element is a container: what is in it belongs to the item before it
        ("<ol><li>甲</li><my-li><li>乙</li></my-li></ol>",
         [("list", "", [("list_item", "甲", [("list_item", "乙")])])], {"ordered": True}),
        ("<ul> </ul><p>x</p>", [("paragraph", "x")], None),
        ("<ul><li>a<li>b</li>c</ul>", [("list", "", [("list_item", "a"), ("list_item", "b", [("paragraph", "c")])])],
         {"ordered": False}),
        ("<ol start=-2><li>a</ol>", [("list", "", [("list_item", "a")])], {"ordered": True, "start": -2}),
        ("<ul start=2><li>a</ul>", [("list", "", [("list_item", "a")])], {"ordered": False}),
        ("<ol start='٣'><li>a</ol>", [("list", "", [("list_item", "a")])], {"ordered": True}),  # no ASCII digit
        # any number a 32-bit integer holds, leading zeros or not (R1-F11)
        ("<ol start=1000000000><li>a</ol>", ONE_ITEM, {"ordered": True, "start": 10**9}),
        ("<ol start=2147483647><li>a</ol>", ONE_ITEM, {"ordered": True, "start": 2**31 - 1}),
        ("<ol start=-2147483648><li>a</ol>", ONE_ITEM, {"ordered": True, "start": -(2**31)}),
        ("<ol start=007><li>a</ol>", ONE_ITEM, {"ordered": True, "start": 7}),
        ("<ol start=" + "0" * 50 + "12><li>a</ol>", ONE_ITEM, {"ordered": True, "start": 12}),
        ("<ol start=2147483648><li>a</ol>", ONE_ITEM, {"ordered": True}),
        ("<ol start=" + "9" * 5000 + "><li>a</ol>", ONE_ITEM, {"ordered": True}),
    ],
)  # fmt: skip
def test_lists_keep_their_items_and_what_pages_put_between_them(
    html: str, expected: list[Any], attrs: dict[str, Any] | None
) -> None:
    found = cleaned(html)["blocks"]
    assert shape(found) == expected
    if attrs is not None:
        assert found[0]["attrs"] == attrs


def test_an_item_in_a_marked_element_is_the_list_s_own_with_its_mark() -> None:
    """An item in an inline element with a mark is one of the list's own, the mark on it; what is in the element but
    not in an item is read as a container's, its mark on each block, and goes to the item before it (R8-F02)."""
    found = cleaned("<ul><li>甲</li>注<del>删<li>乙</li>尾</del>后<a href='/1'><li>一</li></a></ul>")["blocks"]
    assert shape(found) == [("list", "", [
        ("list_item", "甲", [("paragraph", "注"), ("paragraph", "删")]),
        ("list_item", "乙", [("paragraph", "尾"), ("paragraph", "后")]),
        ("list_item", "一"),
    ])]  # fmt: skip
    marks = [b["attrs"].get("marks") for b in canonical.walk(found)]
    deleted, linked = (
        [{"type": "del", "start": 0, "end": 1}],
        [{"type": "link", "href": "https://e.org/1", "start": 0, "end": 1}],
    )
    assert marks == [None, None, None, deleted, deleted, deleted, None, linked]


def test_what_is_not_in_an_item_in_a_marked_element_keeps_where_it_was() -> None:
    """Read as a container's, it is where the page has it: in the marked element, each of several its own, one in
    another too; what follows them is the list's (closing check C-F04)."""
    found = cleaned("<ul><li>甲</li><del>删<li>乙</li>尾</del>后<del>二<sub>下<li>丙</li>标</sub>完</del></ul>")
    where = [(b["text"], b["origin"]["locator"], [m["type"] for m in b["attrs"].get("marks", [])])
             for b in canonical.walk(found["blocks"]) if b["type"] == "paragraph"]  # fmt: skip
    assert where == [
        ("删", "ul > del:nth-of-type(1)", ["del"]), ("尾", "ul > del:nth-of-type(1)", ["del"]), ("后", "ul", []),
        ("二", "ul > del:nth-of-type(2)", ["del"]), ("下", "ul > del:nth-of-type(2) > sub", ["del", "sub"]),
        ("标", "ul > del:nth-of-type(2) > sub", ["del", "sub"]), ("完", "ul > del:nth-of-type(2)", ["del"]),
    ]  # fmt: skip


@pytest.mark.parametrize(
    ("html", "raw", "language"),
    [
        ("<pre>\n  a &lt; b\n\n</pre>", "  a < b", None),  # blank lines before it, space after it: no code's
        ("<pre><code>\nx</code></pre>", "x", None),
        ("<pre class='lang-Rust'>a<br>b<!-- c --><span> d</span></pre>", "a\nb d", "rust"),
        ("<pre class='x language-ts'><code class='language-js'>t</code></pre>", "t", "ts"),
        ("<pre><code class='language-c++'>c 关注我们</code></pre>", "c 关注我们", "c++"),
        ("<pre><code class='language-a_b'>t</code></pre>", "t", None),
        # nothing in a <pre> is cleaned away but what holds none of the page's content (R1-F04), and since ADR-068
        # point 1 the decoration in it (a button)
        ("<pre>if <span class='ad'>not </span>ready:</pre>", "if not ready:", None),
        ("<pre>a<span aria-hidden='true'> // b</span><button>c</button><img src=/i.png width=1>d</pre>", "a // bd",
         None),
        ("<pre>a<script>x()</script><style>p{}</style>b</pre>", "ab", None),
        # one newline, as written (LF, CRLF or CR), right after <pre> and only there (R1-F10); since ADR-068 point 1
        # every line end is a line feed, and blank lines before the code and space after it are no code's
        ("<pre>\r\n  code\r\n</pre>", "  code", None),
        ("<pre>\rcode</pre>", "code", None),
        ("<pre>\n\ncode</pre>", "code", None),
        ("<pre>a\r\n\r\n  b\rc</pre>", "a\n\n  b\nc", None),
        ("<pre><button>copy</button>\ncode</pre>", "code", None),
        ("<pre><!-- c -->\ncode</pre>", "code", None),
        # what is dropped first in a <pre>: the newline after it is the code's (R2-F11), a blank line before it
        ("<pre><script>x()</script>\ncode</pre>", "code", None),
        ("<pre><style>p{}</style>\r\ncode</pre>", "code", None),
        ("<pre><template>t</template>\rcode</pre>", "code", None),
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
        # each lazy-loading attribute, in its order (R1-F13)
        ("<img data-lazy-src='/l.png' data-actualsrc='/a.png' src='/s.png'>", "https://e.org/l.png"),
        ("<img data-actualsrc='/a.png' src='/s.png'>", "https://e.org/a.png"),
        # an address of no host or port is passed over for the next (R1-F08)
        ("<img data-src='http://:80/img' src='/real.png'>", "https://e.org/real.png"),
        ("<img data-src='https://img.example:bad/image' src='/real.png'>", "https://e.org/real.png"),
        # srcset's first candidate whole, commas in its address kept (R1-F09)
        ("<img srcset='/cdn-cgi/image/width=400,quality=80/photo.jpg 1x, /large.jpg 2x'>",
         "https://e.org/cdn-cgi/image/width=400,quality=80/photo.jpg"),
        ("<img data-srcset=' , /a.png?x=1,2 480w,/b.png 800w'>", "https://e.org/a.png?x=1,2"),
        ("<img srcset='/c.png,, /d.png 2x'>", "https://e.org/c.png"),
    ],
)  # fmt: skip
def test_an_image_is_where_the_page_loads_it_from(html: str, src: str | None) -> None:
    block = first(html)
    assert block["type"] == "image"
    assert block["attrs"].get("src") == src
    assert block["attrs"]["image_state"] == "missing" and block["attrs"]["artifact_id"] is None


LAZY = ["data-src", "data-original", "data-lazy-src", "data-actualsrc", "src"]  # ADR-056 point 9, in its order


def test_an_image_s_address_is_the_first_of_its_attributes() -> None:
    """Each one, the ones before it left out one by one (R1-F13)."""
    for n, name in enumerate(LAZY):
        given = " ".join(f"{other}='/{other}.png'" for other in LAZY[n:])
        assert first(f"<img {given} srcset='/set.png 1x'>")["attrs"]["src"] == f"https://e.org/{name}.png"
    assert first("<img srcset='/set.png 1x'>")["attrs"]["src"] == "https://e.org/set.png"


@pytest.mark.parametrize(
    ("html", "expected"),
    [
        ("<h2>步骤<img src='/diagram.png' alt='流程图'></h2>", [("heading", "步骤", 2), ("image", "", "流程图")]),
        ("<h3><img src='/a.png' alt='图'></h3>", [("image", "", "图")]),
        ("<h3>前<img src='/a.png' alt=''>后</h3>", [("heading", "前", 3), ("image", "", ""), ("heading", "后", 3)]),
        # what holds no image in a heading is its text, a container's too
        ("<h2><div>标题</div><img src='/a.png' alt='图'></h2>", [("heading", "标题", 2), ("image", "", "图")]),
        ("<h2><span>标题</span><div>副标题</div></h2>", [("heading", "标题副标题", 2)]),
        # an element with no mark around the image (a span, a container) parts none of the text around it (R7-F03)
        ("<h1>如何<span>使用<img src='/i' alt='图'>新的</span>接口</h1>",
         [("heading", "如何使用", 1), ("image", "", "图"), ("heading", "新的接口", 1)]),
        ("<h1>如何<div>使用<img src='/i' alt='图'>新的</div>接口</h1>",
         [("heading", "如何使用", 1), ("image", "", "图"), ("heading", "新的接口", 1)]),
        ("<p>如何<span>使用<img src='/i' alt='图'>新的</span>接口</p>",
         [("paragraph", "如何使用", None), ("image", "", "图"), ("paragraph", "新的接口", None)]),
        # one with a mark is read as a container: its mark on each block in it
        ("<h1>如何<del>使用<img src='/i' alt='图'>新的</del>接口</h1>",
         [("heading", "如何", 1), ("heading", "使用", 1), ("image", "", "图"), ("heading", "新的", 1),
          ("heading", "接口", 1)]),
    ],
)  # fmt: skip
def test_an_image_in_a_heading_is_an_image_the_heading_s_text_around_it(html: str, expected: list[Any]) -> None:
    """A heading that holds an image is read as a paragraph that holds one is: its text before and after the image
    are headings of its level (R2-F04)."""
    found = cleaned(html)["blocks"]
    assert [(b["type"], b["text"], b["attrs"].get("level", b["attrs"].get("alt"))) for b in found] == expected
    if found[0]["type"] == "heading":  # with no <title>, the page's is its first heading's text, whole
        assert cleaned(html)["title"] == found[0]["text"]


def test_what_a_block_in_a_heading_holds_is_not_the_heading_s() -> None:
    assert blocks("<h2>引<blockquote><p>原话</p></blockquote></h2>") == [
        ("heading", "引"), ("quote", "", [("paragraph", "原话")]),
    ]  # fmt: skip
    assert blocks("<h2>清单<ul><li><p>一</p></li></ul></h2>") == [
        ("heading", "清单"), ("list", "", [("list_item", "", [("paragraph", "一")])]),
    ]  # fmt: skip
    # the body found in a heading, through a wrapper: the heading is read whole (R3-F06)
    assert blocks("<h2>引<div><blockquote><p>原话</p></blockquote></div>结</h2>") == [
        ("heading", "引"), ("quote", "", [("paragraph", "原话")]), ("heading", "结"),
    ]  # fmt: skip
    assert blocks("<h3>前<span><ul><li><p>一项</p></li></ul></span>后</h3>") == [
        ("heading", "前"), ("list", "", [("list_item", "", [("paragraph", "一项")])]), ("heading", "后"),
    ]  # fmt: skip


def test_a_heading_s_marks_stay_on_its_text_beside_an_image() -> None:
    found = cleaned("<h2><code>x</code> 与 y<img src='/a.png'></h2>")["blocks"]
    assert found[0]["attrs"] == {"level": 2, "marks": [{"type": "code", "start": 0, "end": 1}]}


def test_a_caption_that_holds_code_is_read_where_it_is_not_as_a_caption() -> None:
    """A figcaption with a block in it (code, a list, a quote, a paragraph…) is no caption: its blocks are read in
    place, the code as written, nothing twice (R2-F05, R4-F06)."""
    found = cleaned("<figure><img src='/a'><figcaption>清单 1<pre>if x:\n    f()</pre></figcaption></figure>")
    assert shape(found["blocks"]) == [("image", ""), ("paragraph", "清单 1"), ("code", "if x:\n    f()")]
    assert "caption" not in found["blocks"][0]["attrs"]
    assert found["blocks"][2]["attrs"]["raw_code"] == "if x:\n    f()"
    plain = cleaned("<figure><img src='/a'><figcaption><p>图 <b>3</b></p></figcaption></figure>")
    assert [(b["type"], b["text"], b["attrs"].get("caption")) for b in plain["blocks"]] == [
        ("image", "", None), ("paragraph", "图 3", None),
    ]  # fmt: skip
    # a custom element is a container outside a heading, with text alone too (closing check C-F01)
    custom = cleaned("<figure><img src='/a'><figcaption>图 3<my-note>见附录</my-note></figcaption></figure>")
    assert [(b["type"], b["text"], b["attrs"].get("caption")) for b in custom["blocks"]] == [
        ("image", "", None), ("paragraph", "图 3", None), ("paragraph", "见附录", None),
    ]  # fmt: skip


def test_a_caption_with_marks_is_read_where_it_is_not_flattened() -> None:
    """A superscript, a link… change what a caption says: one with a mark is no image's caption, but a paragraph where
    it is, its marks kept; with no image, the same (R4-F03)."""
    found = cleaned(
        "<figure><img src='/i'><figcaption>10<sup>9</sup> 次，<a href='/doc'>来源</a></figcaption></figure>"
    )
    assert [(b["type"], b["text"], b["attrs"].get("caption")) for b in found["blocks"]] == [
        ("image", "", None), ("paragraph", "109 次，来源", None),
    ]  # fmt: skip
    assert found["blocks"][1]["attrs"]["marks"] == [
        {"type": "sup", "start": 2, "end": 3}, {"type": "link", "href": "https://e.org/doc", "start": 6, "end": 8},
    ]  # fmt: skip
    alone = first("<figure><figcaption>10<sup>9</sup> 次</figcaption></figure>")
    assert (alone["text"], alone["attrs"]["marks"]) == ("109 次", [{"type": "sup", "start": 2, "end": 3}])
    # a link around the figure is a mark on its caption's text too
    linked = cleaned("<a href='/p'><figure><img src='/i'><figcaption>标题</figcaption></figure></a>")["blocks"]
    assert [(b["type"], b["text"], b["attrs"].get("caption")) for b in linked] == [
        ("image", "", None), ("paragraph", "标题", None),
    ]  # fmt: skip
    assert linked[1]["attrs"]["marks"] == [{"type": "link", "href": "https://e.org/p", "start": 0, "end": 2}]
    # what is no mark (an element of no kind) leaves the caption the image's
    assert first("<figure><img src='/i'><figcaption>图 <b>1</b></figcaption></figure>")["attrs"]["caption"] == "图 1"
    # a link is one as the page writes it, its address not resolved to tell (R5-F03): one to no address is no mark
    # once its block is made
    found = cleaned("<figure><img src='/i'><figcaption>图 <a href='javascript:x'>见</a></figcaption></figure>")
    assert [(b["type"], b["text"], b["attrs"]) for b in found["blocks"]][1] == ("paragraph", "图 见", {})
    # a link with no text, or U+00A0 alone, puts no mark on the caption's text: it is the image's (R6-F04, R6-F03)
    for empty in ("", "\u00a0"):
        html = f"<figure><img src='/i'><figcaption>图<a href='/ref'>{empty}</a>注</figcaption></figure>"
        assert first(html)["attrs"]["caption"] == f"图{empty}注"


@pytest.mark.parametrize(
    ("html", "marks"),
    [
        ("<figure><a href='/more'><img src='/photo'><figcaption>标题</figcaption></a></figure>",
         [{"type": "link", "href": "https://e.org/more", "start": 0, "end": 2}]),
        ("<figure><del><img src='/photo'><figcaption>标题</figcaption></del></figure>",
         [{"type": "del", "start": 0, "end": 2}]),
        ("<figure><del><div><a href='/m'><img src='/p'><figcaption>标题</figcaption></a></div></del></figure>",
         [{"type": "del", "start": 0, "end": 2}, {"type": "link", "href": "https://e.org/m", "start": 0, "end": 2}]),
    ],
    ids=["link", "del", "both, through a container"],
)  # fmt: skip
def test_a_caption_inside_a_mark_in_its_figure_is_read_where_it_is(html: str, marks: list[dict[str, Any]]) -> None:
    """A link or a deletion between the figure and its caption is a mark on the caption's text: read where it is, as a
    paragraph with those marks, the outer first; not the image's plain caption (R5-F02)."""
    found = cleaned(html)["blocks"]
    assert [(b["type"], b["text"], b["attrs"].get("caption")) for b in found] == [
        ("image", "", None), ("paragraph", "标题", None),
    ]  # fmt: skip
    assert found[1]["attrs"]["marks"] == marks


def test_a_caption_is_read_once_not_again_from_a_caption_or_code_around_it() -> None:
    """A figcaption in another is read with it, once, in order; one in code is the code's, as written, not the image's
    caption (R4-F06); one in a heading is the heading's (R6-F05)."""
    nested = cleaned("<figure><img src='/i'><figcaption>甲<figcaption>乙</figcaption>丙</figcaption></figure>")
    assert [(b["type"], b["text"], b["attrs"].get("caption")) for b in nested["blocks"]] == [
        ("image", "", None), ("paragraph", "甲", None), ("paragraph", "乙", None), ("paragraph", "丙", None),
    ]  # fmt: skip
    code = cleaned(
        "<figure><img src='/i'><pre>f(<figcaption>arg</figcaption>)</pre><figcaption>示例</figcaption></figure>"
    )
    assert [(b["type"], b["text"], b["attrs"].get("caption")) for b in code["blocks"]] == [
        ("image", "", "示例"), ("code", "f(arg)", None),
    ]  # fmt: skip
    # one in a heading, through an inline element too, is the heading's text, as a container in it is (R6-F05)
    for html in (
        "<h2>标题<span><figcaption>图注</figcaption></span></h2>",
        "<h2>标题<figcaption>图注</figcaption></h2>",
    ):
        assert [
            (b["type"], b["text"], b["attrs"].get("caption"))
            for b in cleaned(f"<figure><img src='/a'>{html}</figure>")["blocks"]
        ] == [("image", "", None), ("heading", "标题图注", None)]


def test_an_image_s_alt_is_collapsed() -> None:
    assert first("<img src=/a.png alt=' an \n alt '>")["attrs"]["alt"] == "an alt"


@pytest.mark.parametrize(
    "html",
    [
        "<figure><img src='/a.png'><figure><img src='/b.png'><figcaption>B</figcaption></figure>"
        "<figcaption>A</figcaption></figure>",
        "<figure><figure><img src='/b.png'><figcaption>B</figcaption></figure><img src='/a.png'>"
        "<figcaption>A</figcaption></figure>",
    ],
    ids=["outer image first", "inner figure first"],
)
def test_a_figure_s_caption_is_its_own_image_s_not_an_inner_figure_s(html: str) -> None:
    """Each caption goes to the first image of the figure it is in, once (R3-F07)."""
    found = cleaned(html)["blocks"]
    assert sorted((b["attrs"]["src"], b["attrs"].get("caption")) for b in found) == [
        ("https://e.org/a.png", "A"), ("https://e.org/b.png", "B"),
    ]  # fmt: skip


def test_a_caption_keeps_its_line_breaks_and_with_no_image_to_take_it_its_place() -> None:
    """A caption is read as text is (a <br> a line break); one no image block takes is a paragraph where it is, its
    marks kept (R3-F08)."""
    assert first("<figure><img src='/a.png'><figcaption>10<br>20</figcaption></figure>")["attrs"]["caption"] == "10\n20"
    assert blocks("<figure><figcaption>示例</figcaption><pre>命令<img src='/x.png'></pre></figure>") == [
        ("paragraph", "示例"), ("code", "命令"),
    ]  # fmt: skip
    found = cleaned("<figure><pre>x<img src=/a.png></pre><figcaption>清单 <code>3</code></figcaption></figure>")
    assert found["blocks"][1]["attrs"]["marks"] == [{"type": "code", "start": 3, "end": 4}]


def test_a_figure_s_caption_is_its_first_image_s() -> None:
    found = cleaned("<figure><div><img src=/a.png><img src=/b.png></div><figcaption>图 <b>1</b></figcaption></figure>")
    assert [b["attrs"].get("caption") for b in found["blocks"]] == ["图 1", None]
    two = first("<figure><img src=/a.png><figcaption>甲</figcaption><figcaption>乙</figcaption></figure>")
    assert two["attrs"]["caption"] == "甲 乙"  # its captions, one after the other, apart
    assert blocks("<figure><pre>x</pre><figcaption>清单 1</figcaption></figure>") == [
        ("code", "x"), ("paragraph", "清单 1"),
    ]  # fmt: skip
    assert blocks("<figure><figcaption>清单 2</figcaption><pre>y</pre></figure>") == [
        ("paragraph", "清单 2"), ("code", "y"),
    ]  # fmt: skip
    assert blocks("<figure><h4><img src=/a.png></h4><figcaption>图 2</figcaption></figure>") == [
        ("image", ""),
    ]  # fmt: skip
    # an image no image block takes (one in code, kept as written): the caption is a paragraph of its own
    assert blocks("<figure><pre>x<img src=/a.png></pre><figcaption>清单 3</figcaption></figure>") == [
        ("code", "x"), ("paragraph", "清单 3"),
    ]  # fmt: skip


@pytest.mark.parametrize(
    ("text", "folded"),
    [("扫码关注，领取资料", True), ("点击上方蓝字关注", True), ("欢迎关注" + "长" * (PROMO_MAX - 4), True),
     ("欢迎关注" + "长" * (PROMO_MAX - 3), False), ("关注点在召回率", False)],
)  # fmt: skip
def test_a_short_call_to_follow_is_folded_not_dropped(text: str, folded: bool) -> None:
    found = cleaned(f"<p>{text}</p>")
    assert (found["blocks"][0]["text"], bool(found["blocks"][0]["attrs"].get("folded"))) == (text, folded)
    assert found["report"]["folded"] == (["b_1"] if folded else [])
    if text.startswith("欢迎关注"):  # at the bound: a space before a line break is not shown, so not counted (R7-F05)
        lines = cleaned(f"<p>{text[:-2]} <br>{text[-1]}</p>")["blocks"][0]
        assert (lines["text"], bool(lines["attrs"].get("folded"))) == (f"{text[:-2]}\n{text[-1]}", folded)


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
    ("html", "locator"),
    [
        ("<my-card.v1><p>正文</p></my-card.v1>", "my-card\\.v1 > p"),
        ("<x:y><p>正文</p></x:y>", "x\\:y > p"),
        ("<a'b><p>正文</p></a'b>", "a\\'b > p"),
        ("<x-卡片><p>正文</p></x-卡片>", "x-卡片 > p"),
        ("<a\x01b><p>正文</p></a\x01b>", "a\\1 b > p"),
        ("<h_1-2><p>正文</p></h_1-2>", "h_1-2 > p"),
    ],
)  # fmt: skip
def test_a_tag_name_in_a_locator_is_written_as_a_css_identifier(html: str, locator: str) -> None:
    """A tag name, as html.parser reads it, holds characters CSS reads otherwise (`.` a class, `:` a pseudo-class):
    escaped as CSSOM serializes an identifier, so the selector names the element (R7-F04)."""
    assert first(html)["origin"]["locator"] == locator


@pytest.mark.parametrize(
    ("html", "title"),
    [
        ("<title> A \n B </title><h1>H</h1>", "A B"),
        ("<svg><title>icon</title></svg><h2>Heading</h2><h1>Later</h1>", "Heading"),
        ("<blockquote><p>q</p><h3>Quoted</h3></blockquote><h2>Own</h2>", "Quoted"),  # first in document order
        ("<p>no heading</p>", URL),
        ("<title>" + "t" * 600 + "</title>", "t" * TITLE_MAX),
    ],
)  # fmt: skip
def test_the_title_is_the_page_s_then_its_first_heading_then_its_address(html: str, title: str) -> None:
    assert cleaned(html)["title"] == title


@pytest.mark.parametrize(
    ("head", "language", "author", "published"),
    [
        ("<html lang='zh-Hans-CN'><meta name=author content=' 作者 '>", "zh-Hans-CN", "作者", None),
        ("<html lang='not a tag'><meta name=author content=''>", "", None, None),
        ("<meta name=author content='" + "a" * 300 + "'>", "", "a" * AUTHOR_MAX, None),
        ("<meta property='article:published_time' content='2026-02-30T00:00:00Z'>", "", None, None),
        ("<meta property='article:published_time' content='2026-12-01'>", "", None, None),
        ("<meta property='article:published_time' content='2026-12-01T08:00:00+08:00'>", "", None,
         "2026-12-01T08:00:00+08:00"),
        # ADR-054's check: a leap second there was is kept, one there was not is no time
        ("<meta property='article:published_time' content='2016-12-31T23:59:60Z'>", "", None, "2016-12-31T23:59:60Z"),
        ("<meta property='article:published_time' content='2026-12-01T23:59:60Z'>", "", None, None),
        ("<meta property='article:published_time' content='2026-12-01T08:00:00+08:60'>", "", None, None),
    ],
)  # fmt: skip
def test_language_author_and_publication_time_are_kept_only_when_well_formed(
    head: str, language: str, author: str | None, published: str | None
) -> None:
    found = cleaned(head + "<p>x</p>")
    assert (found["language"], found["author"], found["published_at"]) == (language, author, published)


def limited(html: str) -> None:
    with pytest.raises(Invalid) as caught:
        extracting.extract(html, URL)
    assert caught.value.code == "AST_LIMIT_EXCEEDED"


def test_a_page_nested_past_its_bound_is_refused_not_cut_short() -> None:
    depth = DOM_DEPTH
    assert shown(cleaned("<div>" * (depth - 1) + "<p>deep</p>")) == "deep"
    limited("<div>" * depth + "<p>deep</p>")


@pytest.mark.parametrize(
    ("html", "kind"),
    [("<p>x" * (DOM_DEPTH + 1), "paragraph"), ("<ul>" + "<li>x" * (DOM_DEPTH + 1) + "</ul>", "list_item"),
     ("<dl>" + "<dd>x" * (DOM_DEPTH + 1) + "</dl>", "paragraph")],
    ids=["paragraphs", "items", "definitions"],
)  # fmt: skip
def test_the_nesting_bound_is_on_the_page_as_a_browser_builds_it(html: str, kind: str) -> None:
    """Elements whose end tags are left out (html.parser nests them) are siblings once repaired: the bound is checked
    after that, not on html.parser's tree (R2-F10)."""
    found = [block for block in canonical.walk(cleaned(html)["blocks"]) if block["type"] == kind]
    assert len(found) == DOM_DEPTH + 1


def test_lists_nested_straight_in_lists_to_the_page_s_bound_are_read_not_crashed() -> None:
    # closing check C-F03: a list straight in a list costs the call stack no more than an element does: empty, there
    # is nothing; with text at the bottom, the AST's depth refuses it
    assert extracting.extract("<ul>" * DOM_DEPTH, URL)["blocks"] == []
    limited("<ul>" * DOM_DEPTH + "x")
    limited("<ul><li>a</li>" * (DOM_DEPTH - 1) + "<ul>x")  # the page's bound exactly, an item on each level (R1 F05)


def test_blocks_nested_past_the_ast_s_depth_are_refused_not_cut_short() -> None:
    at = "<blockquote>" * (MAX_DEPTH + 1) + "deep"
    assert shown(cleaned(at)) == "deep"
    limited("<blockquote>" * (MAX_DEPTH + 2) + "deep")
    limited("<blockquote>" * (DOM_DEPTH - 1) + "deep")  # read whole first, deeper than Python's own bound


@pytest.mark.parametrize(
    "html",
    [
        "<p>x</p>" * (MAX_BLOCKS + 1),
        "<p>" + "x" * (TEXT_MAX + 1) + "</p>",
        "<ul>" + "<li>x</li>" * (CHILDREN_MAX + 1) + "</ul>",
        "<ul><li>x</li>" + "<p>y</p>" * (CHILDREN_MAX + 1) + "</ul>",  # past it by what follows an item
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
    limited("<p>x</p>" * (MAX_BLOCKS + 1))


def test_marks_repeated_on_many_blocks_are_refused_as_they_are_made(monkeypatch: pytest.MonkeyPatch) -> None:
    """64 deletions around 20,000 paragraphs: within the page's bounds, but their marks are past the answer's 4 MiB
    outside strings (1,280,000 marks): refused while the blocks are made, before all of them are (R2-F06)."""

    def numbered(blocks: Any) -> Any:
        raise AssertionError("every block was made")

    monkeypatch.setattr(extracting, "walk", numbered)
    limited("<del>" * 64 + "<p>x</p>" * MAX_BLOCKS + "</del>" * 64)


def test_images_whose_addresses_take_the_base_s_long_path_are_refused_as_they_are_made(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A base of 4,000 non-BMP characters (12 bytes each, escaped as the child writes them) and 20,000 images of their
    own short addresses: over 900 MB written out, refused while the images are made (R3-F03)."""

    def numbered(blocks: Any) -> Any:
        raise AssertionError("every block was made")

    monkeypatch.setattr(extracting, "walk", numbered)
    base = "https://e.org/" + "\U0001f600" * 4000 + "/"
    limited(f"<base href='{base}'>" + "".join(f"<img src=a{n}>" for n in range(MAX_BLOCKS)))


def test_a_paragraph_s_addresses_are_resolved_one_by_one_as_its_block_is_made(monkeypatch: pytest.MonkeyPatch) -> None:
    """A link's address is resolved for a block being made, and counted as it is: 1,000 links of about 120 characters
    in one paragraph, with 10,000 bytes for the answer, are refused some 70 addresses in, not once all are held; links
    with no text, no mark, are never resolved (R4-F02)."""
    calls: list[str] = []
    real = links.resolve

    def counted(base: str, reference: str) -> str:
        calls.append(reference)
        return real(base, reference)

    monkeypatch.setattr(extracting, "resolve", counted)
    monkeypatch.setattr(extracting, "OUTPUT_MAX", 10_000)
    limited("<p>" + "".join(f"<a href='/{'x' * 100}{n}'>t</a>" for n in range(1000)) + "</p>")
    assert 0 < len(calls) < 200
    calls.clear()
    empty = "".join(f"<a href='/{'x' * 100}{n}'></a>" for n in range(1000))
    assert blocks(f"<p>正文{empty}</p>") == [("paragraph", "正文")]
    assert calls == []
    # nor a link around blocks with no text, nor one in a caption only told apart from a plain one (R5-F03)
    assert blocks("<a href='/unused'><p></p></a><p>正文</p>") == [("paragraph", "正文")]
    assert calls == []
    # nor a link around the body, its mark on every block of it, when the body has none (round 5's mutants)
    assert blocks("<a href='/unused'><body><p></p></body></a>") == []
    assert calls == []
    assert first("<a href='/x'><body><p>正文</p></body></a>")["attrs"]["marks"] == [
        {"type": "link", "href": "https://e.org/x", "start": 0, "end": 2}
    ]
    assert calls == ["/x"]
    calls.clear()
    # nor a link around code of whitespace alone (R7-F02): since ADR-068 point 1 no code, no block
    assert blocks("<a href='/unused'><pre>\u00a0</pre></a>") == []
    assert calls == []
    # nor a link around U+00A0 or U+3000 alone: no text, no mark (R6-F03)
    for space in ("\u00a0", "\u3000"):
        assert "marks" not in first(f"<p>正<a href='/unused'>{space}</a>文</p>")["attrs"]
    assert calls == []
    # an address is resolved once, however many blocks a link around them marks (R6-F06)
    assert len(blocks("<a href='data:,x'>" + "<p>段</p>" * 100 + "</a>")) == 100
    assert calls == ["data:,x"]
    calls.clear()
    captions = "".join(f"<figcaption><a href='/{'x' * 100}{n}'>t</a></figcaption>" for n in range(1000))
    limited(f"<figure><img src='/i'>{captions}</figure>")
    assert 0 < len(calls) < 200


@pytest.mark.parametrize(
    ("html", "within"),
    [
        # a caption: 1,000 non-BMP characters are 12,000 bytes written out, though 1,000 characters
        ("<figure><img src=/a.png><figcaption>" + "\U0001f600" * 1000 + "</figcaption></figure>", False),
        ("<figure><img src=/a.png><figcaption>" + "x" * 1000 + "</figcaption></figure>", True),
        # the cleaning record: 400 drops, each with where it was
        ("<nav>x</nav>" * 400 + "<p>y</p>", False),
        ("<nav>x</nav>" * 40 + "<p>y</p>", True),
        # where each block is: 30 paragraphs 100 wrappers deep, each locator about 600 characters
        ("<div>" * 100 + "<p>a</p>" * 30 + "</div>" * 100, False),
        ("<div>" * 100 + "<p>a</p>" * 5 + "</div>" * 100, True),
        # an image's alt
        ("<img src=/a.png alt='" + "\U0001f600" * 1000 + "'>", False),
    ],
    ids=["caption", "short caption", "record", "short record", "where", "near", "alt"],
)
def test_what_the_answer_holds_is_counted_as_the_child_writes_it(
    html: str, within: bool, monkeypatch: pytest.MonkeyPatch
) -> None:
    """With 10,000 bytes for the answer: its captions, record and attributes count, as json.dumps writes them
    (R3-F03)."""
    monkeypatch.setattr(extracting, "OUTPUT_MAX", 10_000)
    if within:
        cleaned(html)
    else:
        limited(html)


def test_an_address_repeated_on_many_blocks_is_refused_as_they_are_made(monkeypatch: pytest.MonkeyPatch) -> None:
    """A 4,096-character link around 20,000 paragraphs: its address on each is past the 64 MiB the child may write,
    the marks well within 4 MiB outside strings: refused while the blocks are made, not once the whole answer is
    written out (R2-F06)."""

    def numbered(blocks: Any) -> Any:
        raise AssertionError("every block was made")

    monkeypatch.setattr(extracting, "walk", numbered)
    href = "https://e.org/" + "x" * (URL_MAX - len("https://e.org/"))
    limited(f"<a href='{href}'>" + "<p>x</p>" * MAX_BLOCKS + "</a>")


def test_a_page_at_the_ast_s_bounds_is_cleaned_whole() -> None:
    assert len(cleaned("<p>x</p>" * MAX_BLOCKS)["blocks"]) == MAX_BLOCKS
    assert len(first("<p>" + "x" * TEXT_MAX + "</p>")["text"]) == TEXT_MAX
    assert len(first("<ul>" + "<li>x</li>" * CHILDREN_MAX + "</ul>")["children"]) == CHILDREN_MAX


def test_text_at_the_top_of_a_page_with_no_body_is_where_the_page_is() -> None:
    """With no <body>, a paragraph of what is at the top of the page is where the page's root is (:root), not an empty
    locator (R5-F06)."""
    assert first("<span>正文</span>")["origin"]["locator"] == ":root"
    found = cleaned("<p>普通段落</p><span>尾注</span>")["blocks"]
    assert [(b["text"], b["origin"]["locator"]) for b in found] == [("普通段落", "p"), ("尾注", ":root")]
