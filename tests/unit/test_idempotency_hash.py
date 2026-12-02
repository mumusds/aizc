"""The body hash is SHA-256 of canonical JSON: sorted keys at every level, no whitespace, UTF-8 as is (T020)."""

import hashlib

from app.idempotency import payload_hash


def test_the_hash_is_of_the_canonical_json() -> None:
    canonical = '{"a":"知藏","b":{"x":[1,{"m":null,"n":true}],"y":1.5}}'
    body = {"b": {"y": 1.5, "x": [1, {"n": True, "m": None}]}, "a": "知藏"}
    assert payload_hash(body) == hashlib.sha256(canonical.encode()).hexdigest()


def test_order_of_keys_does_not_matter_but_order_in_a_list_does() -> None:
    assert payload_hash({"a": 1, "b": {"c": 2, "d": 3}}) == payload_hash({"b": {"d": 3, "c": 2}, "a": 1})
    assert payload_hash({"a": [1, 2]}) != payload_hash({"a": [2, 1]})
