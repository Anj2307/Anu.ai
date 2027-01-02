"""Read-only share links."""

from fastapi import HTTPException, Request
from sqlalchemy import func, select

from anu.api.deps import Me, Svc, client_ip, own_chat, router
from anu.core.db import Conversation, Message
from anu.core.limits import rate_limit
from anu.core.security import new_token
from anu.services.makers import CARDS, shareable


def visible_text(m: Message) -> str:
    """Shared links leave images out, so say where one was."""
    pictures = any(c["type"] == "image" for c in m.meta.get("cards", []))
    return "\n\n".join(filter(None, [m.content, "*[Image not shared]*" * pictures]))


@router.post("/chats/{chat_id}/share")
async def share_chat(chat_id: str, user: Me, svc: Svc):
    """Make a public link to the chat as it is now. Later messages stay private."""
    async with svc.db.write() as s:
        chat = await own_chat(s, user, chat_id)
        top = await s.scalar(
            select(func.max(Message.seq)).where(Message.conversation_id == chat_id)
        )
        if not top:
            raise HTTPException(400, "This chat is empty.")
        chat.share_id = chat.share_id or new_token()
        chat.share_upto = top
        return {"share_id": chat.share_id}


@router.delete("/chats/{chat_id}/share")
async def unshare_chat(chat_id: str, user: Me, svc: Svc):
    async with svc.db.write() as s:
        chat = await own_chat(s, user, chat_id)
        chat.share_id, chat.share_upto = None, 0
    return {"ok": True}


@router.get("/shared/{share_id}")
async def shared_chat(share_id: str, request: Request, svc: Svc):
    await rate_limit(svc.cache, "shared", client_ip(request), 60)
    async with svc.db.read() as s:
        chat = await s.scalar(
            select(Conversation).where(Conversation.share_id == share_id)
        )
        if chat is None:
            raise HTTPException(404, "This link does not exist any more.")
        rows = await s.scalars(
            select(Message)
            .where(
                Message.conversation_id == chat.id,
                Message.seq <= chat.share_upto,
                Message.role != "note",
            )
            .order_by(Message.seq)
        )
        return {
            "title": chat.title,
            "messages": [
                {
                    "role": m.role,
                    "content": visible_text(m),
                    "cards": [
                        shareable(c)
                        for c in m.meta.get("cards", [])
                        if c["type"] in CARDS
                    ],
                }
                for m in rows
            ],
        }
