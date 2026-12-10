"""Parsing in a child process with bounds (T007 slice 2, ADR-055; docs/16 section 7): the child bounds itself before it
reads anything (no socket, no process, no file written, memory, output), runs with none of the worker's environment, in
a process group of its own that is killed whole when it ends or its time is over, and nothing else is. Its entries: a
stored page (ADR-056), a captured page (ADR-084) and Markdown (ADR-064)."""

import codecs
import contextlib
import json
import os
import signal
import subprocess
import sys
import time
from collections.abc import Iterator
from datetime import UTC, datetime
from pathlib import Path

import pytest

from app import fetch, fetching
from app.content import child, sandbox
from app.content.sandbox import Failed

PYTHON = [sys.executable, "-I", "-B", "-c"]
GUARDED = "from app.content import child; child.guard()\n"


def failure(command: list[str], data: bytes = b"", wall_s: float = 30.0) -> str:
    with pytest.raises(Failed) as caught:
        sandbox.spawn(command, data, wall_s)
    return caught.value.code


def gone(pid: int) -> bool:
    """Whether `pid` has ended (or is a zombie no one has reaped yet, which runs nothing). A process reaped while its
    stat is read answers ESRCH (ProcessLookupError), one reaped before it no such file."""
    try:
        state = Path(f"/proc/{pid}/stat").read_text().rsplit(")", 1)[1].split()[0]
    except (FileNotFoundError, ProcessLookupError):
        return True
    return state == "Z"


def wait_gone(pid: int) -> bool:
    for _ in range(250):  # a killed process is reaped by init: give it its moment
        if gone(pid):
            return True
        time.sleep(0.02)
    return gone(pid)


@pytest.fixture
def left(tmp_path: Path) -> Iterator[Path]:
    """Where a test's child writes the id of the process it leaves behind; that process is killed after the test
    whatever happened (it must be gone before that)."""
    where = tmp_path / "pid"
    yield where
    if where.exists():
        with contextlib.suppress(ProcessLookupError):
            os.kill(int(where.read_text()), signal.SIGKILL)


def leaving(where: Path, then: str) -> list[str]:
    """A child (not guarded) that starts a process sleeping a minute, writes its id to `where`, then runs `then`."""
    return [*PYTHON, f"import os, sys, time\npid = os.fork()\nif pid == 0:\n    time.sleep(60)\n    os._exit(0)\n"
            f"open({str(where)!r}, 'w').write(str(pid))\n{then}"]  # fmt: skip


def test_a_child_given_up_on_is_killed_with_its_whole_group(left: Path) -> None:
    assert failure(leaving(left, "time.sleep(60)"), wall_s=1.0) == "PARSER_TIMEOUT"
    assert wait_gone(int(left.read_text())), "what the child started is killed with it"


def test_a_child_that_ended_leaves_nothing_behind(left: Path) -> None:
    assert sandbox.spawn(leaving(left, "print('done')"), b"") == b"done\n"
    assert wait_gone(int(left.read_text()))


def test_nothing_outside_the_child_s_group_is_killed() -> None:
    neighbour = subprocess.Popen(
        [sys.executable, "-c", "import time; time.sleep(30)"]
    )  # in this test's group, not the child's
    try:
        assert failure([*PYTHON, "import time; time.sleep(60)"], wall_s=0.5) == "PARSER_TIMEOUT"
        assert neighbour.poll() is None, "a process of another group is not killed"
    finally:
        neighbour.kill()
        neighbour.wait()


@pytest.mark.parametrize(
    "action",
    [
        "import socket; socket.socket()",
        "import socket; socket.create_connection(('127.0.0.1', 9))",
        "import socket; socket.getaddrinfo('localhost', 80)",
        "import subprocess; subprocess.run(['true'])",
        "import os; os.system('true')",
        "import os; os.fork()",
        "import os; os.execv('/bin/true', ['true'])",
        "import os; os.posix_spawn('/bin/true', ['true'], {})",
        "import os; os.kill(os.getppid(), 0)",
        "open(WRITTEN, 'w')",
        "import os; os.open(WRITTEN, os.O_WRONLY | os.O_CREAT)",
        "open(WRITTEN, 'a+')",
        "import ctypes; ctypes.CDLL(None)",
        "bytearray(2 * 1024 * 1024 * 1024)",  # past its memory
    ],
)
def test_a_guarded_child_may_not(action: str, tmp_path: Path) -> None:
    written = tmp_path / "written-by-a-parser"  # this test's own: a refused write leaves nothing anywhere
    assert failure([*PYTHON, f"WRITTEN = {str(written)!r}\n" + GUARDED + action]) == "PARSER_CRASHED"
    assert not written.exists()


@pytest.mark.parametrize("args", [("f",), ("f", "r", None), ("f", "r", "0"), ("f", None, os.O_RDONLY | os.O_CREAT)])
def test_an_open_whose_flags_the_hook_cannot_read_or_that_writes_is_refused(args: tuple[object, ...]) -> None:
    with pytest.raises(child.Refused):
        child._audit("open", args)


def test_an_open_to_read_is_let_through() -> None:
    child._audit("open", ("f", "r", os.O_RDONLY | os.O_CLOEXEC))
    child._audit("open", ("f", None, os.O_RDONLY))


def test_a_guarded_child_has_the_bounds_it_says() -> None:
    show = (
        "import json, resource, signal, sys\n"
        "print(json.dumps([resource.getrlimit(r) for r in (resource.RLIMIT_AS, resource.RLIMIT_CPU,"
        " resource.RLIMIT_FSIZE)] + [sys.dont_write_bytecode, signal.getsignal(signal.SIGXFSZ) == signal.SIG_DFL]))"
    )
    shown = json.loads(sandbox.spawn([sys.executable, "-I", "-c", GUARDED + show], b""))  # no -B: guard says so
    assert shown == [[child.MEMORY] * 2, [child.CPU_S] * 2, [child.OUTPUT_MAX] * 2, True, True]


def test_a_guarded_child_may_read_its_input_and_answer() -> None:
    command = [*PYTHON, GUARDED + "import sys; sys.stdout.write(sys.stdin.read()[::-1])"]
    assert sandbox.spawn(command, "正文".encode()) == "文正".encode()


def test_an_answer_past_the_child_s_bound_is_refused() -> None:
    write = "import sys; from app.content import child\nsys.stdout.buffer.write(b'x' * (child.OUTPUT_MAX + 1))"
    assert failure([*PYTHON, GUARDED + write]) == "PARSER_OUTPUT"


def test_the_child_has_none_of_the_worker_s_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("TECHVAULT_DATABASE_URL", "postgresql://secret@db/x")
    names = json.loads(sandbox.spawn([*PYTHON, "import json, os; print(json.dumps(sorted(os.environ)))"], b""))
    assert set(names) <= {"PATH", "LANG", "LC_CTYPE"}


def test_a_child_that_ends_but_with_0_has_no_answer() -> None:
    assert failure([*PYTHON, "import sys; print('{\"ok\": 1}'); sys.exit(3)"]) == "PARSER_CRASHED"
    assert failure([*PYTHON, "import os, signal; os.kill(os.getpid(), signal.SIGTERM)"]) == "PARSER_CRASHED"


@pytest.mark.parametrize(
    ("written", "code"),
    [
        (b"[]", "PARSER_OUTPUT"),
        (b"{", "PARSER_OUTPUT"),
        (b"\xff", "PARSER_OUTPUT"),
        (b'{"ok": 1, "error": "NOT_HTML"}', "PARSER_OUTPUT"),
        (b'{"result": 1}', "PARSER_OUTPUT"),
        (b'{"error": "not_html"}', "PARSER_OUTPUT"),
        (b'{"error": "\\u00c9CHEC"}', "PARSER_OUTPUT"),
        (b'{"error": 1}', "PARSER_OUTPUT"),
        (b'{"ok": ' + b"[" * 100_000 + b"]" * 100_000 + b"}", "PARSER_OUTPUT"),  # nested past what is read
        (b'{"error": "NOT_HTML"}', "NOT_HTML"),
    ],
)
def test_an_answer_is_an_ok_or_an_error_code(written: bytes, code: str) -> None:
    with pytest.raises(Failed) as caught:
        sandbox.answer(written)
    assert caught.value.code == code


def test_an_ok_answer_is_its_value() -> None:
    assert sandbox.answer(b'{"ok": {"title": "\\u6807\\u9898"}}') == {"title": "标题"}


def stored(body: bytes, media_type: str = "text/html", charset: str | None = None) -> bytes:
    page = fetch.Page(url="https://e.org/a", status=200, media_type=media_type, charset=charset, body=body)
    return fetching.warc_record(page, "https://e.org/a", datetime(2026, 12, 8, tzinfo=UTC))


def test_a_stored_page_is_cleaned_in_the_child() -> None:
    body = "<html><head><title> 标题\n一 </title></head><body><p>正文</p></body></html>".encode("gbk")
    found = sandbox.run("extract", stored(body, charset="gbk"))
    assert (found["url"], found["title"], found["encoding"]) == ("https://e.org/a", "标题 一", "gb18030")
    assert found["captured_at"] == "2026-12-08T00:00:00Z"  # the record's WARC-Date (ADR-058 point 5)
    assert [(block["type"], block["text"]) for block in found["blocks"]] == [("paragraph", "正文")]


@pytest.mark.parametrize(
    ("data", "code"),
    [(b"junk", "WARC_INVALID"), (stored(b"<div>" * 1100), "AST_LIMIT_EXCEEDED")],
    ids=["no record", "a page past its bounds"],
)
def test_an_original_the_child_cannot_take_is_its_own_code(data: bytes, code: str) -> None:
    with pytest.raises(Failed) as caught:
        sandbox.run("extract", data)
    assert caught.value.code == code


def test_an_entry_the_child_does_not_have_is_a_crash() -> None:
    with pytest.raises(Failed) as caught:
        sandbox.run("page", stored(b"<p>x</p>"))  # slice 2's, replaced by extract
    assert caught.value.code == "PARSER_CRASHED"


def test_a_page_that_is_not_html_is_not_parsed() -> None:
    with pytest.raises(Failed) as caught:
        sandbox.run("extract", stored(b"{}", media_type="application/json"))
    assert caught.value.code == "NOT_HTML"


def test_a_captured_page_is_cleaned_in_the_child_by_its_address() -> None:
    """ADR-084 point 4: the page's address on the first line, then its HTML in UTF-8 (a BOM allowed), cleaned as a
    stored page is, its relative links and images made whole by that address; when it was captured is the server's."""
    html = "<html><head><title>标题</title></head><body><p>见 <a href='b?c=1'>链接</a></p><img src='/i.png'></body>"
    found = sandbox.run("capture", b"https://e.org/dir/a\n" + codecs.BOM_UTF8 + html.encode())
    assert (found["url"], found["captured_at"], found["encoding"], found["title"]) == (
        "https://e.org/dir/a", None, "utf-8", "标题",
    )  # fmt: skip
    paragraph, image = found["blocks"]
    assert (paragraph["text"], paragraph["attrs"]["marks"]) == (
        "见 链接", [{"type": "link", "start": 2, "end": 4, "href": "https://e.org/dir/b?c=1"}],
    )  # fmt: skip
    assert image["attrs"]["src"] == "https://e.org/i.png"


def test_a_captured_page_s_byte_order_mark_is_no_text() -> None:
    """A page taken by its .html name may begin with no <html>: a BOM left in would be a paragraph (ADR-084 point 4)."""
    found = sandbox.run("capture", b"https://e.org/a\n" + codecs.BOM_UTF8 + "<p>正文</p>".encode())
    assert [(block["type"], block["text"]) for block in found["blocks"]] == [("paragraph", "正文")]


@pytest.mark.parametrize(
    "data",
    [b"<html><p>no address</p>", b"\n<p>an empty address</p>", "https://例子.org/a\n<p>x</p>".encode()],
    ids=["no line", "an empty line", "not ascii"],
)
def test_a_capture_with_no_address_on_its_first_line_is_its_own_code(data: bytes) -> None:
    with pytest.raises(Failed) as caught:
        sandbox.run("capture", data)
    assert caught.value.code == "CAPTURE_INVALID"


def test_markdown_is_made_blocks_in_the_child() -> None:
    """The parser is imported under the child's bounds (its audit hook refuses no file it reads)."""
    data = json.dumps({"title": " 标题 ", "markdown": "# 一\n\n<b>正文</b>\n\n```sh\nls -l\n```"}).encode()
    found = sandbox.run("markdown", data)
    assert found["title"] == "标题"
    assert [(block["type"], block["text"]) for block in found["blocks"]] == [
        ("heading", "一"),
        ("paragraph", "<b>正文</b>"),
        ("code", "ls -l"),
    ]


def test_markdown_input_the_child_cannot_take_is_its_own_code() -> None:
    with pytest.raises(Failed) as caught:
        sandbox.run("markdown", b'{"title": "T"}')
    assert caught.value.code == "MARKDOWN_INPUT"
