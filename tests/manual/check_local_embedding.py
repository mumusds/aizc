"""T053 slice 3, a check run by hand: the local embedding service (Text Embeddings Inference serving
Qwen3-Embedding-0.6B, with the settings ops/compose.production.template.yaml gives `embed`) answers through routing and
the egress with the production adapter, not a recording endpoint.

It is no gate: CI has neither the service nor its weights, and no gate collects this file (its name is not
test_*.py). The template puts `embed` on the internal network `models` only, with no port published, so it has no way
out. The check starts the same image on its own with the template's limits on an internal network of its own, with no
port published either; the host reaches it on that network's bridge. The weights are in MODELS, as docs/21 section 6
step 1 places them in ops/state/models:

    docker network create --internal t053-models
    docker run -d --name t053-embed --network t053-models --user 10001:10001 --pids-limit 128 --memory 6g \
        --read-only --cap-drop ALL --security-opt no-new-privileges:true --tmpfs /tmp:size=256m,mode=1777 \
        -v "$MODELS:/models:ro" -e HF_HUB_OFFLINE=1 \
        --health-cmd 'curl -fsS http://127.0.0.1:8080/health' --health-interval 10s --health-timeout 5s \
        --health-retries 30 "$EMBED_IMAGE" --model-id /models/Qwen3-Embedding-0.6B --port 8080 \
        --served-model-name qwen3-embedding-0.6b --max-batch-tokens 2048

Once `docker inspect t053-embed --format '{{.State.Health.Status}}'` says healthy, from the repository root, with
TECHVAULT_TEST_DATABASE_URL set as for the tests:

    EMBED_IP=$(docker inspect t053-embed --format '{{range .NetworkSettings.Networks}}{{.IPAddress}}{{end}}')
    TECHVAULT_EMBED_URL=http://$EMBED_IP:8080 \
    TECHVAULT_EMBED_NETWORK=$(docker network inspect t053-models --format '{{(index .IPAM.Config 0).Subnet}}') \
    PYTHONPATH=tests/security uv run --frozen python -m pytest tests/manual/check_local_embedding.py -q -W error

Before it sends anything, the check reads the container with docker (TECHVAULT_EMBED_CONTAINER, default t053-embed) and
stops unless it is healthy, publishes no port and sits only on internal networks, one of them at the address it was
given. The network TECHVAULT_EMBED_NETWORK names is added to the instance's host_networks, as docs/21 section 6 step 4
adds the models network; without it the default loopback networks stand.

Then it goes through docs/21 section 6 step 5 with the API the settings page uses. First it adds an entry of the same
model at another address the instance lists, switched off; a choice by model name alone takes that one. Then it adds the
service's entry and tests it with testAIProvider, run by the worker; this test's job succeeded (what the settings page
waits for before step 5's commands, as healthy may still be an earlier test's), getAISettings shows it healthy. Then the
three jq programs of step 5, read from the document, choose the entry, write the settings and read them back; the first
program's address is replaced by the one the check was given. Then a note is embedded (1024 dimensions, normalized), and
a secret is routed to no model while the service counts no request for it.

What it saw is written to reports/runtime/t053-3/live-embed.json.
"""

import ipaddress
import json
import math
import os
import re
import shutil
import subprocess
import urllib.parse
import urllib.request
import uuid
from collections.abc import Callable
from pathlib import Path
from typing import Any

import test_egress
from conftest import Account, LiveDatabase
from sqlalchemy import Engine
from test_ai_policy import add_resource
from test_ai_probe_api import ask, confirm
from test_ai_settings_api import AI, as_written, put, signed_in
from test_ai_settings_api import settings as settings_body
from test_egress import refused, runs
from test_probe_worker import job_row, outcomes, run_once

from app.ai.egress import Call, send
from app.ai.routing import Route, route
from app.config import AppConfig, HostModel
from app.db import set_context
from app.main import create_app

engine = test_egress.engine  # fixture
EMBED = os.environ.get("TECHVAULT_EMBED_URL", "http://127.0.0.1:18080")
NETWORK = os.environ.get("TECHVAULT_EMBED_NETWORK")
CONTAINER = os.environ.get("TECHVAULT_EMBED_CONTAINER", "t053-embed")
MODEL = "qwen3-embedding-0.6b"
OUT = Path("reports/runtime/t053-3/live-embed.json")
DOC = Path("docs/21_DEPLOYMENT.md")
DOC_URL = "http://embed:8080/v1"  # the address step 5's first program chooses by
# Another address of the same model the instance lists, its entry switched off: what a choice by name alone takes.
DECOY = HostModel(base_url="http://127.0.0.1:9/v1", provider_type="local_tei", role="embedding", model_name=MODEL)
DIRECT = urllib.request.build_opener(urllib.request.ProxyHandler({}))  # the service itself, no proxy of the shell's
BY_NAME = '[.providers[] | select(.location == "host" and .role == "embedding" and .model_name == $m)][0].id'


def tool(name: str) -> str:
    found = shutil.which(name)
    assert found is not None, f"{name} is not installed"
    return found


def fetch(path: str) -> tuple[int, str]:
    with DIRECT.open(f"{EMBED}{path}", timeout=10) as reply:
        return reply.status, reply.read().decode()


def served() -> float:
    """The service's own count of embedding requests (its Prometheus metrics, te_request_count)."""
    _, metrics = fetch("/metrics")
    return sum(float(line.rsplit(" ", 1)[1]) for line in metrics.splitlines() if line.startswith("te_request_count"))


def docker(*args: str) -> Any:
    return json.loads(subprocess.run([tool("docker"), *args], capture_output=True, text=True, check=True).stdout)


def isolation() -> dict[str, Any]:
    """The container's health, the ports it publishes, and its networks: its address on each, and whether the network
    is internal (no way out). Published: the bindings it was given, whether it was to publish every port its image
    exposes, and the host ports bound now (Docker's own choice among them, for a binding that names none)."""
    (box,) = docker("inspect", CONTAINER)
    networks = box["NetworkSettings"]["Networks"]
    return {
        "health": box["State"]["Health"]["Status"],
        "published": {
            "given": box["HostConfig"]["PortBindings"] or {},
            "all": box["HostConfig"]["PublishAllPorts"],
            "bound": {port: hosts for port, hosts in (box["NetworkSettings"]["Ports"] or {}).items() if hosts},
        },
        "networks": {
            name: {"address": network["IPAddress"], "internal": docker("network", "inspect", name)[0]["Internal"]}
            for name, network in networks.items()
        },
    }


def step_5() -> list[str]:
    """The three jq programs of docs/21 section 6 step 5, as written there: choose, write, read back."""
    text = DOC.read_text()
    block = text[text.index("5. 在设置页添加这个本机模型并测试连接") : text.index("## 7. 内网模型连接器")]
    programs = re.findall(r"""jq (?:-er |--arg id "\$ID" |-e --arg id "\$ID" )'([^']*)'""", block)
    assert len(programs) == 3 and DOC_URL in programs[0]
    return programs


def jq(program: str, value: Any, *options: str) -> str:
    done = subprocess.run(
        [tool("jq"), *options, program], input=json.dumps(value), capture_output=True, text=True, check=False
    )
    return f"{done.returncode} {done.stdout.strip()}"


def put_in_the_embedding_slot(
    engine: Engine, live_db: LiveDatabase, config: AppConfig, account: Account
) -> tuple[uuid.UUID, dict[str, Any]]:
    """docs/21 section 6 step 5 through the API the settings page uses (see the module's docstring)."""
    choose, write, read_back = step_5()
    model = config.host_models[-1]
    app = create_app(config)
    try:
        page, csrf = signed_in(app, account)
        decoy = {
            "name": "earlier", "location": "host", "role": "embedding", "provider_type": DECOY.provider_type,
            "base_url": DECOY.base_url, "model_name": MODEL, "connector_id": None, "enabled": False,
        }  # fmt: skip
        added = decoy | {"name": "embed", "base_url": model.base_url, "enabled": True}
        mode: dict[str, Any] = {"enabled": True, "remote_content_policy": "public_only"}
        saves = [put(page, csrf, settings_body([decoy], **mode)).status_code]
        read = page.get(AI).json()
        body = settings_body([*map(as_written, read["providers"]), added], **mode)
        saves.append(put(page, csrf, body, if_match=f'"{read["revision"]}"').status_code)
        (earlier, entry) = page.get(AI).json()["providers"]  # in the order they were added
        asked = ask(page, csrf, confirm(entry, max_cost=0), key=str(uuid.uuid4()))  # a host entry's probe costs nothing
        receipt = asked.json()
        job = uuid.UUID(receipt["job_id"])
        run_once(engine, config, account, None)
        read = page.get(AI).json()
        chosen = jq(choose.replace(DOC_URL, model.base_url), read, "-er")
        written = None
        if chosen == f"0 {entry['id']}":
            saving = put(page, csrf, json.loads(jq(write, read, "--arg", "id", entry["id"])[2:]),
                         if_match=f'"{read["revision"]}"')  # fmt: skip
            written = saving.status_code
        seen = {
            "saves": saves, "probe": asked.status_code, "probe_job": job_row(live_db, job),
            "probe_job_shown": page.get(receipt["status_url"]).json()["state"], "probe_runs": outcomes(live_db, job),
            "healthy": {p["name"]: p["healthy"] for p in read["providers"]},
            "by_name_alone": jq(BY_NAME, read, "-r", "--arg", "m", MODEL), "earlier": earlier["id"],
            "chosen": chosen, "entry": entry["id"], "written": written,
            "read_back": jq(read_back, page.get(AI).json(), "-e", "--arg", "id", entry["id"]),
        }  # fmt: skip
    finally:
        app.state.engine.dispose()
    return uuid.UUID(entry["id"]), seen


def routed(engine: Engine, account: Account, *resources: uuid.UUID) -> Route:
    with engine.begin() as conn:
        set_context(conn, workspace_id=account.workspace_id, user_id=account.user_id)
        return route(conn, account.workspace_id, "embedding", resources)


def test_the_local_embedding_service_answers_through_routing_and_the_egress(
    engine: Engine, live_config: AppConfig, live_db: LiveDatabase, make_account: Callable[..., Account]
) -> None:
    box = isolation()  # before anything is sent to the address (R3-01): the container given, isolated, at it
    host = urllib.parse.urlsplit(EMBED).hostname
    assert box["health"] == "healthy" and box["networks"]
    assert box["published"] == {"given": {}, "all": False, "bound": {}}
    assert all(network["internal"] for network in box["networks"].values())
    assert host in {network["address"] for network in box["networks"].values()}
    health, _ = fetch("/health")
    _, info = fetch("/info")
    model = HostModel(base_url=f"{EMBED}/v1", provider_type="local_tei", role="embedding", model_name=MODEL)
    networks = live_config.host_networks + ((ipaddress.ip_network(NETWORK),) if NETWORK else ())
    config = live_config.model_copy(update={"host_models": (DECOY, model), "host_networks": networks})
    account = make_account()

    before = served()
    embed, settled = put_in_the_embedding_slot(engine, live_db, config, account)
    after_probe = served()
    note, secret = add_resource(live_db, account, "note"), add_resource(live_db, account, "secret")
    texts = ["知藏把收藏的文章、笔记与项目放在一处。", "TechVault keeps saved articles, notes and projects together."]
    route_of_note = routed(engine, account, note)
    reply = send(engine, config, Call(account.workspace_id, account.user_id, embed, (note,), "embed", "e1",
                                      {"input": texts}, role="embedding"), timeout=60)  # fmt: skip
    vectors = [item["embedding"] for item in json.loads(reply.body)["data"]]
    norms = [math.sqrt(sum(v * v for v in vector)) for vector in vectors]
    cosine = sum(a * b for a, b in zip(*vectors, strict=True))
    after_embedding = served()
    route_of_secret = routed(engine, account, secret)
    secret_refused = refused(engine, config, Call(account.workspace_id, account.user_id, embed, (secret,), "embed",
                                                  "e1", {"input": ["s"]}, role="embedding"))  # fmt: skip
    after_secret = served()

    seen: dict[str, Any] = {
        "service": EMBED, "container": box, "host_networks": [str(n) for n in networks], "health": health,
        "info": json.loads(info), "settings": settled,
        "route_of_note": [str(route_of_note.entry_id), route_of_note.location, route_of_note.reason],
        "status": reply.status, "dimensions": [len(v) for v in vectors], "norms": norms, "cosine_zh_en": cosine,
        "requests_counted": {"probe": after_probe - before, "embedding": after_embedding - after_probe,
                             "secret": after_secret - after_embedding},
        "route_of_secret": [route_of_secret.entry_id, route_of_secret.location, route_of_secret.reason],
        "secret_refused": secret_refused,
        "runs": [(state, result.get("error")) for state, result in runs(live_db, account)],
    }  # fmt: skip
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(seen, ensure_ascii=False, indent=1) + "\n")

    assert health == 200 and settled["saves"] == [200, 200] and settled["probe"] == 202
    assert settled["probe_job"] == ("succeeded", 1, None) and settled["probe_job_shown"] == "succeeded"
    assert settled["probe_runs"] == [("succeeded", "ok")] and settled["healthy"] == {"earlier": None, "embed": True}
    assert settled["by_name_alone"] == f"0 {settled['earlier']}"  # the entry a choice by name alone takes
    assert settled["chosen"] == f"0 {embed}" and settled["written"] == 200 and settled["read_back"] == "0 true"
    assert route_of_note == Route(embed, "host", None) and reply.status == 200
    assert seen["dimensions"] == [1024, 1024] and all(abs(n - 1) < 1e-3 for n in norms)
    assert seen["requests_counted"] == {"probe": 1, "embedding": 1, "secret": 0}
    assert route_of_secret == Route(None, None, "secret") and secret_refused == "secret"
    assert seen["runs"] == [("succeeded", None), ("succeeded", None), ("failed", "secret")]
