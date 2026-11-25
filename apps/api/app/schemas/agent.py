"""Agent catalog schemas."""

from pydantic import BaseModel, Field


class AgentDefinition(BaseModel):
    id: str
    name: str
    role: str
    responsibilities: list[str]
    tools: list[str]
    permissions: list[str]
    capabilities: list[str] = Field(default_factory=list)
    supported_task_types: list[str] = Field(default_factory=list)
    input_schema: str
    output_schema: str
    preferred_model_tier: str = Field(description="economy | standard | strong")
    can_modify_files: bool = False
    failure_handling: str
    execution_status: str = "ready"
