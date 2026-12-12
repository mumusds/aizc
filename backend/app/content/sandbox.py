"""Parsing in a child process with bounds (T007 slice 2, ADR-055; docs/16 section 7, docs/17).

A page is parsed by `python -I -B -m app.content.child <entry> <this process's id>` (child.py), never in the worker: the
child reads its input from stdin and loads all it runs, then bounds itself before it parses (memory, CPU time, the
kernel's bounds: it dies with this process, opens or looks up no file, no socket, no process, no signal but to itself;
child.guard), and writes its one JSON answer to stdout. It runs in a session of its own, with none of the worker's
environment. It is held by a pidfd from the moment it is started: waited for, killed once it ends or its wall time is
over, and reaped through that pidfd, which stays the child's whatever its id comes to name; nothing is sent to an id
(no `kill`, no `killpg`, no `pkill`), and the child can start no process to be left behind. Its pidfd is opened as soon
as it is started and taken only if the child is still this process's (one that another wait, for any child, reaped
before is sent nothing); none is started while SIGCHLD is ignored (the kernel would reap it). Input and answer go
through files of this process's own: the answer is bounded by the child's RLIMIT_FSIZE, and read only if what is not
in its strings is at most SKELETON_MAX bytes (a bound on how many values it holds). A child that is killed, crashes,
or answers anything but ASCII JSON with an `ok` or an `error` code its entry answers (child.ERRORS) is Failed, with a
fixed code and no content. Linux 5.4 or later (pidfd_open, waitid on a pidfd).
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
from typing import Any, cast

from app.content import child as parser

WALL_S = 60.0  # a parse's wall time
SKELETON_MAX = 64 * 1024  # an answer's bytes outside its strings: its values, keys aside, are fewer
# A JSON string (RFC 8259), and an answer as strings, each closed, and what is between them. Every quantifier is
# possessive: the answer is matched in one pass, and a string left open fails it there (no other start is tried).
_STRING = r'"(?:[^"\\]++|\\.)*+"'
STRINGS = re.compile(_STRING, re.DOTALL)
TOKENS = re.compile(rf'(?:{_STRING}|[^"]++)*+', re.DOTALL)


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
        child = subprocess.Popen(  # noqa: S603 -- our own interpreter and module, no shell
            list(command),
            stdin=given,
            stdout=out,
            stderr=subprocess.DEVNULL,  # the child writes no content there; nothing to keep
            start_new_session=True,  # no signal meant for the worker's group or terminal reaches it
            close_fds=True,
            env={"PATH": os.defpath, "LANG": "C.UTF-8"},  # nothing of the worker's: no database URL, no key
        )
        handle = _held(child)
        try:
            try:
                ended = _ended(handle, wall_s)
            finally:  # the wait cut short too (an interrupt, the job lost): the child does not outlive it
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


def _held(child: subprocess.Popen[bytes]) -> int:
    """A pidfd on the child, opened while it is still this process's child (alive or not yet reaped): one opened on
    its id after another wait reaped it could be another process's, and is closed unused (PARSER_CRASHED)."""
    try:
        handle = os.pidfd_open(child.pid)
    except ProcessLookupError:  # reaped already, its id not yet another's
        _forget(child)
        raise Failed("PARSER_CRASHED") from None
    try:
        os.waitid(os.P_PIDFD, handle, os.WEXITED | os.WNOHANG | os.WNOWAIT)
    except ChildProcessError:  # not a child of this process: the id went to another process
        os.close(handle)
        _forget(child)
        raise Failed("PARSER_CRASHED") from None
    return handle


def _ended(handle: int, wall_s: float) -> bool:
    """Whether the child held by `handle` ended within `wall_s` seconds (a pidfd is readable once its process ends)."""
    waiting = select.poll()
    waiting.register(handle, select.POLLIN)
    return bool(waiting.poll(max(wall_s, 0.0) * 1000))


def _end(child: subprocess.Popen[bytes], handle: int) -> None:
    """The child killed if it still runs, then reaped, both through its pidfd; its end noted for Popen."""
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
    `codes` (its entry's; any other, and anything but such an object, PARSER_OUTPUT). It is read only if it is ASCII
    (the child writes it so) and what is outside its strings is at most SKELETON_MAX bytes: what it decodes to holds
    no more values than that, nested or not."""
    try:
        text = written.decode("ascii")
    except UnicodeDecodeError:
        raise Failed("PARSER_OUTPUT") from None
    if not TOKENS.fullmatch(text) or len(STRINGS.sub("", text)) > SKELETON_MAX:
        raise Failed("PARSER_OUTPUT")
    try:
        parsed = json.loads(text)
    except (ValueError, RecursionError):  # not JSON (JSONDecodeError), an integer of too many digits; nested too deep
        raise Failed("PARSER_OUTPUT") from None
    if not isinstance(parsed, dict) or set(parsed) not in ({"ok"}, {"error"}):
        raise Failed("PARSER_OUTPUT")
    if "error" in parsed:
        code = parsed["error"]
        raise Failed(code if isinstance(code, str) and code in codes else "PARSER_OUTPUT")
    return parsed["ok"]
