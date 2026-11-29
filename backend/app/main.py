"""HTTP application factory.

Only operations defined in contracts/openapi.yaml may be served; tests/contract checks this.
"""

from typing import Literal

from fastapi import FastAPI
from pydantic import BaseModel, ConfigDict

# Schema version this code expects; must equal the row inserted into schema_metadata by database/001_initial.sql.
SCHEMA_VERSION = "0001"


class Health(BaseModel):
    model_config = ConfigDict(extra="forbid")

    status: Literal["ok", "degraded"]
    schema_version: str


def create_app() -> FastAPI:
    # The contract is contracts/openapi.yaml; FastAPI's generated schema and docs pages are not part of it.
    app = FastAPI(openapi_url=None, docs_url=None, redoc_url=None)

    @app.get("/health/live", operation_id="liveness")
    def liveness() -> Health:
        """The process can answer requests. Dependencies are checked by /health/ready, not here (docs/16)."""
        return Health(status="ok", schema_version=SCHEMA_VERSION)

    return app
