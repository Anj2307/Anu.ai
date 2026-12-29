"""Everything Anu keeps about a user, in one file they can take away."""

import asyncio
import json
import tempfile
import zipfile
from datetime import datetime, timezone
from pathlib import Path

from fastapi import Request
from fastapi.responses import FileResponse
from sqlalchemy import select
from starlette.background import BackgroundTask

from anu.api.auth import record
from anu.api.deps import Me, Svc, router
from anu.core.db import (
    ApiKey,
    Audit,
    Conversation,
    File,
    FlightOffer,
    Memory,
    Message,
    Project,
    Prompt,
    ReviewCard,
    Task,
    Usage,
)
from anu.core.limits import rate_limit

README = """Your Anu data

chats/        one readable text file for each chat
files/        everything you uploaded or created
data.json     all of it for other programs: profile, chats, memories, projects,
              prompts, tasks, review cards, token use and account activity

Passwords, sign-in codes and the model keys you saved are not included. Keys are listed
by provider only.
"""
# Never leave the server, or mean nothing outside it.
PRIVATE = {
    "user_id", "secret", "busy_token", "busy_until", "stop_requested", "lease_until",
    "summary_upto", "share_upto", "tainted",
}  # fmt: skip
TABLES = {
    "projects": Project,
    "prompts": Prompt,
    "memories": Memory,
    "files": File,
    "tasks": Task,
    "review_cards": ReviewCard,
    "flight_offers": FlightOffer,
    "model_keys": ApiKey,
    "token_use": Usage,
    "activity": Audit,
}


def plain(row) -> dict:
    out = {}
    for column in row.__table__.columns:
        if column.name in PRIVATE:
            continue
        value = getattr(row, column.name)
        if column.name.endswith("_at") and isinstance(value, (int, float)) and value:
            value = datetime.fromtimestamp(value, timezone.utc).isoformat()
        out[column.name] = value
    return out


def safe(name: str) -> str:
    kept = "".join(c if c.isalnum() or c in " ._-" else "_" for c in name)
    return kept.strip(" .")[:60] or "untitled"


def pack(target: Path, data: dict, originals: list[tuple[str, Path]]):
    with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as box:
        box.writestr("README.txt", README)
        box.writestr("data.json", json.dumps(data, ensure_ascii=False, indent=2))
        for i, chat in enumerate(data["chats"], 1):
            lines = [chat["title"], "=" * len(chat["title"]), ""]
            for m in chat["messages"]:
                who = "You" if m["role"] == "user" else "Anu"
                lines += [f"{who} ({m['created_at'][:16]}):", m["content"], ""]
            name = f"chats/{i:04} {safe(chat['title'])}.txt"
            box.writestr(name, "\n".join(lines))
        for name, path in originals:
            if path.exists():
                box.write(path, name)


@router.get("/me/data")
async def my_data(request: Request, user: Me, svc: Svc):
    await rate_limit(svc.cache, "my-data", user.id, 5, 3600)
    data = {
        "profile": {
            "email": user.email,
            "name": user.name,
            "phone": user.phone,
            "address": user.address,
            "instructions": user.instructions,
            "style": user.style or "",
            "google_connected": bool(user.google_sub),
            "two_step_sign_in": bool(user.totp),
        }
    }
    async with svc.db.read() as s:
        for name, table in TABLES.items():
            rows = await s.scalars(select(table).where(table.user_id == user.id))
            data[name] = [plain(r) for r in rows]
        chats = {
            c.id: plain(c) | {"messages": []}
            for c in await s.scalars(
                select(Conversation)
                .where(Conversation.user_id == user.id)
                .order_by(Conversation.created_at)
            )
        }
        for m in await s.scalars(
            select(Message)
            .join(Conversation, Conversation.id == Message.conversation_id)
            .where(Conversation.user_id == user.id)
            .order_by(Message.conversation_id, Message.seq)
        ):
            chats[m.conversation_id]["messages"].append(plain(m))
    data["chats"] = list(chats.values())
    originals = [
        (f"files/{i:04} {safe(f['name'])}", svc.files.path(f["id"]))
        for i, f in enumerate(data["files"], 1)
    ]
    with tempfile.NamedTemporaryFile(suffix=".zip", delete=False) as made:
        target = Path(made.name)
    try:
        await asyncio.to_thread(pack, target, data, originals)
    except BaseException:
        target.unlink(missing_ok=True)
        raise
    await record(svc, user.id, "data_downloaded", request)
    return FileResponse(
        target,
        media_type="application/zip",
        filename="my-anu-data.zip",
        background=BackgroundTask(target.unlink, missing_ok=True),
    )
