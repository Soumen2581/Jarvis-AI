"""Auth introspection — never returns raw tokens or secrets."""

from fastapi import APIRouter, Depends

from app.core.auth import AuthPrincipal, get_current_principal, issue_sse_ticket
from app.core.config import Settings, get_settings

router = APIRouter(prefix="/auth", tags=["auth"])


@router.get("/me")
async def auth_me(
    principal: AuthPrincipal = Depends(get_current_principal),
    settings: Settings = Depends(get_settings),
) -> dict:
    return {
        "authenticated": principal.auth_source != "disabled" or not settings.auth_required,
        "auth_required": settings.auth_required,
        "username": principal.username,
        "role": principal.role,
        "user_id": str(principal.user_id) if principal.user_id else None,
        "auth_source": principal.auth_source,
        "note": "CORS is not authentication. Use Authorization: Bearer <token>.",
    }


@router.post("/sse-ticket")
async def create_sse_ticket(
    principal: AuthPrincipal = Depends(get_current_principal),
) -> dict:
    """Issue a short-lived single-use ticket for authenticated EventSource streams."""
    return {
        "ticket": issue_sse_ticket(principal),
        "expires_in_seconds": 60,
    }
