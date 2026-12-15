"""Parsing in a child process with bounds (T007 slice 2, ADR-055; docs/16 section 7, docs/17).

A page is parsed by `python -I -B -m app.content.child <entry> <this process's id> <a descriptor>` (child.py), never in
the worker: the child bounds itself (memory, CPU time, output, no core file; it dies with this process), waits to be
told to go on, reads its input from stdin and loads all it runs, then seals itself before it parses (it opens or looks
up no file, no socket, no process, no signal but to itself; child.seal), and writes its one JSON answer to stdout. It
runs in a session of its own, with none of the worker's environment. It is held by a pidfd from the moment it is
started: waited for, killed once it ends or its wall time is over, and reaped through that pidfd, which stays the
child's whatever its id comes to name; nothing is sent to an id (no `kill`, no `killpg`, no `pkill`), and the child can
start no process to be left behind. Its pidfd is opened as soon as it is started and taken only if the child is still
this process's; only then is the child told to go on (child.GO on the descriptor whose number spawn adds to its
command; every command spawn runs must wait for it). Without it (another wait, for any child, reaped the child first;
no pidfd to be had) the child reads end of file, ends by itself having read nothing, and is sent nothing. None is
started while SIGCHLD is ignored (the kernel would reap it). Input and answer go through files of this process's own:
the answer is bounded by the child's RLIMIT_FSIZE, and read only if it is ASCII and, scanned once and no further than
needed, its strings are closed and what is outside them, their quotes counted, is at most SKELETON_MAX bytes (a bound
on how many values it holds). A child that is killed, crashes, or answers anything but JSON with an `ok` or an `error`
code its entry answers (child.ERRORS) is Failed, with a fixed code and no content. Linux 5.4 or later (pidfd_open,
waitid on a pidfd), in a process allowed to signal and wait for its own child through a pidfd (no seccomp or LSM policy
that forbids it).

What spawn sees to holds for anything the calls it makes raise, an error or an interrupt raised there. An asynchronous
exception (one a signal handler raises, which Python runs in the main thread only) never reaches it in the worker: jobs
run in threads of their own, and the worker blocks its stop signals in all of them (worker.run). In a main thread whose
signal handler raises (an interactive run, a test), one can fall between two steps, and leave a child that has read
nothing, waiting to be told (it ends with this process: its death signal), a child told to go on and still running
past its wall time (bounded by its CPU time and memory still, it ends with this process), a child killed but not yet
reaped (Popen reaps one that has ended when this process next starts one, once nothing holds its Popen object any more:
the interrupt's traceback may), or a descriptor open (R2-F01, R2-F02, R3-F02: a limit stated, ADR-055).
"""

import contextlib
import json
import os
import re
import select
import signal
import subprocess
import sys
import tempfile
from collections.abc import Collection, Sequence
from typing import Any, NoReturn, cast

from app.content import child as parser

WALL_S = 60.0  # a parse's wall time
SKELETON_MAX = 64 * 1024  # an answer's bytes outside its strings, their quotes counted: more than its values and keys
# A token of an answer: a JSON string (RFC 8259), closed, or a run of what is outside strings. Every quantifier is
# possessive: a token is matched once, in one pass over it.
TOKEN = re.compile(r'"(?:[^"\\]++|\\.)*+"|[^"]++', re.DOTALL)


class Failed(Exception):
    """A parse with no answer: `code` is fixed (PARSER_TIMEOUT, PARSER_CRASHED, PARSER_OUTPUT), or the child's own."""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


def spawn(command: Sequence[str], data: bytes, wall_s: float = WALL_S) -> bytes:
    """What `command` writes to stdout, given `data` on stdin (see the module's docstring): PARSER_TIMEOUT once
    `wall_s` is over, PARSER_OUTPUT for an answer over the child's bound (SIGXFSZ), PARSER_CRASHED for any other end
    but exit 0, and for one another wait reaped. RuntimeError while SIGCHLD is ignored (the kernel reaps children)."""
    if signal.getsignal(signal.SIGCHLD) == signal.SIG_IGN:
        raise RuntimeError("SIGCHLD is ignored: a child would be reaped before it is waited for")
    with tempfile.TemporaryFile() as given, tempfile.TemporaryFile() as out:
        given.write(data)
        given.seek(0)
        reading, going = os.pipe()  # the child is told to go on through it
        try:
            child = subprocess.Popen(  # noqa: S603 -- our own interpreter and module, no shell
                [*command, str(reading)],
                stdin=given,
                stdout=out,
                stderr=subprocess.DEVNULL,  # the child writes no content there; nothing to keep
                start_new_session=True,  # no signal meant for the worker's group or terminal reaches it
                close_fds=True,
                pass_fds=(reading,),
                env={"PATH": os.defpath, "LANG": "C.UTF-8"},  # nothing of the worker's: no database URL, no key
            )
        except BaseException:
            try:
                os.close(reading)
            finally:
                os.close(going)
            raise
        handle = _held(child, reading, going)
        try:
            try:
                _go(going)  # once its end is spawn's to see to (R1-F01)
                ended = _ended(handle, wall_s)
            finally:  # told or not, the wait cut short too (an interrupt, the job lost): the child does not outlive it
                _end(child, handle)
        finally:
            os.close(handle)
        if not ended:
            raise Failed("PARSER_TIMEOUT")
        if child.returncode == -signal.SIGXFSZ:
            raise Failed("PARSER_OUTPUT")
        if child.returncode != 0:
            raise Failed("PARSER_CRASHED")
        out.seek(0)
        return out.read()


def _held(child: subprocess.Popen[bytes], reading: int, going: int) -> int:
    """`reading` closed (the child has its own), then a pidfd on the child, taken while it is still this process's
    child (alive or not yet reaped); without one, `going` is closed: the child, told nothing, ends by itself having read
    nothing. One that another wait reaped first gets none (a pidfd opened on its id could be another process's) and is
    sent nothing: PARSER_CRASHED. No pidfd to be had for another reason (no kernel support, no descriptor left, the
    close of `reading` failing, an interrupt): the child is waited for; PARSER_CRASHED, or the interrupt (R3-F01)."""
    handle = -1
    try:
        os.close(reading)  # once the child is started, in here: whatever it raises, the child is seen to (R3-F01)
        handle = os.pidfd_open(child.pid)
        os.waitid(os.P_PIDFD, handle, os.WEXITED | os.WNOHANG | os.WNOWAIT)
    except BaseException as error:
        os.close(going)  # end of file: told nothing, the child ends by itself
        if handle >= 0:
            os.close(handle)
        if isinstance(error, (ProcessLookupError, ChildProcessError)):  # reaped: its id free, or another process's
            _forget(child)
            raise Failed("PARSER_CRASHED") from None
        child.wait()  # still this process's child, which ends by itself
        if isinstance(error, OSError):
            raise Failed("PARSER_CRASHED") from None
        raise
    return handle


def _go(going: int) -> None:
    """The child told to go on (GO on `going`, which is closed either way), only once it is held and spawn is set to
    kill and reap it whatever comes next: telling it fails (but for its having ended: its end says how), PARSER_CRASHED,
    or is interrupted, before the byte is written or after (closing check C-F01, R1-F01)."""
    try:
        with contextlib.suppress(BrokenPipeError):  # it ended already: its end says how
            os.write(going, parser.GO)
    except OSError:
        raise Failed("PARSER_CRASHED") from None
    finally:
        os.close(going)


def _ended(handle: int, wall_s: float) -> bool:
    """Whether the child held by `handle` ended within `wall_s` seconds (a pidfd is readable once its process ends)."""
    waiting = select.poll()
    waiting.register(handle, select.POLLIN)
    return bool(waiting.poll(max(wall_s, 0.0) * 1000))


def _end(child: subprocess.Popen[bytes], handle: int) -> None:
    """The child killed if it still runs, then reaped, both through its pidfd; its end noted for Popen. Neither fails
    but for the child's having been reaped by another wait (handled): the pidfd is the child's, a process of this one's
    user that changes no credentials, in a process allowed to signal and wait for it (pidfd_send_signal(2): EPERM,
    EINVAL, EBADF do not arise; waitid(2): ECHILD, and EINTR, which Python retries). An asynchronous exception is as the
    module's docstring says (R1-F02, R2-F01, R3-F02: a limit stated, ADR-055)."""
    with contextlib.suppress(ProcessLookupError):  # it was reaped by another wait: the pidfd reaches no other
        signal.pidfd_send_signal(handle, signal.SIGKILL)
    try:
        info = cast(os.waitid_result, os.waitid(os.P_PIDFD, handle, os.WEXITED))  # None only with WNOHANG
    except ChildProcessError:  # another wait reaped it: how it ended is not known
        _forget(child)
        return
    child.returncode = info.si_status if info.si_code == os.CLD_EXITED else -info.si_status


def _forget(child: subprocess.Popen[bytes]) -> None:
    """Popen told that the child cannot be waited for (another wait reaped it), so that it never waits for its id,
    which may be another process's by now: its end is not known, and counts as a crash."""
    child.returncode = -signal.SIGKILL


def run(entry: str, data: bytes, wall_s: float = WALL_S) -> Any:
    """The child's answer for `entry` (child.ENTRIES) given `data`, or Failed with its code."""
    command = [sys.executable, "-I", "-B", "-m", "app.content.child", entry, str(os.getpid())]
    return answer(spawn(command, data, wall_s), parser.ERRORS[entry])


def answer(written: bytes, codes: Collection[str]) -> Any:
    """What a child wrote, read as its answer: the value of its `ok`, or Failed with the code of its `error`, one of
    `codes` (its entry's; any other, and anything but such an object, PARSER_OUTPUT). It is decoded only if it is ASCII
    (the child writes it so) and within its bound (_within): what it decodes to holds no more values than that, nested
    or not. NaN and the infinities are no JSON (RFC 8259)."""
    try:
        text = written.decode("ascii")
    except UnicodeDecodeError:
        raise Failed("PARSER_OUTPUT") from None
    if not _within(text):
        raise Failed("PARSER_OUTPUT")
    try:
        parsed = json.loads(text, parse_constant=_no_constant)
    except (ValueError, RecursionError):  # not JSON (JSONDecodeError), an integer of too many digits; nested too deep
        raise Failed("PARSER_OUTPUT") from None
    if not isinstance(parsed, dict) or set(parsed) not in ({"ok"}, {"error"}):
        raise Failed("PARSER_OUTPUT")
    if "error" in parsed:
        code = parsed["error"]
        raise Failed(code if isinstance(code, str) and code in codes else "PARSER_OUTPUT")
    return parsed["ok"]


def _within(text: str) -> bool:
    """Whether `text` is strings, each closed, and what is between them, at most SKELETON_MAX bytes of it outside the
    strings, their quotes counted: scanned token by token, keeping only where it is and the count, and stopped as soon
    as the count is over (each token counts at least one)."""
    at = outside = 0
    while at < len(text):
        token = TOKEN.match(text, at)
        if token is None:  # a string left open
            return False
        outside += 2 if text[at] == '"' else token.end() - at
        if outside > SKELETON_MAX:
            return False
        at = token.end()
    return True


def _no_constant(name: str) -> NoReturn:
    raise ValueError(f"{name} is no JSON")
