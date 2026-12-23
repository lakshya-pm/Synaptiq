"""Real sending, against a local mail server."""
import datetime as dt
import email
import email.policy
import re

import pytest
from aiosmtpd.controller import Controller
from sqlalchemy import select, update

from app.agent import replies
from app.models import Enrollment, Lead, Message, Workspace, utcnow
from app.services import mailbox
from tests.conftest import make_client, prepared, ticks


class Server:
    def __init__(self):
        self.mails, self.refuse, self.reject_with = [], set(), None

    async def handle_RCPT(self, server, session, envelope, address, options):
        if address in self.refuse:
            return "550 No such user"
        envelope.rcpt_tos.append(address)
        return "250 OK"

    async def handle_DATA(self, server, session, envelope):
        if self.reject_with:
            return self.reject_with
        self.mails.append(email.message_from_bytes(envelope.content, policy=email.policy.default))
        return "250 OK"


@pytest.fixture
def smtp():
    server = Server()
    controller = Controller(server, hostname="127.0.0.1", port=8026)
    controller.start()
    yield server
    controller.stop()


@pytest.fixture
async def ready(client, smtp, db):
    profile = (await client.get("/api/settings")).json()
    profile.pop("mailbox")
    res = await client.put("/api/settings", json={
        **profile, "postal_address": "1 Road, Pune", "calendar_url": "https://cal.com/asha"})
    assert res.status_code == 200, res.text
    res = await client.put("/api/settings/mailbox", json={
        "provider": "other", "email": "asha@example.com", "password": "secret-pass", "smtp_host": "127.0.0.1",
        "smtp_port": 8026})
    assert res.status_code == 200 and res.json()["mailbox"]["connected"], res.text
    assert "secret-pass" not in res.text
    return client


async def start(client) -> dict:
    campaign = await prepared(client)
    res = await client.post(f"/api/campaigns/{campaign['id']}/approve", json={"live": True})
    assert res.status_code == 200, res.text
    return campaign


async def make_due(db) -> None:
    await db.execute(update(Enrollment).values(run_at=utcnow()))
    await db.execute(update(Message).values(not_before=utcnow()))
    await db.commit()


def reply(sent, text: str, **header) -> tuple[mailbox.Incoming, mailbox.Header]:
    refs = [sent["Message-ID"]] if sent else []
    sender = header.pop("sender", "priya@acme.example.com")
    return (mailbox.Incoming(1, sender, "Re: hello", f"<{hash(text)}@acme>", text, header.pop("raw_ids", []),
                             header.pop("permanent", False)),
            mailbox.Header(1, sender, refs, header.pop("automatic", False)))


async def receive(db, *args, **kwargs) -> None:
    ws = await db.scalar(select(Workspace).execution_options(populate_existing=True))
    await replies.receive(db, ws, *reply(*args, **kwargs))
    db.expire_all()


async def test_sequence_with_threading_footer_and_waits(ready, smtp, db):
    await start(ready)
    await ticks(3)
    assert len(smtp.mails) == 2  # the follow-up waits its three days
    first = next(m for m in smtp.mails if m["To"] == "priya@acme.example.com")
    text = first.get_body(("plain",)).get_content()
    assert first["From"] == "Asha <asha@example.com>" and "1 Road, Pune" in text and "/unsubscribe/" in text
    assert first["List-Unsubscribe-Post"] == "List-Unsubscribe=One-Click"
    row = await db.scalar(select(Enrollment).limit(1))
    assert dt.timedelta(hours=71) < row.run_at - utcnow() < dt.timedelta(hours=73)
    await make_due(db)
    await ticks(1)
    second = [m for m in smtp.mails if m["To"] == "priya@acme.example.com"][1]
    assert second["In-Reply-To"] == first["Message-ID"] and second["Subject"] == f"Re: {first['Subject']}"


async def test_unsubscribe_link(ready, smtp, db):
    await start(ready)
    await ticks(1)
    link = re.search(r"/unsubscribe/([\w-]+)", smtp.mails[0].get_body(("plain",)).get_content())[1]
    async with make_client() as stranger:
        info = (await stranger.get(f"/api/public/unsubscribe/{link}")).json()
        assert info["company"] == "Brightdesk" and info["done"] is False
        assert (await stranger.post(f"/api/public/unsubscribe/{link}")).json() == {"done": True}
        assert (await stranger.post("/api/public/unsubscribe/nonsense")).status_code == 404
    await make_due(db)
    await ticks(2)
    assert len([m for m in smtp.mails if m["To"] == info["email"]]) == 1
    # Deleting the lead and importing the file again does not bring them back
    lead = (await ready.get("/api/leads", params={"status": "unsubscribed"})).json()["items"][0]
    await ready.post("/api/leads/delete", json={"ids": [lead["id"]]})
    again = await prepared(ready, f"email\n{info['email']}\nnew@new.example.com")
    assert [x["email"] for x in again["leads"]] == ["new@new.example.com"]


async def test_agent_answers_when_sure_and_asks_when_not(ready, smtp, db, ai):
    campaign = await start(ready)
    await ticks(1)
    first = next(m for m in smtp.mails if m["To"] == "priya@acme.example.com")
    ai.answers = {"ReplyWork": {"intent": "interested", "answer": "Great, pick a time.", "sure": True, "reason": "ok"}}
    await receive(db, first, "Sounds good\r\n")
    await make_due(db)
    await ticks(1)
    answer = smtp.mails[-1]
    assert answer["To"] == "priya@acme.example.com" and "pick a time" in answer.get_body(("plain",)).get_content()
    assert "Unsubscribe" not in answer.get_body(("plain",)).get_content() and answer["In-Reply-To"].endswith("@acme>")

    ai.answers = {"ReplyWork": {"intent": "question", "answer": "Let me check.", "sure": False, "reason": "No price"}}
    await receive(db, answer, "What does it cost?")
    count = len(smtp.mails)
    await make_due(db)
    await ticks(1)
    priya = (await ready.get("/api/inbox")).json()[0]
    assert priya["needs_you"] and priya["messages"][-1]["reason"] == "No price"
    sent_to_priya = [m for m in smtp.mails[count:] if m["To"] == "priya@acme.example.com"]
    assert not sent_to_priya  # neither the unsure answer nor another follow-up
    await ready.post(f"/api/inbox/{priya['id']}/answer", json={"body": "It is 10 a month."})
    await ticks(1)
    assert "10 a month" in smtp.mails[-1].get_body(("plain",)).get_content()
    stats = (await ready.get(f"/api/campaigns/{campaign['id']}")).json()["stats"]
    assert stats["replied"] == 1 and stats["needs_you"] == 0


async def test_auto_reply_off_means_a_person_decides(ready, smtp, db, ai):
    campaign = await prepared(ready)
    await ready.post(f"/api/campaigns/{campaign['id']}/approve", json={"live": True, "auto_reply": False})
    await ticks(1)
    ai.answers = {"ReplyWork": {"intent": "interested", "answer": "Great", "sure": True, "reason": "ok"}}
    await receive(db, None, "Yes please")  # found by who it is from, without a thread
    await make_due(db)
    before = len([m for m in smtp.mails if m["To"] == "priya@acme.example.com"])
    await ticks(1)
    assert len([m for m in smtp.mails if m["To"] == "priya@acme.example.com"]) == before
    assert (await ready.get("/api/inbox")).json()[0]["needs_you"]


async def test_opt_out_by_reply_needs_no_ai(ready, smtp, db, ai):
    ai.answers = {"ReplyWork": {"intent": "interested", "answer": "Buy!", "sure": True, "reason": ""}}
    await start(ready)
    await ticks(1)
    await receive(db, None, "Please stop emailing me.")
    assert (await db.scalar(select(Lead.status).where(Lead.email == "priya@acme.example.com"))) == "unsubscribed"
    assert not (await db.scalars(select(Message).where(Message.kind == "reply", Message.direction == "out"))).all()


async def test_out_of_office_keeps_going_and_strangers_are_ignored(ready, smtp, db):
    await start(ready)
    await ticks(1)
    await receive(db, None, "I am away", automatic=True)
    await receive(db, None, "Newsletter", sender="news@shop.example.com")
    assert {e.status for e in await db.scalars(select(Enrollment))} == {"active"}
    assert not (await db.scalars(select(Message).where(Message.direction == "in"))).all()


async def test_bounce_notice(ready, smtp, db):
    await start(ready)
    await ticks(1)
    first = next(m for m in smtp.mails if m["To"] == "priya@acme.example.com")
    await receive(db, None, "failed", sender="mailer-daemon@example.com", raw_ids=[first["Message-ID"]], permanent=True)
    assert (await db.scalar(select(Lead.status).where(Lead.email == "priya@acme.example.com"))) == "bounced"


class FakeInbox:
    """Answers like imaplib does, for a mailbox given as {uid: raw email}."""

    def __init__(self, mails: dict[int, bytes], validity: int = 7):
        self.mails, self.validity = mails, validity

    def status(self, *_):
        return "OK", [f'"INBOX" (UIDVALIDITY {self.validity} UIDNEXT {max(self.mails, default=0) + 1})'.encode()]

    def uid(self, command, uids, *what):
        if command == "SEARCH":  # like real servers, "9:*" returns the last email even if its number is lower
            first = int(uids.split()[1].split(":")[0])
            return "OK", [" ".join(str(u) for u in self.mails if u >= first or u == max(self.mails)).encode()]
        data = []
        for uid in map(int, uids.split(",")):
            raw = self.mails[uid]
            data += [(f"1 (UID {uid} BODY[] {{{len(raw)}}}".encode(), raw), b")"]
        return "OK", data

    def shutdown(self):
        pass

    logout = shutdown


async def test_reading_the_inbox(ready, smtp, db, monkeypatch):
    await start(ready)
    await ticks(1)
    sent = {m["To"]: m["Message-ID"] for m in smtp.mails}
    inbox = FakeInbox({
        4: b"From: priya@acme.example.com\r\nSubject: old\r\nMessage-ID: <4@x>\r\n\r\nFrom before we connected",
        5: b"From: news@shop.example.com\r\nSubject: Sale\r\nMessage-ID: <5@x>\r\n\r\nHello",
        # Priya answers from another address, so only the thread shows who it is
        6: f"From: P <private@home.example.com>\r\nIn-Reply-To: {sent['priya@acme.example.com']}\r\n"
           "Message-ID: <6@x>\r\nSubject: Re: hi\r\n\r\nTell me more\r\n\r\nOn Monday, Asha wrote:\r\n> hi".encode(),
        7: ("From: MAILER-DAEMON@example.com\r\nSubject: Undelivered\r\nMessage-ID: <7@x>\r\n"
            'Content-Type: multipart/report; report-type=delivery-status; boundary="b"\r\n\r\n'
            "--b\r\nContent-Type: text/plain\r\n\r\nSorry\r\n"
            "--b\r\nContent-Type: message/delivery-status\r\n\r\nReporting-MTA: dns; x\r\n\r\n"
            "Final-Recipient: rfc822; rahul@zed.example.com\r\nAction: failed\r\nStatus: 5.1.1\r\n\r\n"
            "--b\r\nContent-Type: text/rfc822-headers\r\n\r\n"
            f"Message-ID: {sent['rahul@zed.example.com']}\r\n\r\n--b--\r\n"
            ).encode()})
    monkeypatch.setattr(mailbox, "_open_inbox", lambda creds: inbox)
    await db.execute(update(Workspace).values(imap_host="imap.example.com", imap_uid_validity=7, imap_last_uid=4))
    await db.commit()
    for _ in range(2):  # reading again changes nothing
        await replies.poll_all()
    got = (await db.scalars(select(Message).where(Message.direction == "in"))).all()
    assert [m.body for m in got] == ["Tell me more"]
    db.expire_all()
    assert {x.email: x.status for x in await db.scalars(select(Lead))} == {
        "priya@acme.example.com": "active", "rahul@zed.example.com": "bounced"}
    # A renumbered inbox starts from now instead of reading everything again
    inbox.validity = 8
    await replies.poll_all()
    db.expire_all()
    ws = await db.scalar(select(Workspace))
    assert (ws.imap_uid_validity, ws.imap_last_uid) == (8, 7)


async def test_refused_address(ready, smtp, db):
    smtp.refuse.add("priya@acme.example.com")
    await start(ready)
    await ticks(1)
    states = {x.email: x.status for x in await db.scalars(select(Lead))}
    assert states == {"priya@acme.example.com": "bounced", "rahul@zed.example.com": "active"}


async def test_temporary_trouble_is_retried_and_mailbox_trouble_pauses(ready, smtp, db):
    campaign = await start(ready)
    smtp.reject_with = "451 Try later"
    await ticks(1)
    assert not smtp.mails
    smtp.reject_with = None
    await make_due(db)
    await ticks(1)
    assert len(smtp.mails) == 2
    smtp.reject_with = "554 Account disabled"
    await make_due(db)
    await ticks(1)
    now = (await ready.get(f"/api/campaigns/{campaign['id']}")).json()
    assert now["status"] == "paused" and "Account disabled" in now["pause_reason"]
    smtp.reject_with = None
    await ready.post(f"/api/campaigns/{campaign['id']}/resume")
    await make_due(db)
    await ticks(1)
    assert len(smtp.mails) == 4


async def test_daily_limit(ready, smtp, db):
    await db.execute(update(Workspace).values(daily_send_limit=1))
    await db.commit()
    await start(ready)
    await ticks(3)
    assert len(smtp.mails) == 1
    waiting = next(row for row in await db.scalars(select(Enrollment)) if row.path == ["intro"])
    assert waiting.run_at - utcnow() > dt.timedelta(hours=23)


async def test_wrong_mail_server_is_caught_when_connecting(client):
    res = await client.put("/api/settings/mailbox", json={
        "provider": "other", "email": "a@example.com", "password": "x", "smtp_host": "127.0.0.1", "smtp_port": 1})
    assert res.status_code == 400 and "Could not reach" in res.json()["detail"]


async def test_private_addresses_are_refused_outside_development(client, monkeypatch):
    monkeypatch.setattr(mailbox.get_settings(), "allow_private_mail_hosts", False)
    for host in ("127.0.0.1", "169.254.169.254", "10.0.0.1", "localhost"):
        res = await client.put("/api/settings/mailbox", json={
            "provider": "other", "email": "a@example.com", "password": "x", "smtp_host": host})
        assert res.status_code == 400 and "not a public mail server" in res.json()["detail"]


async def test_opens_are_counted(ready, smtp, db):
    await start(ready)
    await ticks(1)
    pixel = re.search(r"/api/public/open/[\w-]+\.png", smtp.mails[0].get_body(("html",)).get_content())[0]
    async with make_client() as stranger:
        assert (await stranger.get(pixel)).headers["content-type"] == "image/gif"
        assert (await stranger.get("/api/public/open/nope.png")).status_code == 200
    assert [m.open_count for m in await db.scalars(select(Message).where(Message.status == "sent"))].count(1) == 1


