"""T053 slice 3, a check run by hand: the local embedding service (Text Embeddings Inference serving
Qwen3-Embedding-0.6B, started as ops/compose.production.template.yaml starts `embed`) answers through routing and the
egress with the production adapter, not a recording endpoint: a vector of 1024 dimensions, normalized; the settings
page's probe of the entry ends ok; a secret is routed to no model, and the service counts no request for it. It is no
gate: CI has neither the service nor its weights, and no gate collects this file (its name is not test_*.py). Against
a service at TECHVAULT_EMBED_URL (default http://127.0.0.1:18080), from the repository root, with
TECHVAULT_TEST_DATABASE_URL set as for the tests:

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
from test_egress import refused, routing, runs, settings
from test_outbound import LOOPBACK
from test_probe_worker import job_row, outcomes, queued, run_once

from app.ai.egress import Call, send
from app.ai.routing import Route, route
from app.config import AppConfig, HostModel
from app.db import set_context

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


def host_entry(live_db: LiveDatabase, account: Account) -> uuid.UUID:
    with live_db.admin() as su:
        row = su.execute(
            "INSERT INTO provider_configs(workspace_id, name, location, role, provider_type, base_url, model_name,"
            " enabled) VALUES (%s, 'embed', 'host', 'embedding', 'local_tei', %s, %s, true) RETURNING id",
            (account.workspace_id, f"{EMBED}/v1", MODEL),
        ).fetchone()
    assert row is not None
    return uuid.UUID(str(row[0]))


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
    settings(live_db, account)
    embed = host_entry(live_db, account)
    routing(live_db, account, embedding=embed)
    note, secret = add_resource(live_db, account, "note"), add_resource(live_db, account, "secret")
    texts = ["知藏把收藏的文章、笔记与项目放在一处。", "TechVault keeps saved articles, notes and projects together."]

    before = served()
    assert routed(engine, account, note) == Route(embed, "host", None)
    reply = send(engine, config, Call(account.workspace_id, account.user_id, embed, (note,), "embed", "e1",
                                      {"input": texts}, role="embedding"), timeout=60)  # fmt: skip
    vectors = [item["embedding"] for item in json.loads(reply.body)["data"]]
    norms = [math.sqrt(sum(v * v for v in vector)) for vector in vectors]
    cosine = sum(a * b for a, b in zip(*vectors, strict=True))
    after_embedding = served()
    job = queued(engine, live_db, account, embed)
    run_once(engine, config, account, None)
    after_probe = served()
    assert routed(engine, account, secret) == Route(None, None, "secret")
    assert refused(engine, config, Call(account.workspace_id, account.user_id, embed, (secret,), "embed", "e1",
                                        {"input": ["s"]}, role="embedding")) == "secret"  # fmt: skip
    after_secret = served()

    seen: dict[str, Any] = {
        "service": EMBED, "health": health, "info": json.loads(info), "status": reply.status,
        "dimensions": [len(v) for v in vectors], "norms": norms, "cosine_zh_en": cosine,
        "requests_counted": {"embedding": after_embedding - before, "probe": after_probe - after_embedding,
                             "secret": after_secret - after_probe},
        "probe_job": job_row(live_db, job), "probe_runs": outcomes(live_db, job),
        "runs": [(state, result.get("error")) for state, result in runs(live_db, account)],
    }  # fmt: skip
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(seen, ensure_ascii=False, indent=1) + "\n")

    assert health == 200 and reply.status == 200 and seen["dimensions"] == [1024, 1024]
    assert all(abs(n - 1) < 1e-3 for n in norms)
    assert seen["requests_counted"] == {"embedding": 1, "probe": 1, "secret": 0}
    assert seen["probe_job"] == ("succeeded", 1, None) and seen["probe_runs"] == [("succeeded", "ok")]
    assert seen["runs"] == [("succeeded", None), ("succeeded", None), ("failed", "secret")]
