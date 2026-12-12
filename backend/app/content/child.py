"""The parsing child (sandbox.py): `python -I -B -m app.content.child <entry> <the id of the process starting it>`.

It bounds itself first (guard), then reads its input from stdin and writes one JSON answer to stdout: {"ok": …}, or
{"error": CODE} for an input it cannot take (one of its entry's ERRORS: fixed, no content). Bounds: MEMORY bytes of
address space, CPU_S seconds of CPU, OUTPUT_MAX bytes written to any file (its answer included: past it the kernel ends
the child, SIGXFSZ), no bytecode written; the kernel's (confine.py: it dies with its starter, reads no file but its
runtime's and writes none, no socket, no process, no signal but to itself); then an audit hook that refuses any socket,
any process started or signalled, any file opened to write, ctypes. What a bound refuses raises, and the child exits
non-zero; a bound it cannot set, and it reads nothing.
"""

import json
import os
import re
import resource
import signal
import sys
from collections.abc import Callable
from typing import Any

from app.content import confine

MEMORY = 1024 * 1024 * 1024
CPU_S = 60
OUTPUT_MAX = 64 * 1024 * 1024
# Audit events the child never raises: a socket, a process (started, replaced or signalled).
REFUSED = ("socket.", "subprocess.", "os.system", "os.exec", "os.posix_spawn", "os.spawn", "os.fork", "os.forkpty",
           "os.kill", "os.killpg", "pty.spawn", "ctypes.")  # fmt: skip
SPACES = re.compile(r"[ \t\n\f\r]+")  # ASCII whitespace, collapsed in a title as HTML has it (not U+3000)
WRITING = os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_APPEND | os.O_TRUNC


class Refused(RuntimeError):
    pass


def _audit(event: str, args: tuple[Any, ...]) -> None:
    if event.startswith(REFUSED):
        raise Refused(event)
    # (path, mode, flags): the flags say what any open asks for, a mode string or none ('w' is O_WRONLY|O_CREAT|…)
    if event == "open" and (len(args) < 3 or not isinstance(args[2], int) or args[2] & WRITING):
        raise Refused(event)


def runtime() -> list[str]:
    """The directories the interpreter reads its code from (sys.path: the standard library, its extension modules,
    site-packages, the app), the only files a bounded child reads besides its input."""
    return [path for path in sys.path if os.path.isabs(path) and os.path.isdir(path)]


def guard(parent: int) -> None:
    """The child's bounds, before it reads anything; `parent` started it (see the module's docstring)."""
    resource.setrlimit(resource.RLIMIT_AS, (MEMORY, MEMORY))
    resource.setrlimit(resource.RLIMIT_CPU, (CPU_S, CPU_S))
    resource.setrlimit(resource.RLIMIT_FSIZE, (OUTPUT_MAX, OUTPUT_MAX))
    signal.signal(signal.SIGXFSZ, signal.SIG_DFL)  # Python ignores it: past the bound the kernel ends the child
    sys.dont_write_bytecode = True
    confine.confine(parent, runtime())
    sys.addaudithook(_audit)


def _page(data: bytes) -> dict[str, Any]:
    """A stored original (a page's WARC record): the URI it came from, its title and the encoding it was read in."""
    from bs4 import BeautifulSoup

    from app.content import page

    captured = page.read_record(data)
    if captured.media_type not in page.HTML:
        return {"error": "NOT_HTML"}
    soup = BeautifulSoup(page.decoded(captured), "html.parser")
    title = SPACES.sub(" ", soup.title.get_text()).strip(" ") if soup.title else ""
    return {"ok": {"url": captured.url, "title": title, "encoding": page.encoding(captured)}}


ENTRIES: dict[str, Callable[[bytes], dict[str, Any]]] = {"page": _page}
ERRORS: dict[str, frozenset[str]] = {"page": frozenset({"WARC_INVALID", "NOT_HTML"})}  # what each entry may answer


def main(argv: list[str]) -> int:
    entry = ENTRIES.get(argv[1]) if len(argv) == 3 and argv[2].isascii() and argv[2].isdigit() else None
    if entry is None:
        return 2
    guard(int(argv[2]))
    from app.content.page import NotAPage

    data = sys.stdin.buffer.read()
    try:
        answer = entry(data)
    except NotAPage as wrong:
        answer = {"error": wrong.code}
    sys.stdout.buffer.write(json.dumps(answer).encode("ascii"))
    sys.stdout.flush()
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
