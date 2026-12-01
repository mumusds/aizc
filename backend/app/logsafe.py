"""Logs never carry exception text or SQL parameters (S-M7, ADR-028 decision 1).

Database diagnostics can echo the offending value, and that value may be note text or vault ciphertext. This module
has no web-framework imports, so the API, the worker and the migration command all install it at start.
"""

import logging
import sys
import sysconfig
import threading
import traceback
from pathlib import Path
from types import TracebackType
from typing import Any


class SafeMessage(Exception):
    """An exception whose text we write ourselves and that never carries user content (configuration errors, say).
    Its message is kept in the summary; every other exception's text is dropped."""


_LIBRARY_PATHS = tuple({sysconfig.get_paths()[key] for key in ("stdlib", "platstdlib", "purelib", "platlib")})


_MAX_EXCEPTIONS = 12
_APP_ROOT = str(Path(__file__).resolve().parent)  # the app package, wherever it is installed (source tree or wheel)


def _is_own(filename: str) -> bool:
    """Our code: the app package even when a wheel put it under site-packages, or anything outside the libraries."""
    resolved = str(Path(filename).resolve())
    return resolved.startswith(_APP_ROOT) or not ("site-packages" in filename or filename.startswith(_LIBRARY_PATHS))


def exception_summary(exc: BaseException) -> str:
    """Exception types, SQLSTATE and code locations for the log, without any exception text.

    Database diagnostics can echo the offending value (`invalid input syntax for type uuid: "..."`), and that value may
    be note text or vault ciphertext, so messages never reach the log (S-M7, ADR-028). The innermost frames of our own
    code come first so the call site that issued the query survives; the trace id ties the line to the request.
    """
    parts: list[str] = []
    seen: set[int] = set()
    queue: list[BaseException] = [exc]
    while queue and len(parts) < _MAX_EXCEPTIONS:  # causes, contexts and exception-group members, bounded and deduped
        current = queue.pop(0)
        if id(current) in seen:
            continue
        seen.add(id(current))
        parts.append(_describe(current))
        if isinstance(current, BaseExceptionGroup):
            queue.extend(current.exceptions)
        for linked in (current.__cause__, current.__context__):
            if linked is not None:
                queue.append(linked)
    return " <- ".join(parts)


def _describe(current: BaseException) -> str:
    frames = traceback.extract_tb(current.__traceback__)
    own = [i for i, frame in enumerate(frames) if _is_own(frame.filename)][-3:]
    library = [i for i, frame in enumerate(frames) if not _is_own(frame.filename)][-2:]
    where = "; ".join(
        f"{frames[i].filename.rsplit('/', 1)[-1]}:{frames[i].lineno} {frames[i].name}" for i in sorted(own + library)
    )
    sqlstate = getattr(getattr(current, "orig", None), "sqlstate", None) or getattr(current, "sqlstate", None)
    label = f"{type(current).__module__}.{type(current).__qualname__}"
    if isinstance(current, SafeMessage):
        label += f": {current}"
    return label + (f" sqlstate={sqlstate}" if sqlstate else "") + (f" at {where}" if where else "")


_redaction_installed = False


def install_log_redaction() -> None:
    """No exception text anywhere in the process output.

    Not only our handlers log exceptions: Uvicorn re-logs what Starlette re-raises after the 500 response, SQLAlchemy's
    pool logs failed connection resets, asyncio reports unretrieved exceptions, and an uncaught exception (say a failed
    migration) is printed by Python itself. So:
    - a record factory covers every logger, whatever handlers are configured later. A record that carries an exception
      gets a fixed message (logger, code location, exception summary): the original text cannot be trusted, asyncio
      for one puts the exception's repr in it. Exceptions passed as message arguments are summarised too;
    - sys.excepthook and threading.excepthook print the summary instead of the traceback.
    Idempotent.
    """
    global _redaction_installed
    if _redaction_installed:
        return
    previous = logging.getLogRecordFactory()

    def factory(*args: Any, **kwargs: Any) -> logging.LogRecord:
        record = previous(*args, **kwargs)
        if isinstance(record.args, tuple) and any(isinstance(arg, BaseException) for arg in record.args):
            record.args = tuple(exception_summary(a) if isinstance(a, BaseException) else a for a in record.args)
        if record.exc_info and record.exc_info[1] is not None:
            where = f"{record.module}:{record.lineno}"
            record.msg = f"exception logged by {record.name} at {where} [{exception_summary(record.exc_info[1])}]"
            record.args = None
            record.exc_info = None
            record.exc_text = None
        return record

    def excepthook(kind: type[BaseException], exc: BaseException, tb: TracebackType | None) -> None:
        print(f"uncaught exception [{exception_summary(exc.with_traceback(tb))}]", file=sys.stderr)

    def thread_excepthook(hook: threading.ExceptHookArgs) -> None:
        if hook.exc_value is not None:
            name = hook.thread.name if hook.thread else "?"
            print(f"uncaught exception in thread {name} [{exception_summary(hook.exc_value)}]", file=sys.stderr)

    logging.setLogRecordFactory(factory)
    sys.excepthook = excepthook
    threading.excepthook = thread_excepthook
    _redaction_installed = True
