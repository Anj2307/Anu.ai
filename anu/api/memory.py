"""What Anu remembers about a user."""

from fastapi import HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select

from anu.agent import memory
from anu.api.deps import Me, Svc, router
from anu.core.db import Memory, User
from anu.services import plans, usage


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


@router.get("/usage")
async def token_usage(user: Me, svc: Svc):
    return await usage.report(svc.db, user.id) | {
        "plan": await plans.standing(svc, user)
    }
