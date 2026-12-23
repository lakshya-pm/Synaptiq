import os
import secrets
import tempfile

_dir = tempfile.mkdtemp()
os.environ.update({
    "ENVIRONMENT": "test", "RUN_WORKER": "false", "ALLOW_PRIVATE_MAIL_HOSTS": "true", "SIMULATED_DAY_SECONDS": "0",
    "GEMINI_API_KEY": "", "GROQ_API_KEY": "", "TAVILY_API_KEY": "", "SYSTEM_SMTP_HOST": "",
    "DATABASE_URL": os.environ.get("TEST_DATABASE_URL", f"sqlite+aiosqlite:///{_dir}/test.db"),
})

import httpx  # noqa: E402
import pytest  # noqa: E402

from app import deps, worker  # noqa: E402
from app.agent import timing  # noqa: E402
from app.db import Base, SessionLocal, engine  # noqa: E402
from app.services import llm  # noqa: E402
from main import app  # noqa: E402

CSV = """Full Name,Work Email,Org,Designation,Funding
priya sharma,priya@acme.example.com,Acme,CTO,Series B
Rahul Mehta,rahul@zed.example.com,Zed,VP Engineering,
Rahul Again,RAHUL@zed.example.com,Zed,VP Engineering,
Nobody,not-an-email,Nope,,
"""
BRIEF = "We help support teams answer tickets faster"


@pytest.fixture(autouse=True)
async def database(monkeypatch):
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)
        await conn.run_sync(Base.metadata.create_all)
    # A new "address" for every request, so the per-address limit only matters where a test sets it back
    monkeypatch.setattr(deps, "client_ip", lambda request: secrets.token_hex(4))
    # Most tests care about what is sent, not about waiting for office hours
    monkeypatch.setattr(timing, "next_window", lambda ws, at: at)
    monkeypatch.setattr(timing, "send_gap", lambda ws: timing.dt.timedelta(0))
    yield


@pytest.fixture
async def db():
    async with SessionLocal() as session:
        yield session


def make_client() -> httpx.AsyncClient:
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test")


@pytest.fixture
async def client():
    async with make_client() as c:
        res = await c.post("/api/auth/signup", json={
            "name": "Asha", "email": "Asha@Example.com", "password": "correct horse", "company": "Brightdesk"})
        assert res.status_code == 201, res.text
        yield c


@pytest.fixture
def ai(monkeypatch):
    """Answer AI requests from a function: ai.answers[SchemaName] = value or callable(prompt)."""

    class FakeAI:
        answers: dict = {}
        prompts: list[str] = []

    fake = FakeAI()
    fake.answers, fake.prompts = {}, []

    async def ask(db, workspace_id, system, prompt, schema):
        fake.prompts.append(prompt)
        value = fake.answers.get(schema.__name__)
        return schema.model_validate(value(prompt) if callable(value) else value) if value is not None else None

    monkeypatch.setattr(llm, "ask", ask)
    return fake


async def upload(client, csv: str = CSV, brief: str = BRIEF, name: str = "leads.csv", autopilot: str = ""):
    return await client.post("/api/campaigns", files={"file": (name, csv.encode())},
                             data={"brief": brief, "autopilot": autopilot})


async def prepared(client, csv: str = CSV, brief: str = BRIEF) -> dict:
    res = await upload(client, csv, brief)
    assert res.status_code == 201, res.text
    for _ in range(4):  # eight leads at a time
        await worker.prepare_tick()
    campaign = (await client.get(f"/api/campaigns/{res.json()['id']}")).json()
    assert campaign["status"] == "review"
    return campaign


async def ticks(count: int) -> None:
    for _ in range(count):
        await worker.send_tick()
