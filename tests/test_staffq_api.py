import os as _os, sys as _sys
ROOT = _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__)))   # the repository folder
_sys.path.insert(0, _os.path.dirname(_os.path.abspath(__file__)))
import sys, asyncio, types, time, json
sys.path.insert(0, (ROOT + ''))
from unittest.mock import MagicMock, AsyncMock
from aiohttp import web
import store, api
from aiohttp.test_utils import TestClient, TestServer
USERS = {"c-mod": 100, "c-admin": 200, "c-none": 300}
async def token(r):
    d = await r.post(); return web.json_response({"access_token": "AT-" + d["code"]})
async def me(r):
    code = r.headers["Authorization"].split("AT-")[1]; return web.json_response({"id": str(USERS[code]), "username": code, "global_name": "Bob B"})
ROLES = {100: [6], 200: [7], 300: []}
def member(uid):
    if uid not in ROLES: return None
    m = MagicMock(); m.roles = [types.SimpleNamespace(id=x) for x in ROLES[uid]]; m.guild_permissions.administrator = False
    m.display_name = {100: "Sofie", 200: "Kasper", 300: "Bob"}[uid]; m.display_avatar.replace.return_value.url = "http://a"; return m
g = MagicMock(); g.get_member = member; g.fetch_member = AsyncMock(side_effect=lambda u: member(u)); g.name = "WOS EU1"
cl = MagicMock(); cl.get_guild = lambda i: g; cl.application_id = 555
calls = []
async def dev_update(r, state, version, note):
    calls.append((r["id"], state, version, note)); store.set_bug(r["id"], dev_state=state, dev_note=note or None, dev_version=version or None, dev_ts=int(time.time()))
    if state == "fixed": store.set_bug(r["id"], status="fixed")
    return store.get_bug(r["id"])
async def act(r, action, by_id, by_name, reason, minutes):
    calls.append(("report", action, by_name, minutes)); return store.close_msg_report(r["id"], "actioned", action, by_id, by_name)
async def decide(a, accept, note, by_id, by_name, admin):
    if a["kind"] == "ban" and not admin: raise ValueError("Only admins can decide on a ban appeal.")
    return store.decide_appeal(a["id"], "accepted" if accept else "declined", note, by_id, by_name)
CASE = {"v": {"kind": "ban", "case": None, "reason": "spam", "until": None}}
async def appeal_case(uid): return CASE["v"]
async def submit_appeal(uid, name, text):
    if len(text) < 20: raise ValueError("Write between 20 and 1500 characters.")
    store.add_appeal(uid, name, "ban", None, text)
raid = {"on": False}
async def start_raid(by, by_id): d = store.raid_state(); d.update(active=True, since=int(time.time()), by=by); store.save_raid(d)
async def lift_raid(by, by_id): d = store.raid_state(); d.update(active=False); store.save_raid(d)
HOOKS = {"dev_update": dev_update, "act_on_report": act, "decide_appeal": decide, "appeal_case": appeal_case, "submit_appeal": submit_appeal,
         "start_raid": start_raid, "lift_raid": lift_raid, "active_spikes": lambda: [], "spike_dismiss": lambda k: None, "make_known": AsyncMock()}
async def main():
    app0 = web.Application(); app0.add_routes([web.post("/oauth2/token", token), web.get("/users/@me", me)])
    run = web.AppRunner(app0); await run.setup(); await web.TCPSite(run, "127.0.0.1", 8773).start()
    api.DISCORD_API = "http://127.0.0.1:8773"
    now = int(time.time())
    store.db.execute("INSERT INTO bug_reports (reporter_id,text,created_at,status,summary,chief_name,player_uid) VALUES (1,'bank is broken',?, 'passed','Bank','Ragnar','123')", (now,))
    store.db.execute("INSERT INTO bug_reports (reporter_id,text,created_at,status) VALUES (1,'still with mods',?, 'new')", (now,)); store.db.commit()
    store.save_file(1, "s.png", b"\x89PNG....")
    fid = store.bug_files(1)[0]["id"]
    app = api.build_app(cl, 1, "k" * 32, [], HOOKS, {"Moderator role": 6, "Admin role": 7})
    K = {"Authorization": "Bearer " + "k" * 32}
    X = {"X-Requested-With": "wos"}
    async with TestClient(TestServer(app)) as c:
        await c.put("/api/auth/settings", headers=K, json={"secret": "S" * 32, "redirect": "http://site/api/auth/callback", "return_to": "/staff/"})
        # ---- developers' page
        assert (await c.get("/public/dev/list")).status == 401                         # no link yet
        j = await (await c.get("/api/devpage", headers=K)).json(); assert j == {"active": False, "created": None}
        j = await (await c.post("/api/devpage/link", headers=K)).json(); tok = j["token"]; assert len(tok) > 20
        assert "token" not in await (await c.get("/api/devpage", headers=K)).json()       # never shown again
        assert tok not in json.dumps(await (await c.get("/api/settings", headers=K)).json())
        D = {"X-Dev-Key": tok}
        j = await (await c.get("/public/dev/list", headers=D)).json()
        assert [b["id"] for b in j["open"]] == [1] and j["open"][0]["text"] == "bank is broken" and j["open"][0]["uid"] == "123" and j["open"][0]["files"][0]["id"] == fid
        assert (await c.get(f"/public/dev/files/1/{fid}", headers=D)).status == 200
        assert (await c.get(f"/public/dev/files/1/{fid}")).status == 401
        assert (await c.get(f"/public/dev/files/2/{fid}", headers=D)).status == 404
        # ---- file links in the shared bug sheet: a secret per file, no login; nothing without the website's address
        store.put_raw("oauth_redirect", "")
        assert store.sheet_file_links(1) == "s.png (no link – set up the staff login first)"
        store.set_cfg("giftcodes_site_url", "http://1.2.3.4/codes.html")
        links = store.sheet_file_links(1)
        assert links.startswith(f"s.png: http://1.2.3.4/public/sheet-file/1/{fid}/") and links.count("\n") == 0, links
        path = links.split("http://1.2.3.4")[1]
        r = await c.get(path); assert r.status == 200 and (await r.read()).startswith(b"\x89PNG") and r.headers["X-Robots-Tag"] == "noindex"
        assert (await c.get(path[:-4] + "0000")).status == 404, "a wrong secret"
        assert (await c.get(f"/public/sheet-file/2/{fid}/" + store.sheet_file_sig(2, fid))).status == 404, "another bug's file"
        store.db.execute("UPDATE bug_reports SET status='rejected' WHERE id=1"); store.db.commit()
        assert (await c.get(path)).status == 404, "only bugs passed to the admins"
        store.db.execute("UPDATE bug_reports SET status='passed' WHERE id=1"); store.db.commit()
        codes = [(await c.get(path)).status for _ in range(125)]
        assert codes.count(429) >= 1 and codes[0] == 200, "at most 120 file links a minute from one address"
        store.set_cfg("giftcodes_site_url", "")
        # the staff login's return address is this bot's own server – used before the gift-codes page address
        store.set_cfg("giftcodes_site_url", "http://other-site/codes.html"); store.put_raw("oauth_redirect", "http://5.6.7.8/api/auth/callback")
        assert store.sheet_file_links(1).startswith(f"s.png: http://5.6.7.8/public/sheet-file/1/{fid}/")
        store.set_cfg("giftcodes_site_url", ""); store.put_raw("oauth_redirect", "http://site/api/auth/callback")
        r = await c.put("/public/dev/bugs/1", headers=D, json={"state": "fixed", "version": "1.4.2", "note": ""}); assert r.status == 200 and (await r.json())["status"] == "fixed"
        assert calls[-1] == (1, "fixed", "1.4.2", "")
        j = await (await c.get("/public/dev/list", headers=D)).json(); assert j["open"] == [] and j["done"][0]["dev"]["version"] == "1.4.2"
        assert (await (await c.get("/api/bugs/1", headers=K)).json())["dev"]["state"] == "fixed"
        tok2 = (await (await c.post("/api/devpage/link", headers=K)).json())["token"]
        assert (await c.get("/public/dev/list", headers=D)).status == 401 and (await c.get("/public/dev/list", headers={"X-Dev-Key": tok2})).status == 200
        await c.delete("/api/devpage/link", headers=K); assert (await c.get("/public/dev/list", headers={"X-Dev-Key": tok2})).status == 401

        # ---- appeals: player login is never a dashboard session
        assert (await (await c.get("/public/appeal/me")).json())["logged_in"] is False
        r = await c.get("/api/auth/appeal", allow_redirects=False); assert r.status == 302
        state = r.headers["Location"].split("state=")[1].split("&")[0]; assert state.startswith("a.")
        r = await c.get(f"/api/auth/callback?code=c-none&state={state}", allow_redirects=False)
        assert r.status == 302 and r.headers["Location"] == "/appeal.html", r.headers
        assert (await c.get("/api/overview")).status == 401 and (await c.get("/api/reports")).status == 401
        j = await (await c.get("/public/appeal/me")).json(); assert j["logged_in"] and j["name"] == "Bob B" and j["case"]["kind"] == "ban" and j["appeal"] is None
        assert (await c.post("/public/appeal", json={"text": "x" * 40})).status == 403                 # needs the header
        assert (await c.post("/public/appeal", headers=X, json={"text": "short"})).status == 400
        j = await (await c.post("/public/appeal", headers=X, json={"text": "Please unban me, I was hacked last week."})).json()
        assert j["appeal"]["status"] == "open"
        c.session.cookie_jar.clear()
        r = await c.post("/public/appeal", headers=X, json={"text": "x" * 40}); assert r.status == 401
        # a forged cookie is refused
        c.session.cookie_jar.update_cookies({"wos_appeal": "300.9999999999.Qm9i.deadbeef"})
        assert (await (await c.get("/public/appeal/me")).json())["logged_in"] is False
        c.session.cookie_jar.clear()

        # ---- staff queue as a moderator
        store.add_msg_report(1, "Ann", "rude", 300, "Bob", 5, "general", 77, "bad words", [], [{"name": "x", "text": "hi", "ts": 1}])
        async def login(code):
            c.session.cookie_jar.clear()
            r = await c.get("/api/auth/login", allow_redirects=False)
            state = r.headers["Location"].split("state=")[1].split("&")[0]
            return await c.get(f"/api/auth/callback?code={code}&state={state}", allow_redirects=False)
        assert (await login("c-mod")).headers["Location"] == "/staff/"
        j = await (await c.get("/api/queue")).json(); assert j["reports"] == 1 and j["appeals"] == 1 and j["raid"]["active"] is False
        j = await (await c.get("/api/reports")).json(); assert j["items"][0]["target"] == "Bob" and j["items"][0]["reporters"][0]["reason"] == "rude" and j["items"][0]["on_server"]
        r = await c.post("/api/reports/1", headers=X, json={"action": "timeout", "minutes": 30}); assert r.status == 200 and calls[-1] == ("report", "timeout", "Sofie", 30)
        assert (await (await c.get("/api/reports?status=done")).json())["items"][0]["handled_by"] == "Sofie"
        j = await (await c.get("/api/appeals")).json(); aid = j["items"][0]["id"]; assert j["items"][0]["kind"] == "ban"
        r = await c.post(f"/api/appeals/{aid}", headers=X, json={"accept": True}); assert r.status == 400 and "admins" in (await r.json())["error"]
        r = await c.post("/api/raid", headers=X, json={"active": True}); assert (await r.json())["active"] is True
        assert (await c.post("/api/devpage/link", headers=X)).status == 403               # admin only
        assert (await c.get("/api/devpage")).status == 403
        # ---- admin decides the ban appeal
        await login("c-admin")
        r = await c.post(f"/api/appeals/{aid}", headers=X, json={"accept": False, "note": "no"}); assert (await r.json())["status"] == "declined"
        r = await c.post("/api/raid", headers=X, json={"active": False}); assert (await r.json())["active"] is False
    print("staff queue api ok")
asyncio.run(main())
