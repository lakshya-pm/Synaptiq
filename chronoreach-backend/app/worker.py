"""The background loop: prepares leads, sends what is due, reads inboxes.

It runs inside the web process by default. To run it separately, set RUN_WORKER=false on the web service
and start `python -m app.worker`.
"""
import asyncio
import datetime as dt
import logging
import time
from collections.abc import Awaitable, Callable

from sqlalchemy import delete, select

from app.agent import prepare, queue, replies, send, simulate
from app.config import get_settings
from app.db import SessionLocal
from app.models import ResetToken, User, UserSession, Workspace, utcnow

logger = logging.getLogger("synaptiq.worker")
last_tick: dt.datetime | None = None


async def _each(ids: list[int], job: Callable[[int], Awaitable[None]], at_once: int = 4) -> None:
    gate = asyncio.Semaphore(at_once)

    async def one(id_: int) -> None:
        async with gate:
            await job(id_)

    await asyncio.gather(*(one(i) for i in ids))


async def prepare_tick() -> None:
    await prepare.plan_campaigns()
    await _each(await queue.claim("preparing", ("preparing",), 8), prepare.prepare_lead)
    await prepare.finish_preparing()


async def send_tick() -> None:
    global last_tick
    await _each(await queue.claim("active", ("running",), 25), send.send_next)
    await send.send_replies()
    await simulate.deliver_answers()
    await send.finish_campaigns()
    last_tick = utcnow()


async def clean_up() -> None:
    async with SessionLocal() as db:
        await db.execute(delete(UserSession).where(UserSession.expires_at < utcnow()))
        await db.execute(delete(ResetToken).where(ResetToken.expires_at < utcnow()))
        old = select(Workspace.id).where(Workspace.is_demo, Workspace.created_at < utcnow() - dt.timedelta(days=1))
        await db.execute(delete(User).where(User.workspace_id.in_(old)))
        await db.execute(delete(Workspace).where(Workspace.id.in_(old)))
        await db.commit()


async def _every(seconds: float, job: Callable[[], Awaitable[object]]) -> None:
    while True:
        started = time.monotonic()
        try:
            await job()
        except asyncio.CancelledError:
            raise
        except Exception:
            logger.exception("%s failed", job.__name__)
        await asyncio.sleep(max(0.2, seconds - (time.monotonic() - started)))


async def run() -> None:
    s = get_settings()
    logger.info("worker started")
    async with asyncio.TaskGroup() as group:
        # Writing is slow and sending is not, so they never wait for each other
        group.create_task(_every(s.worker_interval_seconds, prepare_tick))
        group.create_task(_every(s.worker_interval_seconds, send_tick))
        group.create_task(_every(s.inbox_poll_seconds, replies.poll_all))
        group.create_task(_every(3600, clean_up))


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    asyncio.run(run())
