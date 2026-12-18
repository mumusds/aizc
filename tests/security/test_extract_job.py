"""The extract job (ADR-058) against the live database, the parsing child and a local site the test controls: a fetched
article's original becomes its resource's first content version (checked whole, validated, by the parser), the resource
ready and titled by its page when its title is still its link (ADR-059), or kept as a link when its body is too short
(ADR-060); the item waits for it and then ends succeeded, as the receipt shows; what the child or the store cannot do
retries or fails the job, and a failure for good leaves the resource failed, its link and original kept."""

import json
import threading
import time
import uuid
from collections.abc import Callable
from datetime import timedelta
from importlib.metadata import version
from typing import Any

import pytest
from sqlalchemy import Engine
from test_cancel_retry_api import Background, behind, cancel
from test_fetch import Site, reply
from test_fetch_job import HTML, admin_job, alone, config, dns, engine, link, record_of, saver, site, sites
from test_ingestions_api import Saver
from test_refresh_api import refresh

from app import extracting, fetching, jobs, pipeline, worker
from app.ai import policy
from app.config import AppConfig
from app.content import canonical, extract, page, sandbox
from app.db import RuntimeRoleError, set_context

__all__ = ["alone", "config", "dns", "engine", "saver", "site", "sites"]  # fixtures
ARTICLE = (
    '<html lang="zh-CN"><head><title>页的标题</title><meta name="author" content="作者">'
    '<meta property="article:published_time" content="2026-12-01T08:00:00Z"></head>'
    "<body><nav>菜单</nav><article><h1>标题</h1><p>正文第一段。</p><pre>code  kept</pre>"
    f"<p>{'第二段' * 165}</p></article></body></html>"
).encode()  # 2 + 6 + 10 + 495 characters of body: just over SHORT_CHARS (ADR-060)
FILLER = f"<p>{'字' * 500}</p>"  # body enough for an article (ADR-060)
SHAPE = [("heading", "标题"), ("paragraph", "正文第一段。"), ("code", "code  kept"), ("paragraph", "第二段" * 165)]


@pytest.fixture
def run(engine: Engine, config: AppConfig) -> Callable[..., None]:
    """Runs the save jobs, then the fetch jobs, then the extract jobs (`extracts`: the extract handler's turns at
    most), each until none is left to take now."""
    fetches = {pipeline.FETCH: fetching.handler(config, engine)}
    extracts = {extracting.EXTRACT: extracting.handler(config, engine)}

    def go(extracts_run: int = 10) -> None:
        for handlers in (pipeline.HANDLERS, fetches):
            while worker.cycle(engine, handlers, timedelta(seconds=30)):
                pass
        for _ in range(extracts_run):
            if not worker.cycle(engine, extracts, timedelta(seconds=30)):
                break

    return go


def jobs_of(saver: Saver) -> list[tuple[Any, ...]]:
    """The workspace's extract jobs: id, state, attempt, error code, payload, save, item, dedupe key, attempts."""
    return saver.rows(
        """SELECT id, state, attempt, error_code, payload, ingestion_id, item_id, dedupe_key, max_attempts FROM jobs
           WHERE workspace_id = %s AND type = 'extract' ORDER BY created_at""",
        saver.account.workspace_id,
    )


def versions(saver: Saver) -> list[tuple[Any, ...]]:
    return saver.rows(
        """SELECT id, resource_id, raw_artifact_id, canonical_ast, content_hash, source_hash, parser_version,
                  pipeline_version, fidelity_report, cleaning_report, status, author_kind
           FROM content_versions WHERE workspace_id = %s""",
        saver.account.workspace_id,
    )


def resource(saver: Saver, url: str) -> tuple[Any, ...]:
    """id, processing state, current version, revision, language, title, original."""
    (row,) = saver.rows(
        """SELECT id, processing_state, current_version_id, revision, content_language, title, source_artifact_id
           FROM resources WHERE workspace_id = %s AND original_url = %s""",
        saver.account.workspace_id,
        url,
    )
    return row


def admin(saver: Saver, sql: str, *params: Any) -> None:
    with saver.db.admin() as su:
        su.execute(sql, params)


def due_now(saver: Saver) -> None:
    admin(
        saver,
        "UPDATE jobs SET next_run_at = now() WHERE workspace_id = %s AND type = 'extract' AND state = 'retry_wait'",
        saver.account.workspace_id,
    )


def fetched(saver: Saver, site: Site, run: Callable[..., None], body: bytes = ARTICLE, *headers: Any) -> str:
    """An article saved and its page fetched (its extract job queued, not run): its link."""
    site.routes["/a"] = reply(200, body, *(headers or (HTML,)))
    url = link(site, "/a")
    saver.save(url)
    run(extracts_run=0)
    return url


def test_the_fetch_queues_the_extract_job_and_the_item_waits_for_it(
    saver: Saver, site: Site, run: Callable[..., None]
) -> None:
    site.routes["/a"] = reply(200, ARTICLE, HTML)
    url = link(site, "/a")
    receipt = saver.save(url)
    run(extracts_run=0)
    status = saver.status(receipt["ingestion_id"])
    assert (status["status"], [item["status"] for item in status["items"]]) == ("processing", ["processing"])
    made, state, current, _, _, _, artifact = resource(saver, url)
    assert (state, current) == ("partial", None)
    ((_, job_state, attempt, code, payload, ingestion, item, key, most),) = jobs_of(saver)
    ((sha256,),) = saver.rows("SELECT sha256 FROM artifacts WHERE id = %s", artifact)
    assert (job_state, attempt, code, most) == ("queued", 0, None, 3)
    assert payload == {"resource_id": str(made), "item_id": status["items"][0]["id"], "artifact_id": str(artifact)}
    assert (str(ingestion), str(item)) == (receipt["ingestion_id"], status["items"][0]["id"])
    assert key == f"extract:{item}:{sha256}:1"  # stage, item, the original's hash, pipeline version
    assert versions(saver) == []


def test_the_original_becomes_the_resource_s_first_version(
    saver: Saver, site: Site, run: Callable[..., None], config: AppConfig
) -> None:
    site.routes["/a"] = reply(301, b"", ("Location", "/final"))
    site.routes["/final"] = reply(200, ARTICLE, HTML)
    url = link(site, "/a")
    receipt = saver.save(url)
    run(extracts_run=0)
    made, _, _, revision, _, _, artifact = resource(saver, url)
    run()
    ((job_state, code),) = [(row[1], row[3]) for row in jobs_of(saver)]
    assert (job_state, code) == ("succeeded", None)
    ((made_id, of, raw, ast, content_hash, source_hash, parser, pipeline_version, fidelity, report, status,
      author),) = versions(saver)  # fmt: skip
    _, fields, _ = record_of(saver, config, artifact)
    ((sha256,),) = saver.rows("SELECT sha256 FROM artifacts WHERE id = %s", artifact)
    canonical.checked(ast)
    assert (of, raw, source_hash, status, author, fidelity) == (made, artifact, sha256, "validated", "parser", {})
    assert content_hash == canonical.document_hash(ast)
    assert (parser, pipeline_version) == (f"extract/1 bs4/{version('beautifulsoup4')}", "rules/1")
    assert (ast["title"], ast["language"]) == ("页的标题", "zh-CN")
    assert ast["source"] == {"kind": "manual", "url": link(site, "/final"), "author": "作者",
                             "published_at": "2026-12-01T08:00:00Z", "captured_at": fields["WARC-Date"]}  # fmt: skip
    assert [(block["type"], block["text"]) for block in ast["blocks"]] == SHAPE
    assert report["encoding"] == "UTF-8"  # the WHATWG name (ADR-055 point 3)
    assert [removed["rule"] for removed in report["removed"]] == ["tag:nav"]
    assert (report["removed_more"], report["folded"]) == (0, [])
    assert saver.rows("SELECT version_id, artifact_id, role FROM version_artifacts WHERE version_id = %s", made_id) == [
        (made_id, artifact, "source")
    ]
    _, state, current, now, language, title, _ = resource(saver, url)
    assert (state, current, now, language, title) == ("ready", made_id, revision + 1, "zh-CN", "页的标题")
    status = saver.status(receipt["ingestion_id"])
    assert [(item["status"], item["title"]) for item in status["items"]] == [("succeeded", "页的标题")]
    assert status["status"] == "completed"


@pytest.mark.parametrize(
    ("body", "title"),
    [
        (f"<html><body>{FILLER}<h2> \n小标题 </h2><h1>later</h1></body></html>".encode(), "小标题"),
        (f"<html><body>{FILLER}</body></html>".encode(), None),
    ],
    ids=["first heading", "neither"],
)
def test_a_page_with_no_title_is_titled_by_its_first_heading_else_keeps_its_link(
    saver: Saver, site: Site, run: Callable[..., None], body: bytes, title: str | None
) -> None:
    """ADR-059 point 1: the address cleaning puts there for a page with neither is not a title of the page's; the link
    stays, not the address it led to."""
    site.routes["/a"] = reply(301, b"", ("Location", "/final"))
    site.routes["/final"] = reply(200, body, HTML)
    url = link(site, "/a")
    saver.save(url)
    run()
    ((made_id, _, _, ast, *_),) = versions(saver)
    assert ast["title"] == (title or link(site, "/final"))  # cleaning's (ADR-056)
    assert resource(saver, url)[1:3] + resource(saver, url)[5:6] == ("ready", made_id, title or url)


def test_a_title_that_is_no_longer_the_link_is_kept(saver: Saver, site: Site, run: Callable[..., None]) -> None:
    url = fetched(saver, site, run)
    made, *_ = resource(saver, url)
    admin(saver, "UPDATE resources SET title = %s WHERE id = %s", "使用者的标题", made)
    run()
    ((made_id, *_),) = versions(saver)
    assert resource(saver, url)[1:3] + resource(saver, url)[5:6] == ("ready", made_id, "使用者的标题")


@pytest.mark.parametrize(
    ("path", "asked"), [("/a?x[]=1", "/a?x%5B%5D=1"), ("/a?#top", "/a?")], ids=["brackets", "empty query"]
)
def test_the_link_as_written_is_the_title_the_page_s_replaces(
    saver: Saver, site: Site, run: Callable[..., None], path: str, asked: str
) -> None:
    """The save titled the resource by its link as written; its original_url is the link rewritten for browsers."""
    site.routes[asked] = reply(200, ARTICLE, HTML)
    url = link(site, path)
    receipt = saver.save(url)
    run()
    ((resource_id,),) = [(item["resource_id"],) for item in saver.status(receipt["ingestion_id"])["items"]]
    ((original_url, title, state),) = saver.rows(
        "SELECT original_url, title, processing_state FROM resources WHERE id = %s", resource_id
    )
    assert original_url != url
    assert (title, state) == ("页的标题", "ready")


def _long(site: Site, escape: str, kept: int) -> str:
    """A path whose address is cut at the title's length (extract.TITLE_MAX) inside `escape`, `kept` of its characters
    left."""
    return "/" + "a" * (extract.TITLE_MAX - kept - len(link(site, "/"))) + escape + "b" * 100


@pytest.mark.parametrize(
    ("final", "tail", "cut"),
    [
        (lambda site: "/b%zz?q=%", "?q=%", False),
        (lambda site: _long(site, "%41", 1), "a%", True),
        (lambda site: _long(site, "%41", 2), "a%4", True),
        (lambda site: _long(site, "%zz", 1), "a%", True),
    ],
    ids=["a lone %", "cut in an escape after its %", "cut in an escape after a hex digit", "cut after a lone %"],
)
def test_a_page_with_neither_keeps_its_link_whatever_its_address(
    saver: Saver, site: Site, run: Callable[..., None], final: Callable[[Site], str], tail: str, cut: bool
) -> None:
    """ADR-059 point 1: cleaning titles a page with neither a title nor a heading by the record's address, cut to the
    title's length, and the source has that address with each lone % written %25: the title is still the address
    then, and the link stays (merge of slice 5's source address)."""
    path = final(site)
    site.routes["/a"] = reply(301, b"", ("Location", path))
    site.routes[path] = reply(200, f"<html><body>{FILLER}</body></html>".encode(), HTML)
    url = link(site, "/a")
    saver.save(url)
    run()
    ((made_id, _, _, ast, *_),) = versions(saver)
    assert ast["title"] == link(site, path)[: extract.TITLE_MAX]  # cleaning's (ADR-056)
    assert (ast["title"].endswith(tail), len(ast["title"]) == extract.TITLE_MAX) == (True, cut)
    assert ast["source"]["url"] == page.source_uri(link(site, path))
    assert resource(saver, url)[1:3] + resource(saver, url)[5:6] == ("ready", made_id, url)


@pytest.mark.parametrize(
    ("title", "url", "page_s"),
    [
        ("页的标题", "http://e.org/a", True),
        ("http://e.org/a", "http://e.org/a", False),
        ("http://e.org/a%zz", "http://e.org/a%25zz", False),
        ("http://e.org/a%25zz", "http://e.org/a%25zz", False),
        ("http://e.org/b", "http://e.org/a", True),
        ("http://e.org/" + "a" * 485 + "%4", "http://e.org/" + "a" * 485 + "%41b", False),
        ("http://e.org/" + "a" * 486 + "%", "http://e.org/" + "a" * 486 + "%41b", False),
        ("http://e.org/" + "a" * 485 + "%z", "http://e.org/" + "a" * 485 + "%25zz", False),
        ("http://e.org/" + "a" * 487, "http://e.org/" + "a" * 490, False),
        ("x" * 500, "http://e.org/" + "x" * 490, True),
        ("http://e.org/a%4", "http://e.org/a%41b", True),
        ("http://e.org/" + "a" * 485 + "%4", "http://e.org/" + "a" * 485, True),
        ("http://e.org/" + "a" * 486 + "%", "http://e.org/" + "a" * 486, True),
        ("http://e.org/" + "a" * 485 + "%4", "http://e.org/" + "a" * 485 + "article", True),
        ("http://e.org/" + "a" * 485 + "%4", "http://e.org/" + "a" * 485 + "%5Ab", True),
        ("http://e.org/" + "b" * 485 + "%4", "http://e.org/" + "a" * 485 + "%41b", True),
    ],
    ids=[
        "the page's",
        "the address",
        "a lone %",
        "an escape",
        "another address",
        "cut in an escape",
        "cut after its %",
        "cut after a lone %",
        "cut",
        "of the full length, not the address",
        "short of the full length, a start of the address",
        "of the full length, the address ending where the escape would be",
        "of the full length after a %, the address ending there",
        "of the full length, the address going on with no escape",
        "of the full length, the address going on with another escape",
        "of the full length, another address going on with the escape",
    ],
)
def test_a_title_is_the_page_s_unless_it_is_the_address(title: str, url: str, page_s: bool) -> None:
    assert extracting.page_titled(title, url) is page_s


def page_of(body: str) -> bytes:
    return f"<html><head><title>短页</title></head><body>{body}</body></html>".encode()


def kept(saver: Saver, url: str) -> tuple[Any, ...]:
    """type, subtype, processing state, revision, title, original, current version."""
    ((*row,),) = saver.rows(
        """SELECT type, subtype, processing_state, revision, title, source_artifact_id, current_version_id
           FROM resources WHERE workspace_id = %s AND original_url = %s""",
        saver.account.workspace_id,
        url,
    )
    return tuple(row)


@pytest.mark.parametrize(
    ("length", "kind"),
    [(499, ("website", "bookmark")), (500, ("article", None))],
    ids=["one short", "just enough"],
)
def test_a_page_with_too_little_body_is_kept_as_a_link(
    saver: Saver, site: Site, run: Callable[..., None], length: int, kind: tuple[str, str | None]
) -> None:
    """ADR-060: less body than 500 characters, and the page is a link (website, bookmark), ready, titled by its page,
    its original kept, no version; the receipt shows it so."""
    site.routes["/a"] = reply(200, page_of(f"<p>{'字' * length}</p>"), HTML)
    url = link(site, "/a")
    receipt = saver.save(url)
    run(extracts_run=0)
    *_, revision, _, artifact, _ = kept(saver, url)
    run()
    assert [(row[1], row[3]) for row in jobs_of(saver)] == [("succeeded", None)]
    made = versions(saver)
    assert len(made) == (0 if kind[0] == "website" else 1)
    current = made[0][0] if made else None
    assert kept(saver, url) == (*kind, "ready", revision + 1, "短页", artifact, current)
    status = saver.status(receipt["ingestion_id"])
    assert [(i["status"], i["resource_type"], i["resource_subtype"], i["title"]) for i in status["items"]] == [
        ("succeeded", *kind, "短页")
    ]
    assert status["status"] == "completed"


def test_the_body_counted_is_every_block_s_nested_ones_too(saver: Saver, site: Site, run: Callable[..., None]) -> None:
    half = 250  # 250 and 250: 500 only when the nested item is counted
    site.routes["/a"] = reply(200, page_of(f"<ul><li>{'甲' * half}<ul><li>{'乙' * half}</li></ul></li></ul>"), HTML)
    url = link(site, "/a")
    saver.save(url)
    run()
    ((made_id, *_),) = versions(saver)
    assert kept(saver, url)[:3] + kept(saver, url)[6:] == ("article", None, "ready", made_id)


def test_a_page_saved_as_an_article_stays_one_however_short(saver: Saver, site: Site, run: Callable[..., None]) -> None:
    """ADR-060 point 3: /网页 (hints.type_hint article) is kept as an article."""
    site.routes["/a"] = reply(200, page_of("<p>短</p>"), HTML)
    url = link(site, "/a")
    saver.save(url, hints={"type_hint": "article"})
    run()
    ((made_id, *_),) = versions(saver)
    assert kept(saver, url)[:3] + kept(saver, url)[6:] == ("article", None, "ready", made_id)


def test_a_page_kept_as_a_link_is_left_as_it_is_by_a_run_again(
    saver: Saver, site: Site, run: Callable[..., None]
) -> None:
    site.routes["/a"] = reply(200, page_of("<p>短</p>"), HTML)
    url = link(site, "/a")
    receipt = saver.save(url)
    run()
    before = kept(saver, url)
    assert before[:2] == ("website", "bookmark")
    rest = whole(saver, url)
    ((job, *_),) = jobs_of(saver)
    admin(saver, "UPDATE jobs SET state = 'queued', next_run_at = now() WHERE id = %s", job)
    run()
    assert [row[1:4] for row in jobs_of(saver)] == [("succeeded", 2, None)]
    assert (kept(saver, url), versions(saver), whole(saver, url)) == (before, [], rest)
    items = saver.status(receipt["ingestion_id"])["items"]
    shown = [(i["resource_id"], i["resource_type"], i["resource_subtype"]) for i in items]
    assert shown == [(str(resource(saver, url)[0]), "website", "bookmark")]


TITLED_SHORT = "<html><head><title>短页</title></head><body><p>短</p></body></html>"


@pytest.mark.parametrize(
    ("body", "before", "language", "titled"),
    [
        ('<html lang="en"><head><title>短页</title></head><body><p>短</p></body></html>', None, "en", True),
        (TITLED_SHORT, "UPDATE resources SET content_language = 'en' WHERE id = %s", "en", True),
        (TITLED_SHORT, None, None, True),
        ("<html><body><p>短</p></body></html>", None, None, False),
        (TITLED_SHORT, "UPDATE resources SET title = '改过的' WHERE id = %s", None, False),
    ],
    ids=["the page's language", "none: the one set before", "none at all", "neither a title nor a heading", "retitled"],
)
def test_a_page_kept_as_a_link_takes_its_language_and_title_as_a_version_would_give_them(
    saver: Saver,
    site: Site,
    run: Callable[..., None],
    body: str,
    before: str | None,
    language: str | None,
    titled: bool,
) -> None:
    """ADR-060 point 2 (merge of slice 6): kept as a link, the resource takes the page's language (when it names none,
    its own stays), and the page's title as ADR-059 point 1 has it: only while its title is still the link the save
    gave it, and not the address cleaning gives a page with neither a title nor a heading (the address the page was
    fetched from, another than the link); its time is the write-back's."""
    site.routes["/a"] = reply(301, b"", ("Location", "/b"))
    site.routes["/b"] = reply(200, body.encode(), HTML)
    url = link(site, "/a")
    saver.save(url)
    run(extracts_run=0)
    made = resource(saver, url)[0]
    if before is not None:
        admin(saver, before, made)
    title = resource(saver, url)[5]
    ((stamp,),) = saver.rows("SELECT updated_at FROM resources WHERE id = %s", made)
    run()
    assert kept(saver, url)[:3] + kept(saver, url)[6:] == ("website", "bookmark", "ready", None)
    assert resource(saver, url)[4:6] == (language, "短页" if titled else title)
    assert saver.rows("SELECT updated_at > %s FROM resources WHERE id = %s", stamp, made) == [(True,)]


def test_a_version_there_is_made_current_however_short_its_body(
    saver: Saver, site: Site, run: Callable[..., None]
) -> None:
    """ADR-060 point 2 (merge of slice 5's reuse): the validated version of the same original, parser and pipeline is
    made current as it is (ADR-058), its body not counted: the stage writes one only for a page long enough or saved as
    an article."""
    url = fetched(saver, site, run)
    run()
    ((job, *_),) = jobs_of(saver)
    ((made_id, *_),) = versions(saver)
    made = resource(saver, url)[0]
    admin(saver, "UPDATE content_versions SET canonical_ast = jsonb_set(canonical_ast, '{blocks}', '[]') WHERE id = %s",
          made_id)  # fmt: skip
    admin(saver, "UPDATE resources SET current_version_id = NULL, processing_state = 'partial' WHERE id = %s", made)
    admin(saver, "UPDATE jobs SET state = 'queued', next_run_at = now() WHERE id = %s", job)
    run()
    assert [row[0] for row in versions(saver)] == [made_id]
    assert kept(saver, url)[:3] + kept(saver, url)[6:] == ("article", None, "ready", made_id)


SHORT = page_of("<p>短</p>")


def whole(saver: Saver, url: str) -> tuple[Any, ...]:
    """The resource's row whole, and its saves' items and saves whole: what a run again must leave as it is."""
    ((*row,),) = saver.rows(
        "SELECT to_jsonb(r) FROM resources r WHERE workspace_id = %s AND original_url = %s",
        saver.account.workspace_id,
        url,
    )
    ws = saver.account.workspace_id
    items = saver.rows("SELECT to_jsonb(i) FROM ingestion_items i WHERE workspace_id = %s ORDER BY id", ws)
    saves = saver.rows("SELECT to_jsonb(g) FROM ingestions g WHERE workspace_id = %s ORDER BY id", ws)
    return (*row, items, saves)


# R1-F05: the threshold and what is counted, as ADR-060 point 1 states them: a character of the supplementary planes is
# one (two UTF-16 code units); the text of code, of a table (its tabs and newlines between cells), of a formula and of
# a quote's own are counted, each sample 500 with them and 499 with one character less.
ASTRAL = "\U00020000"  # one character, two UTF-16 code units
COUNTED = [
    (f"<p>{ASTRAL * 499}</p>", ("website", "bookmark")),
    (f"<p>{ASTRAL * 500}</p>", ("article", None)),
    (f"<p>{'字' * 489}</p><pre>code  kept</pre>", ("website", "bookmark")),
    (f"<p>{'字' * 490}</p><pre>code  kept</pre>", ("article", None)),
    (
        f"<p>{'字' * 492}</p><table><tr><td>a</td><td>b</td></tr><tr><td>c</td><td>d</td></tr></table>",
        ("website", "bookmark"),
    ),
    (
        f"<p>{'字' * 493}</p><table><tr><td>a</td><td>b</td></tr><tr><td>c</td><td>d</td></tr></table>",
        ("article", None),
    ),
    (f'<p>{"字" * 496}</p><math display="block"><mi>x</mi><mo>=</mo><mn>1</mn></math>', ("website", "bookmark")),
    (f'<p>{"字" * 497}</p><math display="block"><mi>x</mi><mo>=</mo><mn>1</mn></math>', ("article", None)),
    (f"<p>{'字' * 491}</p><blockquote>said<p>more</p></blockquote>", ("website", "bookmark")),
    (f"<p>{'字' * 492}</p><blockquote>said<p>more</p></blockquote>", ("article", None)),
]


@pytest.mark.parametrize(
    ("body", "kind"),
    COUNTED,
    ids=[
        "499 of a supplementary plane",
        "500 of a supplementary plane",
        "499 with code",
        "500 with code",
        "499 with a table",
        "500 with a table",
        "499 with a formula",
        "500 with a formula",
        "499 with a quote's own",
        "500 with a quote's own",
    ],
)
def test_the_body_counted_is_every_character_of_every_block(
    saver: Saver, site: Site, run: Callable[..., None], body: str, kind: tuple[str, str | None]
) -> None:
    site.routes["/a"] = reply(200, page_of(body), HTML)
    url = link(site, "/a")
    saver.save(url)
    run()
    assert kept(saver, url)[:2] == kind
    assert len(versions(saver)) == (1 if kind[0] == "article" else 0)


def prefer(saver: Saver, **by_type: str) -> None:
    """The saver's own default AI policy by type (docs/12 section 3: the workspace takes its members' strictest)."""
    admin(
        saver,
        "INSERT INTO user_settings(workspace_id, user_id, default_ai_policy) VALUES (%s, %s, %s)"
        " ON CONFLICT (workspace_id, user_id) DO UPDATE SET default_ai_policy = EXCLUDED.default_ai_policy",
        saver.account.workspace_id,
        saver.account.user_id,
        json.dumps(by_type),
    )


def effective_of(engine: Engine, saver: Saver, url: str) -> tuple[str, str]:
    """The resource's ai_policy as stored and its effective policy, as routing and the egress read it."""
    made = resource(saver, url)[0]
    with engine.begin() as conn:
        set_context(conn, workspace_id=saver.account.workspace_id, user_id=saver.account.user_id)
        found = policy.effective_policies(conn, saver.account.workspace_id, [made])[made].policy
    ((stored,),) = saver.rows("SELECT ai_policy FROM resources WHERE id = %s", made)
    return stored, found


@pytest.mark.parametrize(
    ("body", "hints", "during", "after"),
    [
        (SHORT, None, "local_only", "local_only"),
        (ARTICLE, None, "local_only", "remote_allowed"),
        (SHORT, {"type_hint": "article"}, "remote_allowed", "remote_allowed"),
    ],
    ids=["kept as a link", "an article", "named an article"],
)
def test_while_a_page_may_be_kept_as_a_link_its_policy_is_the_stricter_of_the_two(
    saver: Saver,
    site: Site,
    run: Callable[..., None],
    engine: Engine,
    body: bytes,
    hints: dict[str, str] | None,
    during: str,
    after: str,
) -> None:
    """R1-F01 (docs/12 section 3: a policy holds before any model first reads the content): a website's default stricter
    than an article's. While the page's type may still change (no version, its save waiting for it, no save naming it
    an article), the inherited policy is the stricter of the two; once read, its type's."""
    prefer(saver, website="local_only")
    site.routes["/a"] = reply(200, body, HTML)
    url = link(site, "/a")
    named: dict[str, Any] = {"hints": hints} if hints else {}
    saver.save(url, **named)
    run(extracts_run=0)
    assert effective_of(engine, saver, url) == ("inherit", during)
    run()
    assert effective_of(engine, saver, url) == ("inherit", after)


@pytest.mark.parametrize(
    ("preferred", "own", "before", "after"),
    [
        ({"article": "local_only"}, None, ("inherit", "local_only"), ("local_only", "local_only")),
        ({"article": "disabled", "website": "local_only"}, None, ("inherit", "disabled"), ("disabled", "disabled")),
        ({}, None, ("inherit", "remote_allowed"), ("inherit", "remote_allowed")),
        ({"website": "local_only"}, None, ("inherit", "local_only"), ("inherit", "local_only")),
        (
            {"article": "local_only", "website": "remote_allowed"},
            "disabled",
            ("disabled", "disabled"),
            ("disabled", "disabled"),
        ),
    ],
    ids=[
        "an article's stricter",
        "an article's stricter still",
        "the same",
        "a website's stricter",
        "its own disabled",
    ],
)
def test_a_page_kept_as_a_link_is_sent_no_more_easily_than_before(
    saver: Saver,
    site: Site,
    run: Callable[..., None],
    engine: Engine,
    preferred: dict[str, str],
    own: str | None,
    before: tuple[str, str],
    after: tuple[str, str],
) -> None:
    """R1-F01 (docs/12 section 3: an automatic rule leaves no content easier to send than before it ran): kept as a
    link, a page whose policy is inherited keeps the stricter one it had while it might stay an article, written on it
    when a website's default is looser; a website's default when that is as strict. R3-F04: a page saved with a policy
    of its own (disabled) keeps it, above both defaults (docs/12 section 3), before and after: an article's default
    (local_only), stricter than a website's, is not written over it. R4-F02: the policy before the page is read, stored
    and effective (as routing and the egress read it: policy.effective_policies), is each sample's own, exactly."""
    prefer(saver, **preferred)
    site.routes["/a"] = reply(200, SHORT, HTML)
    url = link(site, "/a")
    fields: dict[str, Any] = {"options": {"ai_policy": own}} if own else {}
    saver.save(url, **fields)
    run(extracts_run=0)
    assert effective_of(engine, saver, url) == before
    run()
    assert kept(saver, url)[:2] == ("website", "bookmark")
    assert effective_of(engine, saver, url) == after
    assert policy.STRICTNESS[after[1]] >= policy.STRICTNESS[before[1]]


def test_a_page_another_save_named_an_article_stays_one_however_short(
    saver: Saver, site: Site, run: Callable[..., None]
) -> None:
    """R1-F01, ADR-060 point 3: a save that named the page an article (/网页), merged while the page was read, keeps it
    one."""
    site.routes["/a"] = reply(200, SHORT, HTML)
    url = link(site, "/a")
    saver.save(url)
    run(extracts_run=0)
    saver.save(url, hints={"type_hint": "article"})
    run()
    ((made_id, *_),) = versions(saver)
    assert kept(saver, url)[:3] + kept(saver, url)[6:] == ("article", None, "ready", made_id)


def test_a_save_of_another_type_merged_while_a_page_may_be_kept_as_a_link_takes_the_stricter_of_its_two(
    saver: Saver, site: Site, run: Callable[..., None], engine: Engine
) -> None:
    """R1-F01, ADR-060 point 7: merged while the page may still be kept as a link, a save of another type (a document)
    makes the resource's policy explicit (pipeline.merged_policy) from the page's as it is then, the stricter of an
    article's and a website's (a website's disabled here), not an article's alone; kept as a link, it stays so."""
    prefer(saver, website="disabled", document="remote_allowed")
    site.routes["/a"] = reply(200, SHORT, HTML)
    url = link(site, "/a")
    saver.save(url)
    run(extracts_run=0)
    saver.save(url, hints={"type_hint": "document"})
    run(extracts_run=0)
    assert effective_of(engine, saver, url) == ("disabled", "disabled")
    run()
    assert kept(saver, url)[:2] == ("website", "bookmark")
    assert effective_of(engine, saver, url) == ("disabled", "disabled")


REVISIONS = "SELECT revision, user_revision FROM resources WHERE id = %s"


def merged_into(saver: Saver, ingestion: Any, made: Any, revisions: tuple[int, int]) -> None:
    """A save seen merged into the resource and committed, not rolled back (an item that fails is rolled back to its
    savepoint, and its save job still ends): the save completed, its item merged into the resource (duplicate), the
    resource's two revisions one up from what they were before it."""
    assert saver.rows("SELECT state FROM ingestions WHERE id = %s", ingestion) == [("completed",)]
    assert saver.rows("SELECT state, resource_id FROM ingestion_items WHERE ingestion_id = %s", ingestion) == [
        ("duplicate", made)
    ]
    assert saver.rows(REVISIONS, made) == [(revisions[0] + 1, revisions[1] + 1)]


NAMING = {"hints": {"type_hint": "article"}}  # a save naming its page an article (/网页)
NAMING_ITS_OWN = {**NAMING, "options": {"ai_policy": "remote_allowed"}}  # and with a policy of its own


@pytest.mark.parametrize(
    ("website", "second", "after", "kind"),
    [
        ("local_only", NAMING, ("local_only", "local_only"), ("article", None)),
        ("disabled", NAMING, ("disabled", "disabled"), ("article", None)),
        ("disabled", NAMING_ITS_OWN, ("disabled", "disabled"), ("article", None)),
        ("remote_allowed", NAMING, ("inherit", "remote_allowed"), ("article", None)),
        ("local_only", {}, ("inherit", "local_only"), ("website", "bookmark")),
    ],
    ids=[
        "a website's local_only", "a website's disabled", "the second its own remote_allowed", "as strict",
        "the second naming none",
    ],
)  # fmt: skip
def test_a_save_merged_while_a_page_may_be_kept_as_a_link_leaves_it_no_easier_to_send(
    saver: Saver,
    site: Site,
    run: Callable[..., None],
    engine: Engine,
    website: str,
    second: dict[str, Any],
    after: tuple[str, str],
    kind: tuple[str, str | None],
) -> None:
    """R3-F01 (docs/12 section 3: an automatic rule leaves no content easier to send than before it ran), ADR-060
    point 7: an article's default lets content out. A page saved inheriting may still be kept as a link, so its content
    has the stricter of an article's and a website's default. A second save of its link naming it an article (/网页),
    inheriting or with remote_allowed of its own, is merged: the page is an article from then on (point 3), and what it
    inherits an article's alone, so the stricter it had is written on it. The first save's content is sent no more
    easily than before the merge, and stays so once the page is read (an article: the merge named it one). A website's
    default as loose as an article's, nothing is written (inherit, as before); a second save naming no type settles
    nothing, and writes nothing either: the page, kept as a link, inherits a website's default. R7-F03: each merge is
    seen committed (merged_into), so a policy kept as it was is not one a merge rolled back left."""
    prefer(saver, website=website)
    site.routes["/a"] = reply(200, SHORT, HTML)
    url = link(site, "/a")
    saver.save(url)
    run(extracts_run=0)
    assert effective_of(engine, saver, url) == ("inherit", website)
    made, *_ = resource(saver, url)
    (revisions,) = saver.rows(REVISIONS, made)
    merging = saver.save(url, **second)["ingestion_id"]
    run(extracts_run=0)
    merged_into(saver, merging, made, revisions)
    assert effective_of(engine, saver, url) == after
    run()
    assert kept(saver, url)[:2] == kind
    assert effective_of(engine, saver, url) == after


def writing(writer: Any, saver: Saver, **by_type: str) -> None:
    """The saver's preferences written on the writer's connection as setPreferences writes them: the workspace row
    first (FOR NO KEY UPDATE, ADR-031 point 2); committed when the writer's transaction is."""
    writer.execute("SELECT 1 FROM workspaces WHERE id = %s FOR NO KEY UPDATE", (saver.account.workspace_id,))
    writer.execute(
        "INSERT INTO user_settings(workspace_id, user_id, default_ai_policy) VALUES (%s, %s, %s)"
        " ON CONFLICT (workspace_id, user_id) DO UPDATE SET default_ai_policy = EXCLUDED.default_ai_policy",
        (saver.account.workspace_id, saver.account.user_id, json.dumps(by_type)),
    )


def tighten(saver: Saver, **by_type: str) -> None:
    with saver.db.admin() as writer, writer.transaction():
        writing(writer, saver, **by_type)


def waits(saver: Saver, *fragments: str) -> bool:
    """Whether, within ten seconds, a session whose statement holds every fragment waits on a lock."""
    deadline = time.monotonic() + 10
    while time.monotonic() < deadline:
        found = saver.rows("SELECT query FROM pg_stat_activity WHERE wait_event_type = 'Lock'")
        if any(all(fragment in query for fragment in fragments) for (query,) in found):
            return True
        time.sleep(0.05)
    return False


def test_a_preference_written_before_a_page_is_kept_as_a_link_is_read_as_committed(
    saver: Saver, site: Site, run: Callable[..., None], engine: Engine
) -> None:
    """R2-F01, ADR-060 point 7 (ADR-031 point 2): a preference writer holds the workspace row (FOR NO KEY UPDATE, as
    setPreferences takes it first) and has written, not committed, an article's default stricter than a website's.
    The write-back that keeps the page as a link takes that row FOR SHARE and waits; once the writer commits, it reads
    the preferences as committed and writes the stricter policy on the page."""
    url = fetched(saver, site, run, SHORT)
    with saver.db.admin() as holder, holder.transaction():
        writing(holder, saver, article="local_only")
        extraction = behind(saver, holder, lambda: run(extracts_run=1))
    extraction.finish()
    assert kept(saver, url)[:2] == ("website", "bookmark")
    assert effective_of(engine, saver, url) == ("local_only", "local_only")


def test_a_preference_written_while_a_page_is_kept_as_a_link_waits_for_it(
    saver: Saver, site: Site, run: Callable[..., None], engine: Engine
) -> None:
    """R2-F01, the other order: the write-back holds the workspace row (FOR SHARE) and waits for the resource's, which
    another transaction holds; a preference writer making an article's default stricter waits for the write-back, so
    the policy it writes on the page rests on preferences no writer changes before it commits. Kept as a link first,
    the page is a website then: an article's default is none of its own."""
    url = fetched(saver, site, run, SHORT)
    made, *_ = resource(saver, url)
    with saver.db.admin() as holder, holder.transaction():
        holder.execute("SELECT 1 FROM resources WHERE id = %s FOR UPDATE", (made,))
        extraction = behind(saver, holder, lambda: run(extracts_run=1))
        writer = Background(lambda: tighten(saver, article="local_only"))
        assert waits(saver, "workspaces", "NO KEY UPDATE"), "the preference writer did not wait"
    extraction.finish()
    writer.finish()
    assert kept(saver, url)[:2] == ("website", "bookmark")
    assert effective_of(engine, saver, url) == ("inherit", "remote_allowed")


OWN: dict[str, Any] = {"options": {"ai_policy": "local_only"}}  # a save's own policy, explicit
LINKED = ("website", "bookmark")


@pytest.mark.parametrize(
    ("saves", "policy_after", "kind"),
    [
        ([OWN, {}], "disabled", LINKED),
        ([{}, OWN], "disabled", LINKED),
        ([OWN, {"hints": {"type_hint": "article"}}], "local_only", ("article", None)),
        ([OWN, {"hints": {"type_hint": "document"}}], "local_only", LINKED),
        ([NAMING, {}], "disabled", ("article", None)),
        ([{}, NAMING], "disabled", ("article", None)),
    ],
    ids=[
        "its own local_only first", "its own local_only second", "the second named an article", "the second a document",
        "named an article first", "named an article second",
    ],
)  # fmt: skip
def test_two_saves_of_a_page_that_may_be_kept_as_a_link_count_its_two_types_in_either_order(
    saver: Saver,
    site: Site,
    run: Callable[..., None],
    engine: Engine,
    saves: list[dict[str, Any]],
    policy_after: str,
    kind: tuple[str, str | None],
) -> None:
    """R2-F02, ADR-060 point 7: an article's default lets content out, a website's is disabled. Two saves of one link,
    one with local_only of its own, the other inheriting, the second merged while the page may still be kept as a link:
    the inheriting save's content counts as the stricter of an article's and a website's, as it would alone, in either
    order, so the resource is disabled before the page is read and once it is kept as a link. A second save naming it
    an article (/网页) settles nothing: its content counts as an article's, and the page stays one; one naming another
    type (a document, local_only by default) counts as that type's. R4-F01: two saves inheriting, one naming the page
    an article, in either order: the one naming none counts as the stricter of the two as it would alone, its page
    still read, whatever the other named; the one naming an article keeps it one, and the resource is disabled from the
    second save on, whichever came first."""
    prefer(saver, website="disabled")
    site.routes["/a"] = reply(200, SHORT, HTML)
    url = link(site, "/a")
    for fields in saves:
        saver.save(url, **fields)
        run(extracts_run=0)
    assert effective_of(engine, saver, url) == (policy_after, policy_after)
    run()
    assert kept(saver, url)[:2] == kind
    assert effective_of(engine, saver, url) == (policy_after, policy_after)


@pytest.mark.parametrize("website", ["local_only", "disabled"])
@pytest.mark.parametrize("blocked", [False, True], ids=["its page being read", "its fetch blocked"])
@pytest.mark.parametrize("saves", [[NAMING_ITS_OWN, {}], [{}, NAMING_ITS_OWN]], ids=["named first", "named second"])
def test_a_save_naming_none_merged_with_one_naming_an_article_with_its_own_remote_allowed_keeps_the_stricter(
    saver: Saver,
    site: Site,
    run: Callable[..., None],
    engine: Engine,
    website: str,
    blocked: bool,
    saves: list[dict[str, Any]],
) -> None:
    """R5-F01, ADR-060 point 7 (docs/12 section 3): an article's default lets content out, a website's is stricter.
    Two saves of one link, one naming the page an article (/网页) with remote_allowed of its own, the other naming
    none and inheriting, the second merged while the page is still read or its fetch blocked. Alone, the one naming
    none would count as the stricter of an article's and a website's default; the other's explicit remote_allowed
    grants its content nothing (merged_policy: the resource then inherits), and the page, named an article, inherits
    an article's default alone. So the stricter is written on the resource, in either order, and stays once the page
    is read (an article: it was named one). R6-F02: a page whose fetch was blocked (not found) is fetched again once
    it is there (refreshResource), as a page being read is fetched: each is read, its first save's item succeeded,
    its extraction done, the resource a ready article whose current version is the one written."""
    prefer(saver, website=website)
    url = link(site, "/a")  # not found until the page is put there
    if not blocked:
        site.routes["/a"] = reply(200, SHORT, HTML)
    first, second = saves
    saver.save(url, **first)
    run(extracts_run=0)
    made = resource(saver, url)[0]
    assert saver.rows("SELECT state FROM ingestion_items WHERE resource_id = %s", made) == [
        ("needs_action" if blocked else "processing",)
    ]
    assert effective_of(engine, saver, url) == (("remote_allowed",) * 2 if first else ("inherit", website))
    saver.save(url, **second)
    run(extracts_run=0)
    assert effective_of(engine, saver, url) == (website, website)
    if blocked:
        site.routes["/a"] = reply(200, SHORT, HTML)  # the page is there now
        assert refresh(saver, made).status_code == 202
    run()
    states = saver.rows("SELECT state FROM ingestion_items WHERE resource_id = %s ORDER BY state", made)
    assert states == [("duplicate",), ("succeeded",)]
    assert [job[1] for job in jobs_of(saver)] == ["succeeded"]
    ((version, *_),) = versions(saver)
    assert kept(saver, url)[:3] + kept(saver, url)[6:] == ("article", None, "ready", version)
    assert effective_of(engine, saver, url) == (website, website)


def test_a_save_merged_after_the_page_is_read_counts_as_its_type(
    saver: Saver, site: Site, run: Callable[..., None], engine: Engine
) -> None:
    """R4-F01, ADR-060 point 7: a website's default disabled, an article's lets content out. A page long enough to be
    an article, read: a second save of its link, naming none, is merged once the page is read, when it may no longer
    be kept as a link; its content counts as an article's, as it would alone, and the resource still inherits. R7-F03:
    the merge is seen committed (merged_into)."""
    prefer(saver, website="disabled")
    site.routes["/a"] = reply(200, ARTICLE, HTML)
    url = link(site, "/a")
    saver.save(url)
    run()
    assert effective_of(engine, saver, url) == ("inherit", "remote_allowed")
    made, *_ = resource(saver, url)
    (revisions,) = saver.rows(REVISIONS, made)
    merging = saver.save(url)["ingestion_id"]
    run(extracts_run=0)
    merged_into(saver, merging, made, revisions)
    assert kept(saver, url)[:2] == ("article", None)
    assert effective_of(engine, saver, url) == ("inherit", "remote_allowed")


def test_a_preference_written_before_a_save_is_merged_is_read_as_committed(
    saver: Saver, site: Site, run: Callable[..., None], engine: Engine
) -> None:
    """R2-F01, a merge: a page saved with local_only of its own may still be kept as a link, and a second save of its
    link, inheriting, waits for its save job. A preference writer holds the workspace row and has written, not
    committed, a website's default disabled. The merge takes that row FOR SHARE before the resource's and waits; once
    the writer commits, it reads the preferences as committed: the second save's content counts as the stricter of an
    article's and a website's, and the resource is disabled."""
    site.routes["/a"] = reply(200, SHORT, HTML)
    url = link(site, "/a")
    saver.save(url, **OWN)
    run(extracts_run=0)
    saver.save(url)
    with saver.db.admin() as holder, holder.transaction():
        writing(holder, saver, website="disabled")
        merging = behind(saver, holder, lambda: run(extracts_run=0))
    merging.finish()
    assert effective_of(engine, saver, url) == ("disabled", "disabled")


def test_a_preference_written_while_a_save_is_merged_waits_for_it(
    saver: Saver, site: Site, run: Callable[..., None], engine: Engine
) -> None:
    """R3-F03, a merge, the other order: a page saved with local_only of its own may still be kept as a link; another
    transaction holds its resource's row when a second save of its link, inheriting, is merged. The merge has taken the
    workspace row (FOR SHARE) before it waits for the resource's, so a preference writer making a website's default
    disabled waits for the merge to commit: the merge read the preferences as they were (both defaults letting content
    out), and the resource keeps its own local_only, the stricter of the two saves'. R6-F03: the merge is seen
    committed, not rolled back (an item that fails is rolled back to its savepoint, and its save job still ends): the
    second save completed, its item merged into the resource (duplicate), the resource's revisions one up; and the
    writer's preference is written."""
    site.routes["/a"] = reply(200, SHORT, HTML)
    url = link(site, "/a")
    saver.save(url, **OWN)
    run(extracts_run=0)
    made, *_ = resource(saver, url)
    revisions = "SELECT revision, user_revision FROM resources WHERE id = %s"
    ((revision, user_revision),) = saver.rows(revisions, made)
    second = saver.save(url)["ingestion_id"]
    with saver.db.admin() as holder, holder.transaction():
        holder.execute("SELECT 1 FROM resources WHERE id = %s FOR UPDATE", (made,))
        merging = behind(saver, holder, lambda: run(extracts_run=0))
        writer = Background(lambda: tighten(saver, website="disabled"))
        assert waits(saver, "workspaces", "NO KEY UPDATE"), "the preference writer did not wait"
    merging.finish()
    writer.finish()
    assert saver.rows("SELECT state FROM ingestions WHERE id = %s", second) == [("completed",)]
    assert saver.rows("SELECT state, resource_id FROM ingestion_items WHERE ingestion_id = %s", second) == [
        ("duplicate", made)
    ]
    assert saver.rows(revisions, made) == [(revision + 1, user_revision + 1)]
    preferences = "SELECT default_ai_policy FROM user_settings WHERE workspace_id = %s AND user_id = %s"
    assert saver.rows(preferences, saver.account.workspace_id, saver.account.user_id) == [({"website": "disabled"},)]
    assert effective_of(engine, saver, url) == ("local_only", "local_only")


def test_a_save_naming_an_article_merged_while_the_page_is_read_keeps_it_one(
    saver: Saver, site: Site, run: Callable[..., None], monkeypatch: pytest.MonkeyPatch
) -> None:
    """R2-F03, ADR-060 points 2 and 3: while the child reads the page, after the attempt read the resource, a save of
    the same link naming it an article (/网页) is merged (its save job run): the write-back reads the saves under its
    locks, so the short page stays an article, its version current."""
    url = fetched(saver, site, run, SHORT)
    real = sandbox.run

    def meanwhile(entry: str, data: bytes, wall_s: float) -> Any:
        found = real(entry, data, wall_s)
        saver.save(url, hints={"type_hint": "article"})
        run(extracts_run=0)
        return found

    monkeypatch.setattr(sandbox, "run", meanwhile)
    run(extracts_run=1)
    ((made_id, *_),) = versions(saver)
    assert kept(saver, url)[:3] + kept(saver, url)[6:] == ("article", None, "ready", made_id)


def test_a_save_naming_an_article_merged_while_the_write_back_waits_keeps_it_one(
    saver: Saver, site: Site, run: Callable[..., None]
) -> None:
    """R2-F03: another transaction holds the resource's row, as a save merging into it does, and records a save of the
    same link naming it an article, its item joined to the resource as _join writes it; the write-back waits for the
    row, then reads the saves as committed: the short page stays an article, its version current."""
    url = fetched(saver, site, run, SHORT)
    made, *_ = resource(saver, url)
    ws = saver.account.workspace_id
    with saver.db.admin() as holder, holder.transaction():
        holder.execute("SELECT 1 FROM resources WHERE id = %s FOR UPDATE", (made,))
        named = holder.execute(
            "INSERT INTO ingestions(workspace_id, idempotency_key, payload_hash, raw_payload, created_by)"
            " VALUES (%s, %s, repeat('0', 64), %s, %s) RETURNING id",
            (ws, str(uuid.uuid4()), json.dumps({"hints": {"type_hint": "article"}}), saver.account.user_id),
        ).fetchone()
        assert named is not None
        holder.execute(
            "INSERT INTO ingestion_items(workspace_id, ingestion_id, ordinal, resource_id, state)"
            " VALUES (%s, %s, 0, %s, 'duplicate')",
            (ws, named[0], made),
        )
        extraction = behind(saver, holder, lambda: run(extracts_run=1))
    extraction.finish()
    ((made_id, *_),) = versions(saver)
    assert kept(saver, url)[:3] + kept(saver, url)[6:] == ("article", None, "ready", made_id)


def test_an_administrator_s_retry_after_its_save_ended_keeps_a_short_page_an_article(
    saver: Saver, site: Site, run: Callable[..., None], monkeypatch: pytest.MonkeyPatch
) -> None:
    """R1-F02 (docs/02 section 1, ADR-058 point 3): the extraction failed for good, its item and its save ended; an
    administrator's retry that then reads the page writes its version: the type stays the one the save ended with."""
    url = fetched(saver, site, run, SHORT)
    wall = extracting.WALL_S
    monkeypatch.setattr(extracting, "WALL_S", 0.001)
    for _ in range(3):
        run(extracts_run=1)
        due_now(saver)
    failed_for_good(saver, url, "PARSER_TIMEOUT")
    monkeypatch.setattr(extracting, "WALL_S", wall)  # its time back alone (undo() would take the dns stub away too)
    ((job, *_),) = jobs_of(saver)
    admin_job(saver, job, "retry")
    run()
    ((made_id, *_),) = versions(saver)
    assert kept(saver, url)[:3] + kept(saver, url)[6:] == ("article", None, "ready", made_id)


def test_a_run_again_makes_no_second_version(
    saver: Saver,
    site: Site,
    run: Callable[..., None],
    engine: Engine,
    config: AppConfig,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    url = fetched(saver, site, run)
    run()
    ((job, *_),) = jobs_of(saver)
    ((made_id, *_),) = versions(saver)
    made, *_ = resource(saver, url)
    again = "UPDATE jobs SET state = 'queued', next_run_at = now() WHERE id = %s"
    revision = resource(saver, url)[3]
    admin(saver, again, job)  # the resource has its version: nothing is written, nothing read (R3-F07)
    with monkeypatch.context() as patched:
        patched.setattr(sandbox, "run", no_child)
        assert worker.cycle(engine, unstored(engine, config), timedelta(seconds=30))
    assert [row[1:4] for row in jobs_of(saver)] == [("succeeded", 2, None)]
    assert [row[0] for row in versions(saver)] == [made_id]
    assert resource(saver, url)[1:4] == ("ready", made_id, revision)
    admin(saver, "UPDATE resources SET current_version_id = NULL WHERE id = %s", made)
    admin(saver, again, job)  # the same original, parser and pipeline: the version there is used
    run()
    assert [row[0] for row in versions(saver)] == [made_id]
    assert resource(saver, url)[1:3] == ("ready", made_id)


NOT_AN_ARTICLE = "UPDATE resources SET type = 'website', subtype = 'bookmark' WHERE id = %s"


def no_child(entry: str, data: bytes, wall_s: float) -> Any:
    raise AssertionError("the page cleaned")


def unstored(engine: Engine, config: AppConfig) -> dict[str, worker.Handler]:
    """The extract handler with a store that cannot be read (no object_store_path)."""
    return {extracting.EXTRACT: extracting.handler(config.model_copy(update={"object_store_path": None}), engine)}


@pytest.mark.parametrize(
    "change",
    [
        lambda saver, made, other: admin(saver, NOT_AN_ARTICLE, made),
        lambda saver, made, other: admin(saver, REPOINT, None, made),
        lambda saver, made, other: admin(saver, REPOINT, other, made),
        lambda saver, made, other: gone(saver, made),
    ],
    ids=["no longer an article", "no original", "another original", "gone"],
)
def test_a_resource_that_no_longer_wants_its_body_is_not_extracted(
    saver: Saver,
    site: Site,
    run: Callable[..., None],
    engine: Engine,
    config: AppConfig,
    monkeypatch: pytest.MonkeyPatch,
    change: Callable[[Saver, Any, Any], Any],
) -> None:
    """R3-F07: such an attempt ends before it reads the original (ADR-058 point 4): with a store that cannot be read
    and no child that could run, its first attempt ends the item all the same."""
    url = fetched(saver, site, run)
    made, *_ = resource(saver, url)
    other = another_original(saver, site, run)
    change(saver, made, other)
    monkeypatch.setattr(sandbox, "run", no_child)
    assert worker.cycle(engine, unstored(engine, config), timedelta(seconds=30))
    assert (jobs_of(saver)[0][1:3], versions(saver)) == (("succeeded", 1), [])
    ((*_, ingestion, _, _, _), _) = jobs_of(saver)
    status = saver.status(str(ingestion))
    assert (status["status"], [item["status"] for item in status["items"]]) == ("completed", ["succeeded"])


def test_a_resource_in_the_trash_is_extracted(saver: Saver, site: Site, run: Callable[..., None]) -> None:
    url = fetched(saver, site, run)
    made, *_ = resource(saver, url)
    admin(saver, "UPDATE resources SET library_state = 'deleted', deleted_at = now() WHERE id = %s", made)
    run()
    ((made_id, *_),) = versions(saver)
    assert resource(saver, url)[1:3] == ("ready", made_id)


def test_a_resource_changed_while_its_page_was_cleaned_gets_no_version(
    saver: Saver, site: Site, run: Callable[..., None], monkeypatch: pytest.MonkeyPatch
) -> None:
    """The resource is checked again under its lock, in the write-back."""
    url = fetched(saver, site, run)
    made, *_ = resource(saver, url)
    real = sandbox.run

    def meanwhile(entry: str, data: bytes, wall_s: float) -> Any:
        found = real(entry, data, wall_s)
        admin(saver, "UPDATE resources SET type = 'website', subtype = 'bookmark' WHERE id = %s", made)
        return found

    monkeypatch.setattr(sandbox, "run", meanwhile)
    run()
    assert ([row[1] for row in jobs_of(saver)], versions(saver)) == (["succeeded"], [])
    assert resource(saver, url)[1:3] + resource(saver, url)[5:6] == ("partial", None, url)
    ended(saver)


def ended(saver: Saver) -> None:
    """The extract job's item ended succeeded, its save completed."""
    ((*_, ingestion, _, _, _),) = jobs_of(saver)
    status = saver.status(str(ingestion))
    assert (status["status"], [item["status"] for item in status["items"]]) == ("completed", ["succeeded"])


def failed_for_good(saver: Saver, url: str, code: str, state: str = "failed") -> None:
    """The job failed with `code`, no version, the resource `state` and still titled by its link; the item ended all the
    same (ended)."""
    ((_, job_state, _, job_code, *_),) = jobs_of(saver)
    assert (job_state, job_code, versions(saver)) == ("failed", code, [])
    assert resource(saver, url)[1:3] + resource(saver, url)[5:6] == (state, None, url)
    ended(saver)


@pytest.mark.parametrize(
    ("body", "header", "code"),
    [
        (b"plain text", ("Content-Type", "text/plain"), "NOT_HTML"),
        (b"<div>" * 1100, HTML, "AST_LIMIT_EXCEEDED"),
    ],
)
def test_an_original_the_child_cannot_take_fails_the_job_at_once(
    saver: Saver, site: Site, run: Callable[..., None], body: bytes, header: tuple[str, str], code: str
) -> None:
    url = fetched(saver, site, run, body, header)
    run(extracts_run=1)
    failed_for_good(saver, url, code)
    ((_, _, attempt, *_),) = jobs_of(saver)
    assert attempt == 1


def test_a_child_out_of_time_is_tried_again_then_fails(
    saver: Saver, site: Site, run: Callable[..., None], monkeypatch: pytest.MonkeyPatch
) -> None:
    url = fetched(saver, site, run)
    monkeypatch.setattr(extracting, "WALL_S", 0.001)  # no child starts that soon
    for attempt in (1, 2):
        run(extracts_run=1)
        ((_, job_state, done, code, _, ingestion, *_),) = jobs_of(saver)
        assert (job_state, done, code) == ("retry_wait", attempt, "PARSER_TIMEOUT")
        assert resource(saver, url)[1] == "partial"
        assert saver.status(str(ingestion))["status"] == "processing"  # the item waits on
        due_now(saver)
    run(extracts_run=1)
    failed_for_good(saver, url, "PARSER_TIMEOUT")


def test_a_store_that_cannot_be_read_is_tried_again_then_fails(
    saver: Saver, site: Site, run: Callable[..., None], engine: Engine, config: AppConfig
) -> None:
    url = fetched(saver, site, run)
    unstored = {extracting.EXTRACT: extracting.handler(config.model_copy(update={"object_store_path": None}), engine)}
    for attempt in (1, 2, 3):
        assert worker.cycle(engine, unstored, timedelta(seconds=30))
        ((_, job_state, done, code, *_),) = jobs_of(saver)
        assert (job_state, done, code) == ("retry_wait" if attempt < 3 else "failed", attempt, "storage_unavailable")
        due_now(saver)
    failed_for_good(saver, url, "storage_unavailable")


@pytest.mark.parametrize(
    ("change", "code"),
    [
        ("UPDATE artifacts SET size_bytes = size_bytes + 1 WHERE id = %s", "original_corrupt"),
        ("UPDATE artifacts SET state = 'quarantined' WHERE id = %s", "original_unavailable"),
    ],
)
def test_an_original_that_cannot_be_had_fails_the_job(
    saver: Saver, site: Site, run: Callable[..., None], change: str, code: str
) -> None:
    url = fetched(saver, site, run)
    admin(saver, change, resource(saver, url)[6])
    run(extracts_run=1)
    failed_for_good(saver, url, code)


def _attrs(block: dict[str, Any], attrs: dict[str, Any]) -> None:
    """The block's attributes these, its hash made again: it passes canonical.checked."""
    block["attrs"] = attrs
    block["content_hash"] = canonical.block_hash(block)


def _fold(found: dict[str, Any], index: int, value: object = True) -> None:
    """The block folded (attrs.folded `value`, true as extract writes it; its hash made again), and listed in the
    report as folded."""
    block = found["blocks"][index]
    _attrs(block, block["attrs"] | {"folded": value})
    found["report"]["folded"] = [block["id"]]


@pytest.mark.parametrize(
    ("spoil", "code"),
    [
        (lambda found: found["blocks"][0].update(content_hash="0" * 64), "AST_HASH_MISMATCH"),
        (lambda found: found["blocks"][1].update(id="b_1"), "AST_DUPLICATE_ID"),
        (lambda found: found.update(published_at="yesterday"), "AST_INVALID"),  # captured_at: the record's
        (lambda found: found.pop("report"), "PARSER_OUTPUT"),
        (lambda found: found.update(report=[]), "PARSER_OUTPUT"),
        (lambda found: found.update(encoding=None), "PARSER_OUTPUT"),
        (lambda found: found.update(more=1), "PARSER_OUTPUT"),
        # R1-F05: the report as ADR-056 point 4 has it, the encoding the parent's, nothing jsonb cannot hold
        (lambda found: found["report"].update(encoding=None), "PARSER_OUTPUT"),
        (lambda found: found["report"].update(more=1), "PARSER_OUTPUT"),
        (lambda found: found["report"].pop("folded"), "PARSER_OUTPUT"),
        (lambda found: found["report"].update(removed={}), "PARSER_OUTPUT"),
        (lambda found: found.update(report=["removed", "removed_more", "folded"]), "PARSER_OUTPUT"),
        (lambda found: found["report"].update(removed=[["rule", "locator", "chars"]]), "PARSER_OUTPUT"),
        (lambda found: found["report"]["removed"][0].update(rule="tag:p"), "PARSER_OUTPUT"),
        (lambda found: found["report"]["removed"][0].update(locator="body\x00"), "PARSER_OUTPUT"),
        (lambda found: found["report"]["removed"][0].update(chars="0"), "PARSER_OUTPUT"),
        (lambda found: found["report"]["removed"][0].update(chars=-1), "PARSER_OUTPUT"),
        (lambda found: found["report"]["removed"][0].update(more=1), "PARSER_OUTPUT"),
        (lambda found: found["report"].update(removed_more=1), "PARSER_OUTPUT"),
        (lambda found: found["report"].update(removed_more=False), "PARSER_OUTPUT"),
        (lambda found: found["report"].update(removed=found["report"]["removed"] * 1001), "PARSER_OUTPUT"),
        (
            lambda found: found["report"].update(removed=found["report"]["removed"] * 1000, removed_more=-1),
            "PARSER_OUTPUT",
        ),
        (lambda found: found["report"]["removed"][0].update(locator=1), "PARSER_OUTPUT"),
        (lambda found: found.update(encoding="utf8"), "PARSER_OUTPUT"),  # a label: the name is UTF-8
        (lambda found: _attrs(found["blocks"][1], {"x\x00": 1}), "PARSER_OUTPUT"),  # a paragraph
        (lambda found: found["report"].update(folded=[found["blocks"][0]["id"]]), "PARSER_OUTPUT"),
        (lambda found: found.update(title="页\x00"), "PARSER_OUTPUT"),
        # R1-F06: the source is the record's, as the parent reads it from the original it checked
        (lambda found: found.update(url="https://other.example/a"), "PARSER_OUTPUT"),
        (lambda found: found.update(url=""), "PARSER_OUTPUT"),
        (lambda found: found.update(captured_at="2000-01-01T00:00:00Z"), "PARSER_OUTPUT"),
        (lambda found: found.update(captured_at=found["captured_at"].replace("Z", "+00:00")), "PARSER_OUTPUT"),
        # R2-F03: a value JSON gives that is not text, where text is looked up
        (lambda found: found.update(encoding=[]), "PARSER_OUTPUT"),
        (lambda found: found.update(encoding={}), "PARSER_OUTPUT"),
        (lambda found: found["report"]["removed"][0].update(rule=[]), "PARSER_OUTPUT"),
        (lambda found: found["report"]["removed"][0].update(rule={}), "PARSER_OUTPUT"),
        # R2-F04: a locator as extract writes one (ADR-056 point 6: its last 2048 characters), one UTF-8 can write
        (lambda found: found["report"]["removed"][0].update(locator="\ud800"), "PARSER_OUTPUT"),
        (lambda found: found["report"]["removed"][0].update(locator="body > \udfff"), "PARSER_OUTPUT"),
        (lambda found: found["report"]["removed"][0].update(locator=""), "PARSER_OUTPUT"),
        (lambda found: found["report"]["removed"][0].update(locator="x" * 2049), "PARSER_OUTPUT"),
        # R3-F04: what jsonb cannot hold, in the document too, before the document is checked
        (lambda found: found.update(title="页\ud800"), "PARSER_OUTPUT"),
        (lambda found: found.update(author="\udfff"), "PARSER_OUTPUT"),
        (lambda found: found["blocks"][1]["attrs"].update(x=["\ud800"]), "PARSER_OUTPUT"),  # no hash takes it
        # R3-F05: only a paragraph folds, attrs.folded true, and it is in the report's list: a value not true, the
        # paragraph not listed; then listed, only its value wrong (closing check C-F01; listed with true, it is
        # trusted: the test after this one)
        (lambda found: _attrs(found["blocks"][1], {"folded": 1}), "PARSER_OUTPUT"),
        (lambda found: _attrs(found["blocks"][1], {"folded": "yes"}), "PARSER_OUTPUT"),
        (lambda found: _attrs(found["blocks"][1], {"folded": False}), "PARSER_OUTPUT"),
        (lambda found: _fold(found, 1, 1), "PARSER_OUTPUT"),
        (lambda found: _fold(found, 1, "yes"), "PARSER_OUTPUT"),
        (lambda found: _fold(found, 1, False), "PARSER_OUTPUT"),
        (lambda found: _fold(found, 2), "PARSER_OUTPUT"),  # the code block, listed as folded
    ],
    ids=[
        "hash",
        "duplicate id",
        "date",
        "no report",
        "report not an object",
        "no encoding",
        "more keys",
        "encoding in the report",
        "more in the report",
        "no folded",
        "removed not a list",
        "a report of its keys",
        "a removal of its keys",
        "a rule not dropped",
        "U+0000 in a locator",
        "chars not a number",
        "chars below 0",
        "more in a removal",
        "more past none left",
        "more a boolean",
        "past the bound",
        "more below 0",
        "locator not a string",
        "an encoding's label",
        "U+0000 in a key",
        "folded not the folded",
        "U+0000 in the title",
        "another address",
        "no address",
        "another moment",
        "the moment written otherwise",
        "encoding a list",
        "encoding an object",
        "rule a list",
        "rule an object",
        "a lone high surrogate",
        "a lone low surrogate",
        "an empty locator",
        "a locator past 2048",
        "a lone surrogate in the title",
        "a lone surrogate in the author",
        "a lone surrogate in an attribute",
        "folded 1",
        "folded a string",
        "folded false",
        "folded 1, listed",
        "folded a string, listed",
        "folded false, listed",
        "a code block folded",
    ],
)
def test_an_answer_that_is_not_a_document_is_not_trusted(
    saver: Saver,
    site: Site,
    run: Callable[..., None],
    monkeypatch: pytest.MonkeyPatch,
    spoil: Callable[[dict[str, Any]], Any],
    code: str,
) -> None:
    url = fetched(saver, site, run)
    real = sandbox.run

    def spoiled(entry: str, data: bytes, wall_s: float) -> Any:
        found = real(entry, data, wall_s)
        spoil(found)
        return found

    monkeypatch.setattr(sandbox, "run", spoiled)
    run(extracts_run=1)
    failed_for_good(saver, url, code)


def test_a_paragraph_folded_as_extract_folds_one_is_trusted(
    saver: Saver, site: Site, run: Callable[..., None], monkeypatch: pytest.MonkeyPatch
) -> None:
    """The control of the folded values refused above (closing check C-F01): the same paragraph folded with true and
    listed in the report is a document; its version keeps it folded, listed."""
    url = fetched(saver, site, run)
    real = sandbox.run

    def folding(entry: str, data: bytes, wall_s: float) -> Any:
        found = real(entry, data, wall_s)
        _fold(found, 1)
        return found

    monkeypatch.setattr(sandbox, "run", folding)
    run(extracts_run=1)
    ((made_id, _, _, ast, *_, report, _, _),) = versions(saver)
    paragraph = ast["blocks"][1]
    assert (paragraph["type"], paragraph["attrs"]) == ("paragraph", {"folded": True})
    assert type(paragraph["attrs"]["folded"]) is bool  # stored true, not 1 (review R2 F01)
    assert report["folded"] == [paragraph["id"]]
    assert resource(saver, url)[1:3] == ("ready", made_id)


def test_a_cancel_of_the_save_cancels_its_extract_jobs(saver: Saver, site: Site, run: Callable[..., None]) -> None:
    """One page kept, its extract job queued, while another of the save waits for another attempt."""
    site.routes["/a"] = reply(200, ARTICLE, HTML)
    site.routes["/b"] = reply(503, b"", HTML)
    receipt = saver.save(f"{link(site, '/a')} {link(site, '/b')}")
    run(extracts_run=0)
    assert saver.status(receipt["ingestion_id"])["status"] == "processing"
    assert cancel(saver, receipt["ingestion_id"]).status_code == 200
    run()
    assert ([row[1] for row in jobs_of(saver)], versions(saver)) == (["cancelled"], [])
    status = saver.status(receipt["ingestion_id"])
    assert (status["status"], [item["status"] for item in status["items"]]) == ("cancelled", ["cancelled"] * 2)


def test_an_administrator_s_cancel_of_an_extraction_ends_its_item_on_the_receipt(
    saver: Saver, site: Site, run: Callable[..., None]
) -> None:
    """The item waited for its page to be read; its extract job cancelled (admin_job_action), no worker ends it: the
    receipt shows it cancelled and the save ended, and the user's cancel finds it ended (409)."""
    url = fetched(saver, site, run)
    ((job, *_, ingestion, _, _, _),) = jobs_of(saver)
    admin_job(saver, job, "cancel")
    for _ in range(2):  # before a worker cycle and after it
        status = saver.status(str(ingestion))
        assert (status["status"], [item["status"] for item in status["items"]]) == ("partial", ["cancelled"])
        run()
    assert (versions(saver), resource(saver, url)[1:3]) == ([], ("partial", None))
    assert cancel(saver, str(ingestion)).status_code == 409  # ended, as shown


def test_an_extraction_cancelled_while_it_runs_writes_nothing(
    saver: Saver, site: Site, run: Callable[..., None], monkeypatch: pytest.MonkeyPatch
) -> None:
    url = fetched(saver, site, run)
    ((job, *_),) = jobs_of(saver)
    real = sandbox.run

    def cancelled(entry: str, data: bytes, wall_s: float) -> Any:
        found = real(entry, data, wall_s)
        admin_job(saver, job, "cancel")
        return found

    monkeypatch.setattr(sandbox, "run", cancelled)
    run(extracts_run=1)
    assert ([row[1] for row in jobs_of(saver)], versions(saver)) == (["cancelled"], [])
    assert resource(saver, url)[1:3] == ("partial", None)
    ((*_, ingestion, _, _, _),) = jobs_of(saver)
    assert [item["status"] for item in saver.status(str(ingestion))["items"]] == ["cancelled"]  # as shown


def test_a_lease_lost_while_the_page_was_cleaned_writes_nothing(
    saver: Saver, site: Site, run: Callable[..., None], engine: Engine, config: AppConfig
) -> None:
    url = fetched(saver, site, run)
    claimed = jobs.claim(engine, saver.account.workspace_id, [extracting.EXTRACT])
    assert claimed is not None
    lost = threading.Event()
    lost.set()
    assert isinstance(extracting.run(engine, config, claimed, lost), worker.Drop)
    assert (versions(saver), resource(saver, url)[1:3]) == ([], ("partial", None))


def test_a_page_with_no_language_leaves_the_resource_s_as_it_was(
    saver: Saver, site: Site, run: Callable[..., None]
) -> None:
    url = fetched(saver, site, run, FILLER.encode())
    revision = resource(saver, url)[3]
    run()
    ((made_id, *_),) = versions(saver)
    assert resource(saver, url)[1:5] == ("ready", made_id, revision + 1, None)


def test_an_administrator_s_retry_of_a_failed_extraction_makes_the_resource_ready(
    saver: Saver, site: Site, run: Callable[..., None], monkeypatch: pytest.MonkeyPatch
) -> None:
    url = fetched(saver, site, run)
    wall = extracting.WALL_S
    monkeypatch.setattr(extracting, "WALL_S", 0.001)
    for _ in range(3):
        run(extracts_run=1)
        due_now(saver)
    failed_for_good(saver, url, "PARSER_TIMEOUT")
    # its time back, the rest as it was: undo() would take the dns fixture's stub away too, and the next fetch would
    # ask the system's resolver for pages.test (a lookup beyond the test, ADR-050 point 7; it hangs with no network)
    monkeypatch.setattr(extracting, "WALL_S", wall)
    ((job, *_),) = jobs_of(saver)
    admin_job(saver, job, "retry")
    run()
    ((made_id, *_),) = versions(saver)
    assert resource(saver, url)[1:3] == ("ready", made_id)


@pytest.mark.parametrize("before", ["extracted", "needs_action"])
def test_a_failure_for_good_fails_only_a_partial_resource_with_no_version(
    saver: Saver, site: Site, run: Callable[..., None], engine: Engine, before: str
) -> None:
    """when_failed (as the worker and the reaper call it) leaves a resource with a body, or one in another state, as
    it is."""
    url = fetched(saver, site, run)
    made, *_ = resource(saver, url)
    if before == "extracted":
        run()  # its body there, partial as one with images missing is (docs/09 section 2)
        admin(saver, "UPDATE resources SET processing_state = 'partial' WHERE id = %s", made)
    else:
        admin(saver, "UPDATE resources SET processing_state = 'needs_action' WHERE id = %s", made)
    kept = resource(saver, url)[1:3]
    ws, payload = saver.account.workspace_id, jobs_of(saver)[0][4]
    with engine.begin() as conn:
        extracting._scope(conn, ws)
        jobs._when_failed(conn, extracting.EXTRACT, ws, payload, "PARSER_CRASHED")
    assert resource(saver, url)[1:3] == kept


@pytest.mark.parametrize(
    ("path", "source"),
    [("/a%zz", "/a%25zz"), ("/100%?q=%", "/100%25?q=%25"), ("/%7?%%41", "/%257?%25%41"), ("/%", "/%25")],
)
def test_a_page_fetched_from_an_address_with_a_lone_percent_gets_its_version(
    saver: Saver, site: Site, run: Callable[..., None], config: AppConfig, path: str, source: str
) -> None:
    """R1-F01: the fetch sends a % that starts no escape as the address had it, and the record keeps it (ADR-050 point
    3); the version's source is that address with each such % written %25 (canonical.checked takes every % as an
    escape), its escapes and its empty query as they are."""
    site.routes[path] = reply(200, ARTICLE, HTML)
    saver.save(link(site, path))
    run()
    ((_, job_state, _, code, payload, *_),) = jobs_of(saver)
    assert (job_state, code) == ("succeeded", None)
    _, fields, _ = record_of(saver, config, payload["artifact_id"])
    assert fields["WARC-Target-URI"] == link(site, path)
    ((_, _, _, ast, *_),) = versions(saver)
    assert ast["source"]["url"] == link(site, source)


@pytest.mark.parametrize("failing", ["NOT_HTML", "PARSER_TIMEOUT"])
def test_a_lease_lost_while_the_child_failed_writes_nothing(
    saver: Saver,
    site: Site,
    run: Callable[..., None],
    engine: Engine,
    config: AppConfig,
    monkeypatch: pytest.MonkeyPatch,
    failing: str,
) -> None:
    """R1-F02: the lease lost while the child ran, its failure is not written either (the job, the resource, the
    item): the worker drops the attempt, whatever the child answered."""
    if failing == "NOT_HTML":
        url = fetched(saver, site, run, b"plain text", ("Content-Type", "text/plain"))
    else:
        url = fetched(saver, site, run)
        monkeypatch.setattr(extracting, "WALL_S", 0.001)  # no child starts that soon
    claimed = jobs.claim(engine, saver.account.workspace_id, [extracting.EXTRACT])
    assert claimed is not None
    lost, raised = threading.Event(), []
    real = sandbox.run

    def losing(entry: str, data: bytes, wall_s: float) -> Any:
        lost.set()  # the heartbeat finds the lease lost while the child runs
        try:
            return real(entry, data, wall_s)
        except sandbox.Failed as failed:
            raised.append(failed.code)
            raise

    monkeypatch.setattr(sandbox, "run", losing)
    assert isinstance(extracting.run(engine, config, claimed, lost), worker.Drop)
    assert raised == [failing]
    assert resource(saver, url)[1:3] == ("partial", None)


REPOINT = "UPDATE resources SET source_artifact_id = %s WHERE id = %s"


def gone(saver: Saver, made: Any) -> None:
    """The resource deleted for good (its item no longer naming it)."""
    admin(saver, "UPDATE ingestion_items SET resource_id = NULL WHERE resource_id = %s", made)
    admin(saver, "DELETE FROM resources WHERE id = %s", made)


def another_original(saver: Saver, site: Site, run: Callable[..., None]) -> Any:
    """The original of another page of the workspace, saved apart (its hash not the first page's); its extract job
    cancelled, so that it never runs."""
    site.routes["/b"] = reply(200, ARTICLE, HTML)
    receipt = saver.save(link(site, "/b"))
    run(extracts_run=0)
    ((job, artifact),) = saver.rows(
        """SELECT j.id, r.source_artifact_id FROM jobs j JOIN ingestion_items i ON i.id = j.item_id
           JOIN resources r ON r.id = i.resource_id WHERE j.ingestion_id = %s AND j.type = 'extract'""",
        receipt["ingestion_id"],
    )
    admin_job(saver, job, "cancel")
    return artifact


@pytest.mark.parametrize(
    "change",
    [
        lambda saver, made, other: admin(saver, REPOINT, other, made),
        lambda saver, made, other: admin(saver, REPOINT, None, made),
        lambda saver, made, other: gone(saver, made),
    ],
    ids=["another original", "no original", "gone"],
)
def test_the_receipt_and_the_cancel_find_an_extract_job_by_one_rule(
    saver: Saver, site: Site, run: Callable[..., None], change: Callable[[Saver, Any, Any], Any]
) -> None:
    """R1-F03, R2-F07: both find an item's extract job by its key, the hash in it the original's its resource points
    at now (ADR-058 point 3). Its resource pointing at another original (another hash), at none, or gone, and the job
    cancelled by an administrator, neither finds it: the item shows processing, as its fetch left it, and the user's
    cancel ends it."""
    url = fetched(saver, site, run)
    made, *_ = resource(saver, url)
    other = another_original(saver, site, run)
    ((job, *_, ingestion, _, _, _), _) = jobs_of(saver)
    change(saver, made, other)
    admin_job(saver, job, "cancel")
    status = saver.status(str(ingestion))
    assert (status["status"], [item["status"] for item in status["items"]]) == ("processing", ["processing"])
    assert cancel(saver, str(ingestion)).status_code == 200
    status = saver.status(str(ingestion))
    assert (status["status"], [item["status"] for item in status["items"]]) == ("cancelled", ["cancelled"])


UNUSABLE = {  # a version's document spoiled as no stage writes one: each a whole statement
    "title false": "UPDATE content_versions SET canonical_ast = "
    "jsonb_set(canonical_ast, '{title}', 'false') WHERE resource_id = %s",
    "title an object": "UPDATE content_versions SET canonical_ast = "
    "jsonb_set(canonical_ast, '{title}', '{}') WHERE resource_id = %s",
    "title empty": "UPDATE content_versions SET canonical_ast = "
    "jsonb_set(canonical_ast, '{title}', '\"\"') WHERE resource_id = %s",
    "no title": "UPDATE content_versions SET canonical_ast = canonical_ast - 'title' WHERE resource_id = %s",
    "url a number": "UPDATE content_versions SET canonical_ast = "
    "jsonb_set(canonical_ast, '{source,url}', '7') WHERE resource_id = %s",
    "url empty": "UPDATE content_versions SET canonical_ast = "
    "jsonb_set(canonical_ast, '{source,url}', '\"\"') WHERE resource_id = %s",
    "no source": "UPDATE content_versions SET canonical_ast = canonical_ast - 'source' WHERE resource_id = %s",
    "title of 501 characters": "UPDATE content_versions SET canonical_ast = "
    "jsonb_set(canonical_ast, '{title}', to_jsonb(repeat('题', 501))) WHERE resource_id = %s",
}


@pytest.mark.parametrize("spoil", UNUSABLE)
def test_a_version_there_with_no_usable_title_titles_nothing(
    saver: Saver, site: Site, run: Callable[..., None], spoil: str
) -> None:
    """R1-F05, R2-F05: the version there is made current as it is (only its status is checked), so its title is read as
    JSON: one that is no text a resource can take, or no source address to tell it from, leaves the link (ADR-059 point
    1); the version is made current all the same."""
    url = fetched(saver, site, run)
    run()
    ((job, *_),) = jobs_of(saver)
    ((made_id, *_),) = versions(saver)
    made, *_ = resource(saver, url)
    admin(saver, UNUSABLE[spoil], made)
    admin(
        saver,
        "UPDATE resources SET current_version_id = NULL, processing_state = 'partial', title = %s WHERE id = %s",
        url,
        made,
    )
    revision = resource(saver, url)[3]
    admin(saver, "UPDATE jobs SET state = 'queued', next_run_at = now() WHERE id = %s", job)
    run()
    assert [row[1:4] for row in jobs_of(saver)] == [("succeeded", 2, None)]
    assert [row[0] for row in versions(saver)] == [made_id]
    assert resource(saver, url)[1:4] + resource(saver, url)[5:6] == ("ready", made_id, revision + 1, url)


@pytest.mark.parametrize("body", [FILLER, "<p>x</p>"], ids=["an article", "kept as a link"])
def test_a_page_s_title_of_500_characters_is_the_resource_s_whole(
    saver: Saver, site: Site, run: Callable[..., None], body: str
) -> None:
    """A document's title is at most 500 characters, as a resource's is: one of the full length is taken whole, by an
    article's version made current and by a page kept as a link alike (R1-F07)."""
    title = "题" * extract.TITLE_MAX
    url = fetched(saver, site, run, f"<html><head><title>{title}</title></head><body>{body}</body></html>".encode())
    run()
    made = versions(saver)
    assert (kept(saver, url)[0], len(made)) == (("article", 1) if body == FILLER else ("website", 0))
    assert resource(saver, url)[5] == title


def test_a_version_there_is_used_without_cleaning_the_page_again(
    saver: Saver,
    site: Site,
    run: Callable[..., None],
    engine: Engine,
    config: AppConfig,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """R1-F04, R2-F08: the stage looks for the version of the same original, parser and pipeline first (docs/09
    section 4), and makes it current with neither the child nor the store (neither could be had now); the resource
    takes that version's language, and its title when its own is still the link (ADR-059)."""
    url = fetched(saver, site, run)
    run()
    ((job, *_),) = jobs_of(saver)
    ((made_id, *_),) = versions(saver)
    made, *_ = resource(saver, url)
    admin(
        saver,
        "UPDATE resources SET current_version_id = NULL, content_language = 'en', title = %s WHERE id = %s",
        url,
        made,
    )
    revision = resource(saver, url)[3]

    def unused(entry: str, data: bytes, wall_s: float) -> Any:
        raise AssertionError("the page cleaned again")

    monkeypatch.setattr(sandbox, "run", unused)
    admin(saver, "UPDATE jobs SET state = 'queued', next_run_at = now() WHERE id = %s", job)
    unstored = {extracting.EXTRACT: extracting.handler(config.model_copy(update={"object_store_path": None}), engine)}
    assert worker.cycle(engine, unstored, timedelta(seconds=30))
    assert [row[1:4] for row in jobs_of(saver)] == [("succeeded", 2, None)]
    assert [row[0] for row in versions(saver)] == [made_id]
    assert resource(saver, url)[1:6] == ("ready", made_id, revision + 1, "zh-CN", "页的标题")


@pytest.mark.parametrize("status", ["candidate", "rejected"])
def test_a_version_there_that_is_not_validated_is_not_made_current(
    saver: Saver, site: Site, run: Callable[..., None], status: str
) -> None:
    """R1-F04: a version of the same original, parser and pipeline that is not validated holds the key a new one would
    take: it is not made current, and the job fails (version_not_validated), the resource failed."""
    url = fetched(saver, site, run)
    run()
    ((job, *_),) = jobs_of(saver)
    ((made_id, *_),) = versions(saver)
    made, *_ = resource(saver, url)
    admin(saver, "UPDATE resources SET current_version_id = NULL, processing_state = 'partial' WHERE id = %s", made)
    admin(saver, "UPDATE content_versions SET status = %s WHERE id = %s", status, made_id)
    admin(saver, "UPDATE jobs SET state = 'queued', next_run_at = now() WHERE id = %s", job)
    run(extracts_run=1)
    assert [row[1:4] for row in jobs_of(saver)] == [("failed", 2, "version_not_validated")]
    assert [(row[0], row[10]) for row in versions(saver)] == [(made_id, status)]
    assert resource(saver, url)[1:3] == ("failed", None)


def test_the_write_back_checks_the_resource_under_its_lock(saver: Saver, site: Site, run: Callable[..., None]) -> None:
    """R1-F07: another transaction holds the resource's row and points it at no original; the write-back waits for it
    (FOR UPDATE), then reads it as committed: no version, the resource as the other left it. Read without the lock,
    the write-back would see the row as it was, write the version and make it current once the other committed."""
    url = fetched(saver, site, run)
    made, *_ = resource(saver, url)
    with saver.db.admin() as holder, holder.transaction():
        holder.execute("SELECT 1 FROM resources WHERE id = %s FOR UPDATE", (made,))
        holder.execute("UPDATE resources SET source_artifact_id = NULL WHERE id = %s", (made,))
        extraction = behind(saver, holder, lambda: run(extracts_run=1))
    extraction.finish()
    assert ([row[1] for row in jobs_of(saver)], versions(saver)) == (["succeeded"], [])
    assert resource(saver, url)[1:3] == ("partial", None)
    ended(saver)


def test_a_title_changed_while_the_write_back_waits_is_kept(saver: Saver, site: Site, run: Callable[..., None]) -> None:
    """R3-F06: another transaction holds the resource's row and changes only its title, as a user's edit does; the
    write-back waits for it (FOR UPDATE), then compares the title as committed (MAKE_CURRENT): the version is made
    current, revision one more than the edit left it, the title the user's."""
    url = fetched(saver, site, run)
    made, *_ = resource(saver, url)
    revision = resource(saver, url)[3]
    with saver.db.admin() as holder, holder.transaction():
        holder.execute("SELECT 1 FROM resources WHERE id = %s FOR UPDATE", (made,))
        holder.execute(
            "UPDATE resources SET title = %s, revision = revision + 1, user_revision = user_revision + 1 WHERE id = %s",
            ("使用者的标题", made),
        )
        extraction = behind(saver, holder, lambda: run(extracts_run=1))
    extraction.finish()
    ((made_id, *_),) = versions(saver)
    assert [row[1] for row in jobs_of(saver)] == ["succeeded"]
    assert resource(saver, url)[1:4] + resource(saver, url)[5:6] == ("ready", made_id, revision + 2, "使用者的标题")
    ended(saver)


def test_a_page_with_no_language_leaves_the_resource_s_language_set_before(
    saver: Saver, site: Site, run: Callable[..., None]
) -> None:
    """R1-F08: a language the resource had stays when the page names none."""
    url = fetched(saver, site, run, FILLER.encode())
    admin(saver, "UPDATE resources SET content_language = 'en' WHERE id = %s", resource(saver, url)[0])
    revision = resource(saver, url)[3]
    run()
    ((made_id, *_),) = versions(saver)
    assert resource(saver, url)[1:5] == ("ready", made_id, revision + 1, "en")


def test_a_record_the_parent_cannot_read_is_not_trusted(
    saver: Saver, site: Site, run: Callable[..., None], monkeypatch: pytest.MonkeyPatch
) -> None:
    """R1-F06: the child answered, but the parent cannot read the record's head from the original it checked: the
    child read another, or lied (PARSER_OUTPUT)."""
    url = fetched(saver, site, run)

    def unread(record: bytes) -> page.Captured:
        raise page.NotAPage("WARC_INVALID")

    monkeypatch.setattr(page, "read_record", unread)  # the parent's: the child reads with its own
    run(extracts_run=1)
    failed_for_good(saver, url, "PARSER_OUTPUT")


@pytest.mark.parametrize("body", [ARTICLE, SHORT], ids=["an article", "a short page"])
def test_a_version_not_validated_written_meanwhile_is_not_made_current(
    saver: Saver, site: Site, run: Callable[..., None], monkeypatch: pytest.MonkeyPatch, body: bytes
) -> None:
    """R1-F04: while the child ran, the version of the same original, parser and pipeline was written, not validated:
    the write-back finds it under the resource's lock and does not make it current; the attempt is tried again
    (handler_error), and the next one fails the job (version_not_validated)."""
    url = fetched(saver, site, run, body)
    made, *_ = resource(saver, url)
    real = sandbox.run

    def meanwhile(entry: str, data: bytes, wall_s: float) -> Any:
        found = real(entry, data, wall_s)
        admin(
            saver,
            """INSERT INTO content_versions(workspace_id, resource_id, raw_artifact_id, canonical_ast, content_hash,
                                            source_hash, parser_version, pipeline_version, status, author_kind)
               SELECT r.workspace_id, r.id, a.id, '{}', repeat('0', 64), a.sha256, %s, %s, 'rejected', 'parser'
               FROM resources r JOIN artifacts a ON a.id = r.source_artifact_id WHERE r.id = %s""",
            extracting.PARSER_VERSION,
            extracting.PIPELINE_VERSION,
            made,
        )
        return found

    monkeypatch.setattr(sandbox, "run", meanwhile)
    run(extracts_run=1)
    assert [row[1:4] for row in jobs_of(saver)] == [("retry_wait", 1, "handler_error")]
    assert resource(saver, url)[1:3] == ("partial", None)
    due_now(saver)
    run(extracts_run=1)
    assert [row[1:4] for row in jobs_of(saver)] == [("failed", 2, "version_not_validated")]
    assert resource(saver, url)[1:3] == ("failed", None)


@pytest.mark.parametrize("when", ["before", "while the page was cleaned", "while the write-back waited"])
def test_a_resource_pointed_at_another_original_gets_no_version_of_this_one(
    saver: Saver, site: Site, run: Callable[..., None], monkeypatch: pytest.MonkeyPatch, when: str
) -> None:
    """R2-F07: the resource points at another original of the workspace (another hash) before the attempt, while the
    child ran, or while the write-back waited for its row: this job's original is not made its version, and the item
    ends all the same."""
    url = fetched(saver, site, run)
    made, *_ = resource(saver, url)
    other = another_original(saver, site, run)
    if when == "before":
        admin(saver, REPOINT, other, made)
        run()
    elif when == "while the page was cleaned":
        real = sandbox.run

        def meanwhile(entry: str, data: bytes, wall_s: float) -> Any:
            found = real(entry, data, wall_s)
            admin(saver, REPOINT, other, made)
            return found

        monkeypatch.setattr(sandbox, "run", meanwhile)
        run()
    else:
        with saver.db.admin() as holder, holder.transaction():
            holder.execute("SELECT 1 FROM resources WHERE id = %s FOR UPDATE", (made,))
            holder.execute(REPOINT, (other, made))
            extraction = behind(saver, holder, lambda: run(extracts_run=1))
        extraction.finish()
    assert ([row[1] for row in jobs_of(saver)], versions(saver)) == (["succeeded", "cancelled"], [])
    assert resource(saver, url)[1:3] + resource(saver, url)[6:] == ("partial", None, other)
    ((*_, ingestion, _, _, _), _) = jobs_of(saver)
    status = saver.status(str(ingestion))
    assert (status["status"], [item["status"] for item in status["items"]]) == ("completed", ["succeeded"])


def test_a_version_used_is_read_under_its_row_s_lock(saver: Saver, site: Site, run: Callable[..., None]) -> None:
    """R2-F01: the version there is made current under its row's lock (FOR SHARE): another transaction that holds the
    row and rejects the version is waited for, and the write-back reads it as committed: it is not made current, the
    attempt is tried again (handler_error) and the next fails the job (version_not_validated). Read without the lock,
    the write-back would not wait, and would make the rejected version current."""
    url = fetched(saver, site, run)
    run()
    ((job, *_),) = jobs_of(saver)
    ((made_id, *_),) = versions(saver)
    made, *_ = resource(saver, url)
    admin(saver, "UPDATE resources SET current_version_id = NULL, processing_state = 'partial' WHERE id = %s", made)
    admin(saver, "UPDATE jobs SET state = 'queued', next_run_at = now() WHERE id = %s", job)
    with saver.db.admin() as holder, holder.transaction():
        holder.execute("UPDATE content_versions SET status = 'rejected' WHERE id = %s", (made_id,))
        extraction = behind(saver, holder, lambda: run(extracts_run=1))
    extraction.finish()
    assert [row[1:4] for row in jobs_of(saver)] == [("retry_wait", 2, "handler_error")]
    assert resource(saver, url)[1:3] == ("partial", None)
    due_now(saver)
    run(extracts_run=1)
    assert [row[1:4] for row in jobs_of(saver)] == [("failed", 3, "version_not_validated")]
    assert [(row[0], row[10]) for row in versions(saver)] == [(made_id, "rejected")]
    assert resource(saver, url)[1:3] == ("failed", None)


@pytest.mark.parametrize("where", ["reading the resource", "using the version there", "reading the store", "checking"])
def test_a_lease_lost_anywhere_in_the_attempt_writes_nothing(
    saver: Saver,
    site: Site,
    run: Callable[..., None],
    engine: Engine,
    config: AppConfig,
    monkeypatch: pytest.MonkeyPatch,
    where: str,
) -> None:
    """R2-F02: the heartbeat finds the lease lost (the database may still hold it) as the attempt reads the resource
    (one that no longer wants its body), finds the version there, reads the store (it cannot), or checks the child's
    answer: the attempt is dropped, whatever it came to (ADR-058 point 4)."""
    url = fetched(saver, site, run)
    made, *_ = resource(saver, url)
    before = versions(saver)
    lost, used = threading.Event(), config
    if where == "reading the resource":
        admin(saver, "UPDATE resources SET type = 'website', subtype = 'bookmark' WHERE id = %s", made)
    elif where == "using the version there":
        run()
        ((job, *_),) = jobs_of(saver)
        before = versions(saver)
        admin(saver, "UPDATE resources SET current_version_id = NULL, processing_state = 'partial' WHERE id = %s", made)
        admin(saver, "UPDATE jobs SET state = 'queued', next_run_at = now() WHERE id = %s", job)
    elif where == "reading the store":
        used = config.model_copy(update={"object_store_path": None})
    if where == "checking":
        real_read = page.read_record

        def read(record: bytes) -> page.Captured:
            lost.set()  # after the child answered
            return real_read(record)

        monkeypatch.setattr(page, "read_record", read)  # the parent's: the child reads with its own
    else:
        real_scope = extracting._scope

        def scope(conn: Any, ws: Any) -> None:
            lost.set()  # as the attempt begins to read
            real_scope(conn, ws)

        monkeypatch.setattr(extracting, "_scope", scope)
    state = resource(saver, url)[1:4]
    claimed = jobs.claim(engine, saver.account.workspace_id, [extracting.EXTRACT])
    assert claimed is not None
    assert isinstance(extracting.run(engine, used, claimed, lost), worker.Drop)
    assert (versions(saver), resource(saver, url)[1:4]) == (before, state)


@pytest.mark.parametrize(
    ("comes_to", "waits_for"),
    [("a version", "resources"), ("no version", "ingestions"), ("a version", "jobs"), ("no version", "jobs")],
)
def test_a_lease_lost_while_the_write_back_waited_writes_nothing(
    saver: Saver,
    site: Site,
    run: Callable[..., None],
    engine: Engine,
    config: AppConfig,
    comes_to: str,
    waits_for: str,
) -> None:
    """R2-F02, R3-F01: the attempt came to a version, or to none (the resource no longer an article); its write-back
    waits for a row another transaction holds (the resource's, the save's, or the job's, which the write-back takes
    last), and the heartbeat finds the lease lost meanwhile: under the locks it waited for, the write-back sees it and
    rolls back (LeaseLost: the worker writes nothing), the job and the item as the database has them."""
    url = fetched(saver, site, run)
    made, *_ = resource(saver, url)
    ((*_, ingestion, _, _, _),) = jobs_of(saver)
    if comes_to == "no version":
        admin(saver, NOT_AN_ARTICLE, made)
    claimed = jobs.claim(engine, saver.account.workspace_id, [extracting.EXTRACT])
    assert claimed is not None
    lost = threading.Event()
    outcome = extracting.run(engine, config, claimed, lost)
    assert isinstance(outcome, worker.Done)
    lock = {
        "resources": ("SELECT 1 FROM resources WHERE id = %s FOR UPDATE", made),
        "ingestions": ("SELECT 1 FROM ingestions WHERE id = %s FOR UPDATE", ingestion),
        "jobs": ("SELECT 1 FROM jobs WHERE id = %s FOR UPDATE", claimed.id),
    }[waits_for]
    with saver.db.admin() as holder, holder.transaction():
        holder.execute(lock[0], (lock[1],))
        written = behind(saver, holder, lambda: jobs.complete(engine, claimed, outcome.write))
        lost.set()
    with pytest.raises(jobs.LeaseLost):
        written.finish()
    assert ([row[1] for row in jobs_of(saver)], versions(saver)) == (["running"], [])
    assert resource(saver, url)[1:3] == ("partial", None)
    assert saver.status(str(ingestion))["status"] == "processing"


def test_an_answer_for_an_original_that_is_not_a_page_is_not_trusted(
    saver: Saver, site: Site, run: Callable[..., None], monkeypatch: pytest.MonkeyPatch
) -> None:
    """R2-F05: the original is no page (text/plain); a child that answers a document for it all the same, of the
    record's address and time, lied: the parent reads the record's media type itself (PARSER_OUTPUT)."""
    url = fetched(saver, site, run, b"plain text", ("Content-Type", "text/plain"))
    real = sandbox.run
    plain, html = b"\r\nContent-Type: text/plain\r\n", b"\r\nContent-Type: text/html\r\n"

    def as_html(entry: str, data: bytes, wall_s: float) -> Any:
        assert data.count(plain) == 1
        return real(entry, data.replace(plain, html), wall_s)

    monkeypatch.setattr(sandbox, "run", as_html)
    run(extracts_run=1)
    failed_for_good(saver, url, "PARSER_OUTPUT")


PICTURED = (
    '<html lang="zh-CN"><body><article><h1>标题</h1><p>正文第一段。</p><img src="/i.png" alt="图">'
    f'<blockquote><p>引用</p><img src="/j.png" alt="二"></blockquote>{FILLER}</article></body></html>'
).encode()


def test_a_page_s_images_are_missing_naming_no_artifact(saver: Saver, site: Site, run: Callable[..., None]) -> None:
    """The stage archives no image (image localization is not this slice's): each is missing, naming no artifact."""
    url = fetched(saver, site, run, PICTURED)
    run()
    ((made_id, _, _, ast, *_),) = versions(saver)
    images = [block["attrs"] for block in canonical.walk(ast["blocks"]) if block["type"] == "image"]
    assert [(image["image_state"], image["artifact_id"], image["alt"]) for image in images] == [
        ("missing", None, "图"),
        ("missing", None, "二"),
    ]
    assert resource(saver, url)[1:3] == ("ready", made_id)


@pytest.mark.parametrize(
    ("where", "state", "named"),
    [
        (lambda blocks: blocks[2], "archived", True),
        (lambda blocks: blocks[3]["children"][1], "archived", True),
        (lambda blocks: blocks[2], "missing", True),
        (lambda blocks: blocks[3]["children"][1], "excluded", False),
    ],
    ids=["archived", "archived in a quote", "missing naming an artifact", "excluded"],
)
def test_an_image_the_stage_did_not_make_is_not_trusted(
    saver: Saver,
    site: Site,
    run: Callable[..., None],
    monkeypatch: pytest.MonkeyPatch,
    where: Callable[[list[Any]], dict[str, Any]],
    state: str,
    named: bool,
) -> None:
    """R2-F06: an image that names an artifact would name one no version_artifacts row holds (docs/06), and one in
    another state is not the stage's: the child lied (PARSER_OUTPUT), however well its hash is made."""
    url = fetched(saver, site, run, PICTURED)
    real = sandbox.run

    def made_up(entry: str, data: bytes, wall_s: float) -> Any:
        found = real(entry, data, wall_s)
        image = where(found["blocks"])
        assert image["type"] == "image"
        _attrs(image, image["attrs"] | {"image_state": state, "artifact_id": str(uuid.uuid4()) if named else None})
        return found

    monkeypatch.setattr(sandbox, "run", made_up)
    run(extracts_run=1)
    failed_for_good(saver, url, "PARSER_OUTPUT")


def test_a_locator_of_2048_characters_is_a_report_s(
    saver: Saver, site: Site, run: Callable[..., None], monkeypatch: pytest.MonkeyPatch
) -> None:
    """R2-F04: the bound is extract's own (a locator's last 2048 characters): one that long is kept."""
    url = fetched(saver, site, run)
    real = sandbox.run

    def long(entry: str, data: bytes, wall_s: float) -> Any:
        found = real(entry, data, wall_s)
        found["report"]["removed"][0]["locator"] = "x" * 2048
        return found

    monkeypatch.setattr(sandbox, "run", long)
    run()
    ((made_id, *_, report, _, _),) = versions(saver)
    assert report["removed"][0]["locator"] == "x" * 2048
    assert resource(saver, url)[1:3] == ("ready", made_id)


def test_an_attempt_that_raised_once_the_lease_was_lost_writes_nothing(
    saver: Saver,
    site: Site,
    run: Callable[..., None],
    engine: Engine,
    config: AppConfig,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """R3-F02: the heartbeat finds the lease lost, and the attempt then raises (here the child cannot be started): the
    handler drops the attempt itself (worker.Drop, not the error: ADR-058 point 4), and the worker writes nothing, not
    even at the job's last attempt (no handler_error, the resource not failed). The worker's own check before it
    writes back (ADR-050 point 2) would drop the error too, so what the handler returns is checked as well (landing
    review R1 F04)."""
    url = fetched(saver, site, run)
    ((job, *_),) = jobs_of(saver)
    admin(saver, "UPDATE jobs SET attempt = max_attempts - 1 WHERE id = %s", job)
    events: list[threading.Event] = []
    returned: list[worker.Outcome] = []

    def unstartable(entry: str, data: bytes, wall_s: float) -> Any:
        events[0].set()  # the worker's own event: its heartbeat finds the lease lost
        raise OSError("the child cannot be started")

    def handled(claimed: jobs.Claimed, lost: threading.Event) -> worker.Outcome:
        events.append(lost)
        outcome = extracting.run(engine, config, claimed, lost)
        returned.append(outcome)
        return outcome

    monkeypatch.setattr(sandbox, "run", unstartable)
    assert worker.cycle(engine, {extracting.EXTRACT: worker.Handler(handled)}, timedelta(seconds=30))
    assert [type(outcome) for outcome in returned] == [worker.Drop]
    assert [row[1:4] for row in jobs_of(saver)] == [("running", 3, None)]
    assert resource(saver, url)[1:3] == ("partial", None)


def test_an_unsafe_role_found_is_raised_though_the_lease_was_lost(
    saver: Saver,
    site: Site,
    run: Callable[..., None],
    engine: Engine,
    config: AppConfig,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """R3-F02: the worker stops on a role that could bypass row-level security, wherever it is found: that error is
    not dropped with the attempt."""
    fetched(saver, site, run)
    claimed = jobs.claim(engine, saver.account.workspace_id, [extracting.EXTRACT])
    assert claimed is not None
    lost = threading.Event()

    def unsafe(entry: str, data: bytes, wall_s: float) -> Any:
        lost.set()
        raise RuntimeRoleError("found")

    monkeypatch.setattr(sandbox, "run", unsafe)
    with pytest.raises(RuntimeRoleError):
        extracting.run(engine, config, claimed, lost)


@pytest.mark.parametrize("ends", ["with its version", "failed for good"])
def test_the_resource_is_never_dated_before_what_its_write_back_waited_for(
    saver: Saver, site: Site, run: Callable[..., None], ends: str
) -> None:
    """R3-F06: the write-back waits for the resource's row, which another transaction holds and dates (a save merging
    into it does so); the resource's updated_at is never before that date: it is taken once the row is locked, with
    its version and when the extraction fails for good. It is not before a moment taken later in that transaction
    either, which a write-back that does not date the resource would leave it before (closing check C-F02)."""
    if ends == "with its version":
        url = fetched(saver, site, run)
    else:
        url = fetched(saver, site, run, b"plain text", ("Content-Type", "text/plain"))
    made, *_ = resource(saver, url)
    with saver.db.admin() as holder, holder.transaction():
        holder.execute("SELECT 1 FROM resources WHERE id = %s FOR UPDATE", (made,))
        extraction = behind(saver, holder, lambda: run(extracts_run=1))
        dated = holder.execute(
            "UPDATE resources SET updated_at = clock_timestamp() WHERE id = %s RETURNING updated_at", (made,)
        ).fetchone()
        later = holder.execute("SELECT clock_timestamp()").fetchone()  # the row still held
    assert dated is not None and later is not None and later[0] > dated[0]
    extraction.finish()
    ((state, changed),) = saver.rows(
        "SELECT processing_state, updated_at FROM resources WHERE workspace_id = %s AND id = %s",
        saver.account.workspace_id,
        made,
    )
    assert (state, changed >= later[0]) == ("ready" if ends == "with its version" else "failed", True)


@pytest.mark.parametrize("body", [ARTICLE, SHORT], ids=["an article", "a short page"])
@pytest.mark.parametrize("titled", [False, True], ids=["no title", "its own title"])
def test_a_version_written_meanwhile_is_used(
    saver: Saver, site: Site, run: Callable[..., None], monkeypatch: pytest.MonkeyPatch, titled: bool, body: bytes
) -> None:
    """R3-F08: while the child ran, another run wrote the validated version of the same original, parser and pipeline
    (its language another): the write-back finds it (the key's conflict) and makes it current at once. The job
    succeeds at its first attempt, no second version, the original its source once, the resource's revision one more,
    its language that version's, and its title (ADR-059: a version with none titles nothing); the item ends."""
    url = fetched(saver, site, run, body)
    made, *_ = resource(saver, url)
    revision = resource(saver, url)[3]
    real = sandbox.run
    ast = {"language": "en"} | ({"title": "另一次的标题", "source": {"url": url}} if titled else {})

    def meanwhile(entry: str, data: bytes, wall_s: float) -> Any:
        found = real(entry, data, wall_s)
        admin(
            saver,
            """INSERT INTO content_versions(workspace_id, resource_id, raw_artifact_id, canonical_ast, content_hash,
                                            source_hash, parser_version, pipeline_version, status, author_kind)
               SELECT r.workspace_id, r.id, a.id, CAST(%s AS jsonb), repeat('0', 64), a.sha256, %s, %s,
                      'validated', 'parser'
               FROM resources r JOIN artifacts a ON a.id = r.source_artifact_id WHERE r.id = %s""",
            json.dumps(ast),
            extracting.PARSER_VERSION,
            extracting.PIPELINE_VERSION,
            made,
        )
        return found

    monkeypatch.setattr(sandbox, "run", meanwhile)
    run(extracts_run=1)
    ((there, *_),) = versions(saver)
    assert [row[1:4] for row in jobs_of(saver)] == [("succeeded", 1, None)]
    assert resource(saver, url)[1:6] == ("ready", there, revision + 1, "en", "另一次的标题" if titled else url)
    sources = "SELECT version_id, artifact_id, role FROM version_artifacts WHERE workspace_id = %s"
    assert saver.rows(sources, saver.account.workspace_id) == [(there, resource(saver, url)[6], "source")]
    ended(saver)


def test_a_folded_promotion_is_kept_in_the_version(saver: Saver, site: Site, run: Callable[..., None]) -> None:
    """ADR-056 point 10: a follow promotion is kept folded (a paragraph, attrs.folded true), listed in the report."""
    body = f"<article><h1>标题</h1><p>正文第一段，足够长的正文。</p>{FILLER}<p>欢迎关注我们</p></article>".encode()
    url = fetched(saver, site, run, body)
    run()
    ((made_id, _, _, ast, *_, report, _, _),) = versions(saver)
    folded = [(block["type"], block["text"], block["id"]) for block in canonical.walk(ast["blocks"])
              if "folded" in block["attrs"]]  # fmt: skip
    assert [kind_text for *kind_text, _ in folded] == [["paragraph", "欢迎关注我们"]]
    marks = [block["attrs"]["folded"] for block in canonical.walk(ast["blocks"]) if "folded" in block["attrs"]]
    assert marks == [True] and type(marks[0]) is bool  # stored true, not 1 (closing check C-F01)
    assert report["folded"] == [folded[0][2]]
    assert resource(saver, url)[1:3] == ("ready", made_id)


def test_a_page_whose_charset_was_written_quoted_is_read_in_it(
    saver: Saver, site: Site, run: Callable[..., None]
) -> None:
    """The fetch job writes a charset that is no token as a quoted string (ADR-050 point 3): the extract job reads the
    original back and decodes the page in it (landing review R1 F01). Its text is over SHORT_CHARS, so the page is kept
    as an article (ADR-060), not as a link."""
    text = " ".join(["Zażółć gęślą jaźń: zdanie dość długie, aby było treścią strony."] * 9)
    body = f"<article><p>{text}</p></article>".encode("iso-8859-2")
    url = fetched(saver, site, run, body, ("Content-Type", 'text/html; charset="ISO_8859-2:1987"'))
    run()
    assert [row[1:4] for row in jobs_of(saver)] == [("succeeded", 1, None)]
    ((made_id, _, _, ast, *_),) = versions(saver)
    assert [block["text"] for block in canonical.walk(ast["blocks"])] == [text]
    assert resource(saver, url)[1:3] == ("ready", made_id)


def test_a_failure_written_back_once_the_lease_was_lost_while_it_waited_writes_nothing(
    saver: Saver, site: Site, run: Callable[..., None], engine: Engine, config: AppConfig
) -> None:
    """The attempt fails for good (the original is no page: NOT_HTML) and the handler returns that; its write-back (the
    job failed, and with it the resource and the item: when_failed) waits for the resource's row another transaction
    holds, and the heartbeat finds the lease lost meanwhile. Though the database still holds the lease, the worker's
    check under the locks (worker._before_commit, ADR-050 point 2) sees it and rolls the write-back back whole: the job,
    the resource and the save as they were (ADR-058; landing review R2-F01)."""
    url = fetched(saver, site, run, b"plain text", ("Content-Type", "text/plain"))
    made, *_ = resource(saver, url)
    ((*_, ingestion, _, _, _),) = jobs_of(saver)
    events: list[threading.Event] = []
    returned: list[worker.Outcome] = []

    def handled(claimed: jobs.Claimed, lost: threading.Event) -> worker.Outcome:
        events.append(lost)
        outcome = extracting.run(engine, config, claimed, lost)
        returned.append(outcome)
        return outcome

    handlers = {extracting.EXTRACT: worker.Handler(handled)}
    with saver.db.admin() as holder, holder.transaction():
        holder.execute("SELECT 1 FROM resources WHERE id = %s FOR UPDATE", (made,))
        cycled = behind(saver, holder, lambda: worker.cycle(engine, handlers, timedelta(seconds=30)))
        # the handler has returned: what waits for the lock is the write-back of its failure
        assert [(type(outcome), getattr(outcome, "code", None)) for outcome in returned] == [(worker.Fail, "NOT_HTML")]
        events[0].set()  # the worker's own event: its heartbeat finds the lease lost
    assert cycled.finish()
    assert [row[1:4] for row in jobs_of(saver)] == [("running", 1, None)]
    assert resource(saver, url)[1:3] == ("partial", None)
    assert saver.status(str(ingestion))["status"] == "processing"
