import csv
import io
from typing import Literal

from fastapi import APIRouter, Query, Response
from pydantic import BaseModel, Field
from sqlalchemy import func, or_, select

from app.agent.queue import stop_lead
from app.api.shapes import lead_out, message_out
from app.deps import CurrentWorkspace, Db, owned
from app.models import Lead, Message
from app.services.events import suppress

router = APIRouter(prefix="/api/leads", tags=["leads"])


class Ids(BaseModel):
    ids: list[int] = Field(min_length=1, max_length=5000)


def _filtered(ws, search: str, status: str):
    query = select(Lead).where(Lead.workspace_id == ws.id)
    if status:
        query = query.where(Lead.status == status)
    for word in search.split()[:5]:
        query = query.where(or_(*(c.icontains(word, autoescape=True) for c in
                                  (Lead.email, Lead.first_name, Lead.last_name, Lead.company, Lead.title))))
    return query


@router.get("")
async def list_leads(ws: CurrentWorkspace, db: Db, search: str = Query("", max_length=200),
                     status: Literal["", "active", "unsubscribed", "bounced"] = "",
                     page: int = Query(1, ge=1), per_page: int = Query(50, ge=1, le=200)) -> dict:
    query = _filtered(ws, search, status)
    total = await db.scalar(select(func.count()).select_from(query.subquery()))
    rows = await db.scalars(query.order_by(Lead.id.desc()).offset((page - 1) * per_page).limit(per_page))
    return {"total": total, "items": [lead_out(x) for x in rows]}


@router.get("/export")
async def export_leads(ws: CurrentWorkspace, db: Db) -> Response:
    def safe(value: str) -> str:  # stop spreadsheets from running a cell as a formula
        return f"'{value}" if value[:1] in ("=", "+", "-", "@", "\t", "\r") else value

    out = io.StringIO()
    writer = csv.writer(out)
    fields = ["email", "first_name", "last_name", "company", "title", "phone", "notes", "status"]
    writer.writerow(fields)
    for lead in await db.scalars(select(Lead).where(Lead.workspace_id == ws.id).order_by(Lead.id)):
        writer.writerow([safe(getattr(lead, f)) for f in fields])
    return Response("\ufeff" + out.getvalue(), media_type="text/csv; charset=utf-8",
                    headers={"Content-Disposition": 'attachment; filename="synaptiq-leads.csv"'})


@router.post("/delete")
async def delete_leads(body: Ids, ws: CurrentWorkspace, db: Db) -> dict:
    rows = (await db.scalars(select(Lead).where(Lead.workspace_id == ws.id, Lead.id.in_(body.ids)))).all()
    for lead in rows:
        await db.delete(lead)
    await db.commit()
    return {"deleted": len(rows)}


@router.get("/{lead_id}")
async def get_lead(lead_id: int, ws: CurrentWorkspace, db: Db) -> dict:
    """A lead and every email in both directions."""
    lead = await owned(db, Lead, lead_id, ws)
    messages = await db.scalars(select(Message).where(
        Message.lead_id == lead.id, Message.status.in_(("sent", "received", "failed"))).order_by(Message.id.desc()))
    return {**lead_out(lead), "messages": [message_out(m) for m in messages]}


@router.post("/{lead_id}/unsubscribe")
async def unsubscribe_lead(lead_id: int, ws: CurrentWorkspace, db: Db) -> dict:
    lead = await owned(db, Lead, lead_id, ws)
    await suppress(db, lead, "unsubscribed")
    await stop_lead(db, lead, None, "stopped", "You marked them as do not email")
    await db.commit()
    return lead_out(lead)
