"""Extension-point protocols for future JARVIS engines.

These interfaces define architectural boundaries. Implementations may be
no-ops or stubs until the corresponding phase lands. Do not invent tool
results or claim actions completed unless a real adapter executed them.
"""

from app.interfaces.computer import ComputerInteractionEngine
from app.interfaces.credentials import CredentialStore
from app.interfaces.intelligence import ProjectIntelligence
from app.interfaces.intent import IntentRouter
from app.interfaces.proactive import ProactiveIntelligenceEngine
from app.interfaces.sandbox import SandboxAdapter
from app.interfaces.tools import ToolExecutor
from app.interfaces.voice import VoiceEngine
from app.interfaces.workspace import WorkspaceEngine

__all__ = [
    "ComputerInteractionEngine",
    "CredentialStore",
    "IntentRouter",
    "ProjectIntelligence",
    "ProactiveIntelligenceEngine",
    "SandboxAdapter",
    "ToolExecutor",
    "VoiceEngine",
    "WorkspaceEngine",
]
