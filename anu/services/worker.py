"""Runs scheduled and tracking tasks in the background.

Each task is claimed with a lease, so several app processes never run the same one
together and a task survives a crash.
"""

import asyncio
import logging

from sqlalchemy import select, update

from anu.agent.runs import RunError
from anu.core.db import Task, now

log = logging.getLogger(__name__)
TICK = 15
LEASE = 600
RETRY = 300
MAX_FAILURES = 3  # tries for each occurrence
MAX_MISSED = 5  # occurrences in a row before a repeating task is paused
BATCH = 5


def _next(task: Task) -> float:
    """The next time in the future, skipping any that were missed."""
    step = task.every_minutes * 60
    missed = max(0, now() - task.next_run) // step
    return task.next_run + (missed + 1) * step


class Worker:
    def __init__(self, services):
        self.services = services
        self.db = services.db
        self._loop: asyncio.Task | None = None

    def start(self):
        self._loop = asyncio.create_task(self._forever())

    async def stop(self):
        if self._loop:
            self._loop.cancel()
            await asyncio.gather(self._loop, return_exceptions=True)

    async def _forever(self):
        while True:
            try:
                await self.tick()
            except Exception:
                log.exception("The task worker had a problem")
            await asyncio.sleep(TICK)

    async def tick(self):
        """Claim and run everything that is due."""
        due = (Task.status == "active", Task.next_run <= now())
        async with self.db.read() as s:
            ids = list(
                await s.scalars(
                    select(Task.id)
                    .where(*due, Task.lease_until < now())
                    .order_by(Task.next_run)
                    .limit(BATCH)
                )
            )
        claimed = []
        for task_id in ids:
            async with self.db.write() as s:
                won = await s.execute(
                    update(Task)
                    .where(Task.id == task_id, *due, Task.lease_until < now())
                    .values(lease_until=now() + LEASE)
                )
                if won.rowcount == 1:
                    claimed.append(await s.get(Task, task_id))
        await asyncio.gather(*(self._run(task) for task in claimed))

    async def _run(self, task: Task):
        try:
            run = await self.services.runs.start(
                task.user_id,
                task.conversation_id,
                text=task.prompt,
                run_key=f"task:{task.id}:{int(task.next_run)}",
                background=True,
            )
        except RunError as exc:
            if exc.status == 409:  # the user is chatting there right now
                await self._save(task, lease_until=now() + 60)
            elif exc.status == 429:  # today's tokens are used up
                await self._save(task, lease_until=now() + 3600)
            else:
                await self._save(task, status="paused")
            return
        await asyncio.wait([run.task])
        if run.error:
            failures = task.failures + 1
            limit = MAX_FAILURES * (MAX_MISSED if task.every_minutes else 1)
            if failures >= limit:
                await self._save(task, failures=failures, status="paused")
            elif failures % MAX_FAILURES == 0:  # give up until the next occurrence
                await self._save(
                    task, failures=failures, next_run=_next(task), lease_until=0
                )
            else:
                # next_run stays, so a retry counts as the same occurrence.
                await self._save(task, failures=failures, lease_until=now() + RETRY)
        elif not task.every_minutes:
            await self._save(task, status="done", last_run=now(), lease_until=0)
        else:
            await self._save(
                task,
                next_run=_next(task),
                last_run=now(),
                failures=0,
                lease_until=0,
            )

    async def _save(self, task: Task, **values):
        async with self.db.write() as s:
            # Leaves alone anything the user paused or rescheduled meanwhile.
            await s.execute(
                update(Task)
                .where(
                    Task.id == task.id,
                    Task.status == "active",
                    Task.next_run == task.next_run,
                )
                .values(**values)
            )
