"""Tool registry and dry-run invocation API."""

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.auth import AuthPrincipal, require_operator
from app.db.session import get_db
from app.interfaces.tools import ToolInvocation, ToolResult
from app.services.tool_executor import get_tool_executor
from app.tools.registry import ToolDefinition, get_tool, list_tools

router = APIRouter(prefix="/tools", tags=["tools"])


class ToolInvokeRequest(BaseModel):
    tool_id: str
    agent_id: str | None = None
    arguments: dict = Field(default_factory=dict)
    dry_run: bool = True


@router.get("", response_model=list[ToolDefinition])
async def get_tools(include_disabled: bool = True) -> list[ToolDefinition]:
    return list_tools(include_disabled=include_disabled)


@router.get("/{tool_id}", response_model=ToolDefinition)
async def get_tool_by_id(tool_id: str) -> ToolDefinition:
    tool = get_tool(tool_id)
    if tool is None:
        raise HTTPException(status_code=404, detail="Tool not found")
    return tool


@router.post("/invoke", response_model=ToolResult)
async def invoke_tool(
    payload: ToolInvokeRequest,
    db: AsyncSession = Depends(get_db),
    principal: AuthPrincipal = Depends(require_operator),
) -> ToolResult:
    """Invoke a registered tool. Defaults to dry_run=True; never fabricates success.

    Non-dry-run filesystem / git / sandbox tools require an authenticated operator.
    """
    del principal
    executor = get_tool_executor(db)
    return await executor.invoke(
        ToolInvocation(
            tool_id=payload.tool_id,
            agent_id=payload.agent_id,
            arguments=payload.arguments,
            dry_run=payload.dry_run,
        )
    )
