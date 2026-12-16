"""getAsset: an original downloaded (ADR-051; docs/07 section 3, docs/17).

A session or an access token with resource:read reads an available artifact of its own workspace; anything else is
the same 404. The route finds the artifact and opens its file (storage.opened); the reply then reads the file once,
in pieces, and finds it to be of the artifact's size and hold its bytes (storage.checked), and reads its first piece
(which may come short: the rest comes in the pieces after), before it begins: a corrupt original sends none of its
bytes (500), one that cannot be read sends none either (503). Then it is sent from the same open file in pieces, one
in memory at a time; a piece that cannot be read once the reply has begun ends it short (its Content-Length not
reached). A client gone away, from the check on, stops the reply (its file closed) and is sent no error either; the
request's database transaction ended before the check began. The media type is the recorded one when it is a
valid type/subtype; raster images the reader shows are inline, everything else an attachment; the reply may not be
sniffed, framed by another site, run anything or be cached, nor may this operation's own errors be cached.
"""

import logging
import os
import weakref
from typing import Annotated
from urllib.parse import quote

import anyio
import anyio.lowlevel
from fastapi import APIRouter, Depends, Path, Request
from starlette.concurrency import run_in_threadpool
from starlette.responses import Response
from starlette.types import Receive, Scope, Send

from app import storage
from app.api import schemas
from app.auth import AuthContext, authenticated_transaction, policy
from app.errors import ApiError, error_response
from app.fetch import MEDIA_TYPE

log = logging.getLogger("techvault.api")
router = APIRouter()

GET = policy("getAsset", scopes=("resource:read",))
OCTETS = "application/octet-stream"
INLINE = frozenset({"image/png", "image/jpeg", "image/gif", "image/webp", "image/avif"})  # what the reader shows
ATTR_CHAR = "!#$&+-.^_`|~"  # RFC 8187 attr-char beyond letters and digits (quote keeps those, and _.-~)
HEADERS = {
    "X-Content-Type-Options": "nosniff",
    "Content-Security-Policy": "default-src 'none'; sandbox",
    "Cross-Origin-Resource-Policy": "same-origin",
    "Cache-Control": "private, no-store",
}
# on its errors too: a 404 kept would outlive the original's return
NO_STORE = {"Cache-Control": HEADERS["Cache-Control"]}


def media_type(recorded: str) -> str:
    """The type the reply is sent as: the recorded one, lowercased, when it is a valid type/subtype."""
    lowered = recorded.lower()
    return lowered if MEDIA_TYPE.fullmatch(lowered) else OCTETS


def disposition(sent_as: str, filename: str | None) -> str:
    """inline for a raster image, attachment for anything else; the original file name as RFC 8187 has it."""
    kind = "inline" if sent_as in INLINE else "attachment"
    return f"{kind}; filename*=UTF-8''{quote(filename, safe=ATTR_CHAR)}" if filename else kind


class Original(Response):
    """The file checked, then sent in pieces, then closed; closed too if the reply is never sent (the object
    collected)."""

    def __init__(self, found: storage.Opened) -> None:
        sent_as = media_type(found.artifact.media_type)
        headers = {  # given whole: Response adds no charset to a text type and no length of its own
            **HEADERS,
            "Content-Type": sent_as,
            "Content-Disposition": disposition(sent_as, found.original_filename),
            "Content-Length": str(found.artifact.size_bytes),
        }
        super().__init__(status_code=200, headers=headers)
        self.found, self.fd, self.size = found, found.fd, found.artifact.size_bytes
        self._closer = weakref.finalize(self, os.close, found.fd)

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        """Sends the file while listening for the client: a server of ASGI before 2.4 (uvicorn's HTTP/1.1) drops what
        is sent after a disconnect without a word, so only `receive` says the client went away."""
        try:
            async with anyio.create_task_group() as group:

                async def gone() -> None:
                    while (await receive())["type"] != "http.disconnect":
                        pass
                    group.cancel_scope.cancel()  # nothing more is read or sent

                group.start_soon(gone)
                await self._send(scope, receive, send)
                group.cancel_scope.cancel()
        finally:
            self._closer()

    async def _first(self) -> bytes:
        """The file checked a piece at a time (storage.checked), then its first piece read: before the reply begins.
        A read in a worker thread ends whatever is cancelled meanwhile: a client gone then stops the check at the next
        step (each call to a worker thread starts by looking for a cancel), and the first piece is not sent."""
        steps = storage.checked(self.found)
        try:
            while await run_in_threadpool(next, steps, False):
                pass
        finally:
            steps.close()
        first = await run_in_threadpool(os.read, self.fd, min(storage.CHUNK, self.size)) if self.size else b""
        await anyio.lowlevel.checkpoint_if_cancelled()  # and for an empty file, which reads nothing more
        if self.size and not first:  # never: the file was checked and is not rewritten (a read short of a piece is
            raise storage.Corrupt(str(self.found.artifact.id))  # not its end: the rest comes in the pieces after)
        return first

    async def _send(self, scope: Scope, receive: Receive, send: Send) -> None:
        artifact = self.found.artifact.id
        try:
            first = await self._first()
        except storage.Corrupt:
            log.error("getAsset %s: the store does not hold the original's bytes", artifact)
            await failed(scope, receive, send, "internal_error")
            return
        except (storage.StorageUnavailable, OSError) as error:
            log.warning("getAsset %s: the original could not be read (%s)", artifact, type(error).__name__)
            await failed(scope, receive, send, "unavailable")
            return
        await send({"type": "http.response.start", "status": self.status_code, "headers": self.raw_headers})
        left = self.size - len(first)
        await send({"type": "http.response.body", "body": first, "more_body": left > 0})
        del first  # one piece in memory at a time (ADR-051 point 2)
        while left > 0:
            piece = await run_in_threadpool(os.read, self.fd, min(storage.CHUNK, left))
            # a read in a worker thread ends whatever is cancelled meanwhile: a client gone while it read gets nothing
            await anyio.lowlevel.checkpoint_if_cancelled()
            if not piece:  # never: the file was checked and is not rewritten; the reply then ends short
                raise OSError(f"the original ended {left} bytes early")
            left -= len(piece)
            await send({"type": "http.response.body", "body": piece, "more_body": left > 0})
            del piece  # one piece in memory at a time (ADR-051 point 2): not still held while the next is read


async def failed(scope: Scope, receive: Receive, send: Send, code: str) -> None:
    """The operation's error reply (the contract's Error, not to be cached), for a failure found before the reply
    began; nothing to a client gone meanwhile (a read in a worker thread that fails ends whatever is cancelled
    meanwhile with its error, not with the cancel)."""
    await anyio.lowlevel.checkpoint_if_cancelled()
    await error_response(Request(scope), ApiError(code, headers=NO_STORE))(scope, receive, send)


@router.get("/api/v1/assets/{id}", operation_id="getAsset", response_class=Response)
def get_asset(
    artifact_id: Annotated[schemas.Uuid, Path(alias="id")],
    ctx: Annotated[AuthContext, Depends(authenticated_transaction(GET), scope="function")],
) -> Response:
    """An available original of the caller's workspace (ADR-051); another's, or one not available, is not found."""
    try:  # the file opened; checked by the reply, once this request's transaction has ended
        found = storage.opened(ctx.conn, ctx.config, ctx.principal.workspace_id, artifact_id)
    except storage.NotAvailable:
        raise ApiError("not_found", headers=NO_STORE) from None
    except storage.StorageUnavailable as error:
        log.warning("getAsset %s: object store unavailable (%s)", artifact_id, error)
        raise ApiError("unavailable", headers=NO_STORE) from None
    except storage.Corrupt:
        log.error("getAsset %s: the store does not hold the original's bytes", artifact_id)
        raise ApiError("internal_error", headers=NO_STORE) from None
    return Original(found)
