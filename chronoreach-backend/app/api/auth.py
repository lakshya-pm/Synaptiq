import asyncio
import datetime as dt
import logging
from email.message import EmailMessage
from typing import Annotated

from fastapi import APIRouter, BackgroundTasks, Cookie, Depends, HTTPException, Response
from pydantic import BaseModel, EmailStr, Field, StringConstraints
from sqlalchemy import delete, select
from sqlalchemy.exc import IntegrityError

from app.agent.timing import is_timezone
from app.config import get_settings
from app.deps import COOKIE, CurrentUser, CurrentWorkspace, Db, RateLimit
from app.models import ResetToken, User, UserSession, Workspace, utcnow
from app.security import hash_password, hash_token, new_token, verify_password
from app.services import mailbox

logger = logging.getLogger("synaptiq.auth")
router = APIRouter(prefix="/api/auth", tags=["accounts"])
limited = Depends(RateLimit(20, 300))

Password = Annotated[str, Field(min_length=10, max_length=200)]
Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]
MAX_FAILURES = 10


class SignUp(BaseModel):
    name: Name
    email: EmailStr
    password: Password
    company: str = Field(default="", max_length=120)
    timezone: str = Field(default="", max_length=64)


class SignIn(BaseModel):
    email: EmailStr
    password: str = Field(max_length=200)


class Forgot(BaseModel):
    email: EmailStr


class Reset(BaseModel):
    token: str = Field(max_length=100)
    password: Password


class ChangePassword(BaseModel):
    current: str = Field(max_length=200)
    password: Password


async def _start_session(db, user: User, response: Response) -> None:
    s = get_settings()
    token = new_token()
    age = dt.timedelta(days=s.session_days)
    db.add(UserSession(token_hash=hash_token(token), user_id=user.id, expires_at=utcnow() + age))
    await db.commit()
    response.set_cookie(COOKIE, token, max_age=int(age.total_seconds()), httponly=True, samesite="lax",
                        secure=s.is_production, path="/")


def _me(user: User, ws: Workspace) -> dict:
    s = get_settings()
    return {
        "name": user.name, "email": user.email, "demo": ws.is_demo, "company_name": ws.company_name,
        "sender_name": ws.sender_name, "mailbox_connected": ws.mailbox_connected, "mailbox_error": ws.mailbox_error,
        "postal_address": bool(ws.postal_address), "ai": s.ai_enabled,
        "research": bool(s.ai_enabled and s.tavily_api_key), "outbound": s.outbound_enabled,
        "max_leads": s.demo_max_leads if ws.is_demo else s.max_leads,
    }


@router.post("/signup", status_code=201, dependencies=[limited])
async def sign_up(body: SignUp, db: Db, response: Response) -> dict:
    email = body.email.lower()
    if not get_settings().allow_signups:
        raise HTTPException(403, "New accounts are closed on this server.")
    if await db.scalar(select(User.id).where(User.email == email)):
        raise HTTPException(409, "An account with this email already exists. Sign in instead.")
    company = body.company.strip()
    ws = Workspace(name=company or f"{body.name}'s workspace", sender_name=body.name, company_name=company)
    if is_timezone(body.timezone):
        ws.timezone = body.timezone
    db.add(ws)
    await db.flush()
    user = User(workspace_id=ws.id, email=email, name=body.name,
                password_hash=await asyncio.to_thread(hash_password, body.password))
    db.add(user)
    try:
        await db.flush()
    except IntegrityError as exc:
        raise HTTPException(409, "An account with this email already exists. Sign in instead.") from exc
    await _start_session(db, user, response)
    return _me(user, ws)


@router.post("/demo", status_code=201, dependencies=[Depends(RateLimit(6, 3600))])
async def demo(db: Db, response: Response) -> dict:
    """A private, throwaway account that can only simulate. Deleted after a day."""
    if not get_settings().demo_enabled:
        raise HTTPException(403, "The demo is switched off on this server.")
    ws = Workspace(name="Demo", is_demo=True, sender_name="Asha", company_name="Brightdesk",
                   calendar_url="https://example.com/book-asha")
    db.add(ws)
    await db.flush()
    user = User(workspace_id=ws.id, email=f"{new_token()[:16].lower()}@demo.invalid", name="Demo visitor",
                password_hash="!")
    db.add(user)
    await db.flush()
    await _start_session(db, user, response)
    return _me(user, ws)


@router.post("/login", dependencies=[limited])
async def sign_in(body: SignIn, db: Db, response: Response) -> dict:
    user = await db.scalar(select(User).where(User.email == body.email.lower()))
    if user and user.locked_until and user.locked_until > utcnow():
        raise HTTPException(429, "Too many failed attempts. Try again in 15 minutes, or reset your password.")
    if not await asyncio.to_thread(verify_password, body.password, user.password_hash if user else None):
        if user:
            user.failed_logins += 1
            if user.failed_logins >= MAX_FAILURES:
                user.failed_logins, user.locked_until = 0, utcnow() + dt.timedelta(minutes=15)
            await db.commit()
        raise HTTPException(401, "The email or password is not correct.")
    user.failed_logins, user.locked_until = 0, None
    await _start_session(db, user, response)
    return _me(user, await db.get(Workspace, user.workspace_id))


@router.post("/logout", status_code=204)
async def sign_out(db: Db, response: Response, synaptiq_session: Annotated[str | None, Cookie()] = None) -> None:
    if synaptiq_session:
        await db.execute(delete(UserSession).where(UserSession.token_hash == hash_token(synaptiq_session)))
        await db.commit()
    response.delete_cookie(COOKIE, path="/")


@router.get("/me")
async def me(user: CurrentUser, ws: CurrentWorkspace) -> dict:
    return _me(user, ws)


def _send_reset(to: str, link: str) -> None:
    s = get_settings()
    creds = mailbox.Creds(s.system_from_email or s.system_smtp_user, "Synaptiq", s.system_smtp_host,
                          s.system_smtp_port, s.system_smtp_user, s.system_smtp_pass)
    msg: EmailMessage = mailbox.compose(
        creds, to, "Reset your Synaptiq password",
        f"Open this link to choose a new password. It works once and expires in one hour.\n\n{link}\n\n"
        "If you did not ask for this, you can ignore this email.")
    try:
        mailbox.send(creds, msg)
    except mailbox.MailError as exc:
        logger.error("password reset email failed: %s", exc)


@router.post("/forgot", status_code=202, dependencies=[Depends(RateLimit(5, 900))])
async def forgot(body: Forgot, db: Db, tasks: BackgroundTasks) -> dict:
    s = get_settings()
    if not s.system_smtp_host:
        raise HTTPException(503, "Password reset emails are not set up on this server. Ask its administrator to run "
                                 "`python manage.py reset-link <email>`.")
    user = await db.scalar(select(User).where(User.email == body.email.lower()))
    if user:
        tasks.add_task(_send_reset, user.email, await make_reset_link(db, user))
    return {"message": "If that email has an account, a reset link is on its way."}


async def make_reset_link(db, user: User) -> str:
    token = new_token()
    await db.execute(delete(ResetToken).where(ResetToken.user_id == user.id))
    db.add(ResetToken(token_hash=hash_token(token), user_id=user.id, expires_at=utcnow() + dt.timedelta(hours=1)))
    await db.commit()
    return f"{get_settings().public_url}/reset-password?token={token}"


@router.post("/reset", status_code=204, dependencies=[limited])
async def reset(body: Reset, db: Db) -> None:
    row = await db.get(ResetToken, hash_token(body.token))
    # Deleting it is the check, so it cannot be used twice at once
    if not row or row.expires_at < utcnow() or not (await db.execute(
            delete(ResetToken).where(ResetToken.token_hash == row.token_hash))).rowcount:
        raise HTTPException(400, "This link has expired or was already used. Ask for a new one.")
    user = await db.get(User, row.user_id)
    user.password_hash = await asyncio.to_thread(hash_password, body.password)
    user.failed_logins, user.locked_until = 0, None
    await db.execute(delete(UserSession).where(UserSession.user_id == user.id))
    await db.commit()


@router.post("/password", status_code=204, dependencies=[limited])
async def change_password(body: ChangePassword, user: CurrentUser, db: Db, response: Response) -> None:
    if not await asyncio.to_thread(verify_password, body.current, user.password_hash):
        raise HTTPException(400, "Your current password is not correct.")
    user.password_hash = await asyncio.to_thread(hash_password, body.password)
    await db.execute(delete(UserSession).where(UserSession.user_id == user.id))
    await _start_session(db, user, response)
