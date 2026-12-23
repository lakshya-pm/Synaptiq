import time
from collections import defaultdict, deque
from typing import Annotated

from fastapi import Cookie, Depends, HTTPException, Request
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db import get_db
from app.models import User, UserSession, Workspace, utcnow
from app.security import hash_token

COOKIE = "synaptiq_session"
Db = Annotated[AsyncSession, Depends(get_db)]


async def current_user(db: Db, synaptiq_session: Annotated[str | None, Cookie()] = None) -> User:
    if synaptiq_session:
        user = await db.scalar(
            select(User).join(UserSession, UserSession.user_id == User.id)
            .where(UserSession.token_hash == hash_token(synaptiq_session), UserSession.expires_at > utcnow()))
        if user:
            return user
    raise HTTPException(401, "Please sign in.")


CurrentUser = Annotated[User, Depends(current_user)]


async def current_workspace(user: CurrentUser, db: Db) -> Workspace:
    return await db.get(Workspace, user.workspace_id)


CurrentWorkspace = Annotated[Workspace, Depends(current_workspace)]


async def owned(db: AsyncSession, model, id_: int, ws: Workspace):
    """Load a row that belongs to this workspace. Someone else's row looks exactly like one that does not exist."""
    row = await db.scalar(select(model).where(model.id == id_, model.workspace_id == ws.id))
    if row is None:
        raise HTTPException(404, "Not found.")
    return row


def client_ip(request: Request) -> str:
    # Set by our own web server. Someone calling the API directly could make it up, which is why failed sign-ins
    # are also counted per account, in the database.
    forwarded = request.headers.get("x-synaptiq-client-ip") or request.headers.get("x-forwarded-for", "")
    return forwarded.split(",")[0].strip() or (request.client.host if request.client else "unknown")


class RateLimit:
    """A small per-process limit for public endpoints. Account lockout (in the database) backs up sign-in."""

    def __init__(self, times: int, seconds: int):
        self.times, self.seconds = times, seconds
        self.hits: dict[str, deque[float]] = defaultdict(deque)

    def __call__(self, request: Request) -> None:
        now = time.monotonic()
        if len(self.hits) > 10_000:
            self.hits.clear()
        hits = self.hits[client_ip(request)]
        while hits and hits[0] < now - self.seconds:
            hits.popleft()
        if len(hits) >= self.times:
            raise HTTPException(429, "Too many attempts. Please wait a few minutes and try again.")
        hits.append(now)
