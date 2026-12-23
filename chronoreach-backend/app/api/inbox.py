from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select, update

from app.api.shapes import message_out
from app.deps import CurrentWorkspace, Db, owned
from app.models import Campaign, Enrollment, Lead, Message, utcnow
from app.security import new_token

router = APIRouter(prefix="/api", tags=["inbox"])


class Edit(BaseModel):
    subject: str = Field(min_length=1, max_length=300)
    body: str = Field(min_length=1, max_length=10000)


class Answer(BaseModel):
    body: str = Field(min_length=1, max_length=10000)


@router.get("/inbox")
async def inbox(ws: CurrentWorkspace, db: Db) -> list[dict]:
    """Every conversation in which a lead answered, the ones that need a person first."""
    latest = (await db.execute(
        select(Enrollment, Lead, Campaign).join(Lead, Lead.id == Enrollment.lead_id)
        .join(Campaign, Campaign.id == Enrollment.campaign_id)
        .where(Enrollment.workspace_id == ws.id, Enrollment.outcome != "")
        .order_by(Enrollment.id.desc()).limit(200))).all()
    ids = [e.id for e, _, _ in latest]
    threads: dict[int, list[Message]] = {i: [] for i in ids}
    for m in await db.scalars(select(Message).where(
            Message.enrollment_id.in_(ids), Message.status != "rejected").order_by(Message.id)):
        threads[m.enrollment_id].append(m)
    result = []
    for e, lead, campaign in latest:
        thread = threads[e.id]
        waiting = next((m for m in thread if m.kind == "reply" and m.direction == "out" and m.status == "draft"), None)
        last = next((m for m in reversed(thread) if m.direction == "in"), None)
        result.append({
            "id": e.id, "lead_id": lead.id, "name": lead.name, "company": lead.company, "email": lead.email,
            "campaign_id": campaign.id, "campaign": campaign.name, "simulated": campaign.simulated,
            "outcome": e.outcome, "needs_you": bool(waiting), "can_answer": lead.status == "active",
            "at": last.created_at if last else campaign.created_at,
            # Of the sequence, only what really went out belongs in the conversation
            "messages": [message_out(m) for m in thread if m.kind == "reply" or m.status == "sent"]})
    return sorted(result, key=lambda r: (r["needs_you"], r["at"]), reverse=True)


@router.post("/inbox/{enrollment_id}/answer")
async def answer(enrollment_id: int, body: Answer, ws: CurrentWorkspace, db: Db) -> dict:
    """Send an answer written or approved by a person. Uses the agent's draft if one is waiting."""
    row = await owned(db, Enrollment, enrollment_id, ws)
    lead = await db.get(Lead, row.lead_id)
    if lead.status != "active":
        raise HTTPException(409, "This person must not be emailed.")
    last = await db.scalar(select(Message).where(
        Message.enrollment_id == row.id, Message.direction == "in").order_by(Message.id.desc()).limit(1))
    if not last:
        raise HTTPException(409, "This person has not answered yet.")
    msg = await db.scalar(select(Message).where(
        Message.enrollment_id == row.id, Message.kind == "reply", Message.direction == "out",
        Message.status == "draft").order_by(Message.id.desc()).limit(1))
    if msg is None:
        subject = last.subject if last.subject.lower().startswith("re:") else f"Re: {last.subject}"
        msg = Message(workspace_id=ws.id, campaign_id=row.campaign_id, enrollment_id=row.id, lead_id=lead.id,
                      kind="reply", subject=subject[:300], token=new_token(), in_reply_to=last.message_id)
        db.add(msg)
    if msg.body.strip() != body.body.strip():
        msg.source = "person"
    msg.body, msg.status, msg.reason, msg.not_before = body.body.strip(), "approved", "", utcnow()
    await db.commit()
    return message_out(msg)


@router.post("/inbox/{enrollment_id}/dismiss", status_code=204)
async def dismiss(enrollment_id: int, ws: CurrentWorkspace, db: Db) -> None:
    row = await owned(db, Enrollment, enrollment_id, ws)
    for msg in await db.scalars(select(Message).where(
            Message.enrollment_id == row.id, Message.kind == "reply", Message.status == "draft")):
        msg.status = "rejected"
    await db.commit()


@router.put("/messages/{message_id}")
async def edit_message(message_id: int, body: Edit, ws: CurrentWorkspace, db: Db) -> dict:
    msg = await owned(db, Message, message_id, ws)
    if msg.kind != "sequence" or msg.status not in ("draft", "approved"):
        raise HTTPException(409, "This email can no longer be changed.")
    subject = " ".join(body.subject.split())
    if msg.step == 0 and subject != msg.subject:  # follow-ups are replies to the first email, so they carry its subject
        await db.execute(update(Message).where(
            Message.enrollment_id == msg.enrollment_id, Message.kind == "sequence", Message.status == msg.status,
            Message.subject == f"Re: {msg.subject}").values(subject=f"Re: {subject}"[:300]))
    msg.subject, msg.body, msg.source = subject, body.body.strip(), "person"
    await db.commit()
    return message_out(msg)
