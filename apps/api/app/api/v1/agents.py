"""Agent catalog routes."""

from fastapi import APIRouter, HTTPException

from app.schemas.agent import AgentDefinition
from app.services.agents import get_agent, list_agents

router = APIRouter(prefix="/agents", tags=["agents"])


@router.get("", response_model=list[AgentDefinition])
async def get_agents() -> list[AgentDefinition]:
    return list_agents()


@router.get("/{agent_id}", response_model=AgentDefinition)
async def get_agent_by_id(agent_id: str) -> AgentDefinition:
    agent = get_agent(agent_id)
    if agent is None:
        raise HTTPException(status_code=404, detail="Agent not found")
    return agent
