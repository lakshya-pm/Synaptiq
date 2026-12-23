"""Hands-free: with autopilot on, nobody approves. So these checks are all that stands before a real inbox."""
from sqlalchemy import select, update

from app import worker
from app.models import Lead, Message, Workspace
from tests.conftest import make_client, ticks, upload
from tests.test_live import ready, smtp  # noqa: F401  (fixtures)


def writes(**bodies):
    """An AI that writes the given body for leads whose name is in the prompt."""
    def work(prompt):
        body = next((text for name, text in bodies.items() if name in prompt), "Hello, is this useful for you?")
        fit = "low" if body == "low" else "high"
        return {"fit": fit, "fit_reason": "Because", "emails": [{"subject": "Tickets", "body": body}] * 4}
    return {"LeadWork": work}


async def started(client, **kwargs) -> dict:
    res = await upload(client, **kwargs)
    assert res.status_code == 201, res.text
    for _ in range(3):
        await worker.prepare_tick()
    return (await client.get(f"/api/campaigns/{res.json()['id']}")).json()


async def test_file_to_sent_without_a_click(ready, smtp, ai):  # noqa: F811
    ai.answers = writes()
    campaign = await started(ready, autopilot="live")
    assert (campaign["status"], campaign["simulated"], campaign["autopilot"]) == ("running", False, "")
    await ticks(1)
    assert {m["To"] for m in smtp.mails} == {"priya@acme.example.com", "rahul@zed.example.com"}
    diary = [e["text"] for e in (await ready.get(f"/api/campaigns/{campaign['id']}/events")).json()]
    assert "Autopilot is on. Starting with 2 leads." in diary


async def test_approval_stays_the_default(ready, smtp, ai):  # noqa: F811
    ai.answers = writes()
    assert (await started(ready))["status"] == "review"
    await ticks(2)
    assert not smtp.mails


async def test_unsafe_emails_and_poor_fits_are_held_back(ready, smtp, ai, db):  # noqa: F811
    ai.answers = writes(Rahul="Get 40% off, today only.", Meera="low", Jo="See https://evil.example/x")
    csv = "name,email\n" + "\n".join(f"{n},{n}@{n}.example.com" for n in ("Priya", "Rahul", "Meera", "Jo"))
    campaign = await started(ready, csv=csv, autopilot="live")
    states = {x["name"]: (x["status"], x["note"]) for x in campaign["leads"]}
    assert states["Priya"][0] == "active" and states["Meera"] == ("skipped", "Not a good fit")
    assert "number or a link that you never gave me" in states["Rahul"][1] == states["Jo"][1]
    assert any("Your last try was refused" in p for p in ai.prompts)  # it was given a chance to correct itself
    await ticks(1)
    assert [m["To"] for m in smtp.mails] == ["priya@priya.example.com"]
    # A person can still let one of them through
    rahul = next(x for x in campaign["leads"] if x["name"] == "Rahul")
    await ready.post(f"/api/campaigns/{campaign['id']}/leads/{rahul['id']}/include")
    await ticks(1)
    assert smtp.mails[-1]["To"] == "rahul@rahul.example.com"


async def test_an_email_the_agent_corrected_goes_out(ready, smtp, ai):  # noqa: F811
    def work(prompt):
        body = "Better now" if "Your last try was refused" in prompt else "We saved others $900"
        return {"fit": "high", "fit_reason": "", "emails": [{"subject": "Hi", "body": body}] * 4}
    ai.answers = {"LeadWork": work}
    assert (await started(ready, autopilot="live"))["stats"]["active"] == 2


async def test_without_ai_it_asks_instead_of_sending_templates(ready, smtp):  # noqa: F811
    campaign = await started(ready, autopilot="live")
    assert (campaign["status"], campaign["autopilot"]) == ("review", "")
    await ticks(2)
    assert not smtp.mails


async def test_sending_limits_still_apply(ready, smtp, ai, db):  # noqa: F811
    ai.answers = writes()
    await db.execute(update(Workspace).values(daily_send_limit=1))
    await db.commit()
    await started(ready, autopilot="live")
    await ticks(3)
    assert len(smtp.mails) == 1


async def test_people_who_opted_out_are_not_picked_up(ready, smtp, ai, db):  # noqa: F811
    ai.answers = writes()
    campaign = await started(ready)
    lead = await db.scalar(select(Lead).where(Lead.email == "priya@acme.example.com"))
    await ready.post(f"/api/leads/{lead.id}/unsubscribe")
    await ready.delete(f"/api/campaigns/{campaign['id']}")
    await started(ready, autopilot="live")
    await ticks(1)
    assert [m["To"] for m in smtp.mails] == ["rahul@zed.example.com"]


async def test_live_autopilot_needs_a_mailbox_first(client, ai):
    ai.answers = writes()
    res = await upload(client, autopilot="live")
    assert res.status_code == 400 and "mailbox" in res.json()["detail"]


async def test_mailbox_lost_while_preparing(ready, smtp, ai):  # noqa: F811
    ai.answers = writes()
    created = (await upload(ready, autopilot="live")).json()
    await ready.delete("/api/settings/mailbox")
    for _ in range(2):
        await worker.prepare_tick()
    assert (await ready.get(f"/api/campaigns/{created['id']}")).json()["status"] == "review"


async def test_changing_your_mind_while_it_prepares(ready, smtp, ai):  # noqa: F811
    ai.answers = writes()
    created = (await upload(ready, autopilot="live")).json()
    url = f"/api/campaigns/{created['id']}"
    assert (await ready.post(f"{url}/ask-first")).json()["autopilot"] == ""
    for _ in range(2):
        await worker.prepare_tick()
    assert (await ready.get(url)).json()["status"] == "review"
    assert (await ready.post(f"{url}/ask-first")).status_code == 409


async def test_demo_on_autopilot_only_practices(db):
    async with make_client() as c:
        await c.post("/api/auth/demo")
        assert (await upload(c, autopilot="live")).status_code == 400
        campaign = await started(c, autopilot="practice")
        assert campaign["status"] == "running" and campaign["simulated"]
        await ticks(12)
        assert (await c.get(f"/api/campaigns/{campaign['id']}")).json()["status"] == "completed"
        assert (await db.scalars(select(Message).where(Message.status == "sent"))).all()
