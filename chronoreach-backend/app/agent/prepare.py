"""Before the approval: plan the campaign, then research, judge and write to every lead."""
import logging

from sqlalchemy import delete, func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.agent import queue
from app.config import get_settings
from app.db import SessionLocal
from app.models import Campaign, Enrollment, Lead, Message, Workspace, utcnow
from app.security import new_token
from app.services import writer
from app.services.events import log

logger = logging.getLogger("synaptiq.agent")


async def plan_campaigns() -> None:
    async with SessionLocal() as db:
        waiting = (await db.scalars(select(Campaign).where(
            Campaign.status == "preparing", Campaign.plan.is_(None)).order_by(Campaign.id).limit(5))).all()
        for campaign in waiting:
            ws = await db.get(Workspace, campaign.workspace_id)
            sample = (await db.scalars(select(Lead).join(Enrollment, Enrollment.lead_id == Lead.id)
                                       .where(Enrollment.campaign_id == campaign.id).limit(15))).all()
            name, plan = await writer.make_plan(db, ws, campaign, list(sample))
            campaign.plan = plan
            if name:
                campaign.name = name
            days = [f"{p['wait_hours'] / 24:g}" for p in plan[1:]]
            log(db, campaign, "planned", f"Planned {len(plan)} email{'s' if len(plan) > 1 else ''}"
                + (f", with waits of {', then '.join(days)} days. They stop as soon as someone replies." if days
                   else " per lead."))
            await db.commit()


async def prepare_lead(enrollment_id: int) -> None:
    try:
        async with SessionLocal() as db:
            row = await db.get(Enrollment, enrollment_id)
            campaign = await db.get(Campaign, row.campaign_id)
            ws = await db.get(Workspace, row.workspace_id)
            lead = await db.get(Lead, row.lead_id)
            if await writer.research(db, ws, lead):
                log(db, campaign, "researched", f"Found news about {lead.company}: {lead.insight}", lead)
            await db.commit()
            version = (campaign.guidance, str(campaign.plan))
            work, source = await writer.work_on_lead(db, ws, campaign, lead)

            await db.refresh(campaign)
            if version != (campaign.guidance, str(campaign.plan)):
                return  # the customer changed the instructions meanwhile: it is still queued, so write it again
            low = work.fit == "low"
            if not await queue.move(db, row, "preparing", "skipped" if low else "ready", fit=work.fit,
                                    fit_reason=work.fit_reason[:500], step=0, attempts=0,
                                    note="Not a good fit" if low else ""):
                await db.rollback()
                return
            await db.execute(delete(Message).where(Message.enrollment_id == row.id, Message.kind == "sequence"))
            first = " ".join(work.emails[0].subject.split())[:290]
            for i, email in enumerate(work.emails):
                db.add(Message(workspace_id=ws.id, campaign_id=campaign.id, enrollment_id=row.id, lead_id=lead.id,
                               step=i, source=source, token=new_token(), body=email.body.strip(),
                               # follow-ups stay in the same conversation
                               subject=first if i == 0 else f"Re: {first}"))
            if low:
                log(db, campaign, "skipped", f"Suggest leaving out {lead.name}: {work.fit_reason}", lead)
            else:
                log(db, campaign, "written", f"Wrote {len(work.emails)} email{'s' if len(work.emails) > 1 else ''} for "
                    f"{lead.name}{f' at {lead.company}' if lead.company else ''}", lead)
            await db.commit()
    except Exception:
        logger.exception("preparing enrollment %s failed", enrollment_id)
        async with SessionLocal() as db:
            row = await db.get(Enrollment, enrollment_id)
            if row:
                row.attempts += 1
                row.run_at = queue.backoff(row.attempts)
                if row.attempts >= 3:
                    row.status, row.note = "failed", "The agent could not prepare this lead"
                await db.commit()
    finally:
        await queue.release(enrollment_id)


async def finish_preparing() -> None:
    async with SessionLocal() as db:
        busy = select(Enrollment.id).where(Enrollment.campaign_id == Campaign.id, Enrollment.status == "preparing")
        for campaign in (await db.scalars(select(Campaign).where(
                Campaign.status == "preparing", Campaign.plan.is_not(None), ~busy.exists()))).all():
            ready = await db.scalar(select(func.count(Enrollment.id)).where(
                Enrollment.campaign_id == campaign.id, Enrollment.status == "ready"))
            everything = f"Everything is ready for {ready} lead{'' if ready == 1 else 's'}."
            if not campaign.autopilot:
                log(db, campaign, "ready", f"{everything} Nothing is sent until you approve.")
                campaign.status = "review"
                continue
            mode = campaign.autopilot
            # Claims the campaign, so switching autopilot off at this very moment either wins or is told it is too late
            if not (await db.execute(update(Campaign).where(
                    Campaign.id == campaign.id, Campaign.status == "preparing", Campaign.autopilot == mode)
                    .values(autopilot=""))).rowcount:
                continue
            if problem := await _take_off(db, campaign, live=mode == "live"):
                log(db, campaign, "needs_you", f"Autopilot stopped before sending anything: {problem} "
                    "Please look at it and approve.")
                campaign.status = "review"
        await db.commit()


def missing_for_live(ws: Workspace) -> list[str]:
    checks = [(not ws.is_demo, "an account of your own, because the demo only simulates"),
              (get_settings().outbound_enabled, "sending switched on for this server"),
              (ws.mailbox_connected, "your mailbox"), (ws.postal_address, "your business's postal address"),
              (ws.sender_name and ws.company_name, "your name and company")]
    return [what for ok, what in checks if not ok]


async def _take_off(db: AsyncSession, campaign: Campaign, live: bool) -> str:
    """Start a campaign that is on autopilot. Returns why not, if a person has to look first.

    Nobody reads these emails before they go out, so code checks each one. A lead whose emails do not pass is left out.
    """
    ws = await db.get(Workspace, campaign.workspace_id)
    if live and (missing := missing_for_live(ws)):
        return f"I still need {'; '.join(missing)}."
    ready = (await db.execute(select(Enrollment, Lead).join(Lead, Lead.id == Enrollment.lead_id).where(
        Enrollment.campaign_id == campaign.id, Enrollment.status == "ready"))).all()
    if not ready:
        return "nobody in the file is left to write to."
    held = []
    for row, lead in ready:
        emails = (await db.scalars(select(Message).where(
            Message.enrollment_id == row.id, Message.kind == "sequence"))).all()
        problem = writer.problem_with(ws, campaign, lead, emails)
        if live and any(m.source == "template" for m in emails):
            problem = "The AI did not write these emails, so they are only a template"
        if problem:
            held.append((row, lead, problem))
    if len(held) == len(ready):
        return f"none of the emails passed my checks. {held[0][2]}."
    for row, lead, problem in held:
        row.status, row.note = "skipped", f"Held back by autopilot: {problem}"
        log(db, campaign, "skipped", f"Held back {lead.name}: {problem}.", lead)
    await db.flush()
    campaign.simulated = not live
    await approve(db, campaign, auto_reply=True, by_autopilot=True)
    return ""


async def approve(db: AsyncSession, campaign: Campaign, auto_reply: bool, by_autopilot: bool = False) -> None:
    now = utcnow()
    rows = (await db.scalars(select(Enrollment).where(
        Enrollment.campaign_id == campaign.id, Enrollment.status == "ready"))).all()
    for row in rows:
        row.status, row.run_at = "active", now
    ids = [r.id for r in rows]
    for msg in await db.scalars(select(Message).where(
            Message.campaign_id == campaign.id, Message.kind == "sequence", Message.status == "draft")):
        if msg.enrollment_id in ids:
            msg.status = "approved"
    campaign.status, campaign.started_at, campaign.auto_reply = "running", now, auto_reply
    log(db, campaign, "approved", f"{'Autopilot is on' if by_autopilot else 'Approved by you'}. "
        f"Starting with {len(rows)} lead{'' if len(rows) == 1 else 's'}"
        + (" (simulation: no real email is sent)." if campaign.simulated else "."))
