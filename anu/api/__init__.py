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
    mydata,
    review,
    sharing,
    signin,
    tasks,
    twostep,
)
from anu.api.deps import router

__all__ = ["router"]
