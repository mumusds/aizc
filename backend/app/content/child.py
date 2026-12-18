"""The parsing child (sandbox.py): `python -I -B -m app.content.child <entry> <the id of the process starting it> <the
descriptor it is told to go on by>`.

In this order: it bounds itself (bound: MEMORY bytes of address space, CPU_S seconds of CPU, OUTPUT_MAX bytes written
to any file, its answer included (past it the kernel ends the child, SIGXFSZ), no core file, no bytecode written; it
dies with its starter and cannot be dumped, confine.tie); it waits to be told to go on (GO on its last descriptor: its
starter holds it; anything else, and it ends, 2, reading nothing); it reads its input from stdin (bytes: nothing of
them runs or is parsed yet) and loads all its entry runs; it seals itself (seal: the kernel's bounds, confine.seal: it
opens or looks up no file at all, no socket, no process, no signal but to itself; then an audit hook that refuses any
socket, any process started or signalled, any file opened to write, ctypes); then it parses and writes one JSON answer
to stdout: {"ok": …}, or {"error": CODE} for an input it cannot take (one of its entry's ERRORS: fixed, no content).
What a bound refuses raises, and the child exits non-zero; a bound it cannot set, and it parses nothing.
"""

import codecs
import json
import os
import re
import resource
import signal
import sys
import warnings
from collections.abc import Callable
from typing import Any

from app.content import confine

MEMORY = 1024 * 1024 * 1024
CPU_S = 60
OUTPUT_MAX = 64 * 1024 * 1024
GO = b"\x01"  # what its starter writes once it holds the child
# An answer's bytes outside its strings, their quotes counted: what the worker reads (sandbox.answer), and what an entry
# keeps its answer within (ADR-056 point 12: 20,000 plain paragraphs take about 1.3 MB).
SKELETON_MAX = 4 * 1024 * 1024
# A token of an answer: a JSON string (RFC 8259), closed, or a run of what is outside strings. Every quantifier is
# possessive: a token is matched once, in one pass over it.
TOKEN = re.compile(r'"(?:[^"\\]++|\\.)*+"|[^"]++', re.DOTALL)
# Audit events the child never raises: a socket, a process (started, replaced or signalled).
REFUSED = ("socket.", "subprocess.", "os.system", "os.exec", "os.posix_spawn", "os.spawn", "os.fork", "os.forkpty",
           "os.kill", "os.killpg", "pty.spawn", "ctypes.")  # fmt: skip
WRITING = os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_APPEND | os.O_TRUNC


class Refused(RuntimeError):
    pass


def _audit(event: str, args: tuple[Any, ...]) -> None:
    if event.startswith(REFUSED):
        raise Refused(event)
    # (path, mode, flags): the flags say what any open asks for, a mode string or none ('w' is O_WRONLY|O_CREAT|…)
    if event == "open" and (len(args) < 3 or not isinstance(args[2], int) or args[2] & WRITING):
        raise Refused(event)


def outside(text: str, most: int | None = None) -> int | None:
    """How many bytes of `text` are outside its strings, their quotes counted; None for a string left open, or once the
    count is past `most`: scanned token by token, keeping only where it is and the count, and stopped as soon as the
    count is over (each token counts at least one)."""
    at = count = 0
    while at < len(text):
        token = TOKEN.match(text, at)
        if token is None:  # a string left open
            return None
        count += 2 if text[at] == '"' else token.end() - at
        if most is not None and count > most:
            return None
        at = token.end()
    return count


def within(text: str) -> bool:
    """Whether `text` is strings, each closed, and what is between them, at most SKELETON_MAX bytes of it outside the
    strings, their quotes counted (outside)."""
    return outside(text, SKELETON_MAX) is not None


def bound(parent: int) -> None:
    """The bounds set before the child reads anything: its resources and the kernel's tie to `parent`, which started
    it (see the module's docstring)."""
    resource.setrlimit(resource.RLIMIT_AS, (MEMORY, MEMORY))
    resource.setrlimit(resource.RLIMIT_CPU, (CPU_S, CPU_S))
    resource.setrlimit(resource.RLIMIT_FSIZE, (OUTPUT_MAX, OUTPUT_MAX))
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    signal.signal(signal.SIGXFSZ, signal.SIG_DFL)  # Python ignores it: past the bound the kernel ends the child
    sys.dont_write_bytecode = True
    confine.tie(parent)


def seal() -> None:
    """The bounds set once the child has read its input and loaded all it runs: the kernel's, then the audit hook."""
    confine.seal()
    sys.addaudithook(_audit)


def guard(parent: int) -> None:
    """All of the child's bounds at once (bound, then seal): for a child with nothing to read or load first."""
    bound(parent)
    seal()


def _extract() -> Callable[[bytes], dict[str, Any]]:
    """The extract entry, loaded: what it runs imported, each codec it may decode in looked up (a codec's module is
    imported on its first lookup), so that bounded it opens no file. It cleans a stored original (a page's WARC record)
    into blocks (extract.py): the URI it came from, when (WARC-Date), the encoding it was read in, and what
    extract.extract gives."""
    from app.content import extract, page
    from app.content.canonical import LIMIT, Invalid

    for codec, _labels in page.ENCODINGS.values():
        if codec is not None:
            codecs.lookup(codec)

    def parse(data: bytes) -> dict[str, Any]:
        captured = page.read_record(data)
        if captured.media_type not in page.HTML:
            return {"error": "NOT_HTML"}
        found = extract.extract(page.decoded(captured), captured.url, captured.media_type == "application/xhtml+xml")
        when, encoding = captured.captured_at, page.encoding(captured)
        answer = {"ok": {"url": captured.url, "captured_at": when, "encoding": encoding, **found}}
        written = json.dumps(answer)
        # past what the worker reads, or what the child may write: refused whole, not cut short (ADR-056 point 12)
        if len(written) > OUTPUT_MAX or not within(written):
            raise Invalid(LIMIT)
        return answer

    return parse


def _markdown() -> Callable[[bytes], dict[str, Any]]:
    """The markdown entry, loaded: what it runs imported, and the punycode codec looked up (markdown-it-py writes a
    link's host not in ASCII in punycode and an autolink's punycode host as Unicode, through codecs, and swallows what
    fails: unloaded, a sealed child would drop the link or leave its text in punycode, ADR-064 point 2). It makes a
    title and its Markdown (an AI-written article's original, ADR-039) blocks (markdown.py): what extract.extract
    gives."""
    from app.content import markdown
    from app.content.canonical import LIMIT, Invalid

    codecs.lookup("punycode")

    def parse(data: bytes) -> dict[str, Any]:
        answer = {"ok": markdown.blocks(data)}
        written = json.dumps(answer)
        # past what the worker reads, or what the child may write: refused whole, not cut short (ADR-056 point 12)
        if len(written) > OUTPUT_MAX or not within(written):
            raise Invalid(LIMIT)
        return answer

    return parse


# Each entry's loader: it imports what the entry runs and returns it, before the child is bounded.
ENTRIES: dict[str, Callable[[], Callable[[bytes], dict[str, Any]]]] = {"extract": _extract, "markdown": _markdown}
# What each entry may answer: a fixed code, no content.
ERRORS: dict[str, frozenset[str]] = {
    "extract": frozenset({"WARC_INVALID", "NOT_HTML", "AST_LIMIT_EXCEEDED"}),
    "markdown": frozenset({"MARKDOWN_INPUT", "AST_LIMIT_EXCEEDED"}),
}


def main(argv: list[str]) -> int:
    numbers = argv[2:]
    ruled = len(argv) == 4 and all(n.isascii() and n.isdigit() and len(n) < 10 for n in numbers)
    load = ENTRIES.get(argv[1]) if ruled else None
    if load is None:
        return 2
    bound(int(argv[2]))
    told = os.read(int(argv[3]), len(GO))
    os.close(int(argv[3]))
    if told != GO:  # its starter does not hold it: it goes no further
        return 2
    data = sys.stdin.buffer.read()
    parse = load()
    from app.content.canonical import Invalid  # what an entry raises for a fixed code: loaded with it, bound
    from app.content.page import NotAPage

    warnings.simplefilter("ignore")  # stderr is /dev/null: a warning shown would only look for its source line's file
    seal()
    try:
        answer = parse(data)
    except (NotAPage, Invalid) as wrong:  # a fixed code, no content
        answer = {"error": wrong.code}
    sys.stdout.buffer.write(json.dumps(answer).encode("ascii"))
    sys.stdout.flush()
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
