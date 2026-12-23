import datetime as dt

from sqlalchemy import select, update

from app.api.auth import make_reset_link
from app.models import User, Workspace, utcnow
from tests.conftest import make_client, prepared


async def test_sign_in_and_out(client):
    async with make_client() as c:
        assert (await c.get("/api/auth/me")).status_code == 401
        bad = await c.post("/api/auth/login", json={"email": "asha@example.com", "password": "wrong"})
        unknown = await c.post("/api/auth/login", json={"email": "who@example.com", "password": "wrong"})
        assert (bad.status_code, bad.json()) == (unknown.status_code, unknown.json()) == (401, bad.json())
        res = await c.post("/api/auth/login", json={"email": "ASHA@example.com", "password": "correct horse"})
        assert res.status_code == 200 and "httponly" in res.headers["set-cookie"].lower()
        token = c.cookies["synaptiq_session"]
        await c.post("/api/auth/logout")
        assert (await c.get("/api/auth/me", cookies={"synaptiq_session": token})).status_code == 401


async def test_signup_rules(client):
    async with make_client() as c:
        body = {"name": "B", "email": "asha@example.com", "password": "long enough"}
        assert (await c.post("/api/auth/signup", json=body)).status_code == 409
        res = await c.post("/api/auth/signup", json={**body, "email": "b@example.com", "password": "short"})
        assert res.status_code == 422 and "Password" in res.json()["detail"]


async def test_lockout(client):
    async with make_client() as c:
        for _ in range(10):
            await c.post("/api/auth/login", json={"email": "asha@example.com", "password": "wrong"})
        good = {"email": "asha@example.com", "password": "correct horse"}
        assert (await c.post("/api/auth/login", json=good)).status_code == 429


async def test_reset_link_works_once_and_signs_out_everywhere(client, db):
    link = await make_reset_link(db, await db.scalar(select(User)))
    body = {"token": link.partition("token=")[2], "password": "a new password"}
    assert (await client.post("/api/auth/reset", json=body)).status_code == 204
    assert (await client.post("/api/auth/reset", json=body)).status_code == 400
    assert (await client.get("/api/auth/me")).status_code == 401
    good = {"email": "asha@example.com", "password": "a new password"}
    assert (await client.post("/api/auth/login", json=good)).status_code == 200


async def test_customers_cannot_reach_each_other(client):
    campaign = await prepared(client)
    lead = campaign["leads"][0]
    url = f"/api/campaigns/{campaign['id']}"
    message = (await client.get(f"{url}/leads/{lead['id']}")).json()["messages"][0]
    async with make_client() as other:
        await other.post("/api/auth/signup", json={
            "name": "Eve", "email": "eve@example.com", "password": "correct horse", "company": "Evil"})
        assert (await other.get("/api/campaigns")).json() == []
        assert (await other.get("/api/leads")).json()["total"] == 0
        assert (await other.get("/api/inbox")).json() == []
        tries = [("GET", url), ("GET", f"{url}/events"), ("GET", f"{url}/leads/{lead['id']}"),
                 ("POST", f"{url}/approve"), ("POST", f"{url}/pause"), ("POST", f"{url}/resume"),
                 ("POST", f"{url}/reset"), ("POST", f"{url}/ask-first"), ("POST", f"{url}/instruct"), ("DELETE", url),
                 ("POST", f"{url}/leads/{lead['id']}/exclude"), ("PUT", f"/api/messages/{message['id']}"),
                 ("POST", f"/api/inbox/{lead['id']}/answer"), ("POST", f"/api/inbox/{lead['id']}/dismiss"),
                 ("GET", f"/api/leads/{lead['lead_id']}"), ("POST", f"/api/leads/{lead['lead_id']}/unsubscribe")]
        for method, path in tries:
            res = await other.request(method, path, json={"text": "hello", "subject": "s", "body": "b"})
            assert res.status_code == 404, f"{method} {path} gave {res.status_code}"
        assert (await other.post("/api/leads/delete", json={"ids": [lead["lead_id"]]})).json() == {"deleted": 0}


async def test_everything_private_needs_a_session():
    from main import app

    public = {"/api/health", "/api/auth/signup", "/api/auth/login", "/api/auth/logout", "/api/auth/demo",
              "/api/auth/forgot", "/api/auth/reset"}
    async with make_client() as c:
        checked = 0
        for path, methods in app.openapi()["paths"].items():
            if path in public or path.startswith("/api/public/"):
                continue
            for method in methods:
                url = path.replace("{action}", "include")
                for name in ("campaign_id", "enrollment_id", "message_id", "lead_id"):
                    url = url.replace(f"{{{name}}}", "1")
                assert (await c.request(method.upper(), url)).status_code == 401, f"{method} {path}"
                checked += 1
        assert checked > 20


async def test_delete_account(client, db):
    await prepared(client)
    assert (await client.delete("/api/settings/account")).status_code == 204
    assert (await client.get("/api/auth/me")).status_code == 401
    assert not (await db.scalars(select(Workspace))).all()


async def test_expired_session(client, db):
    from app.models import UserSession
    await db.execute(update(UserSession).values(expires_at=utcnow() - dt.timedelta(seconds=1)))
    await db.commit()
    assert (await client.get("/api/auth/me")).status_code == 401
