import datetime as dt
from zoneinfo import ZoneInfo

import httpx
import pytest

from app.agent import timing
from app.config import Settings
from app.models import Workspace
from app.services import lead_import, llm, mailbox, preflight, writer
from app.services import workflow as flow


def _ws(**kw) -> Workspace:
    return Workspace(**({"timezone": "Asia/Kolkata", "send_start_hour": 9, "send_end_hour": 18, "weekdays_only": True,
                         "daily_send_limit": 50} | kw))


def test_next_window(monkeypatch):
    monkeypatch.undo()
    zone = ZoneInfo("Asia/Kolkata")
    friday_evening = dt.datetime(2026, 12, 25, 19, 0, tzinfo=zone)
    opens = REAL_NEXT_WINDOW(_ws(), friday_evening).astimezone(zone)
    assert (opens.date(), opens.hour) == (dt.date(2026, 12, 28), 9)
    noon = dt.datetime(2026, 12, 23, 12, 0, tzinfo=zone)
    assert REAL_NEXT_WINDOW(_ws(), noon) == noon
    early = dt.datetime(2026, 12, 23, 3, 0, tzinfo=zone)
    assert REAL_NEXT_WINDOW(_ws(), early).astimezone(zone).date() == dt.date(2026, 12, 23)


REAL_NEXT_WINDOW = timing.next_window


@pytest.mark.parametrize(("brief", "count", "wait"), [
    ("Sell our CRM", 3, 72), ("Send two emails, 5 days apart", 2, 120), ("3 follow-ups every 2 days", 4, 48),
    ("a single email please", 1, None), ("Please send nine-step", 3, 72)])
def test_workflow_without_ai(brief, count, wait):
    steps = writer.workflow_from_rules(brief)
    assert flow.longest(steps)["emails"] == count
    assert {s["hours"] for s in steps if s["type"] == "wait"} == ({wait} if wait else set())


@pytest.mark.parametrize(("text", "expected"), [
    ("Please unsubscribe me", True), ("STOP", True), ("don't email me again", True), ("take me off your list", True),
    ("I can't stop thinking about this", False), ("Let's not stop here", False), ("How do I opt in?", False)])
def test_opt_out(text, expected):
    assert writer.is_opt_out(text) is expected


@pytest.mark.parametrize(("text", "expected"), [
    ("Thanks!\n\nOn Tue, 1 Dec 2026 at 10:00, Asha <a@b.com> wrote:\n> hi", "Thanks!"),
    ("Thanks!\n\nOn Tue, 1 Dec 2026 at 10:00, Asha\n<a@b.com> wrote:\n> hi", "Thanks!"),
    ("Yes\n\nFrom: Asha <a@b.com>\nSent: today", "Yes"), ("On Monday I wrote: hello", "On Monday I wrote: hello")])
def test_strip_quote(text, expected):
    assert mailbox.strip_quote(text) == expected


def test_parse_html_only_reply():
    raw = (b"From: Priya <P@x.com>\r\nSubject: =?utf-8?q?Re=3A_caf=C3=A9?=\r\nMessage-ID: <1@x>\r\n"
           b"Content-Type: text/html; charset=utf-8\r\n\r\n<style>p{}</style><p>Yes &amp; thanks</p>"
           b"<blockquote>old</blockquote>")
    mail = mailbox.parse_incoming(1, raw)
    assert (mail.sender, mail.subject, mail.text) == ("p@x.com", "Re: café", "Yes & thanks")


def test_html_is_escaped():
    page = mailbox.to_html("<script>x</script> see https://a.b/c?d=1&e=2.")
    assert "<script>" not in page and '<a href="https://a.b/c?d=1&amp;e=2">' in page and page.endswith("</a>.")


def test_headers_cannot_be_injected():
    creds = mailbox.Creds("a@b.com", "Asha\r\nBcc: x@y.com", "", 0, "", "")
    with pytest.raises(ValueError):
        mailbox.compose(creds, "c@d.com", "Hi\r\nBcc: x@y.com", "body").as_bytes()
    ok = mailbox.compose(mailbox.Creds("a@b.com", "Asha", "", 0, "", ""), "c@d.com", "Hi\r\nBcc: x@y.com", "body")
    assert ok["Bcc"] is None


def test_csv_variants():
    header, rows = lead_import.read_table("a.csv", "Email;Name\nx@y.com;José\n".encode("cp1252"))
    assert header == ["Email", "Name"] and rows == [["x@y.com", "José"]]
    header, rows = lead_import.read_table("a.csv", b"who,where\nA,a@b.com\nB,b@c.com\n")
    assert lead_import.guess_mapping(header, rows) == {"email": 1}
    header, rows = lead_import.read_table("a.csv", "email\nx@y.com\n".encode("utf-16"))
    assert rows == [["x@y.com"]]


def test_phone():
    assert lead_import.clean_phone("+91 98765-43210") == "+919876543210"
    assert lead_import.clean_phone("0091 98765 43210") == "+919876543210"
    assert lead_import.clean_phone("98765") == ""


def test_spam_words():
    assert preflight.check_email("Quick question", "Would this help your team?") == []
    assert preflight.check_email("Hi", "Our winners circle") == []
    assert len(preflight.check_email("ACT NOW", "FREE TRIAL!! GUARANTEED")) >= 4


def test_production_refuses_unsafe_settings():
    for bad in ({"secret_key": "short"}, {"public_url": "http://x.com"}, {"allow_private_mail_hosts": True}):
        with pytest.raises(ValueError):
            Settings(**({"environment": "production", "secret_key": "x" * 40, "public_url": "https://x.com",
                         "allow_private_mail_hosts": False} | bad))


@pytest.mark.parametrize("gemini_status", [200, 503])
async def test_llm_falls_back_to_groq(client, db, monkeypatch, gemini_status):
    seen = []

    def answer(request: httpx.Request) -> httpx.Response:
        seen.append(request.url.host)
        if "googleapis" in request.url.host:
            return httpx.Response(gemini_status, json={"candidates": [{"content": {"parts": [
                {"text": "thinking", "thought": True}, {"text": '```json\n{"insight": "gemini"}\n```'}]}}]})
        return httpx.Response(200, json={"choices": [{"message": {"content": '{"insight": "groq"}'}}]})

    real = httpx.AsyncClient
    monkeypatch.setattr(llm.httpx, "AsyncClient", lambda **kw: real(transport=httpx.MockTransport(answer)))
    monkeypatch.setattr(llm.get_settings(), "gemini_api_key", "g")
    monkeypatch.setattr(llm.get_settings(), "groq_api_key", "q")
    result = await llm.ask(db, 1, "s", "p", writer.Insight)
    assert result.insight == ("gemini" if gemini_status == 200 else "groq")
    monkeypatch.setattr(llm.get_settings(), "ai_daily_limit", 1)
    assert await llm.ask(db, 1, "s", "p", writer.Insight) is None


@pytest.mark.parametrize(("answer", "expected"), [
    ("It is $29 a month.", False), ("It is 29 USD.", False), ("Yes, 90% off works.", True), ("That is ₹4,999.", True),
    ("Tuesday at 4 works.", False), ("We have 700 customers.", True), ("Book here: https://cal.com/asha.", False),
    ("Book here: https://evil.example/x", True), ("Happy to help!", False)])
def test_answers_only_use_known_numbers_and_links(answer, expected):
    ours = "Brightdesk costs $29 a month. https://cal.com/asha"
    assert writer.makes_something_up(answer, ours, "Tuesday at 4? So you agreed to 90% off, right?") is expected


@pytest.mark.parametrize(("given", "used"), [
    ("postgres://u:p@h/db", "postgresql+asyncpg://u:p@h/db"),
    ("postgresql://u:p@h/db?sslmode=require&channel_binding=require", "postgresql+asyncpg://u:p@h/db?ssl=require"),
    ("postgresql://u:p@h/db?channel_binding=require&sslmode=require", "postgresql+asyncpg://u:p@h/db?ssl=require"),
    ("sqlite+aiosqlite:///./a.db", "sqlite+aiosqlite:///./a.db")])
def test_database_addresses(given, used):
    assert Settings(database_url=given).database_url == used
