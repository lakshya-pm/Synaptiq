from typing import Annotated, Literal

from fastapi import APIRouter, File, Form, HTTPException, Query, UploadFile
from pydantic import BaseModel, Field
from sqlalchemy import case, delete, distinct, func, select, update

from app.agent import prepare
from app.api.shapes import lead_out, message_out
from app.config import get_settings
from app.deps import CurrentWorkspace, Db, owned
from app.models import Campaign, Enrollment, Event, Lead, Message, Suppression, utcnow
from app.services import lead_import, writer
from app.services.events import log

router = APIRouter(prefix="/api/campaigns", tags=["campaigns"])
MAX_OPEN_CAMPAIGNS = 10


class Approval(BaseModel):
    live: bool = False
    auto_reply: bool = True


class Request(BaseModel):
    text: str = Field(min_length=2, max_length=1000)


async def stats(db, campaign_ids: list[int]) -> dict[int, dict]:
    result = {i: {"leads": 0, "preparing": 0, "ready": 0, "skipped": 0, "active": 0, "failed": 0, "contacted": 0,
                  "sent": 0, "opened": 0, "replied": 0, "interested": 0, "unsubscribed": 0, "needs_you": 0}
              for i in campaign_ids}
    rows = await db.execute(select(Enrollment.campaign_id, Enrollment.status, Enrollment.outcome, func.count())
                            .where(Enrollment.campaign_id.in_(campaign_ids))
                            .group_by(Enrollment.campaign_id, Enrollment.status, Enrollment.outcome))
    for id_, status, outcome, count in rows:
        r = result[id_]
        r["leads"] += count
        if status in ("preparing", "ready", "skipped", "active", "failed"):
            r[status] += count
        if outcome:
            r["replied"] += count
        if outcome == "interested":
            r["interested"] += count
        if outcome == "unsubscribe":
            r["unsubscribed"] += count
    out = Message.kind == "sequence"
    rows = await db.execute(
        select(Message.campaign_id,
               func.count(case((out & (Message.status == "sent"), 1))),
               func.count(distinct(case((out & (Message.status == "sent"), Message.enrollment_id)))),
               func.count(distinct(case((out & (Message.open_count > 0), Message.enrollment_id)))),
               func.count(case(((Message.kind == "reply") & (Message.direction == "out")
                                & (Message.status == "draft"), 1))))
        .where(Message.campaign_id.in_(campaign_ids)).group_by(Message.campaign_id))
    for id_, sent, contacted, opened, needs in rows:
        result[id_] |= {"sent": sent, "contacted": contacted, "opened": opened, "needs_you": needs}
    return result


def _out(campaign: Campaign, numbers: dict) -> dict:
    shape = {k: getattr(campaign, k) for k in ("id", "name", "status", "pause_reason", "simulated", "brief", "guidance",
                                               "plan", "auto_reply", "autopilot", "created_at", "started_at",
                                               "completed_at")}
    return {**shape, "stats": numbers}


async def _one(db, campaign: Campaign) -> dict:
    return _out(campaign, (await stats(db, [campaign.id]))[campaign.id])


@router.get("")
async def list_campaigns(ws: CurrentWorkspace, db: Db) -> list[dict]:
    rows = (await db.scalars(select(Campaign).where(Campaign.workspace_id == ws.id)
                             .order_by(Campaign.id.desc()).limit(200))).all()
    numbers = await stats(db, [c.id for c in rows])
    return [_out(c, numbers[c.id]) for c in rows]


@router.post("", status_code=201)
async def create_campaign(
    ws: CurrentWorkspace, db: Db, file: Annotated[UploadFile, File()],
    brief: Annotated[str, Form(min_length=10, max_length=3000)],
    company_name: Annotated[str, Form(max_length=120)] = "",
    sender_name: Annotated[str, Form(max_length=120)] = "",
    autopilot: Annotated[Literal["", "practice", "live"], Form()] = "",
) -> dict:
    """The one thing a customer has to do: hand over a file and say what it is for."""
    ws.company_name = company_name.strip() or ws.company_name
    ws.sender_name = sender_name.strip() or ws.sender_name
    if not ws.company_name or not ws.sender_name:
        raise HTTPException(400, "Tell the agent your name and your company, so the emails can say who they are from.")
    if autopilot == "live" and (missing := prepare.missing_for_live(ws)):
        raise HTTPException(400, f"To send for real, the agent still needs {'; '.join(missing)}.")
    busy = await db.scalar(select(func.count(Campaign.id)).where(
        Campaign.workspace_id == ws.id, Campaign.status.in_(("preparing", "review"))))
    if busy >= MAX_OPEN_CAMPAIGNS:
        raise HTTPException(400, f"You have {busy} campaigns waiting. Approve or delete one first.")
    filename = file.filename or "the file"
    try:
        header, rows = lead_import.read_table(filename, await file.read(lead_import.MAX_BYTES + 1))
    except lead_import.ImportProblem as exc:
        raise HTTPException(400, str(exc)) from exc
    mapping = lead_import.guess_mapping(header, rows)
    if "email" not in mapping:
        raise HTTPException(400, f"I could not find a column with email addresses. I saw: {', '.join(header[:12])}.")
    found, invalid = lead_import.to_leads(header, rows, mapping)
    if not found:
        raise HTTPException(400, "None of the rows has a valid email address.")
    limit = get_settings().demo_max_leads if ws.is_demo else get_settings().max_leads
    cut = max(0, len(found) - limit)
    found = dict(list(found.items())[:limit])

    campaign = Campaign(workspace_id=ws.id, name=filename.rpartition(".")[0][:120] or "Campaign", brief=brief.strip(),
                        autopilot=autopilot)
    db.add(campaign)
    await db.flush()
    known = {x.email: x for x in await db.scalars(
        select(Lead).where(Lead.workspace_id == ws.id, Lead.email.in_(list(found))))}
    never = dict((await db.execute(select(Suppression.email, Suppression.reason).where(
        Suppression.workspace_id == ws.id, Suppression.email.in_(list(found))))).all())
    elsewhere = set(await db.scalars(
        select(Lead.email).join(Enrollment, Enrollment.lead_id == Lead.id)
        .join(Campaign, Campaign.id == Enrollment.campaign_id)
        .where(Lead.workspace_id == ws.id, Enrollment.status == "active", Campaign.simulated.is_(False))))
    blocked_domains = [d.lower() for d in ws.blocked_domains]
    reasons = {"unsubscribed": 0, "bounced": 0, "blocked": 0, "busy": 0}
    added = 0
    for email, values in found.items():
        lead = known.get(email)
        if lead is None:
            lead = Lead(workspace_id=ws.id, email=email, status=never.get(email, "active"), **values)
            db.add(lead)
        else:
            for key, value in values.items():  # fill in what is missing, never overwrite
                if value and not getattr(lead, key):
                    setattr(lead, key, value)
        domain = email.rpartition("@")[2]
        if lead.status != "active":
            reasons[lead.status] += 1
        elif any(domain == d or domain.endswith(f".{d}") for d in blocked_domains):
            reasons["blocked"] += 1
        elif email in elsewhere:
            reasons["busy"] += 1
        else:
            await db.flush()
            db.add(Enrollment(workspace_id=ws.id, campaign_id=campaign.id, lead_id=lead.id))
            added += 1
    if not added:
        raise HTTPException(400, "Everyone in this file has unsubscribed, bounced, is blocked, or is already in a "
                                 "running campaign.")
    used = ", ".join(f"{field.replace('_', ' ')} from “{header[i]}”" for field, i in mapping.items())
    log(db, campaign, "read", f"Read {len(rows)} rows from {filename}. I took {used}.")
    repeats = len(rows) - invalid - len(found) - cut
    left_out = [f"{n} {what}" for n, what in (
        (invalid, "without a valid email"), (repeats, "repeated"), (reasons["unsubscribed"], "unsubscribed"),
        (reasons["bounced"], "with an address that bounced before"), (reasons["blocked"], "on your blocklist"),
        (reasons["busy"], "already in a running campaign"), (cut, f"over the limit of {limit} per file")) if n > 0]
    log(db, campaign, "cleaned", f"{added} leads to work on."
        + (f" Left out: {', '.join(left_out)}." if left_out else " Nothing had to be left out."))
    if not get_settings().ai_enabled:
        log(db, campaign, "problem", "No AI is connected to this server, so I will write the emails from a template.")
    await db.commit()
    return await _one(db, campaign)


@router.get("/{campaign_id}")
async def get_campaign(campaign_id: int, ws: CurrentWorkspace, db: Db) -> dict:
    campaign = await owned(db, Campaign, campaign_id, ws)
    rows = await db.execute(select(Enrollment, Lead).join(Lead, Lead.id == Enrollment.lead_id)
                            .where(Enrollment.campaign_id == campaign.id).order_by(Enrollment.id))
    leads = [{"id": e.id, "lead_id": lead.id, "name": lead.name, "email": lead.email, "company": lead.company,
              "title": lead.title, "status": e.status, "step": e.step, "fit": e.fit, "fit_reason": e.fit_reason,
              "outcome": e.outcome, "note": e.note, "next_at": e.run_at if e.status == "active" else None}
             for e, lead in rows]
    return {**await _one(db, campaign), "leads": leads}


@router.get("/{campaign_id}/events")
async def events(campaign_id: int, ws: CurrentWorkspace, db: Db, after: int = Query(0, ge=0)) -> list[dict]:
    """The agent's diary, oldest first. Pass the last id you have to get only what is new."""
    campaign = await owned(db, Campaign, campaign_id, ws)
    rows = (await db.scalars(select(Event).where(Event.campaign_id == campaign.id, Event.id > after)
                             .order_by(Event.id.desc()).limit(300))).all()
    return [{"id": e.id, "type": e.type, "text": e.text, "lead_id": e.lead_id, "at": e.created_at}
            for e in reversed(rows)]


async def _enrollment(db, campaign: Campaign, enrollment_id: int) -> Enrollment:
    row = await db.scalar(select(Enrollment).where(
        Enrollment.id == enrollment_id, Enrollment.campaign_id == campaign.id))
    if not row:
        raise HTTPException(404, "Not found.")
    return row


@router.get("/{campaign_id}/leads/{enrollment_id}")
async def get_lead_work(campaign_id: int, enrollment_id: int, ws: CurrentWorkspace, db: Db) -> dict:
    row = await _enrollment(db, await owned(db, Campaign, campaign_id, ws), enrollment_id)
    messages = await db.scalars(select(Message).where(Message.enrollment_id == row.id).order_by(Message.id))
    return {"id": row.id, "status": row.status, "fit": row.fit, "fit_reason": row.fit_reason, "note": row.note,
            "outcome": row.outcome, "lead": lead_out(await db.get(Lead, row.lead_id)),
            "messages": [message_out(m) for m in messages if not (m.kind == "reply" and m.status == "rejected")]}


@router.post("/{campaign_id}/leads/{enrollment_id}/{action}")
async def change_lead(campaign_id: int, enrollment_id: int, action: Literal["include", "exclude"],
                      ws: CurrentWorkspace, db: Db) -> dict:
    campaign = await owned(db, Campaign, campaign_id, ws)
    row = await _enrollment(db, campaign, enrollment_id)
    if action == "include" and campaign.status == "review" and row.status == "skipped":
        row.status, row.note = "ready", ""
    elif action == "include" and campaign.status in ("running", "paused") and row.status == "skipped":
        # Including someone after the start is this lead's approval
        row.status, row.note, row.run_at = "active", "", utcnow()
        await db.execute(update(Message).where(
            Message.enrollment_id == row.id, Message.kind == "sequence", Message.status == "draft")
            .values(status="approved"))
    elif action == "exclude" and row.status == "ready":
        row.status, row.note = "skipped", "Left out by you"
    elif action == "exclude" and row.status == "active":
        row.status, row.note = "stopped", "Stopped by you"
        await db.execute(update(Message).where(
            Message.enrollment_id == row.id, Message.kind == "sequence", Message.status == "approved")
            .values(status="rejected"))
    else:
        raise HTTPException(409, "This lead has already moved on.")
    await db.commit()
    return {"status": row.status}


@router.post("/{campaign_id}/approve")
async def approve(campaign_id: int, body: Approval, ws: CurrentWorkspace, db: Db) -> dict:
    campaign = await owned(db, Campaign, campaign_id, ws)
    if body.live and (missing := prepare.missing_for_live(ws)):
        raise HTTPException(400, f"To send for real, the agent still needs {'; '.join(missing)}.")
    if not await db.scalar(select(Enrollment.id).where(
            Enrollment.campaign_id == campaign.id, Enrollment.status == "ready").limit(1)):
        raise HTTPException(409, "There is nobody to email. Include at least one lead.")
    # The conditional update makes a double click harmless
    if not (await db.execute(update(Campaign).where(Campaign.id == campaign.id, Campaign.status == "review")
                             .values(status="running"))).rowcount:
        raise HTTPException(409, "This campaign is not waiting for approval.")
    campaign.simulated = not body.live
    await prepare.approve(db, campaign, body.auto_reply)
    await db.commit()
    return await _one(db, campaign)


@router.post("/{campaign_id}/ask-first")
async def ask_first(campaign_id: int, ws: CurrentWorkspace, db: Db) -> dict:
    """Switch autopilot off while the agent is still preparing."""
    campaign = await owned(db, Campaign, campaign_id, ws)
    if not (await db.execute(update(Campaign).where(
            Campaign.id == campaign.id, Campaign.status == "preparing", Campaign.autopilot != "")
            .values(autopilot=""))).rowcount:
        raise HTTPException(409, "The campaign has already started. You can pause it.")
    log(db, campaign, "changed", "Autopilot is off. I will ask you before anything is sent.")
    await db.commit()
    await db.refresh(campaign)
    return await _one(db, campaign)


@router.post("/{campaign_id}/pause")
async def pause(campaign_id: int, ws: CurrentWorkspace, db: Db) -> dict:
    campaign = await owned(db, Campaign, campaign_id, ws)
    if campaign.status != "running":
        raise HTTPException(409, "Only a running campaign can be paused.")
    campaign.status, campaign.pause_reason = "paused", ""
    log(db, campaign, "paused", "Paused by you. Nothing is sent until you resume.")
    await db.commit()
    return await _one(db, campaign)


@router.post("/{campaign_id}/resume")
async def resume(campaign_id: int, ws: CurrentWorkspace, db: Db) -> dict:
    campaign = await owned(db, Campaign, campaign_id, ws)
    if campaign.status != "paused":
        raise HTTPException(409, "This campaign is not paused.")
    if not campaign.simulated and not ws.mailbox_connected:
        raise HTTPException(400, "Connect your mailbox first.")
    campaign.status, campaign.pause_reason = "running", ""
    log(db, campaign, "resumed", "Carrying on.")
    await db.commit()
    return await _one(db, campaign)


@router.post("/{campaign_id}/reset")
async def reset(campaign_id: int, ws: CurrentWorkspace, db: Db) -> dict:
    """After a simulation: put the same leads and emails back up for approval."""
    campaign = await owned(db, Campaign, campaign_id, ws)
    if not campaign.simulated or campaign.status not in ("running", "paused", "completed"):
        raise HTTPException(409, "Only a simulation can be started again.")
    campaign.status, campaign.started_at, campaign.completed_at = "review", None, None
    await db.execute(delete(Message).where(Message.campaign_id == campaign.id, Message.kind == "reply"))
    await db.execute(update(Message).where(Message.campaign_id == campaign.id).values(
        status="draft", message_id=None, in_reply_to=None, open_count=0, sent_at=None, sim_reply="",
        sim_reply_at=None, error=""))
    await db.execute(update(Enrollment).where(
        Enrollment.campaign_id == campaign.id,
        Enrollment.status.in_(("active", "completed", "replied", "stopped"))).values(
        status="ready", step=0, outcome="", note="", attempts=0, run_at=utcnow()))
    log(db, campaign, "ready", "Back to the start. The same emails are waiting for your approval.")
    await db.commit()
    return await _one(db, campaign)


@router.post("/{campaign_id}/instruct")
async def instruct(campaign_id: int, body: Request, ws: CurrentWorkspace, db: Db) -> dict:
    """Ask for a change in plain words while reviewing: "make them shorter", "leave out HR people"."""
    campaign = await owned(db, Campaign, campaign_id, ws)
    if campaign.status != "review":
        raise HTTPException(409, "The agent can take changes once it has finished preparing, and before you approve.")
    rows = {e.id: (e, lead) for e, lead in await db.execute(
        select(Enrollment, Lead).join(Lead, Lead.id == Enrollment.lead_id)
        .where(Enrollment.campaign_id == campaign.id, Enrollment.status.in_(("ready", "skipped"))))}
    people = [(i, ", ".join(filter(None, [x.name, x.title, x.company])), e.status) for i, (e, x) in rows.items()]
    changes = await writer.plan_changes(db, ws, campaign, people, body.text)
    if changes is None:
        raise HTTPException(503, "The AI is not available right now, so I could not understand that. "
                                 "You can still edit any email by hand.")
    await db.refresh(campaign)
    if campaign.status != "review":
        raise HTTPException(409, "The campaign was approved in the meantime.")
    everyone = changes.rewrite_everyone
    if changes.plan:
        plan = writer.clean_plan([p.model_dump() for p in changes.plan])
        everyone = everyone or [p["purpose"] for p in plan] != [p["purpose"] for p in campaign.plan]
        campaign.plan = plan
    if changes.guidance:
        campaign.guidance = f"{campaign.guidance}\n{changes.guidance}".strip()[-3000:]
    for i in set(changes.skip_ids) & set(rows):
        rows[i][0].status, rows[i][0].note = "skipped", "Left out at your request"
    for i in set(changes.include_ids) & set(rows):
        rows[i][0].status, rows[i][0].note = "ready", ""
    redo = [e for i, (e, _) in rows.items() if e.status == "ready" and (everyone or i in changes.rewrite_ids)]
    # Leads left out keep their old emails, which no longer match a changed plan: rewrite those too if it changed
    if everyone:
        redo += [e for e, _ in rows.values() if e.status == "skipped" and changes.plan]
    for row in redo:
        row.status, row.run_at, row.attempts = "preparing", utcnow(), 0
    if redo:
        campaign.status = "preparing"
    log(db, campaign, "asked", f"You: {body.text}")
    log(db, campaign, "changed", changes.answer)
    await db.commit()
    return await _one(db, campaign)


@router.delete("/{campaign_id}", status_code=204)
async def delete_campaign(campaign_id: int, ws: CurrentWorkspace, db: Db) -> None:
    campaign = await owned(db, Campaign, campaign_id, ws)
    if campaign.status == "running" and not campaign.simulated:
        raise HTTPException(409, "Pause the campaign before deleting it.")
    await db.delete(campaign)
    await db.commit()
