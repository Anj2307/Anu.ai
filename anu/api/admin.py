"""The owner's view of the whole installation: activity and health.

It never returns chat text, file contents, memories, passwords or keys.
"""

import time
from collections import Counter
from datetime import datetime, timedelta

from fastapi import HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import delete, func, select, update

from anu.api.deps import Me, Svc, router
from anu.commerce.orders import IST
from anu.core import logbook
from anu.core.db import (
    ApiKey,
    Audit,
    Conversation,
    File,
    Message,
    Session,
    Task,
    Usage,
    User,
    now,
)
from anu.core.limits import rate_limit
from anu.services import flights, plans, providers, usage

STARTED = time.time()
DAYS = 14


async def is_admin(svc, user: User) -> bool:
    """The listed emails, or the first account if none are listed."""
    listed = {
        e.strip().lower() for e in svc.settings.anu_admin_emails.split(",") if e.strip()
    }
    if listed:
        return user.email in listed
    async with svc.db.read() as s:
        first = await s.scalar(select(User.id).order_by(User.created_at).limit(1))
    return user.id == first


@router.get("/admin/overview")
async def overview(user: Me, svc: Svc):
    if not await is_admin(svc, user):
        raise HTTPException(404, "Not found.")
    await rate_limit(svc.cache, "admin", user.id, 60)
    today = datetime.now(IST).replace(hour=0, minute=0, second=0, microsecond=0)
    since = today - timedelta(days=DAYS - 1)

    async with svc.db.read() as s:

        async def count(model, *where) -> int:
            return await s.scalar(select(func.count()).select_from(model).where(*where))

        totals = {
            "users": await count(User),
            "chats": await count(Conversation),
            "messages": await count(Message),
            "files": await count(File),
            "file_bytes": await s.scalar(select(func.coalesce(func.sum(File.size), 0))),
            "signed_in": await count(Session, Session.expires_at > now()),
        }
        used = list(
            await s.scalars(select(Usage).where(Usage.created_at >= since.timestamp()))
        )
        people = list(
            await s.scalars(select(User).order_by(User.created_at).limit(500))
        )
        sent = dict(
            (
                await s.execute(
                    select(Conversation.user_id, func.count())
                    .join(Message, Message.conversation_id == Conversation.id)
                    .where(Message.role == "user")
                    .group_by(Conversation.user_id)
                )
            ).all()
        )
        active = dict(
            (
                await s.execute(
                    select(
                        Conversation.user_id, func.max(Conversation.updated_at)
                    ).group_by(Conversation.user_id)
                )
            ).all()
        )
        replies = list(
            await s.execute(
                select(Message.meta, Message.feedback, Message.created_at)
                .where(
                    Message.role == "assistant",
                    Message.created_at >= since.timestamp(),
                )
                .order_by(Message.created_at.desc())
                .limit(2000)
            )
        )
        tasks = Counter(await s.scalars(select(Task.status)))
        keys = Counter(await s.scalars(select(ApiKey.provider)))
        events = list(
            await s.execute(
                select(Audit.action, Audit.created_at, Audit.data, User.email)
                .join(User, User.id == Audit.user_id)
                .order_by(Audit.created_at.desc())
                .limit(30)
            )
        )

    def per(rows, key) -> list[dict]:
        groups: dict = {}
        for row in rows:
            groups.setdefault(key(row), []).append(row)
        made = [{"name": name} | usage.total(group) for name, group in groups.items()]
        return sorted(made, key=lambda g: -g["total"])

    def day_of(at: float) -> str:
        return f"{datetime.fromtimestamp(at, IST):%d %b}"

    by_day = {f"{since + timedelta(days=i):%d %b}": [0, 0, 0] for i in range(DAYS)}
    for row in used:
        if (day := day_of(row.created_at)) in by_day:
            by_day[day][0] += 1
            by_day[day][1] += row.input_tokens + row.output_tokens
    tools: Counter = Counter()
    errors = []
    for meta, _, at in replies:
        tools.update(t["step"] for t in meta.get("trail", []) if "step" in t)
        if meta.get("error"):
            errors.append({"at": at, "text": str(meta["error"])[:200]})
        if (day := day_of(at)) in by_day:
            by_day[day][2] += 1
    tokens, shared_today = Counter(), Counter()
    for row in used:
        size = row.input_tokens + row.output_tokens
        tokens[row.user_id] += size
        # Only the shared models count towards a plan.
        if row.created_at >= today.timestamp() and not providers.split(row.model)[0]:
            shared_today[row.user_id] += size

    settings = svc.settings
    services = {
        "OpenRouter key": bool(settings.openrouter_api_key),
        "Web search": bool(settings.tavily_api_key or settings.serpapi_api_key),
        "Live prices and pictures": bool(settings.serpapi_api_key),
        "Test flight booking": flights.enabled(settings),
        "LangSmith tracing": bool(settings.langsmith_api_key),
        "Image editing": settings.anu_image_model not in ("", "off"),
        "New sign ups": settings.anu_allow_signup,
    }
    return {
        "totals": totals,
        "health": {
            "up_seconds": int(time.time() - STARTED),
            "running": svc.gate.running,
            "waiting": svc.gate.waiting,
            "cache_hits": svc.cache.hits,
            "cache_misses": svc.cache.misses,
        },
        "services": services,
        "usage": {
            "today": usage.total(
                [r for r in used if r.created_at >= today.timestamp()]
            ),
            "period": usage.total(used),
            "by_model": per(used, lambda r: r.model),
            "by_purpose": per(used, lambda r: r.purpose),
        },
        "days": [
            {"day": d, "calls": v[0], "tokens": v[1], "replies": v[2]}
            for d, v in by_day.items()
        ],
        "users": [
            {
                "email": p.email,
                "joined": p.created_at,
                "last_active": active.get(p.id, 0),
                "messages": sent.get(p.id, 0),
                "tokens": tokens.get(p.id, 0),
                "id": p.id,
                "plan": plan.name if (plan := plans.plan_of(settings, p)) else "",
                "today": shared_today.get(p.id, 0),
                "suspended": bool(p.suspended),
                "you": p.id == user.id,
            }
            for p in people
        ],
        "plans": [{"name": p.name, "tokens": p.tokens} for p in plans.plans(settings)],
        "tools": [{"name": n, "count": c} for n, c in tools.most_common(12)],
        "feedback": {
            "up": sum(1 for _, f, _ in replies if f == 1),
            "down": sum(1 for _, f, _ in replies if f == -1),
        },
        "tasks": dict(tasks),
        "keys": dict(keys),
        "errors": errors[:20],
        "warnings": list(logbook.BOOK.lines)[:40],
        "events": [
            {"action": a, "at": at, "who": email, "ip": (data or {}).get("ip", "")}
            for a, at, data, email in events
        ],
    }


class Change(BaseModel):
    plan: str | None = Field(None, max_length=40)
    suspended: bool | None = None


@router.patch("/admin/users/{user_id}")
async def change_user(user_id: str, body: Change, user: Me, svc: Svc):
    if not await is_admin(svc, user):
        raise HTTPException(404, "Not found.")
    names = [p.name for p in plans.plans(svc.settings)]
    if body.plan is not None and body.plan not in names:
        raise HTTPException(400, "There is no such plan.")
    if body.suspended and user_id == user.id:
        raise HTTPException(400, "You cannot suspend yourself.")
    values = body.model_dump(exclude_none=True)
    if not values:
        return {"ok": True}
    async with svc.db.write() as s:
        changed = await s.execute(
            update(User).where(User.id == user_id).values(**values)
        )
        if changed.rowcount != 1:
            raise HTTPException(404, "Person not found.")
        if body.suspended:  # signed out everywhere, at once
            await s.execute(delete(Session).where(Session.user_id == user_id))
        action = "plan_changed"
        if body.suspended is not None:
            action = "suspended" if body.suspended else "restored"
        s.add(Audit(user_id=user_id, action=action, data={}))
    if body.suspended:
        for run in list(svc.runs.active.values()):
            if run.user_id == user_id:
                run.stop()
    return {"ok": True}
