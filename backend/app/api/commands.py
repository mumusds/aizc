"""listCommands (R038, docs/31 §2): the slash-command registry, for any signed-in caller (a browser session or a
token, no scope: the contract's default security), the same for everyone. It is the contract file, read once."""

from typing import Annotated, Any

from fastapi import APIRouter, Depends

from app.auth import AuthContext, authenticated_transaction, policy
from app.commands import command_list

router = APIRouter()

LIST_COMMANDS = policy("listCommands")


@router.get("/api/v1/commands", operation_id="listCommands")
def list_commands(
    _: Annotated[AuthContext, Depends(authenticated_transaction(LIST_COMMANDS), scope="function")],
) -> dict[str, Any]:
    return command_list()
