"""How many tokens each person's replies used."""

import logging
from contextvars import ContextVar
from datetime import datetime, timedelta

from sqlalchemy import select

from anu.commerce.orders import IST
from anu.core.db import Usage, now

log = logging.getLogger(__name__)
# Whose work is running, and what it is for. Set where a run starts.
OWNER: ContextVar[str] = ContextVar("usage_owner", default="")
PURPOSE: ContextVar[str] = ContextVar("usage_purpose", default="reply")
DAYS = 7


async def record(db, model: str, tokens: dict) -> None:
    if not (user_id := OWNER.get()):
        return
    cached = tokens.get("input_token_details", {}).get("cache_read")
    try:
        async with db.write() as s:
            s.add(
                Usage(
                    user_id=user_id,
                    model=model,
                    purpose=PURPOSE.get(),
                    input_tokens=tokens.get("input_tokens") or 0,
                    output_tokens=tokens.get("output_tokens") or 0,
                    cached_tokens=cached or 0,
                )
            )
    except Exception as exc:  # counting must never break a reply
        log.warning("Could not record usage: %s", type(exc).__name__)


def total(rows) -> dict:
    sent = sum(r.input_tokens for r in rows)
    made = sum(r.output_tokens for r in rows)
    return {
        "requests": len(rows),
        "input": sent,
        "output": made,
        "cached": sum(r.cached_tokens for r in rows),
        "total": sent + made,
    }


async def report(db, user_id: str) -> dict:
    today = datetime.now(IST).replace(hour=0, minute=0, second=0, microsecond=0)
    first = today - timedelta(days=DAYS - 1)
    async with db.read() as s:
        rows = list(
            await s.scalars(
                select(Usage)
                .where(Usage.user_id == user_id, Usage.created_at >= first.timestamp())
                .order_by(Usage.created_at)
            )
        )

    def grouped(key) -> list[dict]:
        groups: dict[str, list] = {}
        for row in rows:
            groups.setdefault(key(row), []).append(row)
        made = [{"name": name} | total(group) for name, group in groups.items()]
        return sorted(made, key=lambda g: -g["total"])

    days = []
    for offset in range(DAYS):
        start = first + timedelta(days=offset)
        low, high = start.timestamp(), (start + timedelta(days=1)).timestamp()
        part = [r for r in rows if low <= r.created_at < high]
        days.append({"day": f"{start:%a %d}"} | total(part))
    return {
        "today": days[-1],
        "week": total(rows),
        "days": days,
        "last": total(rows[-1:]) if rows else None,
        "last_minute": total([r for r in rows if r.created_at > now() - 60]),
        "by_purpose": grouped(lambda r: r.purpose),
        "by_model": grouped(lambda r: r.model),
    }
