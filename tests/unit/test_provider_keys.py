"""Model keys at rest (ADR-036 point 1): app.ai.keys and the secret_key of app_config.json.

The known answers come from the system's libsodium 1.0.18 itself (crypto_kdf_derive_from_key, crypto_generichash,
crypto_aead_xchacha20poly1305_ietf_encrypt, called through ctypes), not from PyNaCl: they show that what the module
computes with PyNaCl is what libsodium's own functions give (reports/evidence/T029/README.md)."""

import base64
import hashlib
import json
import struct
from pathlib import Path
from uuid import UUID, uuid4

import nacl.bindings
import pytest
from pydantic import ValidationError

from app.ai import keys
from app.config import CONFIG_ENV, AppConfig, ConfigError, load_app_config

MASTER = bytes(range(32))
KEY = "sk-test-1"
WS, ENTRY = uuid4(), uuid4()
WHERE = ("remote", "openai_compatible", "https://api.example.com/v1")

# master key -> (crypto_kdf_derive_from_key(32, 1, "pkeymac1", master), crypto_generichash(32, "sk-test-1", subkey))
LIBSODIUM = {
    bytes(range(32)): (
        "5b47fd32611ec11fdd8cb8746f9c1b134e916e84e69935e3fbec9f774f62158b",
        "ea421fbde2ad2eab6057790f73212a3cdb63726dc0653a81b312a3eca20d687f",
    ),
    bytes(32): (
        "776ca800493f9ff58d8dbf1117de7c6968eed0543ceabf51be9c6ed74c957ee2",
        "a1fc3cafc5bb3da60063770b88809cf75560709bb68cac2b7cfd556a40d20036",
    ),
    bytes([0xFF] * 32): (
        "dff2b7dc27a8206753c0f654a8297758b58f365ee4428471eb161d296fd7e52d",
        "146392d7f2eac797b12546899822d83b241686529e4d6c94091ff53ceb02d2b4",
    ),
}
# crypto_aead_xchacha20poly1305_ietf_encrypt("sk-test-1", ad "ad", nonce bytes 100..123, key bytes 0..31)
LIBSODIUM_SEALED = "0f18d4c49a5dfdafb636085487cd7607f8a5a0b528d4705ea8"


def ad(workspace: UUID = WS, entry: UUID = ENTRY, location: str = WHERE[0], adapter: str = WHERE[1],
       base_url: str = WHERE[2]) -> bytes:  # fmt: skip
    return keys.associated_data(workspace, entry, location, adapter, base_url)


@pytest.mark.parametrize("master", list(LIBSODIUM), ids=["counting", "zeros", "ones"])
def test_the_digest_s_subkey_and_the_digest_are_libsodium_s(master: bytes) -> None:
    subkey, mac = LIBSODIUM[master]
    assert keys._mac_subkey(master).hex() == subkey
    assert keys.key_mac(master, KEY) == mac


def test_a_key_libsodium_sealed_opens() -> None:
    stored = b"\x01" + bytes(range(100, 124)) + bytes.fromhex(LIBSODIUM_SEALED)
    assert keys.unseal(MASTER, stored, b"ad") == KEY


def test_the_stored_form_is_a_version_byte_a_fresh_nonce_and_the_ciphertext() -> None:
    first, second = keys.seal(MASTER, KEY, ad()), keys.seal(MASTER, KEY, ad())
    assert first[:1] == second[:1] == b"\x01"
    assert len(first) == 1 + 24 + len(KEY) + 16
    assert first[1:25] != second[1:25]  # a random nonce each time
    assert KEY.encode() not in first
    assert keys.unseal(MASTER, first, ad()) == keys.unseal(MASTER, second, ad()) == KEY
    assert keys.cipher_digest(first) == hashlib.sha256(first).hexdigest()


def test_the_associated_data_is_the_prefix_then_each_field_with_its_length() -> None:
    fields = [str(WS), str(ENTRY), *WHERE]
    expected = b"techvault:provider-key:v2" + b"".join(struct.pack(">I", len(f.encode())) + f.encode() for f in fields)
    assert ad() == expected
    assert keys.associated_data(WS, ENTRY, "remote", "雪", "") == (
        b"techvault:provider-key:v2" + b"".join(struct.pack(">I", len(f.encode())) + f.encode()
                                                 for f in [str(WS), str(ENTRY), "remote", "雪", ""])
    )  # fmt: skip


@pytest.mark.parametrize(
    "elsewhere",
    [
        {"workspace": uuid4()},
        {"entry": uuid4()},
        {"location": "host"},
        {"adapter": "openai"},
        {"base_url": "https://other.example.com/v1"},
        {"base_url": "https://api.example.com/v1/"},
    ],
    ids=lambda changed: next(iter(changed)),
)
def test_a_key_opens_only_where_it_was_entered(elsewhere: dict[str, object]) -> None:
    stored = keys.seal(MASTER, KEY, ad())
    with pytest.raises(keys.Unreadable):
        keys.unseal(MASTER, stored, ad(**elsewhere))  # type: ignore[arg-type]


def test_moving_a_colon_between_the_adapter_and_the_address_changes_the_associated_data() -> None:
    """ADR-036's acceptance: the adapter and the address both changed, the fields holding colons."""
    before = ad(adapter="openai:compatible", base_url="https://api.example.com/v1")
    after = ad(adapter="openai", base_url="compatible:https://api.example.com/v1")
    assert before != after
    with pytest.raises(keys.Unreadable):
        keys.unseal(MASTER, keys.seal(MASTER, KEY, before), after)


def test_another_secret_key_does_not_open_it() -> None:
    stored = keys.seal(MASTER, KEY, ad())
    with pytest.raises(keys.Unreadable):
        keys.unseal(bytes(32), stored, ad())


@pytest.mark.parametrize(
    "damage",
    [
        lambda s: s[:-1] + bytes([s[-1] ^ 1]),  # the tag
        lambda s: s[:30] + bytes([s[30] ^ 1]) + s[31:],  # the ciphertext
        lambda s: s[:5] + bytes([s[5] ^ 1]) + s[6:],  # the nonce
        lambda s: b"\x02" + s[1:],  # another format
        lambda s: s[: 1 + 24 + 16 - 1],  # too short to hold a tag
        lambda s: b"",
    ],
    ids=["tag", "ciphertext", "nonce", "format", "short", "empty"],
)
def test_a_damaged_ciphertext_is_unreadable(damage: object) -> None:
    stored = keys.seal(MASTER, KEY, ad())
    with pytest.raises(keys.Unreadable) as raised:
        keys.unseal(MASTER, damage(stored), ad())  # type: ignore[operator]
    assert str(raised.value) == "" and raised.value.__cause__ is None


def test_a_stored_value_longer_than_any_sealed_key_is_unreadable_before_it_is_decrypted(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The longest key, 4096 characters, seals to 1 + 24 + 4096 + 16 = 4137 bytes and opens; one byte more is
    Unreadable without the decryption being tried."""
    longest = "~" * 4096
    stored = keys.seal(MASTER, longest, ad())
    assert len(stored) == 4137 and keys.unseal(MASTER, stored, ad()) == longest
    tried: list[int] = []
    decrypt = nacl.bindings.crypto_aead_xchacha20poly1305_ietf_decrypt

    def counted(*args: bytes) -> bytes:
        tried.append(len(args[0]))
        result: bytes = decrypt(*args)
        return result

    monkeypatch.setattr(nacl.bindings, "crypto_aead_xchacha20poly1305_ietf_decrypt", counted)
    assert keys.unseal(MASTER, stored, ad()) == longest and tried == [4096 + 16]
    for too_long in (stored + b"\x00", stored + bytes(1 << 20)):
        with pytest.raises(keys.Unreadable):
            keys.unseal(MASTER, too_long, ad())
    assert tried == [4096 + 16]


def test_the_digest_depends_on_the_key_and_the_secret_key_only() -> None:
    assert keys.key_mac(MASTER, KEY) == keys.key_mac(MASTER, KEY)
    assert keys.key_mac(MASTER, KEY) != keys.key_mac(MASTER, KEY + "x")
    assert keys.key_mac(MASTER, KEY) != keys.key_mac(bytes(32), KEY)
    assert keys.key_mac(MASTER, KEY) != hashlib.blake2b(KEY.encode(), digest_size=32).hexdigest()  # keyed


@pytest.mark.parametrize(
    ("api_key", "ok"),
    [
        ("", True),
        ("!" * 4096, True),
        ("sk-" + "".join(chr(c) for c in range(0x21, 0x7F)), True),
        ("a" * 4097, False),
        ("demo-雪", False),
        ("sk test", False),
        ("sk-test\n", False),
        ("sk-test\t", False),
        ("sk-test\x7f", False),
    ],
    ids=["empty", "4096", "every visible character", "4097", "not ASCII", "space", "trailing newline", "tab", "DEL"],
)
def test_a_key_is_up_to_4096_visible_ascii_characters(api_key: str, ok: bool) -> None:
    assert keys.well_formed(api_key) is ok
    if not ok:
        for use in (lambda: keys.seal(MASTER, api_key, ad()), lambda: keys.key_mac(MASTER, api_key)):
            with pytest.raises(ValueError, match=r"^not a well-formed key$"):
                use()


def config(**extra: object) -> dict[str, object]:
    return {"database_url": "postgresql://nobody:nothing@127.0.0.1:9/none", "public_origin": "https://x", **extra}


def test_the_secret_key_is_optional_and_its_bytes_are_read(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    assert AppConfig.model_validate(config()).master_key is None
    path = tmp_path / "app_config.json"
    path.write_text(json.dumps(config()), encoding="utf-8")
    monkeypatch.setenv(CONFIG_ENV, str(path))
    assert load_app_config().master_key is None  # left out, the program starts without one
    written = base64.b64encode(MASTER).decode()
    loaded = AppConfig.model_validate(config(secret_key=written))
    assert loaded.master_key == MASTER
    assert written not in repr(loaded) and written not in str(loaded)


ZEROS = base64.b64encode(bytes(32)).decode()  # 43 "A" and "="


@pytest.mark.parametrize(
    "written",
    [
        ZEROS[:-1],  # no padding
        ZEROS[:42] + "B=",  # the same 32 bytes, written with bits Base64 leaves zero
        base64.urlsafe_b64encode(bytes([0xFB] * 32)).decode(),  # the URL-safe alphabet
        base64.b64encode(bytes(31)).decode(),
        base64.b64encode(bytes(33)).decode(),
        bytes(32).hex(),
        " " + ZEROS,
        ZEROS + "\n",
        "",
        None,  # written as null: a key is either left out or given
    ],
    ids=[
        "unpadded", "not canonical", "url-safe", "31 bytes", "33 bytes", "hex", "leading space", "newline", "empty",
        "null",
    ],
)  # fmt: skip
def test_a_secret_key_not_written_as_32_bytes_of_standard_base64_stops_the_start(
    written: str | None, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    with pytest.raises(ValidationError):
        AppConfig.model_validate(config(secret_key=written))
    path = tmp_path / "app_config.json"
    path.write_text(json.dumps(config(secret_key=written)), encoding="utf-8")
    monkeypatch.setenv(CONFIG_ENV, str(path))
    with pytest.raises(ConfigError) as raised:
        load_app_config()
    assert str(raised.value) == f"invalid {CONFIG_ENV}: secret_key: value_error"
