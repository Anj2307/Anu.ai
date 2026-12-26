"""HTTP API used by the web app. Every query is scoped to the signed-in user."""

import asyncio
import json
import logging
import re
from datetime import datetime
from typing import Annotated, Literal
from urllib.parse import quote

from fastapi import (
    APIRouter,
    Depends,
    Form,
    HTTPException,
    Request,
    Response,
    UploadFile,
)
from fastapi.responses import (
    FileResponse,
    HTMLResponse,
    PlainTextResponse,
    StreamingResponse,
)
from pydantic import BaseModel, Field
from sqlalchemy import delete, exists, func, or_, select, text, update
from sqlalchemy.exc import IntegrityError

from anu import documents, memory
from anu.db import (
    Conversation,
    File,
    Memory,
    Message,
    Project,
    Session,
    Task,
    User,
    now,
)
from anu.files import FileError
from anu.limits import rate_limit
from anu.runs import RunError, message_dict
from anu.security import hash_password, hash_token, new_token, verify_password
from anu.study import CARDS, as_markdown
from anu.styles import REASONS, STYLES
from anu.tools import ToolError, add_task

log = logging.getLogger(__name__)
router = APIRouter(prefix="/api")
COOKIE = "anu_session"


# ---- who is asking ----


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
                    Session.token_hash == hash_token(token), Session.expires_at > now()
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


# ---- accounts ----


class Credentials(BaseModel):
    email: str = Field(max_length=254)
    password: str = Field(max_length=200)
    name: str = Field("", max_length=80)


def clean_email(value: str) -> str:
    value = value.strip().lower()
    if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", value):
        raise HTTPException(400, "Enter a valid email address.")
    return value


def check_new_password(password: str):
    if len(password) < 8:
        raise HTTPException(400, "Use a password of at least 8 characters.")


async def sign_in(svc, response: Response, user_id: str):
    token, seconds = new_token(), svc.settings.session_days * 86400
    async with svc.db.write() as s:
        s.add(
            Session(
                token_hash=hash_token(token),
                user_id=user_id,
                expires_at=now() + seconds,
            )
        )
    response.set_cookie(
        COOKIE,
        token,
        max_age=seconds,
        httponly=True,
        samesite="lax",
        secure=svc.settings.anu_cookie_secure,
    )


@router.post("/signup")
async def signup(body: Credentials, request: Request, response: Response, svc: Svc):
    if not svc.settings.anu_allow_signup:
        raise HTTPException(403, "New accounts are closed.")
    await rate_limit(svc.cache, "signup", client_ip(request), 10, 3600)
    email = clean_email(body.email)
    check_new_password(body.password)
    user = User(
        email=email,
        password_hash=await hash_password(body.password),
        name=body.name.strip(),
    )
    try:
        async with svc.db.write() as s:
            s.add(user)
    except IntegrityError:
        raise HTTPException(409, "This email already has an account. Sign in instead.")
    await sign_in(svc, response, user.id)
    return {"ok": True}


@router.post("/login")
async def login(body: Credentials, request: Request, response: Response, svc: Svc):
    email = body.email.strip().lower()
    await rate_limit(svc.cache, "login-ip", client_ip(request), 30, 600)
    await rate_limit(svc.cache, "login", hash_token(email), 10, 600)
    async with svc.db.read() as s:
        user = await s.scalar(select(User).where(User.email == email))
    if not await verify_password(body.password, user.password_hash if user else None):
        raise HTTPException(401, "The email or password is wrong.")
    await sign_in(svc, response, user.id)
    return {"ok": True}


@router.post("/logout")
async def logout(request: Request, response: Response, svc: Svc):
    async with svc.db.write() as s:
        token = hash_token(request.cookies.get(COOKIE, ""))
        await s.execute(delete(Session).where(Session.token_hash == token))
    response.delete_cookie(COOKIE)
    return {"ok": True}


@router.get("/me")
async def me(user: Me, svc: Svc):
    return {
        "email": user.email,
        "name": user.name,
        "instructions": user.instructions,
        "style": user.style or "",
        "models": svc.settings.models,
        "web_search": bool(svc.settings.tavily_api_key),
        "images": svc.settings.anu_image_model != "off",
        "image_editing": svc.settings.anu_image_model not in ("", "off"),
        "live_prices": bool(svc.settings.serpapi_api_key),
        "model_ready": bool(svc.settings.openrouter_api_key),
        "max_upload_mb": svc.settings.max_upload_mb,
    }


class Profile(BaseModel):
    name: str | None = Field(None, max_length=80)
    instructions: str | None = Field(None, max_length=3000)
    style: Literal["", *STYLES] | None = None


@router.patch("/me")
async def update_me(body: Profile, user: Me, svc: Svc):
    values = body.model_dump(exclude_none=True)
    if values:
        async with svc.db.write() as s:
            await s.execute(update(User).where(User.id == user.id).values(**values))
    return {"ok": True}


class PasswordChange(BaseModel):
    current: str = Field(max_length=200)
    new: str = Field(max_length=200)


async def confirm_password(svc, user: User, password: str):
    await rate_limit(svc.cache, "password", user.id, 10, 600)
    if not await verify_password(password, user.password_hash):
        raise HTTPException(403, "The current password is wrong.")


@router.post("/me/password")
async def change_password(body: PasswordChange, response: Response, user: Me, svc: Svc):
    await confirm_password(svc, user, body.current)
    check_new_password(body.new)
    hashed = await hash_password(body.new)
    async with svc.db.write() as s:
        await s.execute(
            update(User).where(User.id == user.id).values(password_hash=hashed)
        )
        # Signs out every other device.
        await s.execute(delete(Session).where(Session.user_id == user.id))
    await sign_in(svc, response, user.id)
    return {"ok": True}


class PasswordOnly(BaseModel):
    password: str = Field(max_length=200)


@router.post("/me/delete")
async def delete_account(body: PasswordOnly, response: Response, user: Me, svc: Svc):
    await confirm_password(svc, user, body.password)
    async with svc.db.write() as s:
        files = list(await s.scalars(select(File.id).where(File.user_id == user.id)))
        await s.execute(delete(User).where(User.id == user.id))
    svc.files.unlink(files)
    response.delete_cookie(COOKIE)
    return {"ok": True}


# ---- chats ----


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


async def check_project(s, user: User, project_id: str | None):
    if project_id:
        project = await s.get(Project, project_id)
        if project is None or project.user_id != user.id:
            raise HTTPException(404, "Project not found.")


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


# ---- sharing ----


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
                    "cards": [c for c in m.meta.get("cards", []) if c["type"] in CARDS],
                }
                for m in rows
            ],
        }


# ---- documents ----

# A preview may run its own scripts, but cannot reach Anu, its cookie or the internet.
PREVIEW_CSP = (
    "sandbox allow-scripts; default-src 'none'; script-src 'unsafe-inline'; "
    "style-src 'unsafe-inline'; img-src data: blob:; frame-ancestors 'self'"
)


class ExportBody(BaseModel):
    title: str = Field("document", max_length=200)
    content: str = Field(min_length=1, max_length=documents.MAX_CHARS)
    format: Literal["pdf", "docx", "xlsx"]


@router.post("/export")
async def export(body: ExportBody, user: Me, svc: Svc):
    await rate_limit(svc.cache, "export", user.id, 30)
    make = documents.MAKE[body.format]
    try:
        data = await asyncio.to_thread(make, body.title, body.content)
    except Exception as exc:
        log.warning("Could not make a %s file: %r", body.format, exc)
        raise HTTPException(422, "This could not be turned into that kind of file.")
    name = quote(documents.file_name(body.title, body.format))
    return Response(
        data,
        media_type=documents.TYPES[body.format],
        headers={"Content-Disposition": f"attachment; filename*=UTF-8''{name}"},
    )


@router.post("/preview")
async def preview(user: Me, html: Annotated[str, Form(max_length=200_000)]):
    return HTMLResponse(html, headers={"Content-Security-Policy": PREVIEW_CSP})


# ---- files ----


def file_dict(f: File) -> dict:
    keys = ("id", "name", "kind", "mime", "size", "created_at")
    return {k: getattr(f, k) for k in keys}


@router.post("/files")
async def upload(
    file: UploadFile,
    user: Me,
    svc: Svc,
    chat_id: Annotated[str, Form()] = "",
    project_id: Annotated[str, Form()] = "",
):
    """Add a file to a chat, else to a project, else to the knowledge base."""
    await rate_limit(svc.cache, "upload", user.id, 30)
    if (file.size or 0) > svc.settings.max_upload_mb * 1024**2:
        raise HTTPException(413, f"Files can be up to {svc.settings.max_upload_mb} MB.")
    if chat_id:
        project_id = ""
    async with svc.db.read() as s:
        if chat_id:
            await own_chat(s, user, chat_id)
        await check_project(s, user, project_id)
    try:
        saved = await svc.files.save(
            user.id,
            file.filename or "file",
            await file.read(),
            chat_id or None,
            project_id or None,
        )
    except FileError as exc:
        raise HTTPException(400, str(exc))
    return file_dict(saved)


@router.get("/files")
async def knowledge_files(user: Me, svc: Svc):
    async with svc.db.read() as s:
        rows = await s.scalars(
            select(File)
            .where(
                File.user_id == user.id,
                File.conversation_id.is_(None),
                File.project_id.is_(None),
            )
            .order_by(File.created_at.desc())
        )
        return [file_dict(f) for f in rows]


@router.get("/files/{file_id}")
async def download(file_id: str, user: Me, svc: Svc):
    async with svc.db.read() as s:
        file = await s.get(File, file_id)
    path = svc.files.path(file_id)
    if file is None or file.user_id != user.id or not path.exists():
        raise HTTPException(404, "File not found.")
    return FileResponse(
        path,
        media_type=file.mime,
        filename=file.name,
        content_disposition_type="inline" if file.kind == "image" else "attachment",
        headers={"Cache-Control": "private, max-age=86400"},
    )


@router.delete("/files/{file_id}")
async def delete_file(file_id: str, user: Me, svc: Svc):
    try:
        await svc.files.delete(user.id, file_id)
    except FileError as exc:
        raise HTTPException(404, str(exc))
    return {"ok": True}


# ---- memory ----


@router.get("/memories")
async def list_memories(user: Me, svc: Svc):
    async with svc.db.read() as s:
        rows = await s.scalars(
            select(Memory)
            .where(Memory.user_id == user.id)
            .order_by(Memory.active, Memory.created_at.desc())
        )
        return [{"id": m.id, "text": m.text, "active": m.active} for m in rows]


class MemoryBody(BaseModel):
    text: str = Field(min_length=1, max_length=400)


@router.post("/memories")
async def add_memory(body: MemoryBody, user: Me, svc: Svc):
    if await memory.remember(svc.db, user.id, body.text) is None:
        raise HTTPException(400, "Write something to remember.")
    return {"ok": True}


async def own_memory(s, user: User, memory_id: str) -> Memory:
    row = await s.get(Memory, memory_id)
    if row is None or row.user_id != user.id:
        raise HTTPException(404, "Memory not found.")
    return row


@router.post("/memories/{memory_id}/keep")
async def keep_memory(memory_id: str, user: Me, svc: Svc):
    async with svc.db.write() as s:
        (await own_memory(s, user, memory_id)).active = True
    return {"ok": True}


@router.delete("/memories/{memory_id}")
async def delete_memory(memory_id: str, user: Me, svc: Svc):
    async with svc.db.write() as s:
        await s.delete(await own_memory(s, user, memory_id))
    return {"ok": True}


# ---- tasks ----


class TaskBody(BaseModel):
    prompt: str = Field(min_length=5, max_length=1000)
    start: datetime
    every_minutes: int = Field(0, ge=0, le=525600)


@router.get("/tasks")
async def list_tasks(user: Me, svc: Svc):
    newest = (
        select(Message.content)
        .where(
            Message.conversation_id == Task.conversation_id,
            Message.role == "assistant",
        )
        .order_by(Message.seq.desc())
        .limit(1)
        .correlate(Task)
        .scalar_subquery()
    )
    async with svc.db.read() as s:
        rows = await s.execute(
            select(Task, newest, Conversation.busy_until)
            .join(Conversation, Conversation.id == Task.conversation_id)
            .where(Task.user_id == user.id)
            .order_by(Task.created_at.desc())
            .limit(100)
        )
        return [
            {
                "id": t.id,
                "chat_id": t.conversation_id,
                "prompt": t.prompt,
                "every_minutes": t.every_minutes,
                "next_run": t.next_run,
                "last_run": t.last_run,
                "status": t.status,
                "failing": t.failures > 0,
                "last": (last or "")[:300],
                "running": busy_until > now(),
            }
            for t, last, busy_until in rows
        ]


@router.post("/tasks")
async def create_task(body: TaskBody, user: Me, svc: Svc):
    try:
        task = await add_task(
            svc.db, user.id, body.prompt.strip(), body.start, body.every_minutes
        )
    except ToolError as exc:
        raise HTTPException(400, str(exc))
    return {"id": task.id}


async def own_task(s, user: User, task_id: str) -> Task:
    task = await s.get(Task, task_id)
    if task is None or task.user_id != user.id:
        raise HTTPException(404, "Task not found.")
    return task


@router.post("/tasks/{task_id}/{action}")
async def change_task(
    task_id: str, action: Literal["pause", "resume", "run"], user: Me, svc: Svc
):
    await rate_limit(svc.cache, "tasks", user.id, 30)
    async with svc.db.write() as s:
        task = await own_task(s, user, task_id)
        if action == "pause":
            task.status = "paused"
        else:
            task.status, task.failures, task.lease_until = "active", 0, 0
            task.next_run = now() if action == "run" else max(task.next_run, now())
    return {"ok": True}


@router.delete("/tasks/{task_id}")
async def delete_task(task_id: str, user: Me, svc: Svc):
    async with svc.db.write() as s:
        await s.delete(await own_task(s, user, task_id))
    return {"ok": True}


# ---- health ----


@router.get("/health")
async def health(svc: Svc):
    async with svc.db.read() as s:
        await s.execute(text("SELECT 1"))
    return {
        "status": "ok",
        "running": svc.gate.running,
        "waiting": svc.gate.waiting,
        "cache_hits": svc.cache.hits,
        "cache_misses": svc.cache.misses,
    }
