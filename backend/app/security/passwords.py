"""Login password hashing with Argon2id (argon2-cffi).

Parameters are argon2-cffi's defaults, the RFC 9106 low-memory profile: time cost 3, 64 MiB, parallelism 4, which
matches the vault's KDF baseline in docs/32. A stored hash made with weaker parameters is upgraded at the next login.
Passwords are NFKC-normalised first, so full-width and half-width input from an IME give the same password.
"""

import secrets
import unicodedata
from functools import cache

from argon2 import PasswordHasher, Type
from argon2.exceptions import InvalidHashError, VerificationError

HASHER = PasswordHasher(type=Type.ID)


def _normalise(password: str) -> str:
    return unicodedata.normalize("NFKC", password)


def hash_password(password: str) -> str:
    return HASHER.hash(_normalise(password))


@cache
def _decoy_hash() -> str:
    return HASHER.hash(secrets.token_urlsafe(24))


def verify_password(stored_hash: str | None, password: str) -> bool:
    """Constant work whether or not the account exists: a missing account is checked against a decoy hash."""
    try:
        return HASHER.verify(stored_hash or _decoy_hash(), _normalise(password)) and stored_hash is not None
    except (VerificationError, InvalidHashError):
        return False


def needs_rehash(stored_hash: str) -> bool:
    return HASHER.check_needs_rehash(stored_hash)
