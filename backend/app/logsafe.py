"""Logs never carry exception text or SQL parameters (S-M7, ADR-028 decision 1).

Database diagnostics can echo the offending value, and that value may be note text or vault ciphertext. This module
has no web-framework imports, so the API, the worker and the migration command all install it at start.
"""

import logging
import sysconfig
import traceback
from typing import Any

_LIBRARY_PATHS = tuple({sysconfig.get_paths()[key] for key in ("stdlib", "platstdlib", "purelib", "platlib")})


def _is_library(filename: str) -> bool:
    return "site-packages" in filename or filename.startswith(_LIBRARY_PATHS)


def exception_summary(exc: BaseException) -> str:
    """Exception types, SQLSTATE and code locations for the log, without any exception text.

    Database diagnostics can echo the offending value (`invalid input syntax for type uuid: "..."`), and that value may
    be note text or vault ciphertext, so messages never reach the log (S-M7, ADR-028). The innermost frames of our own
    code come first so the call site that issued the query survives; the trace id ties the line to the request.
    """
    parts, seen = [], set()
    current: BaseException | None = exc
    while current is not None and id(current) not in seen:
        seen.add(id(current))
        frames = traceback.extract_tb(current.__traceback__)
        own = [i for i, frame in enumerate(frames) if not _is_library(frame.filename)][-3:]
        library = [i for i, frame in enumerate(frames) if _is_library(frame.filename)][-2:]
        where = "; ".join(
            f"{frames[i].filename.rsplit('/', 1)[-1]}:{frames[i].lineno} {frames[i].name}"
            for i in sorted(own + library)
        )
        sqlstate = getattr(getattr(current, "orig", None), "sqlstate", None) or getattr(current, "sqlstate", None)
        label = f"{type(current).__module__}.{type(current).__qualname__}"
        parts.append(label + (f" sqlstate={sqlstate}" if sqlstate else "") + (f" at {where}" if where else ""))
        current = current.__cause__ or current.__context__
    return " <- ".join(parts)


_redaction_installed = False


def install_log_redaction() -> None:
    """Every log record in the process carries exception summaries instead of exception text.

    Not only our handlers log exceptions: Uvicorn re-logs what Starlette re-raises after the 500 response, and
    SQLAlchemy's pool logs failed connection resets with the traceback. A record factory covers all of them, whatever
    handlers are configured later. Exceptions passed as message arguments are summarised the same way. Idempotent.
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
            record.msg = f"{record.getMessage()} [{exception_summary(record.exc_info[1])}]"
            record.args = None
            record.exc_info = None
            record.exc_text = None
        return record

    logging.setLogRecordFactory(factory)
    _redaction_installed = True
