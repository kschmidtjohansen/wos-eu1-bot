import os as _os, sys as _sys
ROOT = _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__)))   # the repository folder
_sys.path.insert(0, _os.path.dirname(_os.path.abspath(__file__)))
import sys, asyncio, types
sys.path.insert(0, (ROOT + ''))
from unittest.mock import MagicMock, AsyncMock
from aiohttp import web
import store, api
from aiohttp.test_utils import TestClient, TestServer
USERS = {"c-mod": 100, "c-admin": 200, "c-none": 300}
async def token(r):
    d = await r.post(); assert d["client_secret"] == "S" * 32 and d["redirect_uri"].endswith("/api/auth/callback")
    return web.json_response({"access_token": "AT-" + d["code"]})
async def me(r):
    code = r.headers["Authorization"].split("AT-")[1]; return web.json_response({"id": str(USERS[code]), "username": code})
ROLES = {100: [6], 200: [7], 300: []}
def member(uid):
    if uid not in ROLES: return None
    m = MagicMock(); m.roles = [types.SimpleNamespace(id=x) for x in ROLES[uid]]; m.guild_permissions.administrator = False
    m.display_name = {100: "Sofie", 200: "Kasper", 300: "Bob"}[uid]; m.display_avatar.replace.return_value.url = "http://a"; return m
g = MagicMock(); g.get_member = member; g.fetch_member = AsyncMock(side_effect=lambda u: member(u))
cl = MagicMock(); cl.get_guild = lambda i: g; cl.application_id = 555
seen = []
async def set_status(r, status, name, uid, **k): seen.append((name, uid)); return store.get_bug(r["id"])
async def main():
    app0 = web.Application(); app0.add_routes([web.post("/oauth2/token", token), web.get("/users/@me", me)])
    run = web.AppRunner(app0); await run.setup(); await web.TCPSite(run, "127.0.0.1", 8772).start()
    api.DISCORD_API = "http://127.0.0.1:8772"
    store.db.execute("INSERT INTO bug_reports (reporter_id,text,created_at) VALUES (1,'x',1)"); store.db.commit()
    app = api.build_app(cl, 1, "k" * 32, [], {"set_bug_status": set_status}, {"Moderator role": 6, "Admin role": 7})
    K = {"Authorization": "Bearer " + "k" * 32}
    async with TestClient(TestServer(app)) as c:
        assert (await (await c.get("/api/auth/info")).json())["discord"] is False
        r = await c.put("/api/auth/settings", headers=K, json={"secret": "S" * 32, "redirect": "http://site/api/auth/callback", "return_to": "/staff/"})
        assert r.status == 200 and (await r.json())["enabled"]
        async def login(code):
            c.session.cookie_jar.clear()
            r = await c.get("/api/auth/login", allow_redirects=False); assert r.status == 302 and "client_id=555" in r.headers["Location"]
            state = r.headers["Location"].split("state=")[1].split("&")[0]
            return await c.get(f"/api/auth/callback?code={code}&state={state}", allow_redirects=False)
        r = await login("c-mod"); assert r.status == 302 and r.headers["Location"] == "/staff/", r.status
        j = await (await c.get("/api/auth/me")).json(); assert j["role"] == "mod" and j["name"] == "Sofie"
        assert (await c.get("/api/overview")).status != 401
        r = await c.put("/api/settings", json={"bugs_enabled": False}, headers={"X-Requested-With": "wos"}); assert r.status == 403
        r = await c.put("/api/bugs/1", json={"status": "fixed"}); assert r.status == 403          # no CSRF header
        r = await c.put("/api/bugs/1", json={"status": "passed"}, headers={"X-Requested-With": "wos"}); assert r.status == 200, await r.text()
        assert seen[-1] == ("Sofie", 100)
        r = await c.put("/api/bugs/1", json={"status": "fixed"}, headers={"X-Requested-With": "wos"}); assert r.status == 403
        assert (await c.get("/api/auth/settings")).status == 403
        # bad state -> refused
        r = await c.get("/api/auth/callback?code=c-mod&state=nope", allow_redirects=False); assert r.status == 400
        # someone without a staff role
        r = await login("c-none"); assert r.status == 403 and "Senior Moderator" in await r.text()
        # admin may change settings
        r = await login("c-admin"); assert r.status == 302
        r = await c.put("/api/settings", json={"bugs_enabled": False}, headers={"X-Requested-With": "wos"}); assert r.status == 200
        # losing the role ends access at once
        ROLES[200] = []
        assert (await c.get("/api/overview")).status == 401
        assert (await c.get("/api/overview", headers=K)).status != 401            # the key still works
        r = await c.post("/api/auth/logout"); assert r.status == 200
        # the key never works through the website (proxied requests carry X-Real-IP)
        assert (await c.get("/api/overview", headers={**K, "X-Real-IP": "1.2.3.4"})).status == 401
        # roles by name: Boss = full access, Senior Moderator = bug dashboard
        R = lambda i, n: types.SimpleNamespace(id=i, name=n, members=[])
        g.roles = [R(50, "👑 Boss"), R(51, "senior moderator"), R(52, "Member")]
        ROLES[300] = [51]; r = await login("c-none"); assert r.status == 302
        assert (await (await c.get("/api/auth/me")).json())["role"] == "mod"
        W = {"X-Requested-With": "wos"}
        for path in ("/api/bugs", "/api/insights", "/api/modstats", "/api/status", "/api/overview"):
            assert (await c.get(path)).status not in (401, 403), path
        for path in ("/api/giftcodes", "/api/timers", "/api/suggestions", "/api/log", "/api/invites", "/api/cases", "/api/backups/list", "/api/access"):
            assert (await c.get(path)).status == 403, path
        assert (await c.post("/api/giveaways", json={}, headers=W)).status == 403
        store.record_action("bug", 1, "passed", 300, "Bob")
        mb = await (await c.get("/api/mybugs")).json(); assert mb["total"] == 1 and mb["recent"][0]["id"] == 1 and mb["recent"][0]["my_action"] == "passed", mb
        lb = await (await c.get("/api/bugs?mine=1")).json(); assert lb["total"] == 1, lb
        st = (await (await c.get("/api/settings")).json())["settings"]; assert "redeem_header" not in st and "redeem_url" not in st and "bug_areas" in st
        ROLES[300] = [50]; assert (await (await c.get("/api/auth/me")).json())["role"] == "admin"
        # admins can rename the roles
        r = await c.put("/api/auth/settings", json={"role_names": {"admin": ["Owner"], "mod": ["Helper"]}}, headers=W); j = await r.json()
        assert r.status == 200 and j["role_names"]["admin"] == ["Owner"]
        assert (await c.get("/api/auth/me")).status == 401          # Boss no longer counts
        # one-time console link
        import subprocess, re as _re
        out = subprocess.run([sys.executable, (ROOT + "/deploy/login-link.py"), "bugs.db"], capture_output=True, text=True).stdout
        code = _re.search(r"code=([\w-]+)", out).group(1)
        c.session.cookie_jar.clear()
        r = await c.get("/api/auth/console?code=" + code, allow_redirects=False); assert r.status == 302
        j = await (await c.get("/api/auth/me")).json(); assert j["role"] == "admin" and j["name"] == "Server console"
        r = await c.get("/api/auth/console?code=" + code, allow_redirects=False); assert r.status == 400     # only once
    print("auth tests passed")
asyncio.run(main())
