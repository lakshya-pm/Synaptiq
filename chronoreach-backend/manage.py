"""Maintenance commands: `python manage.py reset-link someone@example.com`."""
import asyncio
import sys

from sqlalchemy import select

from app.api.auth import make_reset_link
from app.db import SessionLocal
from app.models import User


async def reset_link(email: str) -> int:
    async with SessionLocal() as db:
        user = await db.scalar(select(User).where(User.email == email.lower()))
        if not user:
            print(f"No account uses {email}.")
            return 1
        print(await make_reset_link(db, user))
        return 0


if __name__ == "__main__":
    if len(sys.argv) != 3 or sys.argv[1] != "reset-link":
        print(__doc__)
        sys.exit(2)
    sys.exit(asyncio.run(reset_link(sys.argv[2])))
