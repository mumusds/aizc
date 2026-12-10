"""The parsing child (sandbox.py): `python -I -B -m app.content.child <entry>`.

It bounds itself first (guard), then reads its input from stdin and writes one JSON answer to stdout: {"ok": …}, or
{"error": CODE} for an input it cannot take (the code is fixed, no content). Bounds: MEMORY bytes of address space,
CPU_S seconds of CPU, OUTPUT_MAX bytes written to any file (its answer included: past it the kernel ends the child,
SIGXFSZ), no bytecode written, and an audit hook that refuses any socket, any process started or signalled, any file
opened to write; what it refuses raises, and the child exits non-zero.
"""

import codecs
import json
import os
import resource
import signal
import sys
from collections.abc import Callable
from typing import Any

MEMORY = 1024 * 1024 * 1024
CPU_S = 60
OUTPUT_MAX = 64 * 1024 * 1024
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


def guard() -> None:
    """The child's bounds, before it reads anything (see the module's docstring)."""
    resource.setrlimit(resource.RLIMIT_AS, (MEMORY, MEMORY))
    resource.setrlimit(resource.RLIMIT_CPU, (CPU_S, CPU_S))
    resource.setrlimit(resource.RLIMIT_FSIZE, (OUTPUT_MAX, OUTPUT_MAX))
    signal.signal(signal.SIGXFSZ, signal.SIG_DFL)  # Python ignores it: past the bound the kernel ends the child
    sys.dont_write_bytecode = True
    sys.addaudithook(_audit)


def _extract(data: bytes) -> dict[str, Any]:
    """A stored original (a page's WARC record) cleaned into blocks (extract.py): the URI it came from, when, the
    encoding it was read in, and what extract.extract gives."""
    from app.content import extract, page

    captured = page.read_record(data)
    if captured.media_type not in page.HTML:
        return {"error": "NOT_HTML"}
    found = extract.extract(page.decoded(captured), captured.url)
    when, encoding = captured.captured_at, page.encoding(captured)
    return {"ok": {"url": captured.url, "captured_at": when, "encoding": encoding, **found}}


def _capture(data: bytes) -> dict[str, Any]:
    """A page a client captured (ADR-084 point 4): its address on the first line (ASCII, ending in LF), then its HTML,
    read as UTF-8 (a BOM allowed, as app.uploads recognises it), cleaned as a fetched page is (extract.extract), its
    relative links and images made whole by that address. It answers that address, the encoding read in and what
    extract.extract gives; when the page was captured is the server's to say (none here)."""
    from app.content import extract

    head, newline, body = data.partition(b"\n")
    if not newline or not head or not head.isascii():
        return {"error": "CAPTURE_INVALID"}
    url = head.decode("ascii")
    found = extract.extract(body.removeprefix(codecs.BOM_UTF8).decode("utf-8", errors="replace"), url)
    return {"ok": {"url": url, "captured_at": None, "encoding": "utf-8", **found}}


def _markdown(data: bytes) -> dict[str, Any]:
    """A title and its Markdown (an AI-written article's original, ADR-039) as blocks (markdown.py): what
    extract.extract gives."""
    from app.content import markdown

    return {"ok": markdown.blocks(data)}


def _markdown_file(data: bytes) -> dict[str, Any]:
    """An uploaded Markdown file as blocks (convert.py): its language, author, publication time, blocks, cleaning
    report and its item's warnings; so the two entries after it."""
    from app.content import convert

    return {"ok": convert.markdown_file(data)}


def _html_file(data: bytes) -> dict[str, Any]:
    from app.content import convert

    return {"ok": convert.html_file(data)}


def _text_file(data: bytes) -> dict[str, Any]:
    from app.content import convert

    return {"ok": convert.text_file(data)}


def _docx_file(data: bytes) -> dict[str, Any]:
    from app.content import convert

    return {"ok": convert.docx_file(data)}


def _pdf_file(data: bytes) -> dict[str, Any]:
    from app.content import convert

    return {"ok": convert.pdf_file(data)}


ENTRIES: dict[str, Callable[[bytes], dict[str, Any]]] = {
    "extract": _extract, "capture": _capture, "markdown": _markdown,
    "file_markdown": _markdown_file, "file_html": _html_file, "file_text": _text_file,
    "file_docx": _docx_file, "file_pdf": _pdf_file,
}  # fmt: skip


def main(argv: list[str]) -> int:
    guard()
    entry = ENTRIES.get(argv[1]) if len(argv) == 2 else None
    if entry is None:
        return 2
    from app.content.canonical import Invalid
    from app.content.page import NotAPage

    data = sys.stdin.buffer.read()
    try:
        answer = entry(data)
    except (NotAPage, Invalid) as wrong:  # a fixed code, no content
        answer = {"error": wrong.code}
    sys.stdout.buffer.write(json.dumps(answer).encode("ascii"))
    sys.stdout.flush()
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
