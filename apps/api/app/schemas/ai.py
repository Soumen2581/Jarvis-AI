"""AI status schemas."""

from pydantic import BaseModel


class AIProviderStatus(BaseModel):
    provider: str
    configured: bool
    default_model: str | None = None
    message: str


class AIStatusResponse(BaseModel):
    any_configured: bool
    providers: list[AIProviderStatus]
    daily_budget_usd: float
    request_timeout_seconds: int
    note: str
