"""Parsing in a child process with bounds (T007 slice 2, ADR-055; docs/16 section 7, docs/17): the child bounds itself
(memory, output, no core file; it dies with the process that started it), waits to be told to go on, reads its input
and loads all it runs, then seals itself before it parses (no file opened or looked up, none written, no socket, no
process, no signal but to itself, no other process's clock), by the kernel (confine.py) and by an audit hook; it runs
with none of the worker's environment, in a session of its own, and is held by a pidfd through which it is killed when
it ends or its time is over and reaped; nothing is sent to a process id. Its entries: a stored page (ADR-056) and
Markdown (ADR-064)."""

import contextlib
import errno
import json
import os
import select
import signal
import socket
import subprocess
import sys
import textwrap
import time
import tracemalloc
from collections.abc import Callable, Iterator
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, cast

import pytest

from app import fetch, fetching
from app.content import child, page, sandbox
from app.content.canonical import Invalid
from app.content.sandbox import Failed

PYTHON = [sys.executable, "-I", "-B", "-c"]
# All a test's child runs, loaded before it is bounded: once bounded it opens no file, so it imports nothing more
# (encodings.idna: the codec socket's getaddrinfo looks up).
LOADED = "import ctypes, encodings.idna, errno, fcntl, json, os, resource, signal, socket, subprocess, sys, time\n"
GUARDED = f"from app.content import child; child.guard({os.getpid()})\n"  # this process starts it
STARTED = datetime(2026, 12, 8, tzinfo=UTC)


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
    """Where a test's child writes its id and start time; it is killed after the test whatever happened (it must be
    gone before that), and nothing that took its number since."""
    where = tmp_path / "pid"
    yield where
    if where.exists() and where.read_text().count(" ") == 1:
        kill_if_still(*map(int, where.read_text().split()))


def recording(where: Path, then: str) -> list[str]:
    """A child (not guarded) that writes its own id and start time to `where`, then runs `then`."""
    return [*PYTHON, "import os, time\nstarted = open('/proc/self/stat').read().rsplit(')', 1)[1].split()[19]\n"
            f"open({str(where)!r}, 'w').write(f'{{os.getpid()}} {{started}}')\n{then}"]  # fmt: skip


@pytest.fixture
def sent(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """The signals spawn sends: through a pidfd ("pidfd" for SIGKILL, which nothing blocks or catches; any other is
    named, R2-F04), and whether it reached a process; any to a process id (kill, killpg) too, which it must never
    send."""
    signals: list[str] = []
    through = signal.pidfd_send_signal

    def by_pidfd(handle: int, number: int, *rest: object) -> None:
        kind = "pidfd" if number == signal.SIGKILL else f"pidfd {signal.Signals(number).name}"
        try:
            through(handle, number, *rest)  # type: ignore[arg-type]
        except ProcessLookupError:
            signals.append(f"{kind}: no process")
            raise
        signals.append(kind)

    monkeypatch.setattr(signal, "pidfd_send_signal", by_pidfd)
    monkeypatch.setattr(os, "kill", lambda pid, number: signals.append(f"kill {pid}"))
    monkeypatch.setattr(os, "killpg", lambda group, number: signals.append(f"killpg {group}"))
    return signals


EXITS = (os.CLD_EXITED, os.CLD_KILLED, os.CLD_DUMPED)  # a waitid that took these took the child's end


@pytest.fixture
def reaped(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """How a child is reaped: through a pidfd ("pidfd": waitid on one, not WNOWAIT), or by its id or as any child
    ("waitpid", "waitid by id", "wait", "wait3", "wait4", "Popen.poll"), which spawn must not do once it holds a pidfd
    (ADR-055, R3-F04). A wait through the pidfd counts only once it took the child's end: one that found none (WNOHANG)
    or a stop reaped nothing (closing check C-F01, fix 2 R2-F02). Any other wait counts whatever it found, none too:
    had the child ended just before, it would have reaped it (fix 2 R1-F01). Popen's own poll waits by the child's id
    through os.waitpid as subprocess bound it when it loaded, so the Popen started while the test runs is watched
    itself (fix 2 R2-F01); the tests that use this wait for no other child. A Popen whose end spawn has not told it
    when spawn returns or raises ("Popen left to wait") polls by the child's id once it is collected, which may be
    after the test's asserts (a traceback pytest.raises keeps holds it): it counts as soon as spawn ends (fix 2
    R3-F01)."""
    started: list[subprocess.Popen[bytes]] = []
    reaps: list[str] = []
    waitid = os.waitid

    def by_waitid(kind: int, ident: int, options: int) -> os.waitid_result | None:
        if kind != os.P_PIDFD:
            reaps.append("waitid by id")
        result = waitid(kind, ident, options)
        if kind == os.P_PIDFD and result is not None and not options & os.WNOWAIT and result.si_code in EXITS:
            reaps.append("pidfd")
        return result

    def by_id(name: str) -> Any:
        wait = getattr(os, name)

        def waiting(*arguments: int) -> Any:
            reaps.append(name)
            return wait(*arguments)

        return waiting

    class Watched(subprocess.Popen[bytes]):
        def __init__(self, *arguments: Any, **options: Any) -> None:
            super().__init__(*arguments, **options)
            started.append(self)

        def _internal_poll(self, *arguments: Any, **options: Any) -> int | None:
            if self.returncode is None:  # its end not known yet: it asks the system, by the child's id
                reaps.append("Popen.poll")
            return cast(int | None, super()._internal_poll(*arguments, **options))  # type: ignore[misc]

    monkeypatch.setattr(os, "waitid", by_waitid)
    for name in ("waitpid", "wait", "wait3", "wait4"):
        monkeypatch.setattr(os, name, by_id(name))
    spawn = sandbox.spawn

    def spawned(*arguments: Any, **options: Any) -> bytes:
        try:
            return spawn(*arguments, **options)
        finally:
            if any(child.returncode is None for child in started):
                reaps.append("Popen left to wait")
            started.clear()

    monkeypatch.setattr(subprocess, "Popen", Watched)
    monkeypatch.setattr(sandbox, "spawn", spawned)
    return reaps


def test_a_child_given_up_on_is_killed(left: Path, sent: list[str], reaped: list[str]) -> None:
    """Its time over, the child is killed and reaped through its pidfd before spawn returns: no zombie is left (a
    process with its number that started at another time is another one) (closing check C-F01)."""
    assert failure(recording(left, "time.sleep(60)"), wall_s=2.0) == "PARSER_TIMEOUT"
    pid, started = map(int, left.read_text().split())
    found = stat(pid)
    assert found is None or found[1] != started, "the child is killed and reaped once its time is over"
    assert sent == ["pidfd"]
    assert reaped == ["pidfd"]


def test_a_child_that_ended_is_reaped(left: Path) -> None:
    assert sandbox.spawn(recording(left, "print('done')"), b"") == b"done\n"
    assert stat(int(left.read_text().split()[0])) is None, "no zombie left: the child was reaped"


def test_a_parse_given_up_on_from_outside_kills_the_child(left: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """The wait cut short (the job lost, an interrupt): the child is killed and reaped before the error goes on. The
    stand-in wait gives up by itself if the child ends, or never writes where it is (R2-F08)."""
    ended = sandbox._ended

    def lost(handle: int, wall_s: float) -> bool:
        deadline = time.monotonic() + 30
        while not (left.exists() and left.read_text().count(" ") == 1):
            if ended(handle, 0.02) or time.monotonic() > deadline:
                raise AssertionError("the child ended, or never wrote where it is")
        raise KeyboardInterrupt

    monkeypatch.setattr(sandbox, "_ended", lost)
    with pytest.raises(KeyboardInterrupt):
        sandbox.spawn(recording(left, "time.sleep(60)"), b"")
    assert stat(int(left.read_text().split()[0])) is None, "killed and reaped"


@pytest.mark.parametrize(
    "args",
    [
        ["extract"],
        ["extract", "1"],
        ["extract", "1x", "3"],
        ["extract", "\uff11", "3"],
        ["x", "1", "3"],
        ["page", "1", "3"],
        ["extract", "1", "x"],
        ["extract", "1", "3", "4"],
        ["extract", "1" * 10, "3"],
    ],
)
def test_a_child_asked_for_no_entry_or_with_no_starter_does_nothing(args: list[str]) -> None:
    asked = f"import sys\nfrom app.content import child\nprint(child.main(['child', *{args!r}]))"
    assert sandbox.spawn([*PYTHON, asked], b"") == b"2\n"


def test_a_child_its_starter_does_not_hold_goes_no_further() -> None:
    """Its go-ahead descriptor at end of file (the worker could not hold it): child.main ends, 2, having read nothing
    of its input (R3-F01) and loaded nothing of its entry, its errors' modules neither (T007 slice 3 R2-F09)."""
    code = (
        "import os, sys\nfrom app.content import child\nreading, going = os.pipe()\nos.close(going)\n"
        "print(child.main(['child', 'extract', str(os.getppid()), str(reading)]), sys.stdin.buffer.read())\n"
        "print(sorted(set(sys.modules) & {'app.content.extract', 'app.content.canonical', 'app.content.page', "
        "'app.api.schemas', 'pydantic', 'bs4'}))"
    )
    assert sandbox.spawn([*PYTHON, code], b"input") == b"2 b'input'\n[]\n"


def waiting(where: Path) -> list[str]:
    """A child that waits to be told to go on, as child.main does, then writes its id and what it was told to
    `where`."""
    return [*PYTHON, "import os, sys\ntold = os.read(int(sys.argv[-1]), 1)\n"
            f"open({str(where)!r}, 'w').write(f'{{os.getpid()}} {{told!r}}')\n"
            "print('went on' if told else 'stopped')"]  # fmt: skip


def test_a_child_it_holds_is_told_to_go_on(tmp_path: Path) -> None:
    assert sandbox.spawn(waiting(tmp_path / "told"), b"") == b"went on\n"
    assert (tmp_path / "told").read_text().split()[1] == "b'\\x01'"


@pytest.mark.parametrize("call", ["pidfd_open", "waitid"])
@pytest.mark.parametrize(
    "error",
    [OSError(errno.EMFILE, "no descriptor left"), OSError(errno.ENOSYS, "no pidfd"), KeyboardInterrupt()],
    ids=["EMFILE", "ENOSYS", "interrupt"],
)
def test_a_child_it_cannot_hold_is_told_nothing_sent_nothing_and_waited_for(
    call: str, error: BaseException, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, sent: list[str]
) -> None:
    """No pidfd to be had (its opening or its check fails, or is interrupted): the child is told nothing, ends by
    itself, is reaped, and no descriptor is left open (R3-F01)."""
    where = tmp_path / "told"
    opened = sorted(os.listdir("/proc/self/fd"))

    def failing(*args: object) -> None:
        raise error

    monkeypatch.setattr(os, call, failing)
    with pytest.raises(type(error) if isinstance(error, KeyboardInterrupt) else Failed) as caught:
        sandbox.spawn(waiting(where), b"")
    if isinstance(caught.value, Failed):
        assert caught.value.code == "PARSER_CRASHED"
    pid, told = where.read_text().split()
    assert told == "b''"
    assert stat(int(pid)) is None, "reaped"
    assert sent == []
    assert sorted(os.listdir("/proc/self/fd")) == opened


@pytest.mark.parametrize("error", [OSError(errno.EIO, "no close"), KeyboardInterrupt()], ids=["EIO", "interrupt"])
def test_a_child_whose_go_ahead_end_is_not_closed_cleanly_is_told_nothing_sent_nothing_and_waited_for(
    error: BaseException, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, sent: list[str]
) -> None:
    """The child started, closing this process's copy of the end it reads the go-ahead from fails or is interrupted
    (the descriptor closed all the same, as Linux does): the child is told nothing, ends by itself, is reaped, and no
    descriptor is left open; PARSER_CRASHED, or the interrupt (R3-F01)."""
    where = tmp_path / "told"
    opened = sorted(os.listdir("/proc/self/fd"))
    pipe, close = os.pipe, os.close
    ends: list[int] = []
    cut: list[int] = []

    def piped() -> tuple[int, int]:
        made = pipe()
        if not ends:  # spawn's own, the first made: the child reads the go-ahead from its first end
            ends.append(made[0])
        return made

    def closing(fd: int) -> None:
        close(fd)
        if ends and fd == ends[0] and not cut:
            cut.append(fd)
            raise error

    monkeypatch.setattr(os, "pipe", piped)
    monkeypatch.setattr(os, "close", closing)
    with pytest.raises(type(error) if isinstance(error, KeyboardInterrupt) else Failed) as caught:
        sandbox.spawn(waiting(where), b"")
    if isinstance(caught.value, Failed):
        assert caught.value.code == "PARSER_CRASHED"
    assert cut == ends, "its close failed once the child was started"
    pid, told = where.read_text().split()
    assert told == "b''"
    assert stat(int(pid)) is None, "reaped"
    assert sent == []
    assert sorted(os.listdir("/proc/self/fd")) == opened


@pytest.mark.parametrize("when", ["before it is written", "once it is written"])
@pytest.mark.parametrize("error", [OSError(errno.EIO, "no write"), KeyboardInterrupt()], ids=["EIO", "interrupt"])
def test_a_go_ahead_cut_short_kills_and_reaps_the_child(
    when: str,
    error: BaseException,
    left: Path,
    monkeypatch: pytest.MonkeyPatch,
    sent: list[str],
    reaped: list[str],
) -> None:
    """The go-ahead fails or is interrupted once the child is held, before its byte is written or after: the child, told
    or not, is killed and reaped through its pidfd (not waited for by its id, R3-F04), and no descriptor is left open;
    PARSER_CRASHED, or the interrupt (closing check C-F01)."""
    opened = sorted(os.listdir("/proc/self/fd"))
    write = os.write

    def cut_short(fd: int, data: bytes) -> int:
        if data != child.GO:
            return write(fd, data)
        deadline = time.monotonic() + 30
        while not (left.exists() and left.read_text().count(" ") == 1):  # it runs: it wrote where it is
            assert time.monotonic() < deadline, "the child never wrote where it is"
            time.sleep(0.02)
        if when == "once it is written":
            write(fd, data)
        raise error

    monkeypatch.setattr(os, "write", cut_short)
    with pytest.raises(type(error) if isinstance(error, KeyboardInterrupt) else Failed) as caught:
        sandbox.spawn(recording(left, "import sys\nos.read(int(sys.argv[-1]), 1)\ntime.sleep(60)"), b"")
    if isinstance(caught.value, Failed):
        assert caught.value.code == "PARSER_CRASHED"
    assert stat(int(left.read_text().split()[0])) is None, "killed and reaped"
    assert sent == ["pidfd"]
    assert reaped == ["pidfd"]
    assert sorted(os.listdir("/proc/self/fd")) == opened


def test_an_interrupt_once_the_child_is_told_to_go_on_kills_and_reaps_it(
    left: Path, monkeypatch: pytest.MonkeyPatch, sent: list[str], reaped: list[str]
) -> None:
    """Told to go on, the child is spawn's to kill and reap: an interrupt then, before the wait for it begins, kills and
    reaps it through its pidfd (not by its id, R3-F04), and no descriptor is left open; the interrupt is raised
    (R1-F01)."""
    opened = sorted(os.listdir("/proc/self/fd"))
    go = sandbox._go

    def then_interrupted(going: int) -> None:
        go(going)
        deadline = time.monotonic() + 30
        while not (left.exists() and left.read_text().count(" ") == 1):  # it runs: it wrote where it is
            assert time.monotonic() < deadline, "the child never wrote where it is"
            time.sleep(0.02)
        raise KeyboardInterrupt

    monkeypatch.setattr(sandbox, "_go", then_interrupted)
    with pytest.raises(KeyboardInterrupt):
        sandbox.spawn(recording(left, "import sys\nos.read(int(sys.argv[-1]), 1)\ntime.sleep(60)"), b"")
    assert stat(int(left.read_text().split()[0])) is None, "killed and reaped"
    assert sent == ["pidfd"]
    assert reaped == ["pidfd"]
    assert sorted(os.listdir("/proc/self/fd")) == opened


def test_a_child_reaped_by_another_wait_before_it_is_held_is_sent_nothing(
    monkeypatch: pytest.MonkeyPatch, sent: list[str]
) -> None:
    """Another wait (one for any child) reaps it before its pidfd is opened: there is none to open, nothing is sent,
    and how it ended is not known (R1-F03)."""
    opened = os.pidfd_open

    def after_another_wait(pid: int, *flags: int) -> int:
        os.waitpid(pid, 0)
        return opened(pid, *flags)

    monkeypatch.setattr(os, "pidfd_open", after_another_wait)
    assert failure([*PYTHON, "print('done')"]) == "PARSER_CRASHED"
    assert sent == []


def test_a_pidfd_on_a_process_that_is_not_its_child_is_not_taken(
    monkeypatch: pytest.MonkeyPatch, sent: list[str]
) -> None:
    """Its id another process's by the time the pidfd is opened (here init, no child of this process): the pidfd is
    closed unused, nothing is sent, and the child counts as crashed (R2-F04)."""
    started: list[int] = []
    opened = os.pidfd_open

    def on_another(pid: int, *flags: int) -> int:
        started.append(pid)
        return opened(1, *flags)

    monkeypatch.setattr(os, "pidfd_open", on_another)
    try:
        assert failure([*PYTHON, "print('done')"]) == "PARSER_CRASHED"
    finally:
        for pid in started:
            os.waitpid(pid, 0)  # the child, which spawn left alone as not its own: this test reaps it
    assert sent == []


def test_a_child_reaped_by_another_wait_once_it_ended_is_sent_nothing_by_its_id(
    monkeypatch: pytest.MonkeyPatch, sent: list[str]
) -> None:
    """Another wait reaps it between its end and its kill: the kill goes through its pidfd, which no other process can
    have, and reaches none; how it ended is not known (R2-F04)."""
    ended = sandbox._ended

    def reaped_then(handle: int, wall_s: float) -> bool:
        done = ended(handle, wall_s)
        os.waitid(os.P_PIDFD, handle, os.WEXITED)  # the other wait
        return done

    monkeypatch.setattr(sandbox, "_ended", reaped_then)
    assert failure([*PYTHON, "print('done')"]) == "PARSER_CRASHED"
    assert sent == ["pidfd: no process"]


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
    """The worker killed (a watchdog's SIGKILL, os._exit) leaves no child running past it (R1-F04). The starter names
    itself to the child as the worker does, and is killed only once the child, bounded, says so through a FIFO it
    opened before (R2-F07, R3-F09)."""
    where, ready = tmp_path / "pid", tmp_path / "ready"
    os.mkfifo(ready)
    listening = os.open(ready, os.O_RDONLY | os.O_NONBLOCK)
    record = "s = open('/proc/self/stat').read().rsplit(')', 1)[1].split()[19]"
    inner = (f"import os, time\n{record}\nopen({str(where)!r}, 'w').write(f'{{os.getpid()}} {{s}}')\n"
             f"ready = os.open({str(ready)!r}, os.O_WRONLY)\n"
             "from app.content import child\nchild.guard(STARTER)\nos.write(ready, b'r')\ntime.sleep(60)")  # fmt: skip
    starting = (
        f"import os\nfrom app.content import sandbox\ninner = {inner!r}.replace('STARTER', str(os.getpid()))\n"
        f"sandbox.spawn({PYTHON!r} + [inner], b'', 120)"
    )
    starter = subprocess.Popen([*PYTHON, starting])
    try:
        said = select.poll()
        said.register(listening, select.POLLIN)
        assert said.poll(30_000), "the child never said it was bounded"
        assert os.read(listening, 1) == b"r", "the child ended before it was bounded"
        pid, started = map(int, where.read_text().split())
        starter.kill()
        starter.wait()
        assert wait_gone(pid, started), "the child ends with the process that started it"
    finally:
        os.close(listening)
        starter.kill()
        starter.wait()
        if where.exists() and where.read_text().count(" ") == 1:
            kill_if_still(*map(int, where.read_text().split()))


def test_a_child_whose_starter_has_already_ended_does_not_go_on() -> None:
    gave_up = (
        "from app.content import confine\n"
        "try:\n    confine.confine(1)\nexcept confine.Unconfined:\n    print('unconfined')"
    )  # its starter is this process, not init
    assert sandbox.spawn([*PYTHON, gave_up], b"") == b"unconfined\n"


def test_nothing_but_the_child_is_killed() -> None:
    neighbour = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(30)"])
    try:
        assert failure([*PYTHON, "import time; time.sleep(60)"], wall_s=0.5) == "PARSER_TIMEOUT"
        assert neighbour.poll() is None, "another process is not killed"
    finally:
        neighbour.kill()
        neighbour.wait()


def test_the_child_runs_in_a_session_of_its_own() -> None:
    own = "import os\nprint(os.getsid(0) == os.getpid(), os.getsid(0) != os.getsid(os.getppid()))"
    assert sandbox.spawn([*PYTHON, own], b"") == b"True True\n"


@pytest.mark.parametrize(
    "action",
    [
        "socket.socket()",
        "socket.create_connection(('127.0.0.1', 9))",
        "socket.getaddrinfo('localhost', 80)",
        "subprocess.run(['true'])",
        "os.system('true')",
        "os.fork()",
        "os.execv('/bin/true', ['true'])",
        "os.posix_spawn('/bin/true', ['true'], {})",
        "os.kill(os.getppid(), 0)",
        "open(WRITTEN, 'w')",
        "os.open(WRITTEN, os.O_WRONLY | os.O_CREAT)",
        "open(WRITTEN, 'a+')",
        "ctypes.CDLL(None)",
        "bytearray(2 * 1024 * 1024 * 1024)",  # past its memory
    ],
)
def test_a_guarded_child_may_not(action: str, tmp_path: Path) -> None:
    written = tmp_path / "written-by-a-parser"  # this test's own: a refused write leaves nothing anywhere
    assert failure([*PYTHON, LOADED + f"WRITTEN = {str(written)!r}\n" + GUARDED + action]) == "PARSER_CRASHED"
    assert not written.exists()


def outcome(action: str, *, confined: bool) -> str:
    """What `action` comes to in a child: "done", or the name of the error it failed with. Confined, the child has the
    kernel's bounds only (confine.confine, as child.guard sets them), no audit hook: whatever stops `action` is the
    kernel. Not confined, the same action is the control: it is not the call that fails (R1-F01, R1-F02)."""
    bound = f"confine.confine({os.getpid()})\n" if confined else ""
    code = (
        f"{LOADED}from app.content import confine\n{bound}"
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
        "resource.prlimit({pid}, resource.RLIMIT_NOFILE)",
        "fcntl.fcntl(0, fcntl.F_SETOWN, {pid})",  # its input's I/O signals sent to it (R2-F01)
        # its CPU clock (CPUCLOCK_SCHED of the process), which tells whether it is there and how much it ran (R3-F03)
        "time.clock_gettime(((~{pid}) << 3) | 2)",
        "time.clock_getres(((~{pid}) << 3) | 2)",
    ],
)
def test_a_confined_child_reaches_no_other_process(action: str, neighbour: int) -> None:
    assert outcome(action.format(pid=neighbour), confined=False) == "done"
    assert outcome(action.format(pid=neighbour), confined=True) == "EPERM"


@pytest.mark.parametrize(
    "action",
    [
        "fcntl.fcntl(0, fcntl.F_GETFD)",
        "fcntl.fcntl(0, fcntl.F_SETSIG, signal.SIGKILL)",
        "fcntl.ioctl(0, 0x541B, bytes(4))",  # FIONREAD: what is left of its input
    ],
)
def test_a_confined_child_has_no_fcntl_or_ioctl(action: str) -> None:
    assert outcome(action, confined=False) == "done"
    assert outcome(action, confined=True) == "EPERM"


@pytest.mark.parametrize(
    "action",
    [
        "os.kill(os.getpid(), 0)",
        "signal.raise_signal(signal.SIGWINCH)",  # ignored unless handled
        "resource.prlimit(0, resource.RLIMIT_NOFILE)",
        "resource.prlimit(os.getpid(), resource.RLIMIT_NOFILE)",
        "os.write(1, b'')",  # its answer
        "time.clock_gettime(time.CLOCK_PROCESS_CPUTIME_ID)",  # its own clocks
        "time.clock_gettime(time.CLOCK_REALTIME)",
        "time.clock_getres(time.CLOCK_MONOTONIC)",
        "time.sleep(0.01)",
    ],
)
def test_a_confined_child_may_still_signal_and_bound_itself_and_answer(action: str) -> None:
    assert outcome(action, confined=True) == "done"


def test_a_confined_child_cannot_take_back_that_it_dies_with_its_starter() -> None:
    undo = (
        "libc = ctypes.CDLL(None, use_errno=True)\n"
        "if libc.prctl(1, 0, 0, 0, 0) < 0:  # PR_SET_PDEATHSIG\n    raise OSError(ctypes.get_errno(), 'prctl')"
    )
    assert outcome(undo, confined=False) == "done"
    assert outcome(undo, confined=True) == "EPERM"


@pytest.mark.parametrize(
    "action",
    [
        "open({secret!r}).read()",  # a file beside the runtime: the worker's configuration, say
        "open(os.__file__).read()",  # the runtime's own: once bounded, nothing is read by its name
        "os.listdir({folder!r})",
        "open('/proc/{parent}/environ', 'rb').read()",  # the worker's environment
        "open({secret!r}, 'a').write('x')",
        "open({folder!r} + '/new', 'w')",
        "os.unlink({secret!r})",
        "os.rename({secret!r}, {secret!r} + '.moved')",
        "os.mkdir({folder!r} + '/made')",
        "os.symlink('/etc/passwd', {folder!r} + '/link')",
        "os.truncate({secret!r}, 0)",
        # whether a file is there, its size, its times, where a link leads: another workspace's object, say (R2-F03)
        "os.stat({secret!r})",
        "os.lstat({secret!r})",
        "os.statvfs({folder!r})",
        "os.readlink('/proc/self/exe')",
        "os.getcwd()",
        "os.chdir({folder!r})",
        "if not os.access({secret!r}, os.F_OK):\n    raise FileNotFoundError(errno.ENOENT, 'not seen')",
    ],
)
def test_a_confined_child_opens_looks_up_or_changes_no_file(action: str, tmp_path: Path) -> None:
    secret = tmp_path / "app_config.json"
    secret.write_text('{"secret_key": "s"}')
    code = action.format(secret=str(secret), folder=str(tmp_path), parent=os.getpid())
    expected = "ENOENT" if "os.access" in action else "EPERM"  # access answers no error, only that it is not there
    assert outcome(code, confined=True) == expected
    assert sorted(tmp_path.iterdir()) == [secret]
    assert secret.read_text() == '{"secret_key": "s"}'
    assert outcome(code, confined=False) == "done"


def test_a_confined_child_loads_no_more_code() -> None:
    load = "try:\n    import html.parser\nexcept ImportError:\n    print('not loaded')\nelse:\n    print('loaded')"
    bound = f"from app.content import confine\nconfine.confine({os.getpid()})\n"
    assert sandbox.spawn([*PYTHON, load], b"") == b"loaded\n"
    assert sandbox.spawn([*PYTHON, bound + load], b"") == b"not loaded\n"


@pytest.mark.parametrize(
    "unsupported",
    [
        "confine.MACHINE = 'no-such-machine'",  # no list of system calls for it
        "confine.PR_SET_SECCOMP = 1000",  # a kernel with no seccomp filter: no such option
        "confine.PR_SET_NO_NEW_PRIVS = 1000",
    ],
)
def test_a_child_the_kernel_cannot_bound_parses_nothing(unsupported: str) -> None:
    tried = (
        f"from app.content import confine\n{unsupported}\n"
        f"try:\n    confine.confine({os.getpid()})\n"
        "except confine.Unconfined:\n    print('unconfined')"
    )
    assert sandbox.spawn([*PYTHON, tried], b"") == b"unconfined\n"


@pytest.mark.parametrize(
    "event",
    [
        "socket.__new__", "socket.connect", "socket.getaddrinfo", "subprocess.Popen", "os.system", "os.exec",
        "os.posix_spawn", "os.spawn", "os.fork", "os.forkpty", "os.kill", "os.killpg", "pty.spawn", "ctypes.dlopen",
        "ctypes.dlsym",
    ],
)  # fmt: skip
def test_the_audit_hook_refuses_a_socket_a_process_a_signal_and_ctypes(event: str) -> None:
    """Python's audit events (its audit events table) for what the hook refuses: a layer of its own, whatever the
    kernel refuses after it."""
    with pytest.raises(child.Refused):
        child._audit(event, ())


@pytest.mark.parametrize("args", [("f",), ("f", "r", None), ("f", "r", "0"), ("f", None, os.O_RDONLY | os.O_CREAT)])
def test_an_open_whose_flags_the_hook_cannot_read_or_that_writes_is_refused(args: tuple[object, ...]) -> None:
    with pytest.raises(child.Refused):
        child._audit("open", args)


def test_an_open_to_read_and_an_import_are_let_through() -> None:
    child._audit("open", ("f", "r", os.O_RDONLY | os.O_CLOEXEC))
    child._audit("open", ("f", None, os.O_RDONLY))
    child._audit("import", ("json", None, [], [], []))


def test_a_guarded_child_has_the_bounds_it_says() -> None:
    status = "import os\nstatus = os.open('/proc/self/status', os.O_RDONLY)\n"  # opened before: read after
    show = (
        "fields = dict(line.split(':', 1) for line in os.pread(status, 65536, 0).decode().splitlines())\n"
        "print(json.dumps([resource.getrlimit(r) for r in (resource.RLIMIT_AS, resource.RLIMIT_CPU,"
        " resource.RLIMIT_FSIZE, resource.RLIMIT_CORE)] + [sys.dont_write_bytecode,"
        " signal.getsignal(signal.SIGXFSZ) == signal.SIG_DFL]"
        " + [fields['Seccomp'].strip(), fields['NoNewPrivs'].strip()]))"
    )
    command = [sys.executable, "-I", "-c", LOADED + status + GUARDED + show]  # no -B: guard sets it
    shown = json.loads(sandbox.spawn(command, b""))
    assert shown == [[child.MEMORY] * 2, [child.CPU_S] * 2, [child.OUTPUT_MAX] * 2, [0, 0], True, True, "2", "1"]


def test_the_entry_is_loaded_bound_and_parses_sealed() -> None:
    """child.main as the worker runs it, with an entry of this test's: when it first reads its input and when the entry
    loads, the child is bound (its resources, no core file, the death signal, not dumpable), but is not sealed; by the
    load it has read its input; when it parses, it is sealed (a call the filter refuses fails) (R3-F04, R3-F05, R3-F08;
    the first read, closing check C-F03). Each bound on its resources, soft and hard, is looked at; whether the input
    was first read through what child.main reads is noted before the load looks at what is left, read from the input
    itself (R1-F03); at the first read, nothing of the input has been read yet (R2-F03): it is to be had only through
    what child.main reads, stdin itself /dev/null opened to write, so that a read of it, positioned or not, fails
    (R3-F03)."""
    probe = LOADED + textwrap.dedent(f"""
        import types
        from app.content import child
        libc = ctypes.CDLL(None, use_errno=True)

        def sealed():
            try:
                os.getcwd()
            except PermissionError:
                return True
            return False

        def bounds():
            death = ctypes.c_int()
            libc.prctl(2, ctypes.byref(death), 0, 0, 0)  # PR_GET_PDEATHSIG
            kinds = (resource.RLIMIT_AS, resource.RLIMIT_CPU, resource.RLIMIT_FSIZE, resource.RLIMIT_CORE)
            return {{
                "limits": [resource.getrlimit(kind) for kind in kinds],
                "death": death.value, "dumpable": libc.prctl(3, 0, 0, 0, 0), "sealed": sealed(),
            }}

        given, reading = os.fdopen(os.dup(0), "rb"), []  # the input, had only through Watched: stdin is from
        null = os.open(os.devnull, os.O_WRONLY)  # here on a file not to be read (EBADF, R3-F03)
        os.dup2(null, 0)
        os.close(null)

        class Watched:  # its input, as child.main reads it: the bounds, and how much was read, at the first read
            def read(self, *size):
                if not reading:
                    reading.append(bounds() | {{"at": given.tell()}})
                return given.read(*size)

        sys.stdin = types.SimpleNamespace(buffer=Watched())

        def load():
            read = bool(reading)  # before anything here reads
            loading = bounds() | {{"read": read, "left": given.read().decode()}}
            parsing = lambda data: {{"sealed": sealed(), "input": data.decode()}}
            return lambda data: {{"ok": {{"reading": reading[0], "loading": loading, "parsing": parsing(data)}}}}

        child.ENTRIES["probe"] = load
        sys.exit(child.main(["child", "probe", "{os.getpid()}", sys.argv[-1]]))
    """)
    shown = json.loads(sandbox.spawn([*PYTHON, probe], "原件".encode()))
    limits = [[child.MEMORY] * 2, [child.CPU_S] * 2, [child.OUTPUT_MAX] * 2, [0, 0]]
    bound = {"limits": limits, "death": signal.SIGKILL, "dumpable": 0, "sealed": False}
    reading, loading = bound | {"at": 0}, bound | {"read": True, "left": ""}
    assert shown == {"ok": {"reading": reading, "loading": loading, "parsing": {"sealed": True, "input": "原件"}}}


def test_a_child_reads_its_input_then_bounded_answers() -> None:
    command = [*PYTHON, LOADED + "data = sys.stdin.buffer.read()\n" + GUARDED + "sys.stdout.write(data.decode()[::-1])"]
    assert sandbox.spawn(command, "正文".encode()) == "文正".encode()


def test_an_answer_past_the_child_s_bound_is_refused() -> None:
    write = "sys.stdout.buffer.write(b'x' * (child.OUTPUT_MAX + 1))"
    assert failure([*PYTHON, LOADED + GUARDED + write]) == "PARSER_OUTPUT"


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


def values(outside: int) -> bytes:
    """An answer of zeros in a list whose bytes outside its strings, their quotes counted ({"": [0,…,0] }), are
    `outside` (at least 9)."""
    return b'{"ok": [' + b"0," * ((outside - 9) // 2) + b"0]" + b" " * ((outside - 9) % 2) + b"}"


@pytest.mark.parametrize(
    "written",
    [
        values(sandbox.SKELETON_MAX + 1),  # more values than its bound
        b'{"ok": ' + b"[" * 100_000 + b"]" * 100_000 + b"}",
        b'{"ok": ' + b"[" * 30_000 + b"]" * 30_000 + b"}",  # within it, nested deeper than the decoder goes
        b'{"ok": ' + b"1" * 5_000 + b"}",  # an integer of more digits than int takes
        b'{"ok": "' + b'\\"' * 100_000,  # a string left open
        b'{"ok": "' + b'\\"' * 100_000 + b'"' + b"[0," * (sandbox.SKELETON_MAX // 3 + 1),  # then past its bound
        '{"ok": "标题"}'.encode(),  # not ASCII: the child writes \\u escapes
        b'{"ok": [' + b'"",' * (sandbox.SKELETON_MAX // 3 + 1) + b'""]}',  # strings count, their quotes (R3-F02)
        b'{"ok": NaN}',  # no JSON (R3-F07)
        b'{"ok": Infinity}',
        b'{"ok": [-Infinity]}',
    ],
    ids=[
        "values",
        "nested",
        "deep",
        "digits",
        "open string",
        "string then values",
        "not ascii",
        "strings",
        "NaN",
        "Infinity",
        "-Infinity",
    ],
)
def test_an_answer_it_cannot_decode_within_bounds_is_refused(written: bytes) -> None:
    """Refused before it is decoded into more values than its bound, or as it fails to decode (R2-F06)."""
    with pytest.raises(Failed) as caught:
        sandbox.answer(written, frozenset())
    assert caught.value.code == "PARSER_OUTPUT"


def test_the_bound_is_4_mib_in_the_worker_and_the_child_alike() -> None:
    """ADR-056 point 12: the bound ADR-055 set at 64 KiB, too small for a page's blocks (T007 slice 3 R1-F01)."""
    assert sandbox.SKELETON_MAX == child.SKELETON_MAX == 4 * 1024 * 1024


def test_an_answer_up_to_its_bound_is_read_whatever_its_strings() -> None:
    assert len(sandbox.answer(values(sandbox.SKELETON_MAX), frozenset())) == (sandbox.SKELETON_MAX - 9) // 2 + 1
    text = "\\" + '"' + "x" * sandbox.SKELETON_MAX * 4
    assert sandbox.answer(json.dumps({"ok": {"title": text}}).encode(), frozenset()) == {"title": text}


def test_an_answer_over_its_bound_is_refused_having_built_little() -> None:
    """Many short strings: the scan stops at the bound, and builds nothing but the decoded text (R3-F02)."""
    written = b'{"ok": [' + b'"",' * 3_000_000 + b'""]}'
    tracemalloc.start()
    try:
        with pytest.raises(Failed) as caught:
            sandbox.answer(written, frozenset())
        peak = tracemalloc.get_traced_memory()[1]
    finally:
        tracemalloc.stop()
    assert caught.value.code == "PARSER_OUTPUT"
    assert peak < len(written) + 1024 * 1024


def test_a_string_that_names_a_constant_is_a_string() -> None:
    assert sandbox.answer(b'{"ok": ["NaN", "Infinity"]}', frozenset()) == ["NaN", "Infinity"]


def test_each_entry_answers_its_own_codes() -> None:
    assert {entry: set(codes) for entry, codes in child.ERRORS.items()} == {
        "extract": {"WARC_INVALID", "NOT_HTML", "AST_LIMIT_EXCEEDED"},
        "markdown": {"MARKDOWN_INPUT", "AST_LIMIT_EXCEEDED"},
    }


def test_an_ok_answer_is_its_value() -> None:
    assert sandbox.answer(b'{"ok": {"title": "\\u6807\\u9898"}}', frozenset()) == {"title": "标题"}


def stored(body: bytes, media_type: str = "text/html", charset: str | None = None) -> bytes:
    fetched = fetch.Page(url="https://e.org/a", status=200, media_type=media_type, charset=charset, body=body)
    return fetching.warc_record(fetched, "https://e.org/a", STARTED)


def test_a_stored_page_is_cleaned_in_the_child() -> None:
    body = "<html><head><title> 标题\n一 </title></head><body><p>正文</p></body></html>".encode("gbk")
    found = sandbox.run("extract", stored(body, charset="gbk"))
    assert (found["url"], found["title"], found["encoding"]) == ("https://e.org/a", "标题 一", "GBK")
    assert found["captured_at"] == "2026-12-08T00:00:00Z"  # the record's WARC-Date (ADR-058 point 5)
    assert [(block["type"], block["text"]) for block in found["blocks"]] == [("paragraph", "正文")]


def test_a_bounded_child_reads_a_page_in_every_encoding() -> None:
    """Each encoding's codec is loaded with the extract entry: bounded, the child decodes in any of them, opening no
    file."""
    labels = [labels.split()[0] for _codec, labels in page.ENCODINGS.values()]
    records = [stored(b"<p>x</p>", charset=label) for label in labels]
    read = (
        f"{LOADED}from app.content import child\nparse = child.ENTRIES['extract']()\n{GUARDED}"
        f"print(json.dumps([parse(record)['ok']['encoding'] for record in {records!r}]))"
    )
    assert json.loads(sandbox.spawn([*PYTHON, read], b"")) == list(page.ENCODINGS)


@pytest.mark.parametrize(
    ("data", "code"),
    [(b"junk", "WARC_INVALID"), (stored(b"<div>" * 1100), "AST_LIMIT_EXCEEDED"),
     (stored(b"<ul>" * 1024 + b"x"), "AST_LIMIT_EXCEEDED")],
    ids=["no record", "a page past its bounds", "lists straight in lists to the page's bound (closing check C-F03)"],
)  # fmt: skip
def test_an_original_the_child_cannot_take_is_its_own_code(data: bytes, code: str) -> None:
    with pytest.raises(Failed) as caught:
        sandbox.run("extract", data)
    assert caught.value.code == code


def test_an_entry_the_child_does_not_have_is_a_crash() -> None:
    with pytest.raises(Failed) as caught:
        sandbox.run("page", stored(b"<p>x</p>"))  # slice 2's, replaced by extract
    assert caught.value.code == "PARSER_CRASHED"


def test_a_page_at_the_ast_s_block_bound_comes_back_whole() -> None:
    """20,000 blocks (docs/10 section 8) through the worker's bound on what it reads (T007 slice 3 R1-F01)."""
    found = sandbox.run("extract", stored(b"<p>x</p>" * 20_000))
    assert [block["id"] for block in found["blocks"]] == [f"b_{n}" for n in range(1, 20_001)]


def test_a_page_whose_answer_is_past_what_the_worker_reads_is_refused_whole() -> None:
    """Within the AST's bounds (150,000 characters, as many marks), but its answer is past 4 MiB outside its strings:
    the child answers AST_LIMIT_EXCEEDED, not a page cut short (ADR-056 point 12; T007 slice 3 R1-F01)."""
    with pytest.raises(Failed) as caught:
        sandbox.run("extract", stored(b"<p>" + b"<code>x</code>" * 150_000 + b"</p>"))
    assert caught.value.code == "AST_LIMIT_EXCEEDED"


def test_a_page_whose_answer_is_just_within_what_the_worker_reads_comes_back_whole() -> None:
    """120,000 marks: about 3.86 MB outside strings, within 4 MiB: the child's running bound on its answer (a bound
    from below) does not refuse it (T007 slice 3 R2-F06)."""
    found = sandbox.run("extract", stored(b"<p>" + b"<code>x</code>" * 120_000 + b"</p>"))
    assert len(found["blocks"][0]["attrs"]["marks"]) == 120_000


def test_marks_repeated_on_many_blocks_are_refused_before_they_fill_the_child_s_memory() -> None:
    """512 deletions around 20,000 paragraphs, within the page's bounds: their 10,240,000 marks are refused as they
    are made (AST_LIMIT_EXCEEDED), not built past the child's memory (T007 slice 3 R2-F06)."""
    with pytest.raises(Failed) as caught:
        sandbox.run("extract", stored(b"<del>" * 512 + b"<p>x</p>" * 20_000 + b"</del>" * 512))
    assert caught.value.code == "AST_LIMIT_EXCEEDED"


def test_an_answer_past_what_the_child_may_write_is_refused_whole() -> None:
    """A 4,096-character link around 20,000 paragraphs: its address on each of them is over 64 MiB in all, within the
    bound outside strings; refused (AST_LIMIT_EXCEEDED), not cut off as it is written (SIGXFSZ) (slice 3 R2-F06)."""
    href = b"https://e.org/" + b"x" * (4096 - 14)
    with pytest.raises(Failed) as caught:
        sandbox.run("extract", stored(b"<a href='" + href + b"'>" + b"<p>x</p>" * 20_000 + b"</a>"))
    assert caught.value.code == "AST_LIMIT_EXCEEDED"


def test_images_whose_addresses_take_a_long_base_are_refused_not_written_past_the_child_s_memory() -> None:
    """A base of 4,000 non-BMP characters and 20,000 images of short addresses of their own: each address escaped is
    about 48 KB, over 900 MB in all; refused as the images are made (AST_LIMIT_EXCEEDED), not a child that runs out of
    memory writing them out (T007 slice 3 R3-F03)."""
    base = ("https://e.org/" + "\U0001f600" * 4000 + "/").encode()
    images = b"".join(b"<img src=a%d>" % n for n in range(20_000))
    with pytest.raises(Failed) as caught:
        sandbox.run("extract", stored(b"<base href='" + base + b"'>" + images, charset="utf-8"))
    assert caught.value.code == "AST_LIMIT_EXCEEDED"


def test_one_paragraph_of_links_that_take_a_long_base_is_refused_not_held_past_the_child_s_memory() -> None:
    """The same base and 70,000 links of short addresses of their own in one paragraph: refused as the paragraph's
    addresses are resolved and counted (AST_LIMIT_EXCEEDED), not a child that runs out of memory holding them all;
    70,000 links with no text are no marks, resolved never, and the page is read (T007 slice 3 R4-F02)."""
    base = b"<base href='" + ("https://e.org/" + "\U0001f600" * 4000 + "/").encode() + b"'>"
    links = b"".join(b"<a href=a%d>x</a>" % n for n in range(70_000))
    with pytest.raises(Failed) as caught:
        sandbox.run("extract", stored(base + b"<p>" + links + b"</p>", charset="utf-8"))
    assert caught.value.code == "AST_LIMIT_EXCEEDED"
    empty = b"".join(b"<a href=a%d></a>" % n for n in range(70_000))
    found = sandbox.run("extract", stored(base + b"<p>x" + empty + b"</p>", charset="utf-8"))
    assert [(block["type"], block["text"], block["attrs"]) for block in found["blocks"]] == [("paragraph", "x", {})]


def test_an_xhtml_page_s_cdata_is_text_an_html_page_s_is_not() -> None:
    """Through the entry, as stored: XHTML's CDATA is text (code as written), HTML's a comment (T007 slice 3 R4-F08)."""
    body = b"<pre><![CDATA[if (a < b) f();]]></pre><p>\xe6\xad\xa3<![CDATA[\xe6\x96\x87]]></p>"
    found = sandbox.run("extract", stored(body, media_type="application/xhtml+xml", charset="utf-8"))
    assert [(block["type"], block["text"]) for block in found["blocks"]] == [
        ("code", "if (a < b) f();"),
        ("paragraph", "正文"),
    ]
    found = sandbox.run("extract", stored(body, charset="utf-8"))
    assert [block["text"] for block in found["blocks"] if block["type"] == "paragraph"] == ["正"]
    assert all("if (a" not in block["text"] for block in found["blocks"])


def test_the_entry_checks_its_whole_answer_against_what_the_child_may_write(monkeypatch: pytest.MonkeyPatch) -> None:
    """Up to OUTPUT_MAX bytes, written; past it, AST_LIMIT_EXCEEDED before anything is written, not an answer the
    kernel cuts off (SIGXFSZ), whatever extract.extract counted as it went (T007 slice 3 R2-F06)."""
    from app.content import extract

    parse = child.ENTRIES["extract"]()
    found: dict[str, object] = {"title": "", "blocks": []}
    monkeypatch.setattr(extract, "extract", lambda html, url, xhtml=False: found)
    found["title"] = "x" * (child.OUTPUT_MAX - len(json.dumps(parse(stored(b"<p>x</p>")))))
    assert len(json.dumps(parse(stored(b"<p>x</p>")))) == child.OUTPUT_MAX
    found["title"] = str(found["title"]) + "x"
    with pytest.raises(Invalid) as caught:
        parse(stored(b"<p>x</p>"))
    assert caught.value.code == "AST_LIMIT_EXCEEDED"


def test_a_page_that_is_not_html_is_not_parsed() -> None:
    with pytest.raises(Failed) as caught:
        sandbox.run("extract", stored(b"{}", media_type="application/json"))
    assert caught.value.code == "NOT_HTML"


def test_markdown_is_made_blocks_in_the_child() -> None:
    """The parser is imported under the child's bounds (its audit hook refuses no file it reads). The input as UTF-8,
    not escaped to ASCII, with text outside the BMP: the title, the text and a mark's offsets after it (R1-F04)."""
    written = "# 一\n\n<b>正文</b> 😀 `代码`\n\n```sh\nls -l\n```"
    data = json.dumps({"title": " 𝄞 标题 ", "markdown": written}, ensure_ascii=False).encode()
    found = sandbox.run("markdown", data)
    assert found["title"] == "𝄞 标题"
    assert [(block["type"], block["text"], block["attrs"]) for block in found["blocks"]] == [
        ("heading", "一", {"level": 1}),
        ("paragraph", "<b>正文</b> 😀 代码", {"marks": [{"type": "code", "start": 12, "end": 14}]}),
        ("code", "ls -l", {"raw_code": "ls -l", "language": "sh"}),  # no line end after it (ADR-068)
    ]


def test_a_paragraph_of_many_dollars_is_made_blocks_in_the_child() -> None:
    """R3-F03: a paragraph of prices (`$1 `), of dollars no formula closes (`$a `) and of formulas (`$a$ `), each in a
    block's bound, is made blocks within the child's: no dollar is searched past the next one for a closing one, and
    no formula costs the ones before it. The child's code, if any, is the value compared."""

    def made(markdown: str) -> Any:
        try:
            found = sandbox.run("markdown", json.dumps({"title": "T", "markdown": markdown}).encode())
        except sandbox.Failed as failed:
            return failed.code
        return [(block["type"], block["text"], len(block["attrs"].get("marks", []))) for block in found["blocks"]]

    prices, unclosed, formulas = "$1 " * 65_536, "$a " * 65_536, "$a$ " * 50_000
    assert [made(prices), made(unclosed), made(formulas)] == [
        [("paragraph", prices.strip(), 0)],
        [("paragraph", unclosed.strip(), 0)],
        [("paragraph", " ".join(["a"] * 50_000), 50_000)],
    ]


def test_markdown_whose_html_would_outgrow_the_child_is_refused_as_past_its_bounds() -> None:
    """R4-F04: a reference link writes its address each time it is used. 70,000 uses of a 4,090-character address
    (with text outside the BMP, four bytes a character once joined) would render past the child's memory; they are
    refused as past the bounds as they are rendered (ADR-064 point 4), not a crash. The child's code is the value."""
    markdown = "😀 " + "[a][r] " * 70_000 + "\n\n[r]: https://e.org/" + "x" * 4_076
    try:
        sandbox.run("markdown", json.dumps({"title": "T", "markdown": markdown}, ensure_ascii=False).encode())
    except Failed as failed:
        code = failed.code
    else:
        code = "converted"
    assert code == "AST_LIMIT_EXCEEDED"


def test_markdown_whose_tables_would_outgrow_the_child_as_they_are_parsed_is_refused_as_past_its_bounds() -> None:
    """R5-F02: 100 tables, each a 50-cell header and 500 rows of one pipe (129,100 characters), are 2.5 million cells
    once the table rule fills each row in, 7.6 million tokens as they are parsed: past the child's memory before any
    HTML is counted. They are refused as past the bounds (ADR-064 point 4) once the cells in all are past CELLS_MAX,
    at the ninth table, not a crash. The child's code is the value."""
    one = "|".join(f"h{n}" for n in range(50)) + "\n" + "|".join("-" * 50) + "\n" + "|\n" * 500 + "\n"
    try:
        sandbox.run("markdown", json.dumps({"title": "T", "markdown": one * 100}).encode())
    except Failed as failed:
        code = failed.code
    else:
        code = "converted"
    assert code == "AST_LIMIT_EXCEEDED"


# A table of 10 columns and 22,000 rows of one-letter cells: 220,010 cells, within CELLS_MAX (440,041 characters)
TABLE_AT_THE_BOUND = "|".join("h" * 10) + "\n" + "|".join("-" * 10) + "\n" + ("|".join("a" * 10) + "\n") * 22_000 + "\n"


@pytest.mark.parametrize(
    "markdown",
    [
        (">" * 98 + "\n\n") * 15_000,
        TABLE_AT_THE_BOUND + "-\n" * 525_000,
        "|a|\n|-|\n" + "x\n" * 690_000,
        "|a|\n|-|\n" + "|x" * 700_000 + "\n",
        "*a* " * 375_000,
        ("![" + "*a*" * 1000 + "](x) ") * 498,
    ],
    ids=["quotes in quotes", "empty list items after a table", "a column of 690,000 rows", "a row of 700,000 cells",
         "single-letter emphasis", "images of long descriptions"],
)  # fmt: skip
def test_markdown_of_more_tokens_than_the_child_holds_is_refused_as_past_its_bounds(markdown: str) -> None:
    """Within the input's bound (1,500,000 characters): 15,000 lines of 98 `>` (2,940,000 tokens), a table near the
    cells' bound and 525,000 empty list items (about 1,750,000), one table of a column and 690,000 rows (3,450,000,
    made by the table rule before it returns, R6-F02), one of a row of 700,000 cells (2,100,000 as its cells past the
    header's are added), 375,000 single-letter emphases (1,500,000) and 498 images, each with 1000 emphases in its
    description (about 1,500,000, R6-F04). Parsed whole, the first three are past the child's memory, which ends it
    (PARSER_CRASHED); the tokens are counted before each is made and all are refused as past the bounds (ADR-064
    point 4, TOKENS_MAX, CELLS_MAX), not a crash. The child's code is the value."""
    assert len(markdown) <= 1_500_000
    try:
        sandbox.run("markdown", json.dumps({"title": "T", "markdown": markdown}).encode())
    except Failed as failed:
        code = failed.code
    else:
        code = "converted"
    assert code == "AST_LIMIT_EXCEEDED"


def test_markdown_with_a_host_not_in_ascii_is_made_blocks_in_the_child() -> None:
    """markdown-it-py writes a link's host in punycode (its address) and an autolink's punycode host as Unicode (its
    text), each through codecs, whose punycode module is imported on its first lookup: the entry looks it up before the
    child is sealed (a sealed child opens no file)."""
    written = "[看这里](https://例子.测试/页) 与 <https://xn--fsqu00a.xn--0zwm56d/>"
    found = sandbox.run("markdown", json.dumps({"title": "T", "markdown": written}).encode())
    assert [(block["type"], block["text"], block["attrs"]) for block in found["blocks"]] == [
        (
            "paragraph",
            "看这里 与 https://例子.测试/",
            {
                "marks": [
                    {"type": "link", "href": "https://xn--fsqu00a.xn--0zwm56d/%E9%A1%B5", "start": 0, "end": 3},
                    {"type": "link", "href": "https://xn--fsqu00a.xn--0zwm56d/", "start": 6, "end": 20},
                ]
            },
        )
    ]


def refusal(call: Callable[[], object]) -> str:
    """The code `call` refuses with as `Invalid`, or `answered`, a value an assertion compares (a mutant counts as
    killed only by a failed assertion). Any other exception passes through: a crash is no refusal, and no assertion."""
    try:
        call()
    except Invalid as refused:
        return refused.code
    return "answered"


def test_the_markdown_entry_checks_its_whole_answer_against_what_the_child_may_write(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """As the extract entry: up to OUTPUT_MAX bytes, answered; past it, AST_LIMIT_EXCEEDED before anything is written,
    whatever markdown.blocks counted as it went (ADR-064 point 2, ADR-056 point 12)."""
    from app.content import markdown

    parse = child.ENTRIES["markdown"]()
    found: dict[str, object] = {"title": "", "blocks": []}
    monkeypatch.setattr(markdown, "blocks", lambda data: found)
    data = json.dumps({"title": "T", "markdown": "x"}).encode()
    found["title"] = "x" * (child.OUTPUT_MAX - len(json.dumps(parse(data))))
    assert len(json.dumps(parse(data))) == child.OUTPUT_MAX
    found["title"] = str(found["title"]) + "x"
    assert refusal(lambda: parse(data)) == "AST_LIMIT_EXCEEDED"


def test_the_markdown_entry_checks_what_its_answer_holds_outside_its_strings(monkeypatch: pytest.MonkeyPatch) -> None:
    """What the worker reads (child.within): an answer whose bytes outside its strings are past SKELETON_MAX is
    AST_LIMIT_EXCEEDED, at it answered (ADR-064 point 2)."""
    from app.content import markdown

    parse = child.ENTRIES["markdown"]()
    found = {"title": "", "blocks": [0] * 10}
    monkeypatch.setattr(markdown, "blocks", lambda data: found)
    data = json.dumps({"title": "T", "markdown": "x"}).encode()
    held = child.outside(json.dumps({"ok": found}))
    assert held is not None
    monkeypatch.setattr(child, "SKELETON_MAX", held)
    assert parse(data) == {"ok": found}
    monkeypatch.setattr(child, "SKELETON_MAX", held - 1)
    assert refusal(lambda: parse(data)) == "AST_LIMIT_EXCEEDED"


@pytest.mark.parametrize(
    "data",
    [b'{"title": "T"}', b"\xff{}", b"[]", b'"x"', b"null", b'{"title": null, "markdown": "x"}',
     b'{"title": "T", "markdown": ["x"]}', b'{"title": "T", "markdown": "a\\ud800b"}',
     b'{"title": "T", "markdown": ' + b"[" * 100_000 + b"]" * 100_000 + b"}"],
    ids=["no Markdown", "not UTF-8", "a list", "a string", "null", "a title not a string", "Markdown not a string",
         "a lone surrogate", "nested past Python's bound"],
)  # fmt: skip
def test_markdown_input_the_child_cannot_take_is_its_own_code(data: bytes) -> None:
    """What the worker gets for input not of the entry's shape: MARKDOWN_INPUT, not a crash (ADR-064 point 2)."""
    with pytest.raises(Failed) as caught:
        sandbox.run("markdown", data)
    assert caught.value.code == "MARKDOWN_INPUT"


def test_run_takes_from_each_entry_only_its_own_codes(monkeypatch: pytest.MonkeyPatch) -> None:
    """ADR-055 point 4 through sandbox.run itself (R2-F06): a child's error code is taken only from its own entry's
    list; another entry's code is PARSER_OUTPUT. The child's answer is given (spawn), so each entry meets every code."""
    codes = sorted(set().union(*child.ERRORS.values()))
    got: dict[tuple[str, str], str] = {}
    for entry in child.ERRORS:
        for code in codes:
            written = json.dumps({"error": code}).encode()
            monkeypatch.setattr(sandbox, "spawn", lambda command, data, wall_s=sandbox.WALL_S, w=written: w)
            with pytest.raises(Failed) as caught:
                sandbox.run(entry, b"{}")
            got[entry, code] = caught.value.code
    assert got == {
        (entry, code): code if code in child.ERRORS[entry] else "PARSER_OUTPUT"
        for entry in child.ERRORS
        for code in codes
    }
