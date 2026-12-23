"""Synaptiq API. Run with `uvicorn main:app`."""
import asyncio
import contextlib
import datetime as dt
import logging
from pathlib import Path

from alembic import command
from alembic.config import Config
from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from sqlalchemy import text

from app import worker
from app.api import auth, campaigns, inbox, leads, public, settings
from app.config import get_settings
from app.db import SessionLocal, engine
from app.models import utcnow

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
logging.getLogger("httpx").setLevel(logging.WARNING)
logger = logging.getLogger("synaptiq")


@contextlib.asynccontextmanager
async def lifespan(_: FastAPI):
    # The database is always brought up to date here, so there is no separate step to forget when deploying
    await asyncio.to_thread(command.upgrade, Config(Path(__file__).with_name("alembic.ini")), "head")
    task = asyncio.create_task(worker.run()) if get_settings().run_worker else None
    yield
    if task:
        task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await task
    await engine.dispose()


docs = None if get_settings().is_production else "/docs"
app = FastAPI(title="Synaptiq", lifespan=lifespan, docs_url=docs, redoc_url=None,
              openapi_url="/openapi.json" if docs else None)
for module in (auth, campaigns, inbox, leads, public, settings):
    app.include_router(module.router)


@app.exception_handler(RequestValidationError)
async def _invalid(_: Request, exc: RequestValidationError) -> JSONResponse:
    """One readable sentence instead of pydantic's internal structure."""
    first = exc.errors()[0]
    field = str(first["loc"][-1]).replace("_", " ").capitalize() if first["loc"] else "Input"
    message = first["msg"].removeprefix("Value error, ")
    return JSONResponse({"detail": message if first["type"] == "value_error" and "@" not in message
                         else f"{field}: {message}"}, status_code=422)


@app.exception_handler(Exception)
async def _unexpected(request: Request, exc: Exception) -> JSONResponse:
    logger.error("unhandled error on %s %s", request.method, request.url.path, exc_info=exc)
    return JSONResponse({"detail": "Something went wrong on our side. Please try again."}, status_code=500)


@app.get("/api/health", tags=["health"])
async def health() -> dict:
    async with SessionLocal() as db:
        await db.execute(text("SELECT 1"))
    if get_settings().run_worker and worker.last_tick and utcnow() - worker.last_tick > dt.timedelta(minutes=10):
        raise HTTPException(503, "The background worker has stopped.")
    return {"status": "ok"}
