"""Deliver a stored message: builds it, sends it, and records that it went out."""
import asyncio
import hashlib

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.models import Campaign, Lead, Message, Suppression, Workspace, utcnow
from app.services import mailbox


async def is_suppressed(db: AsyncSession, lead: Lead) -> bool:
    if lead.status != "active":
        return True
    return bool(await db.scalar(select(Suppression.id).where(
        Suppression.workspace_id == lead.workspace_id, Suppression.email == lead.email)))


async def deliver(db: AsyncSession, ws: Workspace, lead: Lead, msg: Message, campaign: Campaign) -> None:
    """`msg` must already be saved as "sending". Raises MailError; the caller decides what that means."""
    s = get_settings()
    if campaign.simulated or ws.is_demo or not s.outbound_enabled:
        msg.message_id = f"<{hashlib.sha256(msg.token.encode()).hexdigest()[:24]}@simulated.invalid>"
    else:
        creds = mailbox.Creds.of(ws)
        outreach = msg.kind == "sequence"
        email = mailbox.compose(
            creds, lead.email, msg.subject, msg.body,
            footer=" · ".join(filter(None, [ws.company_name, ws.postal_address])) if outreach else "",
            unsubscribe_url=f"{s.public_url}/unsubscribe/{msg.token}" if outreach else "",
            pixel_url=f"{s.public_url}/api/public/open/{msg.token}.png" if outreach and ws.track_opens else "",
            in_reply_to=msg.in_reply_to)
        if outreach:
            email["List-Unsubscribe"] = f"<{s.public_url}/api/public/unsubscribe/{msg.token}>"
            email["List-Unsubscribe-Post"] = "List-Unsubscribe=One-Click"
        await asyncio.to_thread(mailbox.send, creds, email)
        msg.message_id = str(email["Message-ID"])
    msg.status, msg.sent_at, msg.error = "sent", utcnow(), ""
    await db.commit()
