"""The workflow is what runs: the agent designs it, every lead follows it, and a change to it changes what happens."""
import datetime as dt

import pytest
from sqlalchemy import select, update

from app import worker
from app.models import Enrollment, Lead, Message, utcnow
from app.services import workflow as flow
from tests.conftest import make_client, prepared, ticks
from tests.test_live import make_due, ready, smtp  # noqa: F401  (fixtures)


def email(id_, following="end", purpose="Say hello"):
    return {"id": id_, "type": "email", "purpose": purpose, "next": following}


def wait(id_, following, days=3):
    return {"id": id_, "type": "wait", "hours": days * 24, "next": following}


def check(id_, what, yes="end", no="end", words=()):
    return {"id": id_, "type": "check", "check": what, "yes": yes, "no": no, "words": list(words)}


def tidy(steps, **kwargs):
    return flow.tidy([flow.Step(**s) for s in steps], **kwargs)


SPLIT = [check("boss", "mentions", "a", "b", ["CTO"]), email("a", "w", "For the boss"), email("b", "w", "For others"),
         wait("w", "opened"), check("opened", "opened", "c", "call"), email("c", purpose="They read it"),
         {"id": "call", "type": "person", "purpose": "Give them a call"}]


async def save(client, campaign, steps):
    return await client.put(f"/api/campaigns/{campaign['id']}/workflow", json={"steps": steps})


async def written(client, campaign):
    for _ in range(3):
        await worker.prepare_tick()
    return (await client.get(f"/api/campaigns/{campaign['id']}")).json()


async def emails(db, **where) -> dict:
    query = select(Message).where(Message.kind == "sequence").execution_options(populate_existing=True)
    return {(m.lead_id, m.node): m for m in await db.scalars(query.filter_by(**where))}


@pytest.mark.parametrize(("steps", "words"), [
    ([email("a", "w"), wait("w", "a")], "circle"),
    ([email("a", "b"), email("b")], "at least a day between two emails"),
    ([email("a", "q"), check("q", "good_fit", "b"), email("b")], "at least a day between two emails"),
    ([email("a", "nowhere")], "does not exist"),
    ([email("a"), email("a")], "same name"),
    ([email("end")], "same name"),
    ([wait("w", "end")], "at least one email"),
    ([email("a", purpose=" ")], "what each email should achieve"),
    ([email("a", "w"), wait("w", "q"), check("q", "good_fit", "b", "b"), email("b")], "same step"),
    ([check("q", "opened", "a"), email("a")], "needs an email before it"),
    ([check("p", "good_fit", "a", "w"), email("a", "w"), wait("w", "q"), check("q", "opened", "b"), email("b")],
     "needs an email before it"),
    ([email("a", "q"), check("q", "opened", "p"), {"id": "p", "type": "person"}], "needs a wait before it"),
    ([check("q", "mentions", "a", words=[" "]), email("a")], "which words"),
    ([s for i in range(6) for s in (email(f"e{i}", f"w{i}"), wait(f"w{i}", f"e{i + 1}" if i < 5 else "end"))],
     "more than 5 emails"),
    ([], "between 1 and 20"),
])
def test_workflows_that_cannot_run_say_why(steps, words):
    with pytest.raises(flow.WorkflowProblem, match=words):
        tidy(steps)


def test_small_mistakes_by_the_ai_are_repaired():
    steps = tidy([email("first mail", "q"), check("q", "opened", "b", "gone"), email("b", "c"), email("c"),
                  email("lost")], repair=True)
    assert [s["type"] for s in steps] == ["email", "wait", "check", "email", "wait", "email"]  # and "lost" is dropped
    assert steps[2]["no"] == "end" and flow.longest(steps) == {"emails": 3, "days": 6}
    # A question that makes no sense is skipped, also at the very start
    assert [s["type"] for s in tidy([check("q", "opened", "end", "a"), email("a")], repair=True)] == ["email"]
    with pytest.raises(flow.WorkflowProblem):
        tidy([email("a", "w"), wait("w", "a")], repair=True)
    assert tidy(steps := tidy(SPLIT)) == steps  # tidying twice changes nothing


def test_when_an_email_goes_out_in_words():
    steps = tidy(SPLIT)
    assert flow.when(steps, "a") == "First email, if their details mention CTO"
    assert flow.when(steps, "c") == "3 days after the last email, if they opened it"


def test_words_are_matched_whole():
    def fits(title, *words):
        return flow.walk([check("q", "mentions", "a", "b", words)], "q", Lead(title=title, company="", notes=""), "",
                         False)[-1] == "a"
    assert fits("Co-founders", "founder") and fits("cto", "CTO") and fits("C++ lead", "c++")
    assert not fits("Editor", "it") and not fits("Director", "cto")


async def test_everyone_follows_their_own_branch(ready, smtp, db):  # noqa: F811
    campaign = await prepared(ready)
    res = await save(ready, campaign, SPLIT)
    assert res.status_code == 200 and res.json()["status"] == "preparing"
    campaign = await written(ready, campaign)
    assert campaign["status"] == "review"
    priya, rahul = (x["lead_id"] for x in campaign["leads"])  # a CTO and a VP
    assert set(await emails(db)) == {(priya, "a"), (priya, "c"), (rahul, "b"), (rahul, "c")}

    url = f"/api/campaigns/{campaign['id']}"
    await ready.post(f"{url}/approve", json={"live": True})
    await ticks(1)
    assert len(smtp.mails) == 2
    await db.execute(update(Message).where(Message.lead_id == priya, Message.node == "a").values(open_count=2))
    await db.commit()
    await ticks(1)
    assert len(smtp.mails) == 2  # the wait is real
    await make_due(db)
    await ticks(1)
    assert len(smtp.mails) == 3 and smtp.mails[2]["To"] == "priya@acme.example.com"
    first = next(m for m in smtp.mails if m["To"] == "priya@acme.example.com")
    assert smtp.mails[2]["In-Reply-To"] == first["Message-ID"]
    assert smtp.mails[2]["Subject"] == f"Re: {first['Subject']}"

    done = (await ready.get(url)).json()
    assert done["status"] == "completed" and done["stats"]["handed"] == 1
    states = {x["lead_id"]: (x["status"], x["at"], x["note"], x["emails"]) for x in done["leads"]}
    assert states == {priya: ("completed", "end", "", 2), rahul: ("handed", "call", "Give them a call", 1)}
    seen = done["progress"]["steps"]
    assert seen["w"] == {"been": 2, "here": 0, "sent": 0, "opened": 0, "replied": 0}
    assert seen["a"]["sent"] == seen["a"]["opened"] == 1 and seen["b"]["opened"] == 0
    assert {"from": "opened", "to": "call", "count": 1} in done["progress"]["links"]
    diary = [e["text"] for e in (await ready.get(f"{url}/events")).json()]
    assert "Your turn with Rahul Mehta: Give them a call" in diary


async def test_a_change_only_rewrites_what_changed(client, db):
    campaign = await prepared(client)
    lead = campaign["leads"][0]["lead_id"]
    before = (await emails(db))[lead, "intro"]
    await client.put(f"/api/messages/{before.id}", json={"subject": "Mine", "body": "My own words"})
    steps = campaign["workflow"]
    steps[-1]["purpose"] = "Offer a free trial"
    old = (await emails(db))[lead, "bye"].id
    assert (await save(client, campaign, steps)).json()["status"] == "preparing"
    campaign = await written(client, campaign)
    after = await emails(db)
    assert after[lead, "intro"].body == "My own words"
    assert after[lead, "bye"].id != old and after[lead, "bye"].purpose == "Offer a free trial"
    assert after[lead, "bye"].subject == "Re: Mine"
    # Only a different wait: nothing has to be written, so the approval stays where it is
    steps = [{**s, "hours": 120} if s["type"] == "wait" else s for s in campaign["workflow"]]
    changed = (await save(client, campaign, steps)).json()
    assert changed["status"] == "review" and changed["most"] == {"emails": 3, "days": 10}


async def test_changing_it_while_leads_are_halfway(ready, smtp, db):  # noqa: F811
    campaign = await prepared(ready)
    url = f"/api/campaigns/{campaign['id']}"
    await ready.post(f"{url}/approve", json={"live": True})
    await ticks(1)
    assert (await save(ready, campaign, SPLIT)).status_code == 409  # not while it is running
    await ready.post(f"{url}/pause")

    # A longer wait moves the people who are in it
    steps = [{**s, "hours": 240} if s["id"] == "wait1" else s for s in campaign["workflow"]]
    assert (await save(ready, campaign, steps)).status_code == 200
    rows = (await db.scalars(select(Enrollment))).all()
    assert all(dt.timedelta(days=9) < row.run_at - utcnow() <= dt.timedelta(days=10) for row in rows)

    # Their step is gone: they carry on with the next one that is left, which is new to them
    await save(ready, campaign, [email("intro", "w9", campaign["workflow"][0]["purpose"]), wait("w9", "bye", 1),
                                 email("bye", purpose="One last try")])
    assert (await ready.post(f"{url}/resume")).status_code == 409  # it is still writing
    paused = await written(ready, campaign)
    assert paused["status"] == "paused" and paused["stats"]["preparing"] == 0
    assert {x["at"] for x in paused["leads"]} == {"bye"}
    await ready.post(f"{url}/resume")
    await ticks(2)
    assert len(smtp.mails) == 4 and (await ready.get(url)).json()["status"] == "completed"
    assert {m.purpose for m in (await emails(db, node="bye")).values()} == {"One last try"}


async def test_nobody_gets_the_same_email_twice_after_a_change(ready, smtp, db):  # noqa: F811
    campaign = await prepared(ready)
    url = f"/api/campaigns/{campaign['id']}"
    await ready.post(f"{url}/approve", json={"live": True})
    await ticks(1)
    await ready.post(f"{url}/pause")
    intro = campaign["workflow"][0]["purpose"]
    # Everyone is waiting at wait1, which now leads to the email they already had
    await save(ready, campaign, [email("new", "wait1", "A new start"), wait("wait1", "intro"),
                                 email("intro", "end", intro)])
    await written(ready, campaign)
    await ready.post(f"{url}/resume")
    await make_due(db)
    await ticks(2)
    assert len(smtp.mails) == 2


async def test_practice_goes_both_ways_and_starts_over_after_a_change(client, db):
    csv = "name,email\n" + "\n".join(f"Lead {i},lead{i}@x{i}.example.com" for i in range(9))
    campaign = await prepared(client, csv)
    url = f"/api/campaigns/{campaign['id']}"
    await client.post(f"{url}/approve", json={})
    await ticks(2)
    await client.post(f"{url}/pause")
    halfway = (await client.get(url)).json()["progress"]
    assert halfway["steps"]["warm"]["been"] and halfway["steps"]["again"]["been"]
    assert (await save(client, campaign, SPLIT)).status_code == 200
    assert (await client.post(f"{url}/reset")).json()["status"] == "preparing"
    again = await written(client, campaign)
    assert again["status"] == "review" and again["stats"]["ready"] == 9
    assert {node for _, node in await emails(db)} == {"b", "c"}  # nobody here is a CTO
    await client.post(f"{url}/approve", json={})
    await ticks(8)
    assert (await client.get(url)).json()["status"] == "completed"


async def test_people_the_workflow_does_not_write_to_are_left_out(client, ai):
    ai.answers = {"Design": {"name": "", "why": "Only bosses.", "steps": [check("q", "mentions", "a", words=["CTO"]),
                                                                        email("a")]},
                  "LeadWork": {"fit": "high", "fit_reason": "", "emails": [{"subject": "s", "body": "b"}]}}
    campaign = await prepared(client)
    assert [(x["status"], x["note"]) for x in campaign["leads"]] == [
        ("ready", ""), ("skipped", "The workflow has no email for them")]


async def test_ai_corrects_a_workflow_that_cannot_run(client, ai):
    loop = {"name": "x", "why": "", "steps": [email("a", "w"), wait("w", "a")]}
    ai.answers = {"Design": lambda p: {**loop, "steps": [email("a")]} if "round in a circle" in p else loop,
                  "LeadWork": {"fit": "high", "fit_reason": "", "emails": [{"subject": "s", "body": "b"}]}}
    campaign = await prepared(client)
    assert [s["type"] for s in campaign["workflow"]] == ["email"]


async def test_changing_the_workflow_in_plain_words(client, ai):
    ai.answers = {"LeadWork": {"fit": "high", "fit_reason": "", "emails": [{"subject": "s", "body": "b"}] * 4}}
    campaign = await prepared(client)
    url = f"/api/campaigns/{campaign['id']}"
    ai.answers["Changes"] = {"answer": "One email it is.", "workflow": [campaign["workflow"][0] | {"next": "end"}]}
    res = (await client.post(f"{url}/instruct", json={"text": "just one email"})).json()
    assert res["status"] == "review" and res["most"]["emails"] == 1  # it was already written
    ai.answers["Changes"] = {"answer": "Done.", "workflow": [email("a", "w"), wait("w", "a")]}
    res = await client.post(f"{url}/instruct", json={"text": "again and again"})
    assert res.status_code == 400 and "circle" in res.json()["detail"]


async def test_other_customers_cannot_change_it(client):
    campaign = await prepared(client)
    async with make_client() as stranger:
        await stranger.post("/api/auth/demo")
        assert (await save(stranger, campaign, SPLIT)).status_code == 404
    res = await save(client, campaign, [email("a", "a")])
    assert res.status_code == 400 and "circle" in res.json()["detail"]
