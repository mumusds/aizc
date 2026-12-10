"""HTTP application factory.

Only operations defined in contracts/openapi.yaml may be served; tests/contract checks this.
"""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Literal

from fastapi import FastAPI
from pydantic import BaseModel, ConfigDict
from sqlalchemy import Engine

from app import commands, errors
from app.ai.fake import Fake
from app.api import (
    ai_probe,
    ai_settings,
    annotations,
    assets,
    auth,
    content,
    ingestions,
    preferences,
    resource,
    resource_list,
    resources,
    search,
    tokens,
    uploads,
    versions,
)
from app.api import commands as commands_api
from app.api import jobs as jobs_api
from app.config import AppConfig, load_app_config
from app.db import create_db_engine

# Schema version this code expects; must equal the row inserted into schema_metadata by database/001_initial.sql.
SCHEMA_VERSION = "0001"


class Health(BaseModel):
    model_config = ConfigDict(extra="forbid")

    status: Literal["ok", "degraded"]
    schema_version: str


def create_app(config: AppConfig | None = None, *, engine: Engine | None = None, fake: Fake | None = None) -> FastAPI:
    """With no arguments (the `techvault serve` path) the configuration comes from TECHVAULT_CONFIG_FILE. `fake`: the
    fake model a test registered (ADR-036 point 10); never in production, which registers none."""
    config = config or load_app_config()
    commands.registry()  # contracts/commands.json: a tree without it stops here, not at a request
    engine = engine or create_db_engine(config.database_url)

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        yield
        engine.dispose()

    # The contract is contracts/openapi.yaml; FastAPI's generated schema and docs pages are not part of it.
    # Routes are passed in directly rather than with include_router, so app.routes stays a flat list of
    # APIRoute objects that tests/contract can compare with the contract.
    app = FastAPI(
        openapi_url=None,
        docs_url=None,
        redoc_url=None,
        lifespan=lifespan,
        routes=[
            *auth.router.routes,
            *tokens.router.routes,
            *ai_settings.router.routes,
            *ai_probe.router.routes,
            *preferences.router.routes,
            *commands_api.router.routes,
            *search.router.routes,
            *ingestions.router.routes,
            *jobs_api.router.routes,
            *assets.router.routes,
            *uploads.router.routes,
            *resources.router.routes,
            *resource.router.routes,
            *resource_list.router.routes,
            *content.router.routes,
            *annotations.router.routes,
            *versions.router.routes,
        ],
    )
    app.state.config = config
    app.state.engine = engine
    app.state.fake = fake  # setAISettings takes fake entries only while one is registered
    app.state.limiters = auth.Limiters.default()
    errors.install(app)
    app.add_middleware(ingestions.BodyLimit)  # createIngestion's 2 MiB, counted before the body is read

    @app.get("/health/live", operation_id="liveness")
    def liveness() -> Health:
        """The process can answer requests. Dependencies are checked by /health/ready, not here (docs/16)."""
        return Health(status="ok", schema_version=SCHEMA_VERSION)

    return app
