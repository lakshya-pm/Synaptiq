"""Shared rules for the queue of leads: claiming, retrying, stopping."""
import datetime as dt

from sqlalchemy import and_, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.db import SessionLocal
from app.models import Campaign, Enrollment, Lead, Message, utcnow

LOCK = dt.timedelta(minutes=10)
MAX_ATTEMPTS = 6


async def claim(status: str, campaign_statuses: tuple[str, ...], limit: int) -> list[int]:
    """Take due leads for this worker. The conditional update means two workers never get the same one."""
    now = utcnow()
    free = or_(Enrollment.locked_until.is_(None), Enrollment.locked_until < now)
    async with SessionLocal() as db:
        ids = (await db.scalars(
            select(Enrollment.id).join(Campaign, Campaign.id == Enrollment.campaign_id)
            .where(Enrollment.status == status, Enrollment.run_at <= now, free,
                   Campaign.status.in_(campaign_statuses), Campaign.plan.is_not(None))
            .order_by(Enrollment.run_at, Enrollment.id).limit(limit))).all()
        claimed = []
        for id_ in ids:
            got = await db.execute(update(Enrollment).where(Enrollment.id == id_, Enrollment.status == status, free)
                                   .values(locked_until=now + LOCK))
            await db.commit()
            if got.rowcount:
                claimed.append(id_)
        return claimed


async def release(enrollment_id: int) -> None:
    async with SessionLocal() as db:
        await db.execute(update(Enrollment).where(Enrollment.id == enrollment_id).values(locked_until=None))
        await db.commit()


async def move(db: AsyncSession, row: Enrollment, before: str, after: str, **values) -> bool:
    """Change a lead's status only if nothing else (a reply, an unsubscribe) changed it first."""
    done = await db.execute(update(Enrollment).where(Enrollment.id == row.id, Enrollment.status == before)
                            .values(status=after, **values))
    return bool(done.rowcount)


def backoff(attempts: int) -> dt.datetime:
    return utcnow() + dt.timedelta(minutes=min(2 ** attempts, 60))


async def stop_lead(db: AsyncSession, lead: Lead, campaign: Campaign | None, status: str, note: str,
                    outcome: str = "") -> None:
    """End this lead's sequences and note why. The caller commits.

    `campaign` is where it happened: its result is updated even if the sequence had already finished. Other
    campaigns only lose what was still to be sent, and a simulation never touches real campaigns.
    """
    here = and_(Enrollment.campaign_id == (campaign.id if campaign else 0),
                Enrollment.status.in_(("preparing", "ready", "active", "completed", "replied")))
    if campaign is None or not campaign.simulated:
        here = or_(here, Enrollment.status.in_(("preparing", "ready", "active")))
    ids = (await db.scalars(select(Enrollment.id).where(Enrollment.lead_id == lead.id, here))).all()
    values = {"status": status, "note": note[:500]} | ({"outcome": outcome} if outcome else {})
    await db.execute(update(Enrollment).where(Enrollment.id.in_(ids)).values(**values))
    await db.execute(update(Message).where(Message.enrollment_id.in_(ids), Message.kind == "sequence",
                                           Message.status.in_(("draft", "approved"))).values(status="rejected"))
