"""After the approval: send each lead their next email at the right time.

An email is saved as "sending" before it leaves. If the process dies in between, it is reported to the customer
instead of being sent twice.
"""
import datetime as dt
import logging

from sqlalchemy import and_, func, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.agent import queue, simulate, timing
from app.config import get_settings
from app.db import SessionLocal
from app.models import Campaign, Enrollment, Lead, Message, Workspace, utcnow
from app.services import outbox
from app.services import workflow as flow
from app.services.events import log, suppress
from app.services.mailbox import MailError

logger = logging.getLogger("synaptiq.agent")
INTERRUPTED = "Synaptiq restarted while sending this email, so it may or may not have arrived. It was not sent again."


class Wait(Exception):
    def __init__(self, until: dt.datetime):
        self.until = until


async def send_next(enrollment_id: int) -> None:
    try:
        async with SessionLocal() as db:
            row = await db.get(Enrollment, enrollment_id)
            try:
                await _step(db, row)
            except Wait as wait:
                row.run_at = wait.until
                await db.commit()
    except Exception as exc:  # a bug or an outage must not lose the lead or stop the others
        logger.exception("sending for enrollment %s failed", enrollment_id)
        async with SessionLocal() as db:
            row = await db.get(Enrollment, enrollment_id)
            if row:
                row.attempts += 1
                row.run_at = queue.backoff(row.attempts)
                await db.commit()
                if row.attempts >= queue.MAX_ATTEMPTS:
                    await queue.move(db, row, "active", "failed", note=f"Unexpected problem ({type(exc).__name__})")
                    await db.commit()
    finally:
        await queue.release(enrollment_id)


async def _stop(db: AsyncSession, row: Enrollment, note: str) -> None:
    await queue.move(db, row, "active", "failed", note=note[:500])
    await db.commit()


async def _step(db: AsyncSession, row: Enrollment) -> None:
    campaign = await db.get(Campaign, row.campaign_id)
    ws = await db.get(Workspace, row.workspace_id)
    lead = await db.get(Lead, row.lead_id)
    if campaign.status != "running" or row.status != "active":
        return
    if await outbox.is_suppressed(db, lead):
        await queue.stop_lead(db, lead, campaign, "stopped", "This person must not be emailed")
        await db.commit()
        return

    steps = campaign.workflow
    if not row.path:
        await enter(db, campaign, row, lead, steps[0]["id"])
        await db.commit()
    elif (here := flow.find(steps, row.path[-1])) and here["type"] == "wait":  # it is due, so the wait is over
        await enter(db, campaign, row, lead, here["next"])
        await db.commit()
    await db.refresh(row)
    if row.status != "active" or row.run_at > utcnow():
        return
    step = flow.find(steps, row.path[-1])
    if not step or step["type"] != "email":
        await _stop(db, row, "The workflow changed, and this lead's step is no longer in it")
        return

    msg = await db.scalar(select(Message).where(
        Message.enrollment_id == row.id, Message.kind == "sequence", Message.node == step["id"]))
    if msg and msg.status == "sending":
        msg.status, msg.error = "failed", INTERRUPTED
        log(db, campaign, "problem", f"{lead.name}: {INTERRUPTED}", lead)
        await _stop(db, row, INTERRUPTED)
        return
    if msg and msg.status == "approved":
        before = await _sent(db, row)
        _join_conversation(msg, before)
        if not await _take_slot(db, ws, campaign, row, msg):
            return
        try:
            await outbox.deliver(db, ws, lead, msg, campaign)
        except MailError as exc:
            await _failed(db, ws, campaign, row, lead, msg, exc)
            return
        await simulate.after_send(db, campaign, row, msg, len(before))
        log(db, campaign, "sent", f"Sent email {len(before) + 1} to {lead.name}: “{msg.subject}”", lead)
    elif not msg or msg.status != "sent":  # "sent" means we stopped right after sending: just move on
        await _stop(db, row, (msg.error if msg else "") or "There was no approved email to send")
        return

    # Someone may have paused and changed the workflow while this email was going out
    await db.refresh(campaign)
    step = flow.find(campaign.workflow, step["id"]) or step
    await enter(db, campaign, row, lead, step["next"])
    await db.commit()


async def _sent(db: AsyncSession, row: Enrollment) -> list[Message]:
    return list(await db.scalars(select(Message).where(
        Message.enrollment_id == row.id, Message.kind == "sequence", Message.status == "sent")
        .order_by(Message.sent_at, Message.id)))


def _join_conversation(msg: Message, before: list[Message]) -> None:
    """A follow-up answers the email before it. Which one that is depends on the path the lead took."""
    msg.in_reply_to = before[-1].message_id if before else None
    if msg.subject.startswith("Re: "):
        first = before[0].subject if before else msg.subject
        msg.subject = ("Re: " if before else "") + first.removeprefix("Re: ")


async def enter(db: AsyncSession, campaign: Campaign, row: Enrollment, lead: Lead, to: str) -> None:
    """Move a lead to a step, unless a reply arrived meanwhile. Answers any checks on the way. The caller commits."""
    before = await _sent(db, row)
    path = flow.walk(campaign.workflow, to, lead, row.fit, opened=bool(before and before[-1].open_count))
    step = flow.find(campaign.workflow, path[-1])
    values = {"attempts": 0, "note": "", "path": [*row.path, *path], "run_at": utcnow()}
    if step and step["type"] == "wait":
        values["run_at"] += waiting_time(campaign, step["hours"])
    if not step:
        await queue.move(db, row, "active", "completed", **values)
    elif step["type"] == "person":
        task = step["purpose"] or "Please take over from here"
        if await queue.move(db, row, "active", "handed", **{**values, "note": task}):
            log(db, campaign, "needs_you", f"Your turn with {lead.name}: {task}", lead)
    else:
        await queue.move(db, row, "active", "active", **values)
    if len(path) > 1 or not step or step["type"] == "person":  # emails on the other branches will not be needed
        keep = [s["id"] for s in flow.emails(flow.ahead(campaign.workflow, path[-1], lead, row.fit))]
        await db.execute(update(Message).where(
            Message.enrollment_id == row.id, Message.kind == "sequence", Message.status == "approved",
            Message.node.not_in(keep)).values(status="rejected"))


def waiting_time(campaign: Campaign, hours: float) -> dt.timedelta:
    return dt.timedelta(seconds=hours / 24 * get_settings().simulated_day_seconds) if campaign.simulated \
        else dt.timedelta(hours=hours)


async def _take_slot(db: AsyncSession, ws: Workspace, campaign: Campaign, row: Enrollment, msg: Message) -> bool:
    """Check hours, pace and the daily limit, then mark the message as sending. Raises Wait when it is not time."""
    now = utcnow()
    if not campaign.simulated:
        opens = timing.next_window(ws, now)
        if opens > now:
            raise Wait(opens)
        # This no-op update locks the workspace row, so parallel workers cannot both take the last slot of the day
        await db.execute(update(Workspace).where(Workspace.id == ws.id).values(next_send_at=Workspace.next_send_at))
        await db.refresh(ws)
        now = utcnow()  # waiting for the lock takes time, and the email before this one may have gone out meanwhile
        if ws.next_send_at and ws.next_send_at > now:
            raise Wait(ws.next_send_at)
        used, oldest = (await db.execute(
            select(func.count(Message.id), func.min(Message.sent_at))
            .join(Campaign, Campaign.id == Message.campaign_id)
            .where(Message.workspace_id == ws.id, Message.kind == "sequence", Campaign.simulated.is_(False),
                   or_(Message.status == "sending", and_(Message.status == "sent",
                                                         Message.sent_at > now - dt.timedelta(days=1)))))).one()
        if used >= ws.daily_send_limit:
            raise Wait((oldest or now) + dt.timedelta(days=1, minutes=1))
        ws.next_send_at = now + timing.send_gap(ws)
    taken = await db.execute(update(Message).where(Message.id == msg.id, Message.status == "approved")
                             .values(status="sending"))
    live = (await db.execute(select(Enrollment.status, Campaign.status).join(
        Campaign, Campaign.id == Enrollment.campaign_id).where(Enrollment.id == row.id))).one()
    if not taken.rowcount or tuple(live) != ("active", "running"):
        await db.rollback()  # someone replied, unsubscribed or paused in the last moment
        return False
    await db.commit()
    await db.refresh(msg)
    return True


async def _failed(db: AsyncSession, ws: Workspace, campaign: Campaign, row: Enrollment, lead: Lead, msg: Message,
                  exc: MailError) -> None:
    msg.error = str(exc)[:500]
    if exc.kind in ("recipient", "uncertain"):
        msg.status = "failed"
        log(db, campaign, "problem", f"Could not email {lead.name}. {exc}", lead)
        if exc.kind == "recipient":
            await suppress(db, lead, "bounced")
        await _stop(db, row, str(exc))
        return
    msg.status = "approved"
    if exc.kind == "mailbox":  # every other email would fail the same way
        await pause(db, ws, campaign, str(exc))
        return
    row.attempts += 1
    row.note, row.run_at = str(exc)[:500], queue.backoff(row.attempts)
    if row.attempts >= queue.MAX_ATTEMPTS:
        msg.status = "failed"
        log(db, campaign, "problem", f"Gave up on {lead.name}. {exc}", lead)
        await _stop(db, row, str(exc))
    await db.commit()


async def pause(db: AsyncSession, ws: Workspace, campaign: Campaign, reason: str) -> None:
    ws.mailbox_error = reason[:500]
    if campaign.status == "running":
        campaign.status, campaign.pause_reason = "paused", reason[:500]
        log(db, campaign, "paused", f"Paused: {reason}")
    await db.commit()


async def send_replies() -> None:
    """Answers that the agent was sure of, or that a person approved."""
    async with SessionLocal() as db:
        stuck = select(Message.id).where(Message.kind == "reply", Message.status == "sending",
                                         Message.not_before < utcnow() - dt.timedelta(minutes=15))
        await db.execute(update(Message).where(Message.id.in_(stuck)).values(status="failed", error=INTERRUPTED))
        await db.commit()
        due = (await db.scalars(select(Message).where(
            Message.kind == "reply", Message.status == "approved", Message.not_before <= utcnow())
            .order_by(Message.id).limit(20))).all()
        for msg in due:
            campaign = await db.get(Campaign, msg.campaign_id, populate_existing=True)
            ws = await db.get(Workspace, msg.workspace_id, populate_existing=True)
            lead = await db.get(Lead, msg.lead_id, populate_existing=True)
            taken = await db.execute(update(Message).where(Message.id == msg.id, Message.status == "approved")
                                     .values(status="sending", not_before=utcnow()))
            await db.commit()
            if not taken.rowcount:
                continue
            await db.refresh(msg)
            if await outbox.is_suppressed(db, lead):
                msg.status, msg.error = "rejected", "This person must not be emailed."
                await db.commit()
                continue
            try:
                await outbox.deliver(db, ws, lead, msg, campaign)
                log(db, campaign, "answered", f"Answered {lead.name}", lead)
            except MailError as exc:
                msg.attempts += 1
                msg.error = str(exc)[:500]
                retry = exc.kind == "temporary" and msg.attempts < queue.MAX_ATTEMPTS
                msg.status, msg.not_before = "approved" if retry else "failed", queue.backoff(msg.attempts)
                if not retry:
                    log(db, campaign, "problem", f"Could not answer {lead.name}. {exc}", lead)
                if exc.kind == "mailbox":
                    await pause(db, ws, campaign, str(exc))
            await db.commit()


async def finish_campaigns() -> None:
    async with SessionLocal() as db:
        still_open = select(Enrollment.id).where(Enrollment.campaign_id == Campaign.id, Enrollment.status == "active")
        coming = select(Message.id).where(Message.campaign_id == Campaign.id, or_(
            Message.sim_reply_at.is_not(None),
            and_(Message.kind == "reply", Message.status.in_(("approved", "sending")))))
        for campaign in (await db.scalars(select(Campaign).where(
                Campaign.status == "running", ~still_open.exists(), ~coming.exists()))).all():
            campaign.status, campaign.completed_at = "completed", utcnow()
            log(db, campaign, "completed", "Finished. I will keep watching for late replies."
                if not campaign.simulated else "Finished. This was a simulation, so no real email was sent.")
        await db.commit()
