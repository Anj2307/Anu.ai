"""Long-term memory: short facts about the user, kept across chats."""

from sqlalchemy import func, select

from anu.core.db import Memory
from anu.services.search import Bm25

MAX_MEMORIES = 200
ALWAYS = 12  # the newest facts are always included
RELEVANT = 8  # plus the best matches among the older ones


async def remember(db, user_id: str, text: str, active: bool = True) -> Memory | None:
    text = " ".join(text.split())[:400]
    if not text:
        return None
    async with db.write() as s:
        rows = list(await s.scalars(select(Memory).where(Memory.user_id == user_id)))
        for row in rows:
            if row.text.lower() == text.lower():
                row.active = row.active or active
                return row
        if len(rows) >= MAX_MEMORIES:
            await s.delete(min(rows, key=lambda r: r.created_at))
        row = Memory(user_id=user_id, text=text, active=active)
        s.add(row)
        await s.flush()
        return row


async def recall(db, user_id: str, query: str) -> list[str]:
    async with db.read() as s:
        rows = await s.scalars(
            select(Memory.text)
            .where(Memory.user_id == user_id, Memory.active.is_(True))
            .order_by(Memory.created_at.desc())
        )
        texts = list(rows)
    recent, older = texts[:ALWAYS], texts[ALWAYS:]
    if older:
        recent += [older[i] for i, _ in Bm25(older).search(query, RELEVANT)]
    return recent


async def count(db, user_id: str) -> int:
    async with db.read() as s:
        return await s.scalar(
            select(func.count()).select_from(Memory).where(Memory.user_id == user_id)
        )
