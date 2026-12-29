"""Chats, replies and ratings."""

import asyncio
import json
import re
from typing import Literal
from urllib.parse import quote

from fastapi import HTTPException
from fastapi.responses import PlainTextResponse, StreamingResponse
from pydantic import BaseModel, Field
from sqlalchemy import delete, exists, or_, select

from anu.agent.check import second_opinion
from anu.agent.llm import LLMError
from anu.agent.runs import RunError, message_dict
from anu.agent.styles import REASONS
from anu.api.deps import Me, Svc, chat_dict, check_project, own_chat, router
from anu.core.db import Conversation, File, Message
from anu.core.limits import Overloaded, rate_limit
from anu.services import plans
from anu.services.study import CARDS, as_markdown


@router.get("/chats")
async def list_chats(
    user: Me,
    svc: Svc,
    q: str = "",
    archived: bool = False,
    project: str = "",
    before: float = 0,
    limit: int = 40,
):
    limit = max(1, min(limit, 100))
    has_messages = exists().where(Message.conversation_id == Conversation.id)
    query = select(Conversation).where(
        Conversation.user_id == user.id,
        Conversation.archived.is_(archived),
        has_messages,
    )
    if project:
        query = query.where(Conversation.project_id == project)
    elif not q.strip() and not archived:
        query = query.where(Conversation.project_id.is_(None))
    if q := q.strip()[:100]:
        found = exists().where(
            Message.conversation_id == Conversation.id,
            Message.content.icontains(q, autoescape=True),
        )
        query = query.where(
            or_(Conversation.title.icontains(q, autoescape=True), found)
        )
    newest = Conversation.updated_at.desc()
    async with svc.db.read() as s:
        # Pinned chats all come with the first page; the rest are paged.
        pinned = []
        if not before:
            pinned = list(
                await s.scalars(
                    query.where(Conversation.pinned.is_(True)).order_by(newest)
                )
            )
        rest = query.where(Conversation.pinned.is_(False)).order_by(newest)
        if before:
            rest = rest.where(Conversation.updated_at < before)
        rows = list(await s.scalars(rest.limit(limit + 1)))
    page = rows[:limit]
    return {
        "chats": [chat_dict(c) for c in pinned + page],
        "next": page[-1].updated_at if len(rows) > limit else None,
    }


class NewChat(BaseModel):
    project_id: str | None = None


@router.post("/chats")
async def create_chat(user: Me, svc: Svc, body: NewChat | None = None):
    project_id = (body and body.project_id) or None
    async with svc.db.write() as s:
        await check_project(s, user, project_id)
        chat = Conversation(user_id=user.id, project_id=project_id)
        s.add(chat)
        await s.flush()
        return chat_dict(chat)


@router.get("/chats/{chat_id}")
async def get_chat(chat_id: str, user: Me, svc: Svc):
    async with svc.db.read() as s:
        chat = await own_chat(s, user, chat_id)
        rows = await s.scalars(
            select(Message)
            .where(Message.conversation_id == chat_id)
            .order_by(Message.seq)
        )
        return {**chat_dict(chat), "messages": [message_dict(m) for m in rows]}


class ChatPatch(BaseModel):
    title: str | None = Field(None, min_length=1, max_length=120)
    pinned: bool | None = None
    archived: bool | None = None
    project_id: str | None = None  # empty text takes the chat out of its project


@router.patch("/chats/{chat_id}")
async def patch_chat(chat_id: str, body: ChatPatch, user: Me, svc: Svc):
    async with svc.db.write() as s:
        chat = await own_chat(s, user, chat_id)
        await check_project(s, user, body.project_id)
        for key, value in body.model_dump(exclude_none=True).items():
            setattr(chat, key, value if value != "" else None)
        return chat_dict(chat)


@router.delete("/chats/{chat_id}")
async def delete_chat(chat_id: str, user: Me, svc: Svc):
    async with svc.db.write() as s:
        await own_chat(s, user, chat_id)
        files = list(
            await s.scalars(select(File.id).where(File.conversation_id == chat_id))
        )
        await s.execute(delete(Conversation).where(Conversation.id == chat_id))
    svc.files.unlink(files)
    if run := svc.runs.active.get(chat_id):
        run.stop()
    return {"ok": True}


class RunBody(BaseModel):
    action: Literal["send", "edit", "regenerate"] = "send"
    text: str = Field("", max_length=50_000)
    files: list[str] = Field([], max_length=10)
    message_id: str = ""
    model: str | None = None
    make: Literal["", "image", "quiz", "flashcards", "flowchart", "match", "guess"] = ""


@router.post("/chats/{chat_id}/run")
async def run_chat(chat_id: str, body: RunBody, user: Me, svc: Svc):
    """Start a reply and stream it as server-sent events."""
    await rate_limit(svc.cache, "runs", user.id, svc.settings.runs_per_minute)
    if body.make == "image" and svc.settings.anu_image_model == "off":
        raise HTTPException(400, "Creating images is switched off.")
    try:
        run = await svc.runs.start(
            user.id,
            chat_id,
            body.action,
            body.text,
            body.files,
            body.message_id,
            body.model,
            make=body.make,
        )
    except RunError as exc:
        raise HTTPException(exc.status, str(exc))

    async def events():
        while (event := await run.events.get()) is not None:
            yield f"data: {json.dumps(event)}\n\n"

    return StreamingResponse(
        events(),
        media_type="text/event-stream",
        headers={"X-Accel-Buffering": "no"},
    )


@router.post("/chats/{chat_id}/stop")
async def stop_chat(chat_id: str, user: Me, svc: Svc):
    await svc.runs.stop(user.id, chat_id)
    return {"ok": True}


class Feedback(BaseModel):
    value: Literal[-1, 0, 1]
    why: Literal["", *REASONS] = ""


@router.post("/messages/{message_id}/feedback")
async def feedback(message_id: str, body: Feedback, user: Me, svc: Svc):
    async with svc.db.write() as s:
        message = await s.get(Message, message_id)
        if message is None:
            raise HTTPException(404, "Message not found.")
        await own_chat(s, user, message.conversation_id)
        message.feedback = body.value
        message.meta = {**message.meta, "why": body.why if body.value == -1 else ""}
    return {"ok": True}


@router.post("/messages/{message_id}/check")
async def check_message(message_id: str, user: Me, svc: Svc):
    """Another model's view of one reply. Kept with the reply."""
    await rate_limit(svc.cache, "check", user.id, 10)
    if no := await plans.refusal(svc, user):
        raise HTTPException(429, no)
    async with svc.db.read() as s:
        message = await s.get(Message, message_id)
        if message is None:
            raise HTTPException(404, "Message not found.")
        await own_chat(s, user, message.conversation_id)
        if message.role != "assistant" or not message.content:
            raise HTTPException(400, "There is no answer to check.")
        question = await s.scalar(
            select(Message.content)
            .where(
                Message.conversation_id == message.conversation_id,
                Message.role == "user",
                Message.seq < message.seq,
            )
            .order_by(Message.seq.desc())
            .limit(1)
        )
    try:
        async with svc.gate.enter(user.id):
            async with asyncio.timeout(svc.settings.run_timeout_seconds):
                found = await second_opinion(svc, user, question or "", message)
    except (LLMError, Overloaded) as exc:
        raise HTTPException(503, str(exc))
    except TimeoutError:
        raise HTTPException(504, "The second model took too long. Please try again.")
    async with svc.db.write() as s:
        if message := await s.get(Message, message_id):
            message.meta = {**message.meta, "check": found}
    return found


@router.get("/chats/{chat_id}/export")
async def export_chat(chat_id: str, user: Me, svc: Svc):
    chat = await get_chat(chat_id, user, svc)
    names = {"user": "You", "assistant": "Anu", "note": "Result"}
    parts = [f"# {chat['title']}"]
    for m in chat["messages"]:
        pictures = [f"[Image: {c['name']}]" for c in m["cards"] if c["type"] == "image"]
        study_cards = [as_markdown(c) for c in m["cards"] if c["type"] in CARDS]
        whole = [f"**{names[m['role']]}**", m["content"], *pictures, *study_cards]
        parts.append("\n\n".join(whole))
    name = quote(re.sub(r"[^\w -]", "", chat["title"]).strip() or "chat")
    return PlainTextResponse(
        "\n\n".join(parts) + "\n",
        media_type="text/markdown",
        headers={"Content-Disposition": f"attachment; filename*=UTF-8''{name}.md"},
    )
