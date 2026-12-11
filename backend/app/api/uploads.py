"""uploadAsset: a file uploaded, kept staged until a save takes it (ADR-083 point 1; docs/07 section 3, docs/17).

- A session (its origin and CSRF token checked) or an access token with ingest:write, authenticated in a transaction
  of its own that ends before the body is read: no database connection is held while a client sends up to 25 MiB.
- The body is multipart/form-data, read as it arrives (app.uploads.Form): a Content-Length past its limit is 413 at
  once, nothing read; a body past it as it comes, or a file past file_max_bytes, is 413 the moment it goes past, the
  rest not read; both name file_max_bytes. Anything but the form (exactly a file with a name and a purpose; a client
  gone before the body ended too) is 422 with the field at fault.
- The purpose must be upload or capture (a page a client captured, ADR-084 point 1; generated is no task's): else 422
  body.purpose.
- The type is found from the bytes (app.uploads.sniff): no type taken is 415; for a capture, any type but HTML too,
  nothing stored. The purpose is not kept: the same bytes are the same file whatever it was, its first name and type
  kept. The same bytes kept already as a kind no upload is (a fetched page's WARC, downloaded and sent back: it is
  UTF-8 text) are 415 too, their row as it was: a save would refuse that id (R2-08); so is a capture of bytes first
  uploaded as another type (plain text, say).
- The bytes are stored (storage.stage) in a second transaction, once the credential is found still valid (the body
  may have taken a while: still_signed_in): staged; the same bytes are the same file; quarantined content is 409
  invalid_state; a store that cannot be written 503.
- 201 with the Asset: its id, size, its type, the purpose asked for. No Idempotency-Key: sent again, the same bytes are
  the same file.
"""

import logging

from fastapi import APIRouter, Request
from starlette.concurrency import run_in_threadpool
from starlette.requests import ClientDisconnect

from app import storage, uploads
from app.api import schemas
from app.auth import Principal, authenticate, policy, still_signed_in, touch_session
from app.config import AppConfig
from app.db import set_context
from app.errors import ApiError

log = logging.getLogger("techvault.api")
router = APIRouter()

UPLOAD = policy("uploadAsset", scopes=("ingest:write",))
PURPOSES = ("upload", "capture")
TOO_LARGE = {"limit": "file_max_bytes"}


def _signed_in(request: Request) -> Principal:
    """The caller, in a transaction of its own that ends here (the session's use recorded last, as for any request)."""
    config: AppConfig = request.app.state.config
    with request.app.state.engine.begin() as conn:
        principal = authenticate(conn, request, config, UPLOAD)
        set_context(conn, workspace_id=principal.workspace_id, user_id=principal.user_id)
        if principal.session_id is not None:
            touch_session(conn, principal.session_id)
    return principal


async def _received(request: Request) -> uploads.Upload:
    """The request's form, read as it arrives; Malformed or TooLarge as app.uploads has them."""
    form = uploads.Form(uploads.boundary_of(request.headers.get("content-type")))
    declared = request.headers.get("content-length")
    if declared is not None and declared.isdigit() and int(declared) > uploads.BODY_MAX_BYTES:
        raise uploads.TooLarge
    try:
        async for chunk in request.stream():
            form.feed(chunk)
    except ClientDisconnect:  # the body cut short: no answer reaches anyone
        raise uploads.Malformed("body") from None
    return form.finish()


def _staged(request: Request, principal: Principal, upload: uploads.Upload, media_type: str) -> storage.Stored:
    """The upload staged, unless the same bytes are kept as a kind its purpose does not take (storage.OtherKind): a
    page's WARC a fetch kept, or for a capture anything but a page (ADR-084 point 1). The file's row, if it is there,
    is taken before the session's, then nothing is written before the session is found still signed in (extract
    review R3-01)."""
    config: AppConfig = request.app.state.config
    kinds = frozenset({uploads.HTML}) if upload.purpose == "capture" else uploads.TYPES
    with request.app.state.engine.begin() as conn:
        set_context(conn, workspace_id=principal.workspace_id, user_id=principal.user_id)
        storage.lock_same(conn, principal.workspace_id, upload.data)
        still_signed_in(conn, principal)
        return storage.stage(conn, config, principal.workspace_id, upload.data, media_type, upload.filename, kinds)


@router.post("/api/v1/assets", operation_id="uploadAsset", status_code=201)
async def upload_asset(request: Request) -> schemas.Asset:
    """A file of the caller's workspace, staged (ADR-083 point 1)."""
    principal = await run_in_threadpool(_signed_in, request)
    try:
        upload = await _received(request)
    except uploads.Malformed as error:
        raise ApiError("invalid_request", details={"fields": [error.field]}) from None
    except uploads.TooLarge:
        raise ApiError("payload_too_large", details=TOO_LARGE) from None
    if upload.purpose not in PURPOSES:
        raise ApiError("invalid_request", details={"fields": ["body.purpose"]})
    media_type = await run_in_threadpool(uploads.sniff, upload.data, upload.filename)
    if media_type is None or (upload.purpose == "capture" and media_type != uploads.HTML):
        raise ApiError("unsupported_media_type")
    try:
        stored = await run_in_threadpool(_staged, request, principal, upload, media_type)
    except storage.Quarantined:
        raise ApiError("invalid_state") from None
    except storage.OtherKind:  # the same bytes kept first as another kind: nothing written (R1-08)
        raise ApiError("unsupported_media_type") from None
    except storage.StorageUnavailable as error:
        log.warning("uploadAsset: object store unavailable (%s)", error)
        raise ApiError("unavailable") from None
    except storage.Corrupt:
        log.error("uploadAsset: the store's row of the content contradicts it")
        raise ApiError("internal_error") from None
    asked = upload.purpose
    return schemas.Asset(
        id=stored.id, size_bytes=stored.size_bytes, media_type=stored.media_type,
        purpose="capture" if asked == "capture" else "upload",
    )  # fmt: skip
