"""getAsset: an original downloaded (ADR-051; docs/07 section 3, docs/17).

A session or an access token with resource:read reads an available artifact of its own workspace; anything else is
the same 404. The file is read once, in pieces, and found to hold the artifact's bytes (storage.opened) before the
reply begins, then sent from the same open file in pieces, one in memory at a time: a corrupt original sends none of
its bytes, and a client gone away stops the reply (its file closed). The media type is the recorded one when it is a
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
from fastapi import APIRouter, Depends, Path
from starlette.concurrency import run_in_threadpool
from starlette.responses import Response
from starlette.types import Receive, Scope, Send

from app import storage
from app.api import schemas
from app.auth import AuthContext, authenticated_transaction, policy
from app.errors import ApiError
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
    """The checked file sent in pieces, then closed; closed too if the reply is never sent (the object collected)."""

    def __init__(self, found: storage.Opened) -> None:
        sent_as = media_type(found.artifact.media_type)
        headers = {  # given whole: Response adds no charset to a text type and no length of its own
            **HEADERS,
            "Content-Type": sent_as,
            "Content-Disposition": disposition(sent_as, found.original_filename),
            "Content-Length": str(found.artifact.size_bytes),
        }
        super().__init__(status_code=200, headers=headers)
        self.fd, self.size = found.fd, found.artifact.size_bytes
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
                await self._send(send)
                group.cancel_scope.cancel()
        finally:
            self._closer()

    async def _send(self, send: Send) -> None:
        await send({"type": "http.response.start", "status": self.status_code, "headers": self.raw_headers})
        left = self.size
        while left > 0:
            piece = await run_in_threadpool(os.read, self.fd, min(storage.CHUNK, left))
            # a read in a worker thread ends whatever is cancelled meanwhile: a client gone while it read gets nothing
            await anyio.lowlevel.checkpoint_if_cancelled()
            if not piece:  # never: the file was checked and is not rewritten; the reply then ends short
                raise OSError(f"the original ended {left} bytes early")
            left -= len(piece)
            await send({"type": "http.response.body", "body": piece, "more_body": left > 0})
            del piece  # one piece in memory at a time (ADR-051 point 2): not still held while the next is read
        if self.size == 0:
            await send({"type": "http.response.body", "body": b"", "more_body": False})


@router.get("/api/v1/assets/{id}", operation_id="getAsset", response_class=Response)
def get_asset(
    artifact_id: Annotated[schemas.Uuid, Path(alias="id")],
    ctx: Annotated[AuthContext, Depends(authenticated_transaction(GET), scope="function")],
) -> Response:
    """An available original of the caller's workspace (ADR-051); another's, or one not available, is not found."""
    try:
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
