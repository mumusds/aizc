"""Password hashing, credentials, the failure limiter, device labels and configuration parsing."""

import json
import re
from pathlib import Path

import pytest
from pydantic import ValidationError

from app.api.auth import describe_client
from app.config import AppConfig, ConfigError, load_app_config
from app.db import sqlalchemy_url
from app.security import credentials, passwords
from app.security.ratelimit import FailureLimiter


def test_passwords_are_hashed_with_argon2id_at_the_rfc9106_baseline() -> None:
    stored = passwords.hash_password("correct horse battery staple")
    assert re.fullmatch(r"\$argon2id\$v=19\$m=65536,t=3,p=4\$[^$]+\$[^$]+", stored)
    assert passwords.verify_password(stored, "correct horse battery staple")
    assert not passwords.verify_password(stored, "correct horse battery stapl")
    assert not passwords.needs_rehash(stored)


def test_full_width_input_is_the_same_password() -> None:
    full_width = "".join(chr(ord(c) + 0xFEE0) for c in "password1234")  # as some IMEs type it
    stored = passwords.hash_password(full_width)
    assert passwords.verify_password(stored, "password1234")


def test_unknown_accounts_and_broken_hashes_never_verify() -> None:
    assert not passwords.verify_password(None, "anything at all")
    assert not passwords.verify_password("not-a-hash", "anything at all")


def test_weaker_stored_hashes_are_flagged_for_upgrade() -> None:
    weak = "$argon2id$v=19$m=8,t=1,p=1$c29tZXNhbHQ$" + "A" * 43
    assert passwords.needs_rehash(weak)


def test_only_digests_of_secrets_are_kept_and_csrf_is_bound_to_the_session() -> None:
    secret = credentials.new_session_secret()
    assert len(secret) >= 43 and credentials.digest(secret) != secret
    assert re.fullmatch(r"[0-9a-f]{64}", credentials.digest(secret))
    token = credentials.new_api_token()
    assert token.startswith(credentials.TOKEN_PREFIX) and len(token) > 40
    assert credentials.csrf_token(secret) == credentials.csrf_token(secret)
    assert credentials.csrf_token(secret) != credentials.csrf_token(credentials.new_session_secret())
    assert credentials.same("abc", "abc") and not credentials.same("abc", "abd")


class FakeClock:
    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now


def test_limiter_blocks_after_the_limit_and_releases_after_the_window() -> None:
    clock = FakeClock()
    limiter = FailureLimiter(3, 60, clock=clock)
    for _ in range(2):
        limiter.failure("k")
        assert limiter.retry_after("k") is None
    limiter.failure("k")
    assert limiter.retry_after("k") == 60
    assert limiter.retry_after("other") is None
    clock.now += 59.5
    assert limiter.retry_after("k") == 1
    clock.now += 1
    assert limiter.retry_after("k") is None


def test_limiter_counts_only_failures_inside_the_window_and_clear_resets() -> None:
    clock = FakeClock()
    limiter = FailureLimiter(2, 60, clock=clock)
    limiter.failure("k")
    clock.now += 61
    limiter.failure("k")
    assert limiter.retry_after("k") is None
    limiter.failure("k")
    assert limiter.retry_after("k") is not None
    limiter.clear("k")
    assert limiter.retry_after("k") is None


@pytest.mark.parametrize(
    ("user_agent", "label"),
    [
        (
            "Mozilla/5.0 (Macintosh; Intel Mac OS X 10.15; rv:140.0) Gecko/20100101 Firefox/140.0",
            "Firefox · macOS",
        ),
        (
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/142.0.0.0 "
            "Safari/537.36 Edg/142.0.0.0",
            "Edge · Windows",
        ),
        (
            "Mozilla/5.0 (iPhone; CPU iPhone OS 18_5 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) "
            "Version/18.5 Mobile/15E148 Safari/604.1",
            "Safari · iOS",
        ),
        ("curl/8.14.1", "curl"),
        (None, ""),
        ("", ""),
    ],
)
def test_device_labels_are_short_and_derived_from_the_user_agent(user_agent: str | None, label: str) -> None:
    assert describe_client(user_agent) == label
    assert len(describe_client(user_agent)) <= 100


def test_public_origin_is_normalised_and_must_be_a_bare_origin() -> None:
    url = "postgresql://u:p@db/techvault"
    assert AppConfig(database_url=url, public_origin="HTTPS://Zc.Example.org").public_origin == "https://zc.example.org"
    for bad in ("https://zc.example.org/", "https://zc.example.org/app", "zc.example.org", "ftp://zc.example.org"):
        with pytest.raises(ValidationError):
            AppConfig(database_url=url, public_origin=bad)


def test_configuration_rejects_unknown_keys_short_secrets_and_other_databases() -> None:
    url, origin = "postgresql://u:p@db/techvault", "https://zc.example.org"
    with pytest.raises(ValidationError):
        AppConfig.model_validate({"database_url": url, "public_origin": origin, "bootstrap_secrt": "x" * 40})
    with pytest.raises(ValidationError):
        AppConfig(database_url=url, public_origin=origin, bootstrap_secret="too-short")
    with pytest.raises(ValidationError):
        AppConfig(database_url="sqlite:///techvault.db", public_origin=origin)


def test_configuration_file_is_named_by_the_environment(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("TECHVAULT_CONFIG_FILE", raising=False)
    with pytest.raises(ConfigError):
        load_app_config()
    path = tmp_path / "app_config.json"
    path.write_text(json.dumps({"database_url": "postgres://u:p@db/x", "public_origin": "https://a.b"}), "utf-8")
    monkeypatch.setenv("TECHVAULT_CONFIG_FILE", str(path))
    assert load_app_config().public_origin == "https://a.b"


@pytest.mark.parametrize(
    "address",
    [
        "http://svc:{secret}@127.0.0.1:8000/v1",  # credentials
        "http://127.0.0.1:8000/v1?key={secret}",  # a key in the query
        "http://127.0.0.1:8000/v1#{secret}",
        "http://127.0.0.1:8000/v1?",  # a bare "?" too: nothing may follow the path
        "ftp://127.0.0.1/{secret}",
        "http://127.0.0.1:0/{secret}",
    ],
)
def test_host_model_addresses_hold_no_secret_and_a_refused_one_is_not_echoed(
    address: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Host entries are stored and returned by getAISettings, so their address may carry no key (docs/17 section 6)."""
    secret = "synthetic-host-key-4f1c"
    model = {"provider_type": "ollama", "role": "generation", "model_name": "g", "base_url": "http://127.0.0.1:8000/v1"}
    config = {"database_url": "postgres://u:p@db/x", "public_origin": "https://a.b", "host_models": [model]}
    path = tmp_path / "app_config.json"
    monkeypatch.setenv("TECHVAULT_CONFIG_FILE", str(path))
    path.write_text(json.dumps(config), "utf-8")
    assert load_app_config().host_models[0].base_url == model["base_url"]
    path.write_text(
        json.dumps(config | {"host_models": [model | {"base_url": address.format(secret=secret)}]}), "utf-8"
    )
    with pytest.raises(ConfigError) as refused:
        load_app_config()
    assert "host_models" in str(refused.value) and secret not in str(refused.value)


def test_database_urls_use_the_psycopg_driver() -> None:
    assert (
        sqlalchemy_url("postgresql://u:p@db:5432/x?sslmode=require")
        == "postgresql+psycopg://u:p@db:5432/x?sslmode=require"
    )
    assert sqlalchemy_url("postgres://u@db/x") == "postgresql+psycopg://u@db/x"
    with pytest.raises(ValueError, match="postgresql"):
        sqlalchemy_url("mysql://u@db/x")
