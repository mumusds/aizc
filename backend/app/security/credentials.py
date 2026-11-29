"""Session secrets, personal access tokens and CSRF tokens.

Only SHA-256 digests of secrets are stored (sessions.secret_hash, api_tokens.token_hash). The CSRF token is derived
from the session secret, so it needs no storage and is worthless without the HttpOnly cookie it belongs to.
"""

import base64
import hashlib
import hmac
import secrets

SESSION_COOKIE = "tv_session"  # contracts/openapi.yaml, securitySchemes.SessionCookie
CSRF_HEADER = "X-CSRF-Token"  # docs/07: cookie-authenticated writes carry this header
TOKEN_PREFIX = "tvp_"  # noqa: S105 - a public marker, not a secret
_CSRF_CONTEXT = b"techvault/csrf/v1"


def new_session_secret() -> str:
    return secrets.token_urlsafe(32)


def new_api_token() -> str:
    return TOKEN_PREFIX + secrets.token_urlsafe(32)


def digest(secret: str) -> str:
    return hashlib.sha256(secret.encode("utf-8")).hexdigest()


def csrf_token(session_secret: str) -> str:
    mac = hmac.new(session_secret.encode("utf-8"), _CSRF_CONTEXT, hashlib.sha256).digest()
    return base64.urlsafe_b64encode(mac).rstrip(b"=").decode("ascii")


def same(a: str, b: str) -> bool:
    return hmac.compare_digest(a.encode("utf-8"), b.encode("utf-8"))
