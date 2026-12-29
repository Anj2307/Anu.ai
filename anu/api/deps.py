"""What every route needs: the router, the signed-in user and ownership checks."""

import logging
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy import select

from anu.core.db import Conversation, File, Project, Session, User, now
from anu.core.limits import rate_limit
from anu.core.security import hash_token

log = logging.getLogger(__name__)


router = APIRouter(prefix="/api")


COOKIE = "anu_session"


def services_of(request: Request):
    return request.app.state.services


Svc = Annotated[object, Depends(services_of)]


async def current_user(request: Request, svc: Svc) -> User:
    token = request.cookies.get(COOKIE)
    if token:
        async with svc.db.read() as s:
            user = await s.scalar(
                select(User)
                .join(Session, Session.user_id == User.id)
                .where(
                    Session.token_hash == hash_token(token),
                    Session.expires_at > now(),
                    User.suspended.is_not(True),
                )
            )
        if user:
            await rate_limit(
                svc.cache, "api", user.id, svc.settings.requests_per_minute
            )
            return user
    raise HTTPException(401, "Please sign in.")


Me = Annotated[User, Depends(current_user)]


def client_ip(request: Request) -> str:
    return request.client.host if request.client else "unknown"


def chat_dict(c: Conversation) -> dict:
    return {
        "id": c.id,
        "title": c.title,
        "pinned": c.pinned,
        "archived": c.archived,
        "project_id": c.project_id,
        "shared": c.share_id if c.share_upto else None,
        "busy": c.busy_until > now(),
        "updated_at": c.updated_at,
    }


async def own_chat(s, user: User, chat_id: str) -> Conversation:
    chat = await s.get(Conversation, chat_id)
    if chat is None or chat.user_id != user.id:
        raise HTTPException(404, "Chat not found.")
    return chat


async def check_project(s, user: User, project_id: str | None):
    if project_id:
        project = await s.get(Project, project_id)
        if project is None or project.user_id != user.id:
            raise HTTPException(404, "Project not found.")


def file_dict(f: File) -> dict:
    keys = ("id", "name", "kind", "mime", "size", "created_at")
    return {k: getattr(f, k) for k in keys}
