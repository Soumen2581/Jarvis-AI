"""DevOS ↔ Hermes Agent integration package."""

from app.integrations.hermes.client import (
    HermesClient,
    close_shared_hermes_clients,
    session_key_for_conversation,
)
from app.integrations.hermes.events import map_hermes_event, publish_hermes_event
from app.integrations.hermes.exceptions import (
    HermesAuthError,
    HermesError,
    HermesTimeoutError,
    HermesUnavailableError,
)
from app.integrations.hermes.specialists import (
    CURATED_SKILL_NAMES,
    HermesSpecialistProfile,
    compose_run_instructions,
    get_specialist,
    list_specialists,
)

__all__ = [
    "CURATED_SKILL_NAMES",
    "HermesAuthError",
    "HermesClient",
    "HermesError",
    "HermesSpecialistProfile",
    "HermesTimeoutError",
    "HermesUnavailableError",
    "close_shared_hermes_clients",
    "compose_run_instructions",
    "get_specialist",
    "list_specialists",
    "map_hermes_event",
    "publish_hermes_event",
    "session_key_for_conversation",
]
