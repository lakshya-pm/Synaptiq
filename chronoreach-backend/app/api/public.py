"""Links inside emails. No sign-in: each one carries its own long random token."""
import base64

from fastapi import APIRouter, HTTPException, Response
from sqlalchemy import select, update

from app.agent.queue import stop_lead
from app.deps import Db
from app.models import Campaign, Lead, Message, Workspace
from app.services.events import log, suppress

router = APIRouter(prefix="/api/public", tags=["public"])
PIXEL = base64.b64decode("R0lGODlhAQABAIAAAAAAAP///yH5BAEAAAAALAAAAAABAAEAAAIBRAA7")


async def _message(db, token: str) -> Message:
    msg = await db.scalar(select(Message).where(Message.token == token, Message.direction == "out"))
    if not msg:
        raise HTTPException(404, "This link is not valid.")
    return msg


@router.get("/open/{token}.png")
async def opened(token: str, db: Db) -> Response:
    await db.execute(update(Message).where(Message.token == token, Message.status == "sent")
                     .values(open_count=Message.open_count + 1))
    await db.commit()
    return Response(PIXEL, media_type="image/gif", headers={"Cache-Control": "no-store"})


@router.get("/unsubscribe/{token}")
async def unsubscribe_info(token: str, db: Db) -> dict:
    """Changes nothing: mail scanners follow links, so only the button (POST) unsubscribes."""
    msg = await _message(db, token)
    lead, ws = await db.get(Lead, msg.lead_id), await db.get(Workspace, msg.workspace_id)
    return {"email": lead.email, "company": ws.company_name, "done": lead.status == "unsubscribed"}


@router.post("/unsubscribe/{token}")
async def unsubscribe(token: str, db: Db) -> dict:
    msg = await _message(db, token)
    lead, campaign = await db.get(Lead, msg.lead_id), await db.get(Campaign, msg.campaign_id)
    if lead.status != "unsubscribed" and not campaign.simulated:
        await suppress(db, lead, "unsubscribed")
        await stop_lead(db, lead, campaign, "stopped", "Used the unsubscribe link", "unsubscribe")
        log(db, campaign, "reply", f"{lead.name} unsubscribed. I will not write to them again.", lead)
        await db.commit()
    return {"done": True}
