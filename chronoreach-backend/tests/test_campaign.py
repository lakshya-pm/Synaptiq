"""The core promise: hand over a file, approve once, and the agent does the rest."""
import datetime as dt
import io

from openpyxl import Workbook
from sqlalchemy import select, update

from app import worker
from app.agent import queue
from app.models import Campaign, Enrollment, Message, utcnow
from tests.conftest import make_client, prepared, ticks, upload


async def messages(db, **where) -> list[Message]:
    query = select(Message).order_by(Message.id).execution_options(populate_existing=True)
    for key, value in where.items():
        query = query.where(getattr(Message, key) == value)
    return list(await db.scalars(query))


async def test_file_becomes_reviewed_campaign_without_sending(client, db):
    campaign = await prepared(client)
    assert [x["name"] for x in campaign["leads"]] == ["Priya Sharma", "Rahul Mehta"]
    assert campaign["most"] == {"emails": 3, "days": 6} and campaign["stats"]["ready"] == 2
    assert campaign["stats"]["sent"] == 0

    work = (await client.get(f"/api/campaigns/{campaign['id']}/leads/{campaign['leads'][0]['id']}")).json()
    assert work["lead"]["notes"] == "Funding: Series B"  # unknown columns are kept for the agent
    first = work["messages"][0]
    assert "Hi Priya," in first["body"] and "support teams" in first["body"] and first["source"] == "template"
    assert work["messages"][1]["subject"] == f"Re: {first['subject']}"

    diary = [e["text"] for e in (await client.get(f"/api/campaigns/{campaign['id']}/events")).json()]
    assert any("1 without a valid email, 1 repeated" in t for t in diary)
    await ticks(3)
    assert not await messages(db, status="sent")


async def test_excel_file(client):
    book = Workbook()
    book.active.append(["Contact", "E-mail address", "Company"])
    book.active.append(["Meera Rao", "meera@kite.example.com", "Kite"])
    data = io.BytesIO()
    book.save(data)
    res = await client.post("/api/campaigns", files={"file": ("People.xlsx", data.getvalue())},
                            data={"brief": "We build better invoices"})
    assert res.status_code == 201 and res.json()["name"] == "People" and res.json()["stats"]["leads"] == 1


async def test_bad_files_explain_themselves(client):
    for name, content, words in [("a.pdf", "x", "csv or .xlsx"), ("a.csv", "Name,City\nA,B", "email addresses"),
                                 ("a.csv", "email\nnope", "valid email"), ("a.xlsx", "junk", "could not be opened"),
                                 ("a.csv", "email", "header row")]:
        res = await upload(client, content, name=name)
        assert res.status_code == 400 and words in res.json()["detail"], res.text


async def test_simulation_runs_to_the_end_and_can_start_again(client, db):
    csv = "name,email,company\n" + "\n".join(f"Lead {i},lead{i}@x{i}.example.com,Co{i}" for i in range(10))
    campaign = await prepared(client, csv)
    url = f"/api/campaigns/{campaign['id']}"
    assert (await client.post(f"{url}/approve", json={})).json()["status"] == "running"
    assert (await client.post(f"{url}/approve", json={})).status_code == 409  # a double click does nothing
    await ticks(12)
    done = (await client.get(url)).json()
    assert done["status"] == "completed"
    outcomes = sorted(x["outcome"] for x in done["leads"] if x["outcome"])
    assert outcomes == ["interested", "interested", "not_interested", "not_now", "question", "unsubscribe",
                        "wrong_person"]
    # Whoever answered got nothing more from the sequence
    for lead in done["leads"]:
        sent = [m for m in await messages(db, lead_id=lead["lead_id"], kind="sequence") if m.status == "sent"]
        assert len(sent) == (3 if not lead["outcome"] else {"not_now": 2, "wrong_person": 2}.get(
            lead["outcome"], len(sent)))
        assert len(sent) < 3 or not lead["outcome"]
    # A simulated "remove me" does not block the real person
    assert {x["status"] for x in (await client.get("/api/leads")).json()["items"]} == {"active"}

    again = (await client.post(f"{url}/reset")).json()
    assert again["status"] == "review" and again["stats"]["ready"] == 10 and again["stats"]["sent"] == 0
    assert not await messages(db, kind="reply")


async def test_ai_writes_judges_and_never_leaves_placeholders(client, ai):
    def work(prompt):
        low = "Rahul" in prompt
        body = "Hi [Name], hello" if low else "Hi Priya, congratulations on the Series B."
        return {"fit": "low" if low else "high", "fit_reason": "Because",
                "emails": [{"subject": "Hi", "body": body}] * 2}

    ai.answers = {"LeadWork": work, "Design": {"name": "Support teams", "why": "Two are enough.", "steps": [
        {"id": "a", "type": "email", "purpose": "Hello", "next": "b"},
        {"id": "b", "type": "wait", "hours": 1, "next": "c"},
        {"id": "c", "type": "email", "purpose": "Follow up"}]}}
    campaign = await prepared(client)
    assert campaign["name"] == "Support teams"
    assert campaign["workflow"][1]["hours"] == 24  # never two emails within a day
    priya, rahul = campaign["leads"]
    assert (priya["fit"], priya["status"]) == ("high", "ready")
    # A draft with an unfilled placeholder is thrown away, along with its verdict
    assert (rahul["fit"], rahul["status"]) == ("medium", "ready")
    assert any("Series B" in p for p in ai.prompts)


async def test_poor_fit_is_left_out_until_included(client, ai, db):
    ai.answers = {"LeadWork": {"fit": "low", "fit_reason": "A student", "emails": [{"subject": "s", "body": "b"}] * 4}}
    campaign = await prepared(client)
    url = f"/api/campaigns/{campaign['id']}"
    assert campaign["stats"]["skipped"] == 2
    assert (await client.post(f"{url}/approve", json={})).status_code == 409
    await client.post(f"{url}/leads/{campaign['leads'][0]['id']}/include")
    await client.post(f"{url}/approve", json={})
    await ticks(1)
    assert {m.lead_id for m in await messages(db, status="sent")} == {campaign["leads"][0]["lead_id"]}


async def test_change_request_in_plain_words(client, ai):
    ai.answers = {"LeadWork": lambda p: {"fit": "high", "fit_reason": "", "emails": [
        {"subject": "s", "body": "short" if "Keep it short" in p else "long"}] * 4}}
    campaign = await prepared(client)
    first, second = (x["id"] for x in campaign["leads"])
    url = f"/api/campaigns/{campaign['id']}"
    ai.answers["Changes"] = {"answer": "Shorter now, and Rahul is out.", "skip_ids": [second, 999],
                             "rewrite_everyone": True, "guidance": "Keep it short"}
    res = await client.post(f"{url}/instruct", json={"text": "shorter, and drop Rahul"})
    assert res.json()["status"] == "preparing"
    await worker.prepare_tick()
    after = (await client.get(url)).json()
    assert after["status"] == "review" and [x["status"] for x in after["leads"]] == ["ready", "skipped"]
    work = (await client.get(f"{url}/leads/{first}")).json()
    assert [m["body"] for m in work["messages"]] == ["short"] * 4


async def test_edited_email_is_what_goes_out(client, db):
    campaign = await prepared(client)
    url = f"/api/campaigns/{campaign['id']}"
    work = (await client.get(f"{url}/leads/{campaign['leads'][0]['id']}")).json()
    msg = work["messages"][0]
    res = await client.put(f"/api/messages/{msg['id']}", json={"subject": "My\nsubject", "body": "Mine! Buy now!"})
    assert res.json()["subject"] == "My subject" and len(res.json()["warnings"]) == 2
    await client.post(f"{url}/approve", json={})
    await ticks(1)
    sent = (await messages(db, id=msg["id"]))[0]
    assert (sent.status, sent.body, sent.source) == ("sent", "Mine! Buy now!", "person")
    follow_up = (await messages(db, enrollment_id=sent.enrollment_id, node="bye"))[0]
    assert follow_up.subject == "Re: My subject"
    assert (await client.put(f"/api/messages/{msg['id']}", json={"subject": "x", "body": "y"})).status_code == 409


async def test_pause_holds_everything(client, db):
    campaign = await prepared(client)
    url = f"/api/campaigns/{campaign['id']}"
    await client.post(f"{url}/approve", json={})
    await client.post(f"{url}/pause")
    await ticks(2)
    assert not await messages(db, status="sent")
    await client.post(f"{url}/resume")
    await ticks(1)
    assert len(await messages(db, status="sent")) == 2


async def test_two_workers_never_take_the_same_lead(client):
    campaign = await prepared(client)
    await client.post(f"/api/campaigns/{campaign['id']}/approve", json={})
    first, second = await queue.claim_sending(10), await queue.claim_sending(10)
    assert len(first) == 2 and second == []


async def test_crash_while_sending_is_reported_not_repeated(client, db):
    campaign = await prepared(client)
    await client.post(f"/api/campaigns/{campaign['id']}/approve", json={})
    await db.execute(update(Message).where(Message.node == "intro").values(status="sending"))
    await db.commit()
    await ticks(1)
    assert {m.status for m in await messages(db, node="intro")} == {"failed"}
    rows = (await client.get(f"/api/campaigns/{campaign['id']}")).json()["leads"]
    assert {x["status"] for x in rows} == {"failed"} and "may or may not" in rows[0]["note"]


async def test_expired_lock_is_picked_up_again(client, db):
    campaign = await prepared(client)
    await client.post(f"/api/campaigns/{campaign['id']}/approve", json={})
    await db.execute(update(Enrollment).values(locked_until=utcnow() - dt.timedelta(seconds=1)))
    await db.commit()
    assert len(await queue.claim_sending(10)) == 2


async def test_live_needs_everything_in_place(client):
    campaign = await prepared(client)
    res = await client.post(f"/api/campaigns/{campaign['id']}/approve", json={"live": True})
    assert res.status_code == 400 and "mailbox" in res.json()["detail"] and "postal address" in res.json()["detail"]


async def test_demo_cannot_send_or_connect_a_mailbox():
    async with make_client() as c:
        assert (await c.post("/api/auth/demo")).json()["demo"] is True
        campaign = await prepared(c)
        res = await c.post(f"/api/campaigns/{campaign['id']}/approve", json={"live": True})
        assert res.status_code == 400 and "demo" in res.json()["detail"]
        res = await c.put("/api/settings/mailbox", json={"email": "a@example.com", "password": "x"})
        assert res.status_code == 403


async def test_old_demos_are_deleted(client, db):
    async with make_client() as c:
        await c.post("/api/auth/demo")
        await prepared(c)
        from app.models import Workspace
        await db.execute(update(Workspace).where(Workspace.is_demo)
                         .values(created_at=utcnow() - dt.timedelta(days=2)))
        await db.commit()
        await worker.clean_up()
        assert (await c.get("/api/auth/me")).status_code == 401
    assert (await client.get("/api/auth/me")).status_code == 200
    assert not (await db.scalars(select(Campaign))).all()
