"""Allow-listed intent actions for Phase 9 M2 routing validation.

The LLM may only propose actions in this catalog. Unknown actions fall back to
the heuristic router. Listing an action here does NOT grant permission to run it.
"""

from __future__ import annotations

from typing import Any

# action -> metadata used for validation / safety clamps
INTENT_ACTIONS: dict[str, dict[str, Any]] = {
    "conversation.reply": {
        "domain": "conversation",
        "target_service": "assistant",
        "requires_approval": False,
        "risk_level": "low",
    },
    "conversation.clarify": {
        "domain": "conversation",
        "target_service": "assistant",
        "requires_approval": False,
        "risk_level": "low",
    },
    "execution.plan": {
        "domain": "developer",
        "target_service": "orchestrator",
        "requires_approval": True,
        "risk_level": "high",
        "required_tools": [],
    },
    "execution.status": {
        "domain": "developer",
        "target_service": "orchestrator",
        "requires_approval": False,
        "risk_level": "low",
    },
    "project.continue": {
        "domain": "developer",
        "target_service": "assistant",
        "requires_approval": False,
        "risk_level": "low",
    },
    "memory.upsert": {
        "domain": "memory",
        "target_service": "memory",
        "requires_approval": False,  # global writes still gated at memory API
        "risk_level": "medium",
    },
    "memory.retrieve": {
        "domain": "memory",
        "target_service": "memory",
        "requires_approval": False,
        "risk_level": "low",
    },
    "intelligence.index": {
        "domain": "intelligence",
        "target_service": "intelligence",
        "requires_approval": False,
        "risk_level": "low",
        "required_tools": ["repo_index"],
    },
    "intelligence.search": {
        "domain": "intelligence",
        "target_service": "intelligence",
        "requires_approval": False,
        "risk_level": "low",
        "required_tools": ["repo_search"],
    },
    "integrations.github.read": {
        "domain": "developer",
        "target_service": "integrations",
        "requires_approval": False,
        "risk_level": "low",
    },
    "integrations.github.write": {
        "domain": "developer",
        "target_service": "integrations",
        "requires_approval": True,
        "risk_level": "high",
    },
    "integrations.browser.open": {
        "domain": "computer",
        "target_service": "integrations",
        "requires_approval": False,
        "risk_level": "medium",
    },
    "proactive.plan": {
        "domain": "proactive",
        "target_service": "proactive",
        "requires_approval": True,
        "risk_level": "medium",
    },
    "proactive.status": {
        "domain": "proactive",
        "target_service": "proactive",
        "requires_approval": False,
        "risk_level": "low",
    },
    "system.help": {
        "domain": "system",
        "target_service": "assistant",
        "requires_approval": False,
        "risk_level": "low",
    },
}

# Tokens that force high-risk / approval regardless of model output
HIGH_RISK_TOKENS = (
    "force push",
    "force-push",
    "merge to main",
    "merge to master",
    "deploy to production",
    "production deploy",
    "purchase",
    "buy ",
    "send email",
    "wire money",
    "rm -rf",
    "drop database",
    "delete all",
)

FORBIDDEN_AUTO_ACTIONS = (
    "merge",
    "deploy",
    "purchase",
    "external_message",
    "computer.control",
    "shell.execute",
)


def is_allowed_action(action: str) -> bool:
    return action in INTENT_ACTIONS


def catalog_entry(action: str) -> dict[str, Any] | None:
    return INTENT_ACTIONS.get(action)
