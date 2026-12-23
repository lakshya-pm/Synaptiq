"""Simulated leads: in a simulation nothing is sent, and some leads "answer" so the whole journey can be seen."""
import datetime as dt

from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.db import SessionLocal
from app.models import Campaign, Enrollment, Lead, Message, Workspace, utcnow
from app.services.mailbox import Header, Incoming

# (how many emails they had before the one they answer, how). Leads take these in turn, so every simulation shows a mix.
SCRIPT: list[tuple[int, str] | None] = [
    (0, "interested"), None, (0, "question"), (1, "not_now"), None, (0, "unsubscribe"), (1, "interested"),
    (0, "not_interested"), None, (1, "wrong_person"),
]
ANSWERS = {
    "interested": "Hi, thanks for writing. This sounds interesting, happy to talk. What do you need from me?",
    "question": "Hi, could be relevant for us. What does it cost, and how long does it take to get started?",
    "not_now": "Thanks, but we are busy with a launch right now. Could you try again next quarter?",
    "not_interested": "Thanks for reaching out, but we're not interested.",
    "wrong_person": "I'm not the right person for this, sorry.",
    "unsubscribe": "Please remove me from your list.",
}


async def after_send(db: AsyncSession, campaign: Campaign, row: Enrollment, msg: Message, emails_before: int) -> None:
    if not campaign.simulated:
        return
    place = await db.scalar(select(func.count(Enrollment.id)).where(
        Enrollment.campaign_id == campaign.id, Enrollment.id < row.id))
    planned = SCRIPT[place % len(SCRIPT)]
    if planned or place % 4:  # most of them open it
        msg.open_count = 1
    if planned and planned[0] == emails_before:
        msg.sim_reply = planned[1]
        msg.sim_reply_at = utcnow() + dt.timedelta(seconds=get_settings().simulated_day_seconds * 0.6)


async def deliver_answers() -> None:
    from app.agent import replies  # replies.py does not depend on simulations, only the other way round

    async with SessionLocal() as db:
        due = (await db.scalars(select(Message).join(Campaign, Campaign.id == Message.campaign_id).where(
            Message.sim_reply_at <= utcnow(), Campaign.status.in_(("running", "completed")))
            .order_by(Message.sim_reply_at).limit(10))).all()
        for msg in due:
            taken = await db.execute(update(Message).where(Message.id == msg.id, Message.sim_reply_at.is_not(None))
                                     .values(sim_reply_at=None))
            await db.commit()
            if not taken.rowcount:
                continue
            ws, lead = await db.get(Workspace, msg.workspace_id), await db.get(Lead, msg.lead_id)
            subject = f"Re: {msg.subject.removeprefix('Re: ')}"
            answer = Incoming(0, lead.email, subject, f"<answer-{msg.token}@simulated>", ANSWERS[msg.sim_reply], [],
                              False)
            await replies.receive(db, ws, answer, Header(0, lead.email, [msg.message_id], False))
