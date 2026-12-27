"""The HTTP API, one module per topic. Every query is limited to the signed-in user."""

from anu.api import (  # noqa: F401  (registers the routes)
    auth,
    chats,
    documents,
    files,
    flights,
    keys,
    memory,
    sharing,
    tasks,
)
from anu.api.deps import router

__all__ = ["router"]
