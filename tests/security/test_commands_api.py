"""listCommands (R038): the registry as the contract's CommandList, for a browser session or a token of any scope (the
operation asks for none), and for no one signed out (the contract's default security)."""

import json
from collections.abc import Callable

from conftest import OPENAPI, ROOT, Account, Contract, bearer, browser, sign_in, writes
from fastapi import FastAPI
from fastapi.testclient import TestClient

PATH = "/api/v1/commands"


def test_a_session_and_a_token_of_any_scope_read_the_registry_as_a_command_list(
    live_app: FastAPI, make_account: Callable[..., Account], contract: Contract
) -> None:
    page = browser(live_app)
    csrf = sign_in(page, make_account())
    response = page.get(PATH)
    assert response.status_code == 200
    body = contract.check("listCommands", response)
    registry = json.loads((ROOT / "contracts/commands.json").read_text(encoding="utf-8"))
    assert body["version"] == registry["version"] and body["trigger"] == "/"
    # Every command, in the registry's order, with each field the contract's Command has, as the registry has it.
    fields = set(OPENAPI["components"]["schemas"]["Command"]["properties"])
    assert body["commands"] == [{k: v for k, v in c.items() if k in fields} for c in registry["commands"]]

    issued = page.post(
        "/api/v1/tokens",
        json={"name": "cli", "scopes": ["jobs:read"], "expires_at": "2099-01-01T00:00:00Z"},  # unrelated to commands
        headers=writes(csrf),
    )
    assert issued.status_code == 201, issued.text
    by_token = TestClient(live_app).get(PATH, headers=bearer(issued.json()["token"]))
    assert by_token.status_code == 200
    assert by_token.json() == body


def test_no_one_signed_out_reads_it(live_app: FastAPI, contract: Contract) -> None:
    response = TestClient(live_app).get(PATH)
    assert response.status_code == 401
    contract.check("listCommands", response)
