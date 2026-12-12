"""Parsing in a child process with bounds (T007 slice 2, ADR-055; docs/16 section 7, docs/17).

A page is parsed by `python -I -B -m app.content.child <entry> <this process's id>` (child.py), never in the worker: the
child bounds itself before it reads its input (memory, CPU time, the kernel's bounds: it dies with this process, reads
only its runtime, writes no file, no socket, no process, no signal but to itself; child.guard), reads its input from
stdin and writes its one JSON answer to stdout. It runs in a session of its own, with none of the worker's environment.
Its whole process group is killed once it ends or its wall time is over, while its own process is not yet reaped by
this one (its id, the group's, cannot have gone to another process meanwhile), and nothing else is (no `pkill`): this
process must reap its children itself, so none is started while SIGCHLD is ignored, and one that another wait (for any
child) has reaped is sent nothing. Input and answer go through files of this process's own: the answer is bounded by
the child's RLIMIT_FSIZE. A child that is killed, crashes, or answers anything but JSON with an `ok` or an `error` code
its entry answers (child.ERRORS) is Failed, with a fixed code and no content.
"""

import contextlib
import json
import os
import signal
import subprocess
import sys
import tempfile
import time
from collections.abc import Collection, Sequence
from typing import Any

from app.content import child as parser

WALL_S = 60.0  # a parse's wall time
POLL_S = 0.02


class Failed(Exception):
    """A parse with no answer: `code` is fixed (PARSER_TIMEOUT, PARSER_CRASHED, PARSER_OUTPUT), or the child's own."""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


def _ended(pid: int, deadline: float) -> bool:
    """Whether the child ended by the deadline, left unreaped (WNOWAIT) either way."""
    while True:
        if os.waitid(os.P_PID, pid, os.WEXITED | os.WNOHANG | os.WNOWAIT) is not None:
            return True
        if time.monotonic() >= deadline:
            return False
        time.sleep(POLL_S)


def spawn(command: Sequence[str], data: bytes, wall_s: float = WALL_S) -> bytes:
    """What `command` writes to stdout, given `data` on stdin (see the module's docstring): PARSER_TIMEOUT once
    `wall_s` is over, PARSER_OUTPUT for an answer over the child's bound (SIGXFSZ), PARSER_CRASHED for any other end
    but exit 0, and for one another wait reaped. RuntimeError while SIGCHLD is ignored (the kernel reaps children)."""
    if signal.getsignal(signal.SIGCHLD) == signal.SIG_IGN:
        raise RuntimeError("SIGCHLD is ignored: a child's id would not stay its own until it is reaped")
    with tempfile.TemporaryFile() as given, tempfile.TemporaryFile() as out:
        given.write(data)
        given.seek(0)
        child = subprocess.Popen(  # noqa: S603 -- our own interpreter and module, no shell
            list(command),
            stdin=given,
            stdout=out,
            stderr=subprocess.DEVNULL,  # the child writes no content there; nothing to keep
            start_new_session=True,  # its own process group, killed whole
            close_fds=True,
            env={"PATH": os.defpath, "LANG": "C.UTF-8"},  # nothing of the worker's: no database URL, no key
        )
        try:
            ended = _ended(child.pid, time.monotonic() + wall_s)
        except ChildProcessError:  # reaped by another wait: its id may be another process's by now, so none is killed
            child.wait()  # (Popen takes note that it can no longer be waited for)
            raise Failed("PARSER_CRASHED") from None
        except BaseException:
            _kill(child)
            raise
        _kill(child)
        if not ended:
            raise Failed("PARSER_TIMEOUT")
        if child.returncode == -signal.SIGXFSZ:
            raise Failed("PARSER_OUTPUT")
        if child.returncode != 0:
            raise Failed("PARSER_CRASHED")
        out.seek(0)
        return out.read()


def _kill(child: subprocess.Popen[bytes]) -> None:
    """The child's group killed while the child is not yet reaped (what it started goes with it), then the child
    reaped."""
    with contextlib.suppress(ProcessLookupError):  # a group with no process: the child ended, nothing it started is
        os.killpg(child.pid, signal.SIGKILL)
    child.wait()


def run(entry: str, data: bytes, wall_s: float = WALL_S) -> Any:
    """The child's answer for `entry` (child.ENTRIES) given `data`, or Failed with its code."""
    command = [sys.executable, "-I", "-B", "-m", "app.content.child", entry, str(os.getpid())]
    return answer(spawn(command, data, wall_s), parser.ERRORS[entry])


def answer(written: bytes, codes: Collection[str]) -> Any:
    """What a child wrote, read as its answer: the value of its `ok`, or Failed with the code of its `error`, one of
    `codes` (its entry's; any other, and anything but such an object, PARSER_OUTPUT)."""
    try:
        parsed = json.loads(written)
    except (UnicodeDecodeError, json.JSONDecodeError):
        raise Failed("PARSER_OUTPUT") from None
    if not isinstance(parsed, dict) or set(parsed) not in ({"ok"}, {"error"}):
        raise Failed("PARSER_OUTPUT")
    if "error" in parsed:
        code = parsed["error"]
        raise Failed(code if isinstance(code, str) and code in codes else "PARSER_OUTPUT")
    return parsed["ok"]
