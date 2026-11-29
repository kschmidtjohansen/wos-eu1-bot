import os as _os, sys as _sys
ROOT = _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__)))   # the repository folder
_sys.path.insert(0, _os.path.dirname(_os.path.abspath(__file__)))
import sys, asyncio
sys.path.insert(0, (ROOT + ''))
from unittest.mock import MagicMock, AsyncMock
from aiohttp.test_utils import TestServer, TestClient
import store, api
H = {"X-Requested-With": "wos"}
g = MagicMock(); g.id = 1; g.roles = []; g.owner_id = 9
async def main():
    acc, pw = store.add_dev_account("Ghost", "Ghost", "Kasper")
    assert store.list_dev_accounts()[0]["username"] == "ghost" and len(pw) == 19
    for bad in ("ab", "has space", "ghost"):
        try: store.add_dev_account(bad, "X", "K"); raise SystemExit("should refuse " + bad)
        except ValueError: pass
    cl = MagicMock(); cl.get_guild = lambda i: g
    hooks = {"announce": AsyncMock(return_value={"ok": True})}
    app = api.build_app(cl, 1, "k" * 32, [], hooks, {"Moderator role": 6, "Admin role": 7})
    async with TestClient(TestServer(app)) as c:
        assert (await c.post("/api/auth/dev-login", json={"username": "ghost", "password": pw})).status == 403   # header needed
        r = await c.post("/api/auth/dev-login", headers=H, json={"username": "ghost", "password": "wrong"}); assert r.status == 401
        r = await c.post("/api/auth/dev-login", headers=H, json={"username": "GHOST ", "password": pw}); assert r.status == 200, await r.text()
        me = await (await c.get("/api/auth/me")).json(); assert me["role"] == "dev" and me["username"] == "ghost" and me["name"] == "Ghost (developer)", me
        # reads like admins, minus secrets / backups / login setup
        assert (await c.get("/api/settings")).status == 200
        st = (await (await c.get("/api/settings")).json())["settings"]; assert not any(api.re.search(r"(secret|token|key|webhook|url)", k, api.re.I) for k in st)
        for path in ("/api/auth/settings", "/api/devaccounts", "/api/backups/x.db"):
            assert (await c.get(path)).status == 403, path
        # writes: settings and bot are blocked; content isn't blocked by the permission check
        for m, path in (("PUT", "/api/settings"), ("PUT", "/api/bot"), ("POST", "/api/devaccounts"), ("PUT", "/api/auth/settings"), ("POST", "/api/backup"),
                        ("POST", "/api/emojis/install"), ("POST", "/api/roleicons"), ("POST", "/api/access/lock"), ("POST", "/api/panel"), ("DELETE", "/api/rolemenus/3"),
                        ("PUT", "/api/translations"), ("POST", "/api/bugs/delete"), ("DELETE", "/api/auth/sessions"), ("PUT", "/api/redeem")):
            r = await c.request(m, path, headers=H, json={}); assert r.status == 403 and "Developer logins" in (await r.json())["error"], (m, path, r.status)
        for m, path in (("POST", "/api/announce"), ("POST", "/api/giftcodes"), ("POST", "/api/timers"), ("PUT", "/api/bugs/1")):
            r = await c.request(m, path, headers=H, json={}); assert r.status != 403, (m, path, r.status, await r.text())
        # developers can't change the password – only admins can (new password)
        r = await c.put("/api/auth/password", headers=H, json={"old": pw, "new": "a-much-longer-one"}); assert r.status in (403, 404, 405), r.status
        assert (await c.post("/api/devaccounts/%d/reset" % acc, headers=H)).status == 403
        # removing the account ends the session at once
        store.remove_dev_account(acc)
        assert (await c.get("/api/settings")).status == 401
        assert (await c.post("/api/auth/dev-login", headers=H, json={"username": "ghost", "password": pw})).status == 401
    # admin side (API key = admin)
    app = api.build_app(cl, 1, "k" * 32, [], hooks, {"Moderator role": 6, "Admin role": 7})
    K = {"Authorization": "Bearer " + "k" * 32}
    async with TestClient(TestServer(app)) as c:
        r = await (await c.post("/api/devaccounts", headers=K, json={"name": "Ivy", "username": "ivy"})).json(); pw2 = r["password"]
        assert [a["name"] for a in r["items"]] == ["Ivy"] and "pw_hash" not in r["items"][0]
        r2 = await (await c.post(f"/api/devaccounts/{r['id']}/reset", headers=K)).json(); assert r2["password"] != pw2
        assert store.check_dev_login("ivy", pw2) is None and store.check_dev_login("ivy", r2["password"]) is not None
        # lock-out after 10 wrong tries
        for _ in range(10): await c.post("/api/auth/dev-login", headers=H, json={"username": "ivy", "password": "x"})
        assert (await c.post("/api/auth/dev-login", headers=H, json={"username": "ivy", "password": r2["password"]})).status == 429
        assert (await c.delete(f"/api/devaccounts/{r['id']}", headers=K)).status == 200 and store.list_dev_accounts() == []
    print("dev login ok")
asyncio.run(main())

async def activity():
    for a in store.list_dev_accounts(): store.remove_dev_account(a["id"])
    acc, pw = store.add_dev_account("developers", "Developer login", "Kasper")
    cl = MagicMock(); cl.get_guild = lambda i: g
    app = api.build_app(cl, 1, "k" * 32, [], {}, {"Moderator role": 6, "Admin role": 7})
    K = {"Authorization": "Bearer " + "k" * 32}
    async with TestClient(TestServer(app)) as c:
        await c.post("/api/auth/dev-login", headers=H, json={"username": "developers", "password": "bad"})
        await c.post("/api/auth/dev-login", headers=dict(H, **{"User-Agent": "Mozilla/5.0 Chrome/131.0 Windows"}), json={"username": "developers", "password": pw})
        me = await (await c.get("/api/auth/me")).json(); assert me["name"] == "Developer login", me
        await c.put("/api/settings", headers=H, json={"welcome_message": "x"})
        await c.post("/api/announce", headers=H, json={"content": "Maintenance tonight", "token": "abc"})
        await c.post("/api/devaccounts/%d/reset" % acc, headers=H)
        await c.post("/api/auth/logout", headers=H)
        c.session.cookie_jar.clear()
        assert (await c.get("/api/devaccounts/activity")).status == 401
        j = await (await c.get("/api/devaccounts/activity", headers=K)).json()
    S_ = j["sessions"]; real = [x for x in S_ if x["session"] != "failed"]
    fail = [x for x in S_ if x["session"] == "failed"][0]
    assert fail["actions"][0]["method"] == "LOGIN_FAILED"
    first = [x for x in real if x["actions"][0]["method"] == "LOGIN" and not x["actions"][0]["path"]][0]
    kinds = [(a["method"], a["path"], a["status"]) for a in first["actions"]]
    assert kinds[0] == ("LOGIN", "", 200) and ("PUT", "/api/settings", 403) in kinds and any(k[:2] == ("POST", "/api/announce") for k in kinds), kinds
    assert ("POST", "/api/devaccounts/%d/reset" % acc, 403) in kinds, kinds
    body = [a for a in first["actions"] if a["path"] == "/api/announce"][0]["body"]
    assert "Maintenance tonight" in body and "abc" not in body, body
    assert kinds[-1][0] == "LOGOUT" and "Chrome" in first["agent"]
    print("dev activity ok")
asyncio.run(activity())
