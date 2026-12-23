import datetime as dt

from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Campaign, Event, Lead, Suppression, Usage


def log(db: AsyncSession, campaign: Campaign, type_: str, text: str, lead: Lead | None = None) -> None:
    db.add(Event(workspace_id=campaign.workspace_id, campaign_id=campaign.id, lead_id=lead.id if lead else None,
                 type=type_, text=text[:500]))


async def suppress(db: AsyncSession, lead: Lead, reason: str) -> None:
    """Never email this address again."""
    lead.status = reason
    await suppress_email(db, lead.workspace_id, lead.email, reason)


async def suppress_email(db: AsyncSession, workspace_id: int, email: str, reason: str) -> None:
    exists = await db.scalar(
        select(Suppression.id).where(Suppression.workspace_id == workspace_id, Suppression.email == email)
    )
    if not exists:
        db.add(Suppression(workspace_id=workspace_id, email=email, reason=reason))


async def use_quota(db: AsyncSession, workspace_id: int, kind: str, limit: int) -> bool:
    """Count one use of a shared provider. False once today's limit is reached. Commits."""
    day = dt.datetime.now(dt.UTC).date().isoformat()
    match = (Usage.workspace_id == workspace_id, Usage.day == day, Usage.kind == kind)
    bump = update(Usage).where(*match, Usage.count < limit).values(count=Usage.count + 1)
    if (await db.execute(bump)).rowcount:
        await db.commit()
        return True
    if await db.scalar(select(Usage.count).where(*match)) is not None:
        return False
    try:
        async with db.begin_nested():
            db.add(Usage(workspace_id=workspace_id, day=day, kind=kind, count=1))
    except IntegrityError:  # another request created today's row first
        ok = bool((await db.execute(bump)).rowcount)
        await db.commit()
        return ok
    await db.commit()
    return limit > 0
