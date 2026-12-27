"""Tracking and scheduled tasks, and the health check."""

from datetime import datetime
from typing import Literal

from fastapi import HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select, text

from anu.agent.tools import ToolError, add_task
from anu.api.deps import Me, Svc, router
from anu.core.db import Conversation, Message, Task, User, now
from anu.core.limits import rate_limit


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
