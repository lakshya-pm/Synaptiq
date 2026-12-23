"""Read replies and bounces to emails Synaptiq sent, and answer them. Everything else in the inbox is left alone."""
import asyncio
import datetime as dt
import logging

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.agent.queue import stop_lead
from app.db import SessionLocal
from app.models import Campaign, Lead, Message, Workspace, utcnow
from app.security import new_token
from app.services import mailbox, writer
from app.services.events import log, suppress

logger = logging.getLogger("synaptiq.replies")
BOUNCERS = ("mailer-daemon@", "postmaster@")
# After this many answers by itself, the agent hands the conversation to a person
MAX_AUTO_ANSWERS = 3
SAID = {"interested": "is interested", "question": "asked a question", "not_now": "said not now",
        "not_interested": "is not interested", "wrong_person": "is not the right person", "other": "replied",
        "unsubscribe": "asked not to be emailed"}


async def poll_all() -> None:
    async with SessionLocal() as db:
        ids = (await db.scalars(select(Workspace.id).where(
            Workspace.imap_host != "", Workspace.smtp_pass_enc != "").order_by(Workspace.id))).all()
    gate = asyncio.Semaphore(5)

    async def one(ws_id: int) -> None:
        async with gate:
            try:
                await poll(ws_id)
            except Exception:
                logger.exception("reading the inbox of workspace %s failed", ws_id)

    await asyncio.gather(*(one(i) for i in ids))


async def poll(workspace_id: int) -> None:
    async with SessionLocal() as db:
        ws = await db.get(Workspace, workspace_id)
        try:
            creds = mailbox.Creds.of(ws)
            validity, last, headers = await asyncio.to_thread(
                mailbox.new_headers, creds, ws.imap_uid_validity, ws.imap_last_uid)
            wanted = {h.uid: h for h in headers if h.sender.startswith(BOUNCERS) or await _original(db, ws, h)}
            mails = await asyncio.to_thread(mailbox.full_messages, creds, sorted(wanted)) if wanted else []
        except mailbox.MailError as exc:
            if exc.kind == "mailbox":
                ws.mailbox_error = str(exc)[:500]
                await db.commit()
            return
        for mail in sorted(mails, key=lambda m: m.uid):
            try:
                await receive(db, ws, mail, wanted[mail.uid])
            except Exception:  # one strange email must not block every reply after it
                logger.exception("could not handle email %s of workspace %s", mail.uid, workspace_id)
                await db.rollback()
                await db.refresh(ws)
            ws.imap_last_uid = max(ws.imap_last_uid, mail.uid)
            await db.commit()
        ws.imap_uid_validity, ws.imap_last_uid, ws.imap_checked_at = validity, last, utcnow()
        ws.mailbox_error = ""
        await db.commit()


async def _original(db: AsyncSession, ws: Workspace, header: mailbox.Header) -> Message | None:
    """The email of ours this one answers: by thread first, then by who it is from."""
    sent = select(Message).where(Message.workspace_id == ws.id, Message.direction == "out", Message.status == "sent")
    if header.references and (found := await db.scalar(
            sent.where(Message.message_id.in_(header.references)).order_by(Message.id.desc()).limit(1))):
        return found
    return await db.scalar(
        sent.join(Lead, Lead.id == Message.lead_id).join(Campaign, Campaign.id == Message.campaign_id)
        .where(Lead.email == header.sender, Campaign.simulated.is_(False)).order_by(Message.id.desc()).limit(1))


async def receive(db: AsyncSession, ws: Workspace, mail: mailbox.Incoming, header: mailbox.Header) -> None:
    if mail.message_id and await db.scalar(select(Message.id).where(
            Message.workspace_id == ws.id, Message.direction == "in", Message.message_id == mail.message_id)):
        return
    if header.sender.startswith(BOUNCERS):
        await _bounce(db, ws, mail)
        return
    original = await _original(db, ws, header)
    if not original:
        return
    lead = await db.get(Lead, original.lead_id)
    campaign = await db.get(Campaign, original.campaign_id)
    if header.automatic:
        log(db, campaign, "auto_reply", f"{lead.name} has an automatic reply on. Carrying on as planned.", lead)
        return

    # Stop the sequence before anything slow, so no follow-up can slip out while the AI is reading
    await stop_lead(db, lead, campaign, "replied", "Replied")
    received = Message(workspace_id=ws.id, campaign_id=campaign.id, enrollment_id=original.enrollment_id,
                       lead_id=lead.id, direction="in", kind="reply", status="received", source="person",
                       subject=mail.subject, body=mail.text[:20000], token=new_token(),
                       message_id=mail.message_id or None, in_reply_to=original.message_id)
    db.add(received)
    # A newer reply makes any answer still waiting to go out stale
    for old in await db.scalars(select(Message).where(
            Message.lead_id == lead.id, Message.campaign_id == campaign.id, Message.kind == "reply",
            Message.direction == "out", Message.status.in_(("draft", "approved")))):
        old.status = "rejected"
    await db.commit()

    thread = (await db.scalars(select(Message).where(
        Message.enrollment_id == original.enrollment_id, Message.id != received.id,
        Message.status.in_(("sent", "received"))).order_by(Message.id))).all()
    decision = await writer.decide_reply(db, ws, campaign, lead, list(thread), mail.text)
    received.intent, received.reason = decision.intent, decision.reason[:500]
    await stop_lead(db, lead, campaign, "stopped" if decision.intent == "unsubscribe" else "replied", decision.reason,
                    decision.intent)
    if decision.intent == "unsubscribe" and not campaign.simulated:
        await suppress(db, lead, "unsubscribed")
    log(db, campaign, "reply", f"{lead.name} {SAID[decision.intent]}: “{' '.join(mail.text.split())[:200]}”", lead)
    if decision.intent in ("unsubscribe", "not_interested"):
        await db.commit()
        return

    answered = await db.scalar(select(func.count(Message.id)).where(
        Message.enrollment_id == original.enrollment_id, Message.kind == "reply", Message.direction == "out",
        Message.source == "ai", Message.status == "sent"))
    alone = campaign.auto_reply and decision.sure and answered < MAX_AUTO_ANSWERS and campaign.status != "paused"
    reason = decision.reason
    if decision.sure and answered >= MAX_AUTO_ANSWERS:
        reason = "This conversation is getting long, so please take it from here."
    subject = mail.subject or original.subject
    db.add(Message(
        workspace_id=ws.id, campaign_id=campaign.id, enrollment_id=original.enrollment_id, lead_id=lead.id,
        kind="reply", status="approved" if alone else "draft", source=decision.source or "person",
        body=decision.answer, reason=reason[:500], token=new_token(), in_reply_to=mail.message_id or None,
        subject=(subject if subject.lower().startswith("re:") else f"Re: {subject}")[:300],
        # A short pause reads as human, and leaves a moment to step in
        not_before=utcnow() + (dt.timedelta(seconds=2) if campaign.simulated else dt.timedelta(minutes=3))))
    if not alone:
        log(db, campaign, "needs_you", f"I need you on this one: {lead.name}. {reason}", lead)
    await db.commit()


async def _bounce(db: AsyncSession, ws: Workspace, mail: mailbox.Incoming) -> None:
    if not mail.permanent_failure or not mail.raw_ids:
        return
    msg = await db.scalar(select(Message).where(
        Message.workspace_id == ws.id, Message.direction == "out", Message.message_id.in_(mail.raw_ids[:100])).limit(1))
    if not msg:
        return
    lead = await db.get(Lead, msg.lead_id)
    msg.error = "The address does not accept email."
    if lead.status == "active":
        await suppress(db, lead, "bounced")
    campaign = await db.get(Campaign, msg.campaign_id)
    await stop_lead(db, lead, campaign, "failed", msg.error)
    log(db, campaign, "problem", f"The email to {lead.name} bounced, so I will not "
        "write to that address again.", lead)
