"""Before the approval: design the workflow, then research, judge and write to every lead."""
import logging
from collections.abc import Collection

from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.agent import queue
from app.config import get_settings
from app.db import SessionLocal
from app.models import Campaign, Enrollment, Lead, Message, Workspace, utcnow
from app.security import new_token
from app.services import workflow as flow
from app.services import writer
from app.services.events import log
from app.services.writer import LeadWork

logger = logging.getLogger("synaptiq.agent")


async def design_campaigns() -> None:
    async with SessionLocal() as db:
        waiting = (await db.scalars(select(Campaign).where(
            Campaign.status == "preparing", Campaign.workflow.is_(None)).order_by(Campaign.id).limit(5))).all()
        for campaign in waiting:
            ws = await db.get(Workspace, campaign.workspace_id)
            sample = (await db.scalars(select(Lead).join(Enrollment, Enrollment.lead_id == Lead.id)
                                       .where(Enrollment.campaign_id == campaign.id).limit(25))).all()
            name, why, steps = await writer.design_workflow(db, ws, campaign, list(sample))
            campaign.workflow = steps
            if name:
                campaign.name = name
            most = flow.longest(steps)
            checks = sum(s["type"] == "check" for s in steps)
            log(db, campaign, "planned", f"Designed the workflow: up to {most['emails']} email"
                f"{'' if most['emails'] == 1 else 's'} each"
                + (f" over {most['days']} days" if most["days"] else "")
                + (f", with {checks} decision{'' if checks == 1 else 's'} on the way" if checks else "")
                + f". It stops for anyone who replies.{f' {why}' if why else ''}")
            await db.commit()


async def _emails(db: AsyncSession, row: Enrollment) -> dict[str | None, Message]:
    return {m.node: m for m in await db.scalars(select(Message).where(
        Message.enrollment_id == row.id, Message.kind == "sequence"))}


def _here(campaign: Campaign, row: Enrollment) -> str:
    return row.path[-1] if row.path else campaign.workflow[0]["id"]


async def queue_writing(db: AsyncSession, campaign: Campaign, rewrite: Collection[int] = ()) -> int:
    """After a change: throw away unsent emails that no longer match, and queue the leads that need new ones.

    `rewrite` are the leads whose emails must be written again in any case. Emails for steps that did not change are
    kept, including the ones a person has edited. Returns how many leads have something to be written.
    """
    purposes = {s["id"]: s["purpose"] for s in flow.emails(campaign.workflow)}
    rows = (await db.execute(select(Enrollment, Lead).join(Lead, Lead.id == Enrollment.lead_id).where(
        Enrollment.campaign_id == campaign.id, Enrollment.status.in_(("ready", "skipped", "active"))))).all()
    count = 0
    for row, lead in rows:
        emails = await _emails(db, row)
        needed = {s["id"] for s in flow.emails(flow.ahead(campaign.workflow, _here(campaign, row), lead, row.fit))}
        for node, msg in list(emails.items()):
            unsent = msg.status in ("draft", "approved", "rejected")
            if unsent and (row.id in rewrite or msg.purpose != purposes.get(node)):
                await db.delete(emails.pop(node))
            elif msg.status == "rejected" and node in needed:  # its branch is open again
                msg.status = "approved" if row.status == "active" else "draft"
        missing = not needed <= set(emails)
        row.write_at, row.attempts = utcnow() if missing else None, 0
        count += missing
    return count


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
            version, status, steps = (campaign.guidance, str(campaign.workflow)), row.status, campaign.workflow
            have = await _emails(db, row)
            here = _here(campaign, row)
            missing = [s for s in flow.emails(flow.ahead(steps, here, lead, row.fit)) if s["id"] not in have]
            work, source = LeadWork(fit="medium", fit_reason="", emails=[]), ""
            if missing:
                work, source = await writer.work_on_lead(db, ws, campaign, lead, missing, list(have.values()))

            await db.refresh(campaign)
            if version != (campaign.guidance, str(campaign.workflow)):
                return  # the customer changed the instructions meanwhile: it is still queued, so write it again
            first_time = status == "preparing"
            # Now that the fit is known, some branches may be out of reach
            coming = flow.ahead(steps, here, lead, work.fit if first_time else row.fit)
            wanted = {s["id"] for s in coming}
            values, after = {}, status
            if first_time:  # judged once. After that, who is in or out is up to the customer
                note = "Not a good fit" if work.fit == "low" else "" if any(
                    s["type"] in ("email", "person") for s in coming) else "The workflow has no email for them"
                values = {"fit": work.fit if missing else "", "fit_reason": work.fit_reason[:500], "note": note}
                after = "skipped" if note else "ready"
            if not await queue.move(db, row, status, after, **values, attempts=0, write_at=None):
                await db.rollback()
                return
            count, before = 0, flow.emails_before(steps)
            subjects = {node: m.subject for node, m in have.items()}
            for step, email in zip(missing, work.emails, strict=True):
                if step["id"] not in wanted:
                    continue
                count += 1
                subject = " ".join(email.subject.split())[:290]
                if before[step["id"]]:  # follow-ups stay in the same conversation
                    first = next((s for node, s in subjects.items() if not before.get(node or "", 1)), subject)
                    subject = f"Re: {first.removeprefix('Re: ')}"
                subjects[step["id"]] = subject
                db.add(Message(workspace_id=ws.id, campaign_id=campaign.id, enrollment_id=row.id, lead_id=lead.id,
                               node=step["id"], purpose=step["purpose"], source=source, token=new_token(),
                               subject=subject, body=email.body.strip(),
                               status="approved" if status == "active" else "draft"))
            if first_time and after == "skipped":
                log(db, campaign, "skipped", f"Suggest leaving out {lead.name}: {work.fit_reason or note}", lead)
            elif count:
                log(db, campaign, "written", f"Wrote {count} email{'' if count == 1 else 's'} for "
                    f"{lead.name}{f' at {lead.company}' if lead.company else ''}", lead)
            await db.commit()
    except Exception:
        logger.exception("preparing enrollment %s failed", enrollment_id)
        async with SessionLocal() as db:
            row = await db.get(Enrollment, enrollment_id)
            if row:
                row.attempts += 1
                row.write_at = queue.backoff(row.attempts)
                if row.attempts >= 3:
                    row.status, row.note, row.write_at = "failed", "The agent could not prepare this lead", None
                await db.commit()
    finally:
        await queue.release(enrollment_id)


async def finish_preparing() -> None:
    async with SessionLocal() as db:
        busy = select(Enrollment.id).where(Enrollment.campaign_id == Campaign.id, Enrollment.write_at.is_not(None))
        for campaign in (await db.scalars(select(Campaign).where(
                Campaign.status == "preparing", Campaign.workflow.is_not(None), ~busy.exists()))).all():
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
