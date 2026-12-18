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
        has_backend = enabled and not isinstance(self.engine, DisabledComputerEngine)
        return IntegrationStatus(
            integration_id=self.id,
            kind=self.kind,
            display_name=self.display_name,
            enabled=enabled,
            connected=has_backend,
            auth_configured=has_backend,
            message=(
                "Desktop computer interaction remains disabled. "
                "No unrestricted host control is available."
                if not enabled
                else (
                    "Gated macOS desktop backend enabled. Every action requires explicit human approval."
                    if has_backend
                    else "Computer flag enabled but no privileged desktop backend is configured."
                )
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


class MacOSDesktopEngine(ComputerInteractionEngine):
    """Strictly gated macOS desktop backend (only active when DESKTOP_ACTIONS_ENABLED=true).

    Every call reaches this engine only after `ComputerAdapter.invoke` verifies
    `effective_desktop_actions_enabled` and explicit `approved=True`.
    """

    _APP_NAME_RE = __import__("re").compile(r"^[A-Za-z0-9 ._\-]{1,64}$")

    async def execute(self, action: ComputerAction) -> ComputerActionResult:
        import asyncio
        import sys
        import tempfile
        from pathlib import Path

        if sys.platform != "darwin":
            return ComputerActionResult(
                ok=False,
                action=action.action,
                executed=False,
                message="MacOSDesktopEngine is only available on macOS.",
            )

        if action.action == ComputerActionType.DESKTOP_SCREENSHOT:
            out_path = Path(tempfile.gettempdir()) / "devos-desktop-capture.png"
            proc = await asyncio.create_subprocess_exec(
                "screencapture",
                "-x",
                str(out_path),
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
            )
            _, stderr = await asyncio.wait_for(proc.communicate(), timeout=10)
            if proc.returncode != 0 or not out_path.is_file():
                return ComputerActionResult(
                    ok=False,
                    action=action.action,
                    executed=True,
                    message=f"screencapture failed: {stderr.decode('utf-8', 'ignore').strip() or 'check Screen Recording permission'}",
                )
            return ComputerActionResult(
                ok=True,
                action=action.action,
                executed=True,
                message=f"Captured desktop screenshot ({out_path.stat().st_size} bytes).",
                evidence={"path": str(out_path), "size_bytes": out_path.stat().st_size},
            )

        if action.action == ComputerActionType.DESKTOP_FOCUS:
            app_name = (action.target or "").strip()
            if not app_name or not self._APP_NAME_RE.match(app_name):
                return ComputerActionResult(
                    ok=False,
                    action=action.action,
                    executed=False,
                    message="Invalid application name for desktop_focus.",
                )
            proc = await asyncio.create_subprocess_exec(
                "osascript",
                "-e",
                f'tell application "{app_name}" to activate',
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
            )
            _, stderr = await asyncio.wait_for(proc.communicate(), timeout=10)
            if proc.returncode != 0:
                return ComputerActionResult(
                    ok=False,
                    action=action.action,
                    executed=True,
                    message=f"osascript failed: {stderr.decode('utf-8', 'ignore').strip() or 'check Accessibility permission'}",
                )
            return ComputerActionResult(
                ok=True,
                action=action.action,
                executed=True,
                message=f"Focused application: {app_name}.",
                evidence={"app_name": app_name},
            )

        return ComputerActionResult(
            ok=False,
            action=action.action,
            executed=False,
            message=f"Unsupported computer action: {action.action}",
        )


def get_computer_engine() -> ComputerInteractionEngine:
    import sys

    settings = get_settings()
    if not settings.effective_desktop_actions_enabled:
        return DisabledComputerEngine()
    if sys.platform == "darwin":
        return MacOSDesktopEngine()
    return DisabledComputerEngine()
