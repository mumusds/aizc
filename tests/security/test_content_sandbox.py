"""Parsing in a child process with bounds (T007 slice 2, ADR-055; docs/16 section 7, docs/17): the child bounds itself
before it reads anything (no socket, no process, no signal but to itself, no file read but its runtime's, none written,
memory, output), by the kernel (confine.py) and by an audit hook, runs with none of the worker's environment, dies with
the process that started it, in a process group of its own that is killed whole when it ends or its time is over, and
nothing else is."""

import contextlib
import json
import os
import signal
import socket
import subprocess
import sys
import textwrap
import time
from collections.abc import Iterator
from datetime import UTC, datetime
from pathlib import Path

import pytest

from app import fetch, fetching
from app.content import child, sandbox
from app.content.sandbox import Failed

PYTHON = [sys.executable, "-I", "-B", "-c"]
GUARDED = f"from app.content import child; child.guard({os.getpid()})\n"  # this process starts it


def failure(command: list[str], data: bytes = b"", wall_s: float = 30.0) -> str:
    with pytest.raises(Failed) as caught:
        sandbox.spawn(command, data, wall_s)
    return caught.value.code


def stat(pid: int) -> tuple[str, int] | None:
    """The state and start time (in clock ticks after boot) of process `pid`, None for none. A process reaped while its
    stat is read answers ESRCH (ProcessLookupError), one reaped before it no such file."""
    try:
        fields = Path(f"/proc/{pid}/stat").read_text().rsplit(")", 1)[1].split()
    except (FileNotFoundError, ProcessLookupError):
        return None
    return fields[0], int(fields[19])


def gone(pid: int, started: int) -> bool:
    """Whether the process `pid` that started at `started` has ended (or is a zombie no one has reaped yet, which runs
    nothing): a process with its number that started at another time is another one."""
    found = stat(pid)
    return found is None or found[1] != started or found[0] == "Z"


def wait_gone(pid: int, started: int) -> bool:
    for _ in range(250):  # a killed process is reaped by init: give it its moment
        if gone(pid, started):
            return True
        time.sleep(0.02)
    return gone(pid, started)


def kill_if_still(pid: int, started: int) -> None:
    """SIGKILL to the process `pid` that started at `started` if it is still there, and to no other: a pidfd holds the
    process it was opened on, and that is the one if its start time is (R1-F09)."""
    try:
        handle = os.pidfd_open(pid)
    except ProcessLookupError:
        return
    try:
        found = stat(pid)
        if found is not None and found[1] == started:
            with contextlib.suppress(ProcessLookupError):
                signal.pidfd_send_signal(handle, signal.SIGKILL)
    finally:
        os.close(handle)


@pytest.fixture
def left(tmp_path: Path) -> Iterator[Path]:
    """Where a test's child writes the id and start time of the process it leaves behind; that process is killed after
    the test whatever happened (it must be gone before that), and nothing that took its number since."""
    where = tmp_path / "pid"
    yield where
    if where.exists():
        kill_if_still(*map(int, where.read_text().split()))


def leaving(where: Path, then: str) -> list[str]:
    """A child (not guarded) that starts a process sleeping a minute, writes its id and start time to `where`, then
    runs `then`."""
    return [*PYTHON, f"import os, sys, time\npid = os.fork()\nif pid == 0:\n    time.sleep(60)\n    os._exit(0)\n"
            f"started = open(f'/proc/{{pid}}/stat').read().rsplit(')', 1)[1].split()[19]\n"
            f"open({str(where)!r}, 'w').write(f'{{pid}} {{started}}')\n{then}"]  # fmt: skip


def test_a_child_given_up_on_is_killed_with_its_whole_group(left: Path) -> None:
    assert failure(leaving(left, "time.sleep(60)"), wall_s=1.0) == "PARSER_TIMEOUT"
    assert wait_gone(*map(int, left.read_text().split())), "what the child started is killed with it"


def test_a_child_that_ended_leaves_nothing_behind(left: Path) -> None:
    assert sandbox.spawn(leaving(left, "print('done')"), b"") == b"done\n"
    assert wait_gone(*map(int, left.read_text().split()))


def test_a_parse_given_up_on_from_outside_kills_the_child_s_group(left: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """The wait cut short (the job lost, an interrupt): the group is killed before the error goes on."""
    ended = sandbox._ended

    def lost(pid: int, deadline: float) -> bool:
        while not left.exists() or left.read_text().count(" ") != 1:
            time.sleep(0.02)
        raise KeyboardInterrupt

    monkeypatch.setattr(sandbox, "_ended", lost)
    with pytest.raises(KeyboardInterrupt):
        sandbox.spawn(leaving(left, "time.sleep(60)"), b"")
    monkeypatch.setattr(sandbox, "_ended", ended)
    assert wait_gone(*map(int, left.read_text().split()))


@pytest.mark.parametrize("args", [["page"], ["page", "1x"], ["page", "\uff11"], ["x", "1"], ["page", "1", "1"]])
def test_a_child_asked_for_no_entry_or_with_no_starter_does_nothing(args: list[str]) -> None:
    asked = f"import sys\nfrom app.content import child\nprint(child.main(['child', *{args!r}]))"
    assert sandbox.spawn([*PYTHON, asked], b"") == b"2\n"


def test_a_child_reaped_by_another_wait_is_not_killed_by_its_number(monkeypatch: pytest.MonkeyPatch) -> None:
    """Once another wait (one for any child) has reaped it, its number may be another process's: nothing is sent to
    it, and how it ended is not known (R1-F03)."""
    killed: list[tuple[int, int]] = []
    monkeypatch.setattr(os, "killpg", lambda group, number: killed.append((group, number)))
    ended = sandbox._ended

    def reaped_first(pid: int, deadline: float) -> bool:
        os.waitpid(pid, 0)
        return ended(pid, deadline)

    monkeypatch.setattr(sandbox, "_ended", reaped_first)
    assert failure([*PYTHON, "print('done')"]) == "PARSER_CRASHED"
    assert killed == []


def test_no_child_is_started_while_the_kernel_reaps_children(tmp_path: Path) -> None:
    ran = tmp_path / "ran"
    previous = signal.signal(signal.SIGCHLD, signal.SIG_IGN)
    try:
        with pytest.raises(RuntimeError):
            sandbox.spawn([*PYTHON, f"open({str(ran)!r}, 'w')"], b"")
    finally:
        signal.signal(signal.SIGCHLD, previous)
    assert not ran.exists()


def test_a_child_dies_with_the_process_that_started_it(tmp_path: Path) -> None:
    """The worker killed (a watchdog's SIGKILL, os._exit) leaves no child running past it (R1-F04)."""
    where = tmp_path / "pid"
    record = "s = open('/proc/self/stat').read().rsplit(')', 1)[1].split()[19]"
    inner = [*PYTHON, f"import os, time\n{record}\nopen({str(where)!r}, 'w').write(f'{{os.getpid()}} {{s}}')\n"
             "from app.content import child\nchild.guard(os.getppid())\ntime.sleep(60)"]  # fmt: skip
    starter = subprocess.Popen([*PYTHON, f"from app.content import sandbox\nsandbox.spawn({inner!r}, b'', 120)"])
    try:
        for _ in range(500):
            if where.exists() and where.read_text().count(" ") == 1:
                pid, started = map(int, where.read_text().split())
                if "Seccomp:\t2" in Path(f"/proc/{pid}/status").read_text():
                    break  # bounded: what is left is to sleep
            time.sleep(0.02)
        else:
            pytest.fail("the child never bounded itself")
        starter.kill()
        starter.wait()
        assert wait_gone(pid, started), "the child ends with the process that started it"
    finally:
        starter.kill()
        starter.wait()
        if where.exists() and where.read_text().count(" ") == 1:
            kill_if_still(*map(int, where.read_text().split()))


def test_a_child_whose_starter_has_already_ended_does_not_go_on() -> None:
    gave_up = (
        "from app.content import child, confine\n"
        "try:\n    confine.confine(1, child.runtime())\nexcept confine.Unconfined:\n    print('unconfined')"
    )  # its starter is this process, not init
    assert sandbox.spawn([*PYTHON, gave_up], b"") == b"unconfined\n"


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


def outcome(action: str, *, confined: bool) -> str:
    """What `action` comes to in a child: "done", or the name of the error it failed with. Confined, the child has the
    kernel's bounds only (confine.confine, as child.guard sets them), no audit hook: whatever stops `action` is the
    kernel. Not confined, the same action is the control: it is not the call that fails (R1-F01, R1-F02)."""
    bound = f"confine.confine({os.getpid()}, child.runtime())\n" if confined else ""
    code = (
        f"import ctypes, errno, os, socket, sys\nfrom app.content import child, confine\n{bound}"
        f"try:\n{textwrap.indent(action, '    ')}\nexcept OSError as error:\n    print(errno.errorcode[error.errno])\n"
        "else:\n    print('done')\n"
    )
    return sandbox.spawn([*PYTHON, code], b"").decode().strip()


@pytest.fixture
def neighbour() -> Iterator[int]:
    """A process of this user's beside the child: what the child must not reach."""
    process = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])
    yield process.pid
    process.kill()
    process.wait()


@pytest.mark.parametrize(
    "action",
    [
        "socket.socket()",
        "socket.socket(socket.AF_INET6, socket.SOCK_DGRAM)",
        "socket.socket(socket.AF_UNIX)",
        "socket.socketpair()",
    ],
)
def test_a_confined_child_has_no_socket(action: str) -> None:
    assert outcome(action, confined=False) == "done"
    assert outcome(action, confined=True) == "EPERM"


def test_a_confined_child_reaches_no_address() -> None:
    with socket.create_server(("127.0.0.1", 0)) as server:
        server.settimeout(5)
        reach = f"socket.create_connection(('127.0.0.1', {server.getsockname()[1]}), timeout=5).close()"
        assert outcome(reach, confined=False) == "done"
        server.accept()[0].close()
        assert outcome(reach, confined=True) == "EPERM"
        server.settimeout(0.2)
        with pytest.raises(TimeoutError):
            server.accept()


@pytest.mark.parametrize(
    ("action", "control"),
    [
        ("pid = os.fork()\nif pid == 0:\n    os._exit(0)\nos.waitpid(pid, 0)", "done"),
        ("os.waitpid(os.posix_spawn('/bin/true', ['true'], {}), 0)", "done"),
        ("os.execv('/bin/true', ['true'])", ""),  # the child is true now, which writes nothing
    ],
)
def test_a_confined_child_starts_or_becomes_no_other_process(action: str, control: str) -> None:
    assert outcome(action, confined=False) == control
    assert outcome(action, confined=True) == "EPERM"


@pytest.mark.parametrize(
    "action",
    [
        "os.kill({pid}, 0)",
        "os.pidfd_open({pid})",
        "import resource; resource.prlimit({pid}, resource.RLIMIT_NOFILE)",
    ],
)
def test_a_confined_child_reaches_no_other_process(action: str, neighbour: int) -> None:
    assert outcome(action.format(pid=neighbour), confined=False) == "done"
    assert outcome(action.format(pid=neighbour), confined=True) == "EPERM"


@pytest.mark.parametrize(
    "action",
    [
        "os.kill(os.getpid(), 0)",
        "import signal; signal.raise_signal(signal.SIGWINCH)",  # ignored unless handled
        "import resource; resource.prlimit(0, resource.RLIMIT_NOFILE)",
        "import resource; resource.prlimit(os.getpid(), resource.RLIMIT_NOFILE)",
    ],
)
def test_a_confined_child_may_still_signal_and_bound_itself(action: str) -> None:
    assert outcome(action, confined=True) == "done"


def test_a_confined_child_cannot_take_back_that_it_dies_with_its_starter() -> None:
    undo = (
        "libc = ctypes.CDLL(None, use_errno=True)\n"
        "if libc.prctl(1, 0, 0, 0, 0) < 0:  # PR_SET_PDEATHSIG\n    raise OSError(ctypes.get_errno(), 'prctl')"
    )
    assert outcome(undo, confined=False) == "done"
    assert outcome(undo, confined=True) == "EPERM"


@pytest.mark.parametrize(
    ("action", "refused"),
    [
        ("open({secret!r}).read()", "EACCES"),  # a file beside the runtime: the worker's configuration, say
        ("os.listdir({folder!r})", "EACCES"),
        ("open('/proc/{parent}/environ', 'rb').read()", "EACCES"),  # the worker's environment
        ("open({secret!r}, 'a').write('x')", "EACCES"),
        ("open({folder!r} + '/new', 'w')", "EACCES"),
        ("os.unlink({secret!r})", "EPERM"),
        ("os.rename({secret!r}, {secret!r} + '.moved')", "EPERM"),
        ("os.mkdir({folder!r} + '/made')", "EPERM"),
        ("os.symlink('/etc/passwd', {folder!r} + '/link')", "EPERM"),
    ],
)
def test_a_confined_child_reads_or_changes_no_file_but_its_runtime(action: str, refused: str, tmp_path: Path) -> None:
    secret = tmp_path / "app_config.json"
    secret.write_text('{"secret_key": "s"}')
    code = action.format(secret=str(secret), folder=str(tmp_path), parent=os.getpid())
    assert outcome(code, confined=True) == refused
    assert sorted(tmp_path.iterdir()) == [secret]
    assert secret.read_text() == '{"secret_key": "s"}'
    assert outcome(code, confined=False) == "done"


@pytest.mark.parametrize("action", ["open(os.__file__).read()", "import html.parser, encodings.gb18030"])
def test_a_confined_child_reads_its_runtime(action: str) -> None:
    assert outcome(action, confined=True) == "done"


@pytest.mark.parametrize(
    "unsupported",
    [
        "confine.MACHINE = 'no-such-machine'",  # no list of system calls for it
        "confine.CREATE_RULESET = 1023",  # a kernel with no Landlock: no such call
    ],
)
def test_a_child_the_kernel_cannot_bound_parses_nothing(unsupported: str) -> None:
    tried = (
        f"from app.content import child, confine\n{unsupported}\n"
        f"try:\n    confine.confine({os.getpid()}, child.runtime())\n"
        "except confine.Unconfined:\n    print('unconfined')"
    )
    assert sandbox.spawn([*PYTHON, tried], b"") == b"unconfined\n"


@pytest.mark.parametrize("args", [("f",), ("f", "r", None), ("f", "r", "0"), ("f", None, os.O_RDONLY | os.O_CREAT)])
def test_an_open_whose_flags_the_hook_cannot_read_or_that_writes_is_refused(args: tuple[object, ...]) -> None:
    with pytest.raises(child.Refused):
        child._audit("open", args)


def test_an_open_to_read_is_let_through() -> None:
    child._audit("open", ("f", "r", os.O_RDONLY | os.O_CLOEXEC))
    child._audit("open", ("f", None, os.O_RDONLY))


def test_a_guarded_child_has_the_bounds_it_says() -> None:
    status = "import os\nstatus = os.open('/proc/self/status', os.O_RDONLY)\n"  # opened before: read after
    show = (
        "import json, resource, signal, sys\n"
        "fields = dict(line.split(':', 1) for line in os.pread(status, 65536, 0).decode().splitlines())\n"
        "print(json.dumps([resource.getrlimit(r) for r in (resource.RLIMIT_AS, resource.RLIMIT_CPU,"
        " resource.RLIMIT_FSIZE)] + [sys.dont_write_bytecode, signal.getsignal(signal.SIGXFSZ) == signal.SIG_DFL]"
        " + [fields['Seccomp'].strip(), fields['NoNewPrivs'].strip()]))"
    )
    shown = json.loads(sandbox.spawn([sys.executable, "-I", "-c", status + GUARDED + show], b""))  # no -B: guard
    assert shown == [[child.MEMORY] * 2, [child.CPU_S] * 2, [child.OUTPUT_MAX] * 2, True, True, "2", "1"]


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
        (b'{"error": ["NOT_HTML"]}', "PARSER_OUTPUT"),
        (b'{"error": "NOT_HTML"}', "NOT_HTML"),
        # only a code the entry answers (R1-F08)
        (b'{"error": "WARC_INVALID"}', "PARSER_OUTPUT"),
        (b'{"error": "PARSER_TIMEOUT"}', "PARSER_OUTPUT"),
        (b'{"error": "NOT_HTML\\nSECRET KEY"}', "PARSER_OUTPUT"),
        (b'{"error": "NOT HTML"}', "PARSER_OUTPUT"),
    ],
)
def test_an_answer_is_an_ok_or_an_error_code_its_entry_answers(written: bytes, code: str) -> None:
    with pytest.raises(Failed) as caught:
        sandbox.answer(written, frozenset({"NOT_HTML"}))
    assert caught.value.code == code


def test_the_page_entry_answers_its_two_codes() -> None:
    assert {entry: set(codes) for entry, codes in child.ERRORS.items()} == {"page": {"WARC_INVALID", "NOT_HTML"}}


def test_an_ok_answer_is_its_value() -> None:
    assert sandbox.answer(b'{"ok": {"title": "\\u6807\\u9898"}}', frozenset()) == {"title": "标题"}


def test_a_stored_page_is_read_in_the_child() -> None:
    body = "<html><head><title> 标题\n一 </title></head><body><p>正文</p></body></html>".encode("gbk")
    page = fetch.Page(url="https://e.org/a", status=200, media_type="text/html", charset="gbk", body=body)
    stored = fetching.warc_record(page, "https://e.org/a", datetime(2026, 12, 8, tzinfo=UTC))
    assert sandbox.run("page", stored) == {"url": "https://e.org/a", "title": "标题 一", "encoding": "GBK"}


@pytest.mark.parametrize(("data", "code"), [(b"junk", "WARC_INVALID")])
def test_an_original_that_is_no_page_s_record_is_the_child_s_own_code(data: bytes, code: str) -> None:
    with pytest.raises(Failed) as caught:
        sandbox.run("page", data)
    assert caught.value.code == code


def test_a_page_that_is_not_html_is_not_parsed() -> None:
    page = fetch.Page(url="https://e.org/a.json", status=200, media_type="application/json", charset=None, body=b"{}")
    stored = fetching.warc_record(page, "https://e.org/a.json", datetime(2026, 12, 8, tzinfo=UTC))
    with pytest.raises(Failed) as caught:
        sandbox.run("page", stored)
    assert caught.value.code == "NOT_HTML"
