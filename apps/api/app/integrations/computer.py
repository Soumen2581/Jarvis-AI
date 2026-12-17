"""Desktop computer interaction — disabled unless explicitly enabled.

Separates desktop GUI from browser, sandboxed terminal, and worktree FS ops.
Unrestricted host control is never granted.
"""

from __future__ import annotations

from uuid import UUID

from app.core.config import Settings, get_settings
from app.interfaces.computer import (
    ComputerAction,
    ComputerActionResult,
    ComputerActionType,
    ComputerInteractionEngine,
)
from app.interfaces.integrations import (
    CapabilityRisk,
    IntegrationAdapter,
    IntegrationCapability,
    IntegrationInvokeRequest,
    IntegrationInvokeResult,
    IntegrationKind,
    IntegrationStatus,
)
from app.services.disabled_engines import DisabledComputerEngine


class ComputerAdapter(IntegrationAdapter):
    id = "computer"
    kind = IntegrationKind.COMPUTER
    display_name = "Desktop computer (gated)"

    def __init__(
        self,
        settings: Settings | None = None,
        engine: ComputerInteractionEngine | None = None,
    ) -> None:
        self.settings = settings or get_settings()
        self.engine = engine or DisabledComputerEngine()

    def list_capabilities(self) -> list[IntegrationCapability]:
        enabled = self.settings.effective_desktop_actions_enabled
        return [
            IntegrationCapability(
                id="desktop_screenshot",
                name="Desktop screenshot",
                description="Capture desktop screenshot (requires enabled backend)",
                read_only=True,
                permission_scopes=["computer_control"],
                risk=CapabilityRisk.CRITICAL,
                requires_approval=True,
                enabled=enabled,
            ),
            IntegrationCapability(
                id="desktop_focus",
                name="Focus window",
                description="Focus a desktop window (requires enabled backend)",
                read_only=False,
                permission_scopes=["computer_control"],
                risk=CapabilityRisk.CRITICAL,
                requires_approval=True,
                enabled=enabled,
                idempotent=False,
            ),
        ]

    async def status(self, *, user_id: UUID | None = None) -> IntegrationStatus:
        del user_id
        enabled = self.settings.effective_desktop_actions_enabled
        return IntegrationStatus(
            integration_id=self.id,
            kind=self.kind,
            display_name=self.display_name,
            enabled=enabled,
            connected=False,
            auth_configured=False,
            message=(
                "Desktop computer interaction remains disabled. "
                "No unrestricted host control is available."
                if not enabled
                else "Computer flag enabled but no privileged desktop backend is configured."
            ),
            capabilities=self.list_capabilities(),
            permission_scopes=["computer_control"],
        )

    async def invoke(self, request: IntegrationInvokeRequest) -> IntegrationInvokeResult:
        if not self.settings.effective_desktop_actions_enabled:
            return IntegrationInvokeResult(
                ok=False,
                executed=False,
                integration_id=self.id,
                capability_id=request.capability_id,
                error="disabled",
                message="Desktop computer interaction is disabled. No action was performed.",
                requires_approval=True,
            )
        if not request.approved and not request.dry_run:
            return IntegrationInvokeResult(
                ok=False,
                executed=False,
                integration_id=self.id,
                capability_id=request.capability_id,
                error="approval_required",
                requires_approval=True,
                message="Desktop actions require explicit human approval.",
            )
        if request.dry_run:
            return IntegrationInvokeResult(
                ok=True,
                executed=False,
                integration_id=self.id,
                capability_id=request.capability_id,
                output={"dry_run": True},
                message="Computer action validated (dry_run). No desktop action executed.",
                requires_approval=True,
            )

        action_map = {
            "desktop_screenshot": ComputerActionType.DESKTOP_SCREENSHOT,
            "desktop_focus": ComputerActionType.DESKTOP_FOCUS,
        }
        action_type = action_map.get(request.capability_id)
        if action_type is None:
            return IntegrationInvokeResult(
                ok=False,
                executed=False,
                integration_id=self.id,
                capability_id=request.capability_id,
                error="unknown_capability",
                message="Unknown computer capability",
            )
        result: ComputerActionResult = await self.engine.execute(
            ComputerAction(
                action=action_type,
                target=str(request.arguments.get("target") or "") or None,
                payload=request.arguments,
                requires_approval=True,
            )
        )
        return IntegrationInvokeResult(
            ok=result.ok and result.executed,
            executed=result.executed,
            integration_id=self.id,
            capability_id=request.capability_id,
            output={"evidence": result.evidence},
            error=None if result.executed else "not_executed",
            message=result.message,
            requires_approval=True,
        )


def get_computer_engine() -> ComputerInteractionEngine:
    settings = get_settings()
    if not settings.effective_desktop_actions_enabled:
        return DisabledComputerEngine()
    # No privileged desktop backend ships in Phase 6.
    return DisabledComputerEngine()
