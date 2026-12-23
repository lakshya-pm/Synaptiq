import asyncio
import re
from typing import Literal
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, EmailStr, Field, field_validator, model_validator
from sqlalchemy import select

from app.deps import CurrentUser, CurrentWorkspace, Db, RateLimit
from app.models import Campaign, utcnow
from app.security import encrypt
from app.services import mailbox

router = APIRouter(prefix="/api/settings", tags=["settings"])

PROFILE = ("sender_name", "company_name", "offer", "postal_address", "calendar_url", "timezone", "send_start_hour",
           "send_end_hour", "weekdays_only", "daily_send_limit", "track_opens", "blocked_domains", "persona")


class Persona(BaseModel):
    assertiveness: int = Field(default=40, ge=0, le=100)
    warmth: int = Field(default=60, ge=0, le=100)
    language: str = Field(default="English", max_length=40, pattern=r"^[\w ()-]*$")
    style: str = Field(default="", max_length=1000)


class Profile(BaseModel):
    sender_name: str = Field(max_length=120)
    company_name: str = Field(max_length=120)
    offer: str = Field(max_length=3000)
    postal_address: str = Field(max_length=300)
    calendar_url: str = Field(max_length=300)
    timezone: str = Field(max_length=64)
    send_start_hour: int = Field(ge=0, le=23)
    send_end_hour: int = Field(ge=1, le=24)
    weekdays_only: bool
    daily_send_limit: int = Field(ge=1, le=300)
    track_opens: bool
    blocked_domains: list[str] = Field(max_length=500)
    persona: Persona

    @field_validator("sender_name", "company_name", "postal_address")
    @classmethod
    def _one_line(cls, value: str) -> str:
        return " ".join(value.split())

    @field_validator("timezone")
    @classmethod
    def _zone(cls, value: str) -> str:
        try:
            ZoneInfo(value)
        except (ZoneInfoNotFoundError, ValueError) as exc:
            raise ValueError("Unknown time zone") from exc
        return value

    @field_validator("calendar_url")
    @classmethod
    def _link(cls, value: str) -> str:
        value = value.strip()
        if value and "://" not in value:
            value = f"https://{value}"
        if value and not re.fullmatch(r"https?://[^\s<>\"]+\.[^\s<>\"]+", value):
            raise ValueError("Enter a web address, such as https://cal.com/you")
        return value

    @field_validator("blocked_domains")
    @classmethod
    def _domains(cls, values: list[str]) -> list[str]:
        cleaned = [re.sub(r"^(https?://)?(www\.)?|/.*$|^.*@", "", v.strip().lower()) for v in values]
        for value in filter(None, cleaned):
            if not re.fullmatch(r"[a-z0-9-]+(\.[a-z0-9-]+)+", value):
                raise ValueError(f"“{value[:60]}” is not a domain")
        return sorted(set(filter(None, cleaned)))

    @model_validator(mode="after")
    def _hours(self) -> "Profile":
        if self.send_end_hour <= self.send_start_hour:
            raise ValueError("The sending day must end after it starts")
        return self


class Mailbox(BaseModel):
    provider: Literal["gmail", "outlook", "other"] = "gmail"
    email: EmailStr
    username: str = Field(default="", max_length=320)
    password: str = Field(min_length=1, max_length=300)
    smtp_host: str = Field(default="", max_length=255)
    smtp_port: int = Field(default=587, ge=1, le=65535)
    imap_host: str = Field(default="", max_length=255)
    imap_port: int = Field(default=993, ge=1, le=65535)


HOSTS = {"gmail": ("smtp.gmail.com", "imap.gmail.com"), "outlook": ("smtp.office365.com", "outlook.office365.com")}


def _out(ws) -> dict:
    return {**{k: getattr(ws, k) for k in PROFILE}, "persona": Persona(**ws.persona).model_dump(),
            "mailbox": {"connected": ws.mailbox_connected, "email": ws.from_email, "smtp_host": ws.smtp_host,
                        "reads_replies": bool(ws.imap_host), "checked_at": ws.imap_checked_at,
                        "error": ws.mailbox_error}}


@router.get("")
async def get_profile(ws: CurrentWorkspace) -> dict:
    return _out(ws)


@router.put("")
async def save_profile(body: Profile, ws: CurrentWorkspace, db: Db) -> dict:
    for key, value in body.model_dump().items():
        setattr(ws, key, value)
    await db.commit()
    return _out(ws)


@router.put("/mailbox", dependencies=[Depends(RateLimit(20, 600))])
async def connect_mailbox(body: Mailbox, user: CurrentUser, ws: CurrentWorkspace, db: Db) -> dict:
    """Sign in to the mailbox before saving anything, so a wrong password shows up now and not mid-campaign."""
    if ws.is_demo:
        raise HTTPException(403, "The demo only simulates sending. Create an account to connect your mailbox.")
    if body.provider in HOSTS:
        body.smtp_host, body.imap_host = HOSTS[body.provider]
        body.smtp_port, body.imap_port = 587, 993
    if not body.smtp_host:
        raise HTTPException(400, "Enter your mail server's address.")
    password = re.sub(r"\s", "", body.password) if body.provider == "gmail" else body.password
    creds = mailbox.Creds(body.email, ws.sender_name, body.smtp_host.strip(), body.smtp_port,
                          body.username.strip() or body.email, password, body.imap_host.strip(), body.imap_port)
    try:
        await asyncio.to_thread(mailbox.check_smtp, creds)
        position = await asyncio.to_thread(mailbox.inbox_position, creds) if creds.imap_host else (None, 0)
    except mailbox.MailError as exc:
        raise HTTPException(400, str(exc)) from exc
    ws.from_email, ws.smtp_host, ws.smtp_port = body.email, creds.smtp_host, creds.smtp_port
    ws.smtp_user, ws.smtp_pass_enc = creds.user, encrypt(password)
    ws.imap_host, ws.imap_port = creds.imap_host, creds.imap_port
    ws.imap_uid_validity, ws.imap_last_uid = position  # only mail that arrives from now on is looked at
    ws.imap_checked_at, ws.mailbox_error = utcnow() if creds.imap_host else None, ""
    await db.commit()
    return _out(ws)


@router.delete("/mailbox")
async def disconnect_mailbox(ws: CurrentWorkspace, db: Db) -> dict:
    ws.smtp_pass_enc = ws.smtp_host = ws.smtp_user = ws.from_email = ws.imap_host = ws.mailbox_error = ""
    for campaign in await db.scalars(select(Campaign).where(
            Campaign.workspace_id == ws.id, Campaign.status == "running", Campaign.simulated.is_(False))):
        campaign.status, campaign.pause_reason = "paused", "The mailbox was disconnected."
    await db.commit()
    return _out(ws)


@router.delete("/account", status_code=204)
async def delete_account(user: CurrentUser, ws: CurrentWorkspace, db: Db) -> None:
    """Delete the account with every lead, email and credential in it."""
    await db.delete(ws)
    await db.commit()


