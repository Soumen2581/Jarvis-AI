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

__all__ = [
    "HermesAuthError",
    "HermesClient",
    "HermesError",
    "HermesTimeoutError",
    "HermesUnavailableError",
    "close_shared_hermes_clients",
    "map_hermes_event",
    "publish_hermes_event",
    "session_key_for_conversation",
]
