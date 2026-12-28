"""The HTTP API, one module per topic. Every query is limited to the signed-in user."""

from anu.api import (  # noqa: F401  (registers the routes)
    admin,
    auth,
    chats,
    documents,
    files,
    flights,
    keys,
    memory,
    review,
    sharing,
    signin,
    tasks,
)
from anu.api.deps import router

__all__ = ["router"]
