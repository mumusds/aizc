"""T060 (R060, D09) against the live database, the parsing child and a local site the test controls: a video page's
link is saved as a website of subtype video, its link, title and description alone: the metadata job reads its page's
public metadata (ADR-081 point 1), and nothing more is fetched or kept. The video file the page points to (og:video,
<video>, <source>) is never asked for; no fetch job is queued, no original kept, no version made."""

from collections.abc import Callable

import pytest
from test_fetch import Site, reply
from test_fetch_job import HTML, alone, config, dns, engine, fetch_count, saver, site, sites
from test_ingestions_api import Saver
from test_metadata_job import nothing_kept, resource, run

__all__ = ["alone", "config", "dns", "engine", "run", "saver", "site", "sites"]  # fixtures
# A video page: its title and description, and its video file named three ways.
VIDEO_PAGE = (
    "<html lang='zh'><head><title>一个视频</title><meta property='og:description' content='视频的简介'>"
    "<meta property='og:video' content='{file}'><meta property='og:video:url' content='{file}'></head>"
    "<body><video src='{file}' controls><source src='{file}' type='video/mp4'></video></body></html>"
)


@pytest.mark.parametrize(
    ("host", "path"),
    [("www.youtube.com", "/watch?v=abc"), ("youtu.be", "/abc"), ("www.bilibili.com", "/video/BV1xx411c7mD")],
    ids=["youtube", "youtu.be", "bilibili"],
)
def test_a_video_page_is_kept_as_its_link_title_and_description_and_its_video_is_never_asked_for(
    saver: Saver, site: Site, dns: dict[str, list[list[str]]], run: Callable[..., None], host: str, path: str
) -> None:
    dns[host] = [["127.0.0.1"]]
    url, file = f"http://{host}:{site.port}{path}", f"http://{host}:{site.port}/v.mp4"
    site.routes[path] = reply(200, VIDEO_PAGE.format(file=file).encode(), HTML)
    site.routes["/v.mp4"] = reply(200, b"\0" * 1024, ("Content-Type", "video/mp4"))
    saver.save(url)
    run(turns=0)
    _, kind, subtype, state, revision, *rest = resource(saver, url)
    assert (kind, subtype, state, rest[:2]) == ("website", "video", "partial", [url, None])
    run()
    assert resource(saver, url)[3:] == ("ready", revision + 1, "一个视频", "视频的简介", "zh", None, None)
    nothing_kept(saver)
    assert [(method, sent) for method, sent, _ in site.requests] == [("GET", path)]  # the page, once; never the file
    assert fetch_count(saver) == 1
    jobs = saver.rows(
        "SELECT type, state FROM jobs WHERE workspace_id = %s ORDER BY created_at", saver.account.workspace_id
    )
    # No fetch, extract or images job: a website is not fetched (ADR-050 point 1); the intent job is the save's own.
    assert sorted(jobs) == [("ingest", "succeeded"), ("intent", "queued"), ("metadata", "succeeded")]
