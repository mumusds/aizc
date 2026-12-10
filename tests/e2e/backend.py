"""The real API for the end-to-end tests (G4): a new database built the way the live tests build one
(tests/conftest.py, docs/21: roles, migrations, grants), the accounts the tests sign in with, the API on 127.0.0.1
behind the web app's preview server, and the worker running the pipeline's jobs beside it (T001: the saves' first
jobs; T006: their articles' fetches, each page the tests' stand-in for the web, conftest.page_double, so no request
leaves for it, and each original kept in a directory of this process's own; T033: the files saved from the command
bar, uploaded into that directory and converted, each in a child process of its own, as the worker converts them).
The database is dropped, and that directory removed, when the process is stopped.

usage: TV_E2E_ACCOUNTS=<accounts file> uv run --frozen python tests/e2e/backend.py <port> <public origin>
Needs TECHVAULT_TEST_DATABASE_URL, as the live tests do. A test can hold the worker back to see a save's job queued
first: while the directory TV_E2E_WORKER_PAUSE names holds a file <pid>-<id>.hold of a live process, the worker takes
no job, and it answers each with <pid>-<id>.held, made between cycles, so the test knows no cycle is under way. Each
test lets go of its own hold only; a hold whose process is gone (killed before it let go) is dropped; the worker goes
on once none is left.

The model tests' accounts (MODELED, T029) have AI on, remote models allowed and a remote fake entry with prices; the
instance lists a fake host model (FAKE_HOST). One fake model (ADR-036 point 10) is registered with the API and the
worker, which runs the probe jobs with it: no request leaves for a real model, and nothing is charged.

The retry tests' accounts (FAILING) have their saves fail (T035, ADR-040): in their workspaces a save's job fails for
good (handler_error, as a handler's failure with no retry of its own) until the test lets them go, in the same
directory, with a file <pid>-<username>.release of a live process; then their jobs run as anywhere. The double lives
here, not in the product's code (backend/app).

The blocked test's accounts (BLOCKING) cannot have their articles' pages (T006, ADR-053): in their workspaces every
fetch is refused as an address the fetcher does not reach (FETCH_BLOCKED), nothing sent, until the test lets them go
the same way; then their pages come from the stand-in as anywhere. The batch test's accounts (BATCHING, T003) are
refused so only for links on PAGELESS: some items of a batch have their pages, some do not.

The annotation test's accounts (ANNOTATING, T027) have AI on and generation for public content routed to the remote
fake entry; every article's page is MARKED_PAGE, and the fake (Structuring) answers the structure request about its
version by merging its first two paragraphs: each article gets two versions, the rules' and the structured one, current
(ADR-062), for highlights to be made on and to move, or to wait, when the rules' one is made current again (ADR-078).

The API answers only once the worker has done a first cycle, and a worker that fails stops the API: a save would get its
202 with no worker to do its job. Stopping fits in Playwright's grace (tests/e2e/playwright.config.ts): the API, then
the worker (its cycle ends), then the database, dropped WITH (FORCE) so that a worker still in a transaction cannot
keep it, its connection and statements bounded (build_database's drop_within); a drop that does not end in time
says what it left, and the exit is not 0.
"""

import dataclasses
import json
import os
import secrets
import shutil
import signal
import sys
import tempfile
import threading
import traceback
import uuid
from collections.abc import Mapping
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit
from uuid import UUID

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # tests/, for conftest

import uvicorn
from conftest import LiveDatabase, build_database, page_double
from sqlalchemy import Engine

from app import converting, extracting, fetch, fetching, jobs, markdowning, metadata, pipeline, structuring, worker
from app.ai import probe, suggest
from app.ai.fake import Fake, Request
from app.config import AppConfig, HostModel
from app.main import create_app
from app.security.passwords import hash_password

# One per test file that changes what an account is, for each engine the tests run in (tests/e2e/playwright.config.ts).
ACCOUNTS = (
    "signin", "shell", "account", "language", "throttled", "commands", "search", "search_prompt", "search_memo",
    "ingest", "ingest_en", "tags", "retry", "blocked", "reader", "tokens", "devices", "models", "model_saves",
    "routing", "unsaved", "unsaved_other", "unsaved_again", "unsaved_moved", "annotations", "appearance", "links",
    "batch", "uploads",
)  # fmt: skip
LOCALES = {"ingest_en": "en"}  # an account whose interface is in English from the start (the save tests)
# What the search tests find (T037, tests/e2e/search.spec.ts): one resource by its title alone and one by the raw
# input it was saved from alone, in each language, and the preferences each search account has (weak signals, short
# text).
SEARCH_SEEDS = (
    ("向量数据库入门", None),
    ("周会备忘", "下次试试 pgvector 的 HNSW 索引"),
    ("Vector database primer", None),
    ("Weekly notes", "try the HNSW index of pgvector next time"),
)
SEARCH_PREFERENCES = {
    "search": ("encrypt", "search"),
    "search_prompt": ("prompt", "search"),
    "search_memo": ("prompt", "memo"),
}
# Accounts with AI on and a remote fake entry: to test (tests/e2e/models.spec.ts), to switch on and off while saves
# get no answer (tests/e2e/model-saves.spec.ts), and to route (tests/e2e/routing.spec.ts).
MODELED = ("models", "model_saves", "routing")
# The remote fake entry: its name, its model, and its prices in US dollars per million tokens (a probe costs a few
# millionths of a dollar).
FAKE_REMOTE = ("替身云", "fake-m", '{"input": 1, "output": 1}')
# Accounts whose workspace has never saved its settings (revision "1", as any such workspace) yet has an entry of its
# own, the remote fake one under this name: a save meant for another such workspace would replace it
# (tests/e2e/model-saves.spec.ts, ADR-042's acceptance item 7).
UNSAVED_OWN = ("unsaved_other",)
OWN_ENTRY = "乙的云"
# Accounts with a second remote fake entry, switched on, under this name: another tab switches it while a save of the
# first gets no answer, so what is saved then differs both from what the page asked for and from what it had read.
SECOND = ("model_saves",)
SECOND_ENTRY = "另一个云"
# A model the instance runs, the fake's: a host entry may be added for it from the page. The fake connects nowhere.
FAKE_HOST = HostModel(base_url="http://127.0.0.1:8090/v1", provider_type="fake", role="generation", model_name="fake-h")
FAILING = ("retry",)  # accounts whose saves' jobs fail until their test lets them go (T035, ADR-040)
FAILED = "handler_error"  # the code their jobs fail with
BLOCKING = ("blocked",)  # accounts whose articles' pages are refused until their test lets them go (T006, ADR-053)
ANNOTATING = ("annotations",)  # accounts whose articles have two versions, for highlights to move (T027)
# Accounts whose links on PAGELESS have no page until their test lets them go (T003's batch, J04); any other link's page
# comes from the stand-in as anywhere.
BATCHING = ("batch",)
PAGELESS = "pageless.example.org"
# MARKED_PAGE's paragraphs (tests/e2e/annotations.spec.ts): the first two are merged by the structure, the second is
# said again after the filler, which makes the page long enough to be an article (ADR-060: 500 characters at least).
OPENING, REPEATED, ONCE = "开头的一句。", "重复的句子在这里。", "只出现一次的句子，写在最后。"
FILLER = "这一段只把正文撑长，让抽取把这一页当成文章，而不是只留下它的链接。" * 24  # 792 characters
MARKED_PAGE = (
    "<!doctype html><html><head><title>批注与版本</title></head><body><article>"
    + "".join(f"<p>{each}</p>" for each in (OPENING, REPEATED, FILLER, REPEATED, ONCE))
    + "</article></body></html>"
).encode()
ENGINES = ("chromium", "firefox", "webkit")
# The tool sites of J18 (tests/e2e/links.spec.ts, ADR-081): each one's page as the metadata job reads it, with a title
# and a description. Any other website's page is not read (described).
TOOL_SITES = {
    "regex-tester.example.org": ("正则表达式在线测试", "在线编写、测试与调试正则表达式，匹配结果实时高亮。"),
    "www.json-viewer.example.net": ("JSON 查看器", "格式化、折叠与校验 JSON。"),
}
READY_S = 60  # the worker's first cycle, within Playwright's start timeout (120 s)
API_STOP_S = 5  # requests still open when the API stops
WORKER_STOP_S = 10  # the worker's cycle
DROP_S = 12  # the drop; with the two above, within Playwright's grace (30 s)


def add_account(db: LiveDatabase, engine: str, name: str) -> dict[str, str]:
    username, password = f"e2e-{engine}-{name}-{uuid.uuid4().hex[:6]}", secrets.token_urlsafe(18)
    with db.admin() as su:
        workspace = su.execute("INSERT INTO workspaces(name) VALUES (%s) RETURNING id", (username,)).fetchone()
        user = su.execute(
            "INSERT INTO users(username, password_hash) VALUES (%s, %s) RETURNING id",
            (username, hash_password(password)),
        ).fetchone()
        assert workspace and user
        su.execute("INSERT INTO memberships VALUES (%s, %s, 'owner')", (workspace[0], user[0]))
        if name in LOCALES:
            su.execute("UPDATE users SET locale = %s WHERE id = %s", (LOCALES[name], user[0]))
        if name in SEARCH_PREFERENCES:
            su.execute(
                "INSERT INTO user_settings(workspace_id, user_id, auto_encrypt_weak, short_text_enter)"
                " VALUES (%s, %s, %s, %s)",
                (workspace[0], user[0], *SEARCH_PREFERENCES[name]),
            )
            for title, raw_input in SEARCH_SEEDS:
                resource = su.execute(
                    "INSERT INTO resources(workspace_id, type, subtype, title, source_kind)"
                    " VALUES (%s, 'note', 'memo', %s, 'manual') RETURNING id",
                    (workspace[0], title),
                ).fetchone()
                assert resource
                if raw_input:
                    su.execute(
                        "INSERT INTO resource_sources(workspace_id, resource_id, capture_method, raw_input)"
                        " VALUES (%s, %s, 'command_bar', %s)",
                        (workspace[0], resource[0], raw_input),
                    )
    return {"username": username, "password": password}


def workspaces_of(db: LiveDatabase, usernames: list[str]) -> dict[UUID, str]:
    """Each account's workspace (add_account names it after its user), by its id."""
    with db.admin() as su:
        rows = su.execute("SELECT id, name FROM workspaces WHERE name = ANY(%s)", (usernames,)).fetchall()
    found = {row[0]: row[1] for row in rows}
    assert sorted(found.values()) == sorted(usernames), "an account has no workspace"
    return found


def alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True  # there, another user's
    return True


def holding(holds: Path) -> bool:
    """Whether a test holds the worker back now: each hold of a live process is answered (.held); one whose process is
    gone is dropped with its answer, so it cannot hold the worker for the rest of the run."""
    held = False
    for hold in sorted(holds.glob("*.hold")):
        pid = hold.name.split("-", 1)[0]
        if pid.isdigit() and int(pid) > 0 and alive(int(pid)):
            hold.with_suffix(".held").touch()
            held = True
        else:
            hold.unlink(missing_ok=True)
            hold.with_suffix(".held").unlink(missing_ok=True)
    if not held:
        for answered in holds.glob("*.held"):
            answered.unlink(missing_ok=True)
    return held


def released(holds: Path | None, username: str) -> bool:
    """Whether the retry test of `username` has let its saves' jobs go: a <pid>-<username>.release of a live process
    (one left by a process that is gone lets nothing go)."""
    if holds is None:
        return False
    for release in holds.glob(f"*-{username}.release"):
        pid = release.name.split("-", 1)[0]
        if pid.isdigit() and int(pid) > 0 and alive(int(pid)):
            return True
    return False


def with_models(db: LiveDatabase, workspaces: list[UUID], unsaved: list[UUID], second: list[UUID]) -> None:
    """Remote models allowed on the instance, and in each of `workspaces` AI on, remote calls for public content, and
    the remote fake entry (FAKE_REMOTE), switched on: what the model tests test. In each of `unsaved`, the fake entry
    alone, named OWN_ENTRY: no settings row, so its settings read as never saved. In each of `second`, another such
    entry, named SECOND_ENTRY."""
    name, model, prices = FAKE_REMOTE
    entry = (
        "INSERT INTO provider_configs(workspace_id, name, location, role, provider_type, base_url, model_name,"
        " enabled, capabilities) VALUES (%s, %s, 'remote', 'generation', 'fake', '', %s, true,"
        " jsonb_build_object('prices', %s::jsonb))"
    )
    with db.admin() as su:
        su.execute("INSERT INTO instance_settings(key, value) VALUES ('allow_remote_providers', 'true')")
        for workspace in workspaces:
            su.execute(
                "INSERT INTO ai_settings(workspace_id, enabled, remote_content_policy)"
                " VALUES (%s, true, 'public_only')",
                (workspace,),
            )
            su.execute(entry, (workspace, name, model, prices))
        for workspace in unsaved:
            su.execute(entry, (workspace, OWN_ENTRY, model, prices))
        for workspace in second:
            su.execute(entry, (workspace, SECOND_ENTRY, model, prices))


def unreachable(config: AppConfig, url: str, **_how: Any) -> fetch.Page:
    """A blocking account's page: refused, nothing sent, as page_double refuses an address not to be reached."""
    raise fetch.Refused("address_not_allowed")


def pageless(config: AppConfig, url: str, **how: Any) -> fetch.Page:
    """A batch account's page: refused, nothing sent, on PAGELESS (as unreachable); any other link's, page_double's."""
    if urlsplit(url).hostname == PAGELESS:
        raise fetch.Refused("address_not_allowed")
    return page_double(config, url, **how)


def marked(config: AppConfig, url: str, **how: Any) -> fetch.Page:
    """An annotation account's page: MARKED_PAGE, for any link the stand-in takes (refused as page_double refuses)."""
    return dataclasses.replace(page_double(config, url, **how), body=MARKED_PAGE)


def described(config: AppConfig, url: str, **how: Any) -> fetch.Page:
    """A website's page as the metadata job gets it (ADR-081): a tool site's of J18 (TOOL_SITES), with its title and
    description; any other is page_double's, but not HTML, so nothing is read and the website's title stays its link,
    as the specs that show a save's rows as it left them expect, however soon the job runs after the save."""
    page = page_double(config, url, **how)
    site = TOOL_SITES.get(urlsplit(url).hostname or "")
    if site is None:
        return dataclasses.replace(page, media_type="text/plain")
    title, description = site
    head = f'<title>{title}</title><meta name="description" content="{description}">'
    body = f"<!doctype html><html><head>{head}</head><body><h1>{title}</h1><p>{description}</p></body></html>"
    return dataclasses.replace(page, body=body.encode())


class Structuring(Fake):
    """The fake model (ADR-036 point 10), but a structure request about a version whose paragraphs hold OPENING and
    then REPEATED is answered with their merge: a reply of the contract's (contracts/structure_ops.schema.json) about
    that version. Any other request is answered as the fake answers it."""

    def take(self, request: Request, end: float) -> Request:
        taken = super().take(request, end)
        if taken.purpose != structuring.PURPOSE:
            return taken
        given = json.loads(taken.body["messages"][1]["content"])
        paragraphs = [block for block in given["blocks"] if block["type"] == "paragraph"]
        texts = [block["text"] for block in paragraphs]
        if texts[:2] != [OPENING, REPEATED]:
            return taken
        merge = {"op": "merge_adjacent", "block_ids": [block["id"] for block in paragraphs[:2]], "reason": "同一段话"}
        reply = {"schema_version": "2.0", "source_version_id": given["source_version_id"], "operations": [merge]}
        return dataclasses.replace(taken, registered=json.dumps(reply, ensure_ascii=False))


def routed(db: LiveDatabase, workspaces: list[UUID]) -> None:
    """In each of `workspaces`, whose remote fake entry with_models made: generation for public content routed to it."""
    with db.admin() as su:
        for workspace in workspaces:
            su.execute(
                "UPDATE ai_settings SET routing_generation_public ="
                " (SELECT id FROM provider_configs WHERE workspace_id = %s AND name = %s) WHERE workspace_id = %s",
                (workspace, FAKE_REMOTE[0], workspace),
            )


def handlers(
    failing: Mapping[UUID, str],
    blocking: Mapping[UUID, str],
    annotating: Mapping[UUID, str],
    batching: Mapping[UUID, str],
    holds: Path | None,
    config: AppConfig,
    engine: Engine,
    fake: Fake,
) -> Mapping[str, worker.Handler]:
    """The pipeline's handlers, the fetch job's (with the page stand-in), the extract job's, the metadata job's (only
    J18's tool sites have pages it reads: described), the probes', the intent job's and the structure job's (with the
    fake) and the convert job's (T033: each file in a child process of its own), as the worker process has them, but a
    save's job (ingest) in a failing account's workspace fails for good, and a fetch in a blocking account's is
    refused, as one on PAGELESS in a batch account's, until its test lets it go (released); then each runs as the
    pipeline's own does. A fetch in an annotating account's has MARKED_PAGE."""
    ingest = pipeline.HANDLERS[pipeline.INGEST]
    fetched = fetching.handler(config, engine, fake=page_double)
    refused = fetching.handler(config, engine, fake=unreachable)
    marking = fetching.handler(config, engine, fake=marked)
    partly = fetching.handler(config, engine, fake=pageless)

    def run(job: jobs.Claimed, lost: threading.Event) -> worker.Outcome:
        username = failing.get(job.workspace_id)
        if username is not None and not released(holds, username):
            return worker.Fail(FAILED)
        return ingest.run(job, lost)

    def page(job: jobs.Claimed, lost: threading.Event) -> worker.Outcome:
        username = blocking.get(job.workspace_id)
        if username is not None and not released(holds, username):
            return refused.run(job, lost)
        username = batching.get(job.workspace_id)
        if username is not None and not released(holds, username):
            return partly.run(job, lost)
        if job.workspace_id in annotating:
            return marking.run(job, lost)
        return fetched.run(job, lost)

    return {
        **pipeline.HANDLERS,
        pipeline.INGEST: worker.Handler(run, ingest.step),
        pipeline.FETCH: worker.Handler(page, fetched.step),
        extracting.EXTRACT: extracting.handler(config, engine),
        pipeline.METADATA: metadata.handler(config, engine, fake=described),
        probe.AI_PROBE: probe.handler(config, engine, fake=fake),
        pipeline.INTENT: suggest.handler(config, engine, fake=fake),
        structuring.STRUCTURE: structuring.handler(config, engine, fake=fake),
        markdowning.MARKDOWN: markdowning.handler(config, engine),
        converting.CONVERT: converting.handler(config, engine),
    }


def work(
    config: AppConfig,
    fake: Fake,
    failing: Mapping[UUID, str],
    blocking: Mapping[UUID, str],
    annotating: Mapping[UUID, str],
    batching: Mapping[UUID, str],
    stop: threading.Event,
    ready: threading.Event,
    failed: list[BaseException],
) -> None:
    """The worker for the save and model tests: the pipeline's jobs and the probes (with `fake`), a cycle at a time, as
    the worker process runs them, until the API stops (before its database is dropped); the failing accounts' saves
    fail, and the blocking accounts' pages are refused (the batch accounts' on PAGELESS), until let go, and the
    annotating accounts' pages are MARKED_PAGE (handlers). `ready`
    once a first cycle is done; a failure goes into `failed` and stops the process (SIGTERM: the API shuts down, the
    database is dropped, the exit is not 0)."""
    holds = Path(os.environ["TV_E2E_WORKER_PAUSE"]) if os.environ.get("TV_E2E_WORKER_PAUSE") else None
    try:
        engine = worker.worker_engine(config.database_url, jobs.LEASE)
        run = handlers(failing, blocking, annotating, batching, holds, config, engine, fake)
        try:
            while not stop.is_set():
                if ready.is_set() and holds and holding(holds):
                    stop.wait(0.1)
                    continue
                ran = worker.cycle(engine, run, jobs.LEASE)
                ready.set()
                if not ran:
                    stop.wait(0.2)
        finally:
            engine.dispose()
    except BaseException as error:
        if stop.is_set():
            return  # stopping: its database may be going under it
        failed.append(error)
        traceback.print_exc()
        os.kill(os.getpid(), signal.SIGTERM)


def main() -> None:
    # The accounts file comes in the environment, not the command line: its path goes through no shell.
    port, origin, accounts_file = int(sys.argv[1]), sys.argv[2], Path(os.environ["TV_E2E_ACCOUNTS"])
    # Playwright stops this process with SIGTERM, and so does a failing worker. uvicorn shuts down, then raises the
    # signal again with the handler it found: this one turns it into SystemExit, so the database is dropped (however
    # far it got: build_database guards it from before it is made) instead of the process just dying; not 0 when the
    # worker failed. A drop that does not end within DROP_S fails, saying what may be left.
    failed: list[BaseException] = []
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(1 if failed else 0))
    with build_database(drop_within=DROP_S) as db:
        serve(db, port, origin, accounts_file, failed)


def serve(db: LiveDatabase, port: int, origin: str, accounts_file: Path, failed: list[BaseException]) -> None:
    accounts = {f"{engine}:{name}": add_account(db, engine, name) for engine in ENGINES for name in ACCOUNTS}
    failing = workspaces_of(db, [accounts[f"{engine}:{name}"]["username"] for engine in ENGINES for name in FAILING])
    blocking = workspaces_of(db, [accounts[f"{engine}:{name}"]["username"] for engine in ENGINES for name in BLOCKING])
    annotating = workspaces_of(
        db, [accounts[f"{engine}:{name}"]["username"] for engine in ENGINES for name in ANNOTATING]
    )
    batching = workspaces_of(db, [accounts[f"{engine}:{name}"]["username"] for engine in ENGINES for name in BATCHING])

    def workspaces(names: tuple[str, ...]) -> list[UUID]:
        return list(workspaces_of(db, [accounts[f"{e}:{name}"]["username"] for e in ENGINES for name in names]))

    with_models(db, workspaces(MODELED + ANNOTATING), workspaces(UNSAVED_OWN), workspaces(SECOND))
    routed(db, workspaces(ANNOTATING))
    # Readable by this user only, and never over another file: the passwords stay in the run's private directory.
    handle = os.open(accounts_file, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    objects = Path(tempfile.mkdtemp(prefix="tv-e2e-objects-"))  # 0700, this process's own: originals fetched, uploaded
    try:
        with os.fdopen(handle, "w", encoding="utf-8") as out:
            json.dump(accounts, out)
        config = AppConfig(
            database_url=db.app_url, public_origin=origin, host_models=(FAKE_HOST,), object_store_path=objects
        )
        fake = Structuring()  # one, for the API (it takes fake entries) and the worker (probes, intent, structure)
        app = create_app(config, fake=fake)
        stop, ready = threading.Event(), threading.Event()
        thread = threading.Thread(
            target=work,
            args=(config, fake, failing, blocking, annotating, batching, stop, ready, failed),
            daemon=True,
            name="worker",
        )
        thread.start()
        try:
            if not ready.wait(READY_S):
                raise RuntimeError(f"the worker did no first cycle in {READY_S} s")
            uvicorn.run(
                app,
                host="127.0.0.1",
                port=port,
                server_header=False,
                log_level="warning",
                timeout_graceful_shutdown=API_STOP_S,
            )
        finally:
            stop.set()
            thread.join(WORKER_STOP_S)
            # still in a cycle: its connection goes with the database (WITH (FORCE)), the thread with the process
            if thread.is_alive():
                print(f"the worker did not stop in {WORKER_STOP_S} s", file=sys.stderr)
    finally:
        accounts_file.unlink(missing_ok=True)
        # a directory this process made; what cannot be removed is said, as the database's drop says what it left
        shutil.rmtree(objects, onexc=lambda _f, path, error: print(f"left {path}: {error}", file=sys.stderr))


if __name__ == "__main__":
    main()
