"""Model keys at rest (ADR-036 point 1): the only code that encrypts, decrypts or digests a model's API key.

A key is sealed with libsodium's AEAD crypto_aead_xchacha20poly1305_ietf (through PyNaCl) under the server's
secret_key. What is stored is one version byte (0x01), a random 24-byte nonce, then the ciphertext. The associated
data binds the ciphertext to where the key may go: the workspace, the entry, and the entry's location, adapter and
address when the key was entered. The last hop decrypts with the values of the entry it holds locked, so a ciphertext
moved to another entry or workspace, or left on an entry whose address, location or adapter has changed in any way,
does not open, and the key never goes to a new destination.

Beside the ciphertext an entry keeps a keyed digest of its key (key_mac): crypto_generichash of the key, keyed with a
subkey crypto_kdf derives from the secret_key (context `pkeymac1`). setAISettings compares digests to tell whether a
key it is sent is the one stored, and the entry's version hashes it, so the settings API never decrypts and sealing
the same key again changes nothing it shows. The last hop compares the digest of what it decrypted with the locked
entry's key_mac, so a ciphertext swapped back to one from before a rotation is not sent. It also keeps the SHA-256 of
the ciphertext (cipher_digest), to tell a damaged ciphertext before the last hop tries it.

No cryptography is implemented here: every primitive is libsodium's. The key is never logged, nor put in an error.
"""

import hashlib
import re
import struct
from uuid import UUID

import nacl.bindings
import nacl.exceptions
import nacl.utils

FORMAT = b"\x01"  # the storage format's version byte
NONCE = nacl.bindings.crypto_aead_xchacha20poly1305_ietf_NPUBBYTES  # 24
TAG = nacl.bindings.crypto_aead_xchacha20poly1305_ietf_ABYTES  # 16
PREFIX = b"techvault:provider-key:v2"  # of the associated data
MAC_CONTEXT = b"pkeymac1"  # crypto_kdf's context for the subkey of key_mac (8 bytes)
MAC_SUBKEY = 1  # crypto_kdf's subkey id
MAC_BYTES = 32  # crypto_generichash_BYTES, for the subkey and the digest alike
LONGEST = 4096  # characters, each one byte, of a key (ADR-036 point 2)
# A key goes as it is into `Authorization: Bearer <key>`: at most 4096 visible ASCII characters, no space (ADR-036
# point 2). Saving and the last hop check this one rule; fullmatch, so a trailing newline is not let through as `$`
# would.
KEY = re.compile(rf"[!-~]{{0,{LONGEST}}}")
SEALED = range(len(FORMAT) + NONCE + TAG, len(FORMAT) + NONCE + LONGEST + TAG + 1)  # what a stored key can measure


class Unreadable(Exception):
    """The ciphertext does not open: another secret_key, other associated data, or damaged. Carries nothing of it."""


def well_formed(api_key: str) -> bool:
    return KEY.fullmatch(api_key) is not None


def associated_data(workspace_id: UUID, entry_id: UUID, location: str, provider_type: str, base_url: str) -> bytes:
    """The prefix, then each field as its UTF-8 bytes' length (4 bytes, big-endian) and those bytes, in this fixed
    order: no two different sets of fields encode the same, whatever colons or other separators they hold."""
    data = bytearray(PREFIX)
    for field in (str(workspace_id), str(entry_id), location, provider_type, base_url):
        raw = field.encode("utf-8")
        data += struct.pack(">I", len(raw)) + raw
    return bytes(data)


def _ascii(api_key: str) -> bytes:
    if not well_formed(api_key):
        raise ValueError("not a well-formed key")  # never the key
    return api_key.encode("ascii")


def seal(master: bytes, api_key: str, associated: bytes) -> bytes:
    nonce = nacl.utils.random(NONCE)
    sealed: bytes = nacl.bindings.crypto_aead_xchacha20poly1305_ietf_encrypt(_ascii(api_key), associated, nonce, master)
    return FORMAT + nonce + sealed


def unseal(master: bytes, stored: bytes, associated: bytes) -> str:
    """The key, or Unreadable. A stored value no key could seal to is Unreadable before anything is copied."""
    if len(stored) not in SEALED or not stored.startswith(FORMAT):
        raise Unreadable
    nonce, sealed = stored[len(FORMAT) : len(FORMAT) + NONCE], stored[len(FORMAT) + NONCE :]
    try:
        opened: bytes = nacl.bindings.crypto_aead_xchacha20poly1305_ietf_decrypt(sealed, associated, nonce, master)
        return opened.decode("ascii")
    except (nacl.exceptions.CryptoError, UnicodeDecodeError):
        raise Unreadable from None


def _mac_subkey(master: bytes) -> bytes:
    """crypto_kdf_derive_from_key(MAC_BYTES, MAC_SUBKEY, MAC_CONTEXT, master). PyNaCl binds no crypto_kdf, so this
    makes the call libsodium's crypto_kdf makes (crypto_kdf_blake2b_derive_from_key): BLAKE2b of nothing, keyed with
    the master key, the subkey id (8 bytes little-endian) as its salt and the context as its personalization, each
    padded with zeros to 16 bytes. tests/unit/test_provider_keys.py checks it against libsodium's own crypto_kdf."""
    derived: bytes = nacl.bindings.crypto_generichash_blake2b_salt_personal(
        b"", digest_size=MAC_BYTES, key=master, salt=struct.pack("<Q", MAC_SUBKEY), person=MAC_CONTEXT
    )
    return derived


def key_mac(master: bytes, api_key: str) -> str:
    """crypto_generichash of the key, keyed with the subkey: hex, as capabilities.key_mac holds it."""
    digest: bytes = nacl.bindings.crypto_generichash_blake2b_salt_personal(
        _ascii(api_key), digest_size=MAC_BYTES, key=_mac_subkey(master)
    )
    return digest.hex()


def cipher_digest(stored: bytes) -> str:
    """The SHA-256 of a stored ciphertext: hex, as capabilities.cipher_digest holds it."""
    return hashlib.sha256(stored).hexdigest()
