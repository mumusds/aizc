"""T053 slice 3, a check run by hand: the local embedding service (Text Embeddings Inference serving
Qwen3-Embedding-0.6B, with the settings ops/compose.production.template.yaml gives `embed`) answers through routing and
the egress with the production adapter, not a recording endpoint. The entry is added and put in the embedding slot
through setAISettings, as docs/21 section 6 says; then a note is embedded (1024 dimensions, normalized), the settings
page's probe of the entry ends ok, and a secret is routed to no model while the service counts no request for it.

It is no gate: CI has neither the service nor its weights, and no gate collects this file (its name is not
test_*.py). The template publishes no port of `embed`, so for the check the same image is started on its own with the
template's limits and one port on loopback (the weights in MODELS, as docs/21 section 6 step 1 places them):

    docker run -d --name t053-embed --user 10001:10001 --pids-limit 128 --memory 6g --read-only --cap-drop ALL \
        --security-opt no-new-privileges:true --tmpfs /tmp:size=256m,mode=1777 -v "$MODELS:/models:ro" \
        -e HF_HUB_OFFLINE=1 -p 127.0.0.1:18080:8080 \
        --health-cmd 'curl -fsS http://127.0.0.1:8080/health' --health-interval 10s --health-timeout 5s \
        --health-retries 30 "$EMBED_IMAGE" --model-id /models/Qwen3-Embedding-0.6B --port 8080 \
        --served-model-name qwen3-embedding-0.6b --max-batch-tokens 2048

Once `docker inspect t053-embed --format '{{.State.Health.Status}}'` says healthy, from the repository root, with
TECHVAULT_TEST_DATABASE_URL set as for the tests (TECHVAULT_EMBED_URL, default http://127.0.0.1:18080, names another
loopback address):

    PYTHONPATH=tests/security uv run --frozen python -m pytest tests/manual/check_local_embedding.py -q -W error

What it saw is written to reports/runtime/t053-3/live-embed.json.
"""

import json
import math
import os
import urllib.request
import uuid
from collections.abc import Callable
from pathlib import Path
from typing import Any

import test_egress
from conftest import Account, LiveDatabase
from sqlalchemy import Engine
from test_ai_policy import add_resource
from test_ai_settings_api import AI, NO_ROUTING, as_written, put, signed_in
from test_ai_settings_api import settings as settings_body
from test_egress import refused, runs
from test_outbound import LOOPBACK
from test_probe_worker import job_row, outcomes, queued, run_once

from app.ai.egress import Call, send
from app.ai.routing import Route, route
from app.config import AppConfig, HostModel
from app.db import set_context
from app.main import create_app

engine = test_egress.engine  # fixture
EMBED = os.environ.get("TECHVAULT_EMBED_URL", "http://127.0.0.1:18080")
MODEL = "qwen3-embedding-0.6b"
OUT = Path("reports/runtime/t053-3/live-embed.json")


def fetch(path: str) -> tuple[int, str]:
    with urllib.request.urlopen(f"{EMBED}{path}", timeout=10) as reply:  # noqa: S310 (the service we were given)
        return reply.status, reply.read().decode()


def served() -> float:
    """The service's own count of embedding requests (its Prometheus metrics, te_request_count)."""
    _, metrics = fetch("/metrics")
    return sum(float(line.rsplit(" ", 1)[1]) for line in metrics.splitlines() if line.startswith("te_request_count"))


def put_in_the_embedding_slot(config: AppConfig, account: Account) -> tuple[uuid.UUID, list[int]]:
    """docs/21 section 6 step 4 through setAISettings: the host model added (as the settings page adds it), then the
    settings read back and written whole with routing.embedding set and If-Match naming the revision read."""
    app = create_app(config)
    try:
        page, csrf = signed_in(app, account)
        added = {
            "name": "embed", "location": "host", "role": "embedding", "provider_type": "local_tei",
            "base_url": f"{EMBED}/v1", "model_name": MODEL, "connector_id": None, "enabled": True,
        }  # fmt: skip
        first = put(page, csrf, settings_body([added], enabled=True, remote_content_policy="public_only"))
        read = page.get(AI).json()
        (provider,) = read["providers"]
        slot = NO_ROUTING | {"embedding": provider["id"]}
        body = settings_body([as_written(provider)], routing=slot, enabled=True, remote_content_policy="public_only")
        second = put(page, csrf, body, if_match=f'"{read["revision"]}"')
        statuses = [first.status_code, second.status_code, 200 if page.get(AI).json()["routing"] == slot else 0]
    finally:
        app.state.engine.dispose()
    return uuid.UUID(provider["id"]), statuses


def routed(engine: Engine, account: Account, *resources: uuid.UUID) -> Route:
    with engine.begin() as conn:
        set_context(conn, workspace_id=account.workspace_id, user_id=account.user_id)
        return route(conn, account.workspace_id, "embedding", resources)


def test_the_local_embedding_service_answers_through_routing_and_the_egress(
    engine: Engine, live_config: AppConfig, live_db: LiveDatabase, make_account: Callable[..., Account]
) -> None:
    health, _ = fetch("/health")
    _, info = fetch("/info")
    model = HostModel(base_url=f"{EMBED}/v1", provider_type="local_tei", role="embedding", model_name=MODEL)
    config = live_config.model_copy(update={"host_models": (model,), "host_networks": (LOOPBACK,)})
    account = make_account()
    embed, saves = put_in_the_embedding_slot(config, account)
    note, secret = add_resource(live_db, account, "note"), add_resource(live_db, account, "secret")
    texts = ["知藏把收藏的文章、笔记与项目放在一处。", "TechVault keeps saved articles, notes and projects together."]

    before = served()
    route_of_note = routed(engine, account, note)
    reply = send(engine, config, Call(account.workspace_id, account.user_id, embed, (note,), "embed", "e1",
                                      {"input": texts}, role="embedding"), timeout=60)  # fmt: skip
    vectors = [item["embedding"] for item in json.loads(reply.body)["data"]]
    norms = [math.sqrt(sum(v * v for v in vector)) for vector in vectors]
    cosine = sum(a * b for a, b in zip(*vectors, strict=True))
    after_embedding = served()
    job = queued(engine, live_db, account, embed)
    run_once(engine, config, account, None)
    after_probe = served()
    route_of_secret = routed(engine, account, secret)
    secret_refused = refused(engine, config, Call(account.workspace_id, account.user_id, embed, (secret,), "embed",
                                                  "e1", {"input": ["s"]}, role="embedding"))  # fmt: skip
    after_secret = served()

    seen: dict[str, Any] = {
        "service": EMBED, "health": health, "info": json.loads(info), "saves": saves,
        "route_of_note": [str(route_of_note.entry_id), route_of_note.location, route_of_note.reason],
        "status": reply.status, "dimensions": [len(v) for v in vectors], "norms": norms, "cosine_zh_en": cosine,
        "requests_counted": {"embedding": after_embedding - before, "probe": after_probe - after_embedding,
                             "secret": after_secret - after_probe},
        "probe_job": job_row(live_db, job), "probe_runs": outcomes(live_db, job),
        "route_of_secret": [route_of_secret.entry_id, route_of_secret.location, route_of_secret.reason],
        "secret_refused": secret_refused,
        "runs": [(state, result.get("error")) for state, result in runs(live_db, account)],
    }  # fmt: skip
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(seen, ensure_ascii=False, indent=1) + "\n")

    assert health == 200 and saves == [200, 200, 200]
    assert route_of_note == Route(embed, "host", None) and reply.status == 200
    assert seen["dimensions"] == [1024, 1024] and all(abs(n - 1) < 1e-3 for n in norms)
    assert seen["requests_counted"] == {"embedding": 1, "probe": 1, "secret": 0}
    assert seen["probe_job"] == ("succeeded", 1, None) and seen["probe_runs"] == [("succeeded", "ok")]
    assert route_of_secret == Route(None, None, "secret") and secret_refused == "secret"
    assert seen["runs"] == [("succeeded", None), ("succeeded", None), ("failed", "secret")]
