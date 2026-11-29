import os as _os, sys as _sys
ROOT = _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__)))   # the repository folder
_sys.path.insert(0, _os.path.dirname(_os.path.abspath(__file__)))
import sys, asyncio, types, time
sys.path.insert(0, (ROOT + ''))
from unittest.mock import MagicMock, AsyncMock
from aiohttp import web
from aiohttp.test_utils import TestClient, TestServer
import store, api

USERS = {"c-mod": 100, "c-admin": 200}
ROLES = {100: [6], 200: [7]}
async def token(r):
    d = await r.post(); return web.json_response({"access_token": "AT-" + d["code"]})
async def me(r):
    code = r.headers["Authorization"].split("AT-")[1]; return web.json_response({"id": str(USERS[code]), "username": code})
def member(uid):
    if uid not in ROLES: return None
    m = MagicMock(); m.roles = [types.SimpleNamespace(id=x) for x in ROLES[uid]]; m.guild_permissions.administrator = False
    m.display_name = {100: "Sofie", 200: "Kasper"}[uid]; m.display_avatar.replace.return_value.url = "http://a"; return m
g = MagicMock(); g.get_member = member; g.fetch_member = AsyncMock(side_effect=lambda u: member(u)); g.get_channel = lambda i: None
cl = MagicMock(); cl.get_guild = lambda i: g; cl.application_id = 555


def bug(status="new", **kw):
    c = store.db.execute("INSERT INTO bug_reports (reporter_id,text,created_at,status,summary,reporter_name) VALUES (1,'text',?,?,?, 'Mira')",
                         (int(time.time()) - 600, status, kw.pop("summary", "A bug")))
    store.db.commit(); bid = c.lastrowid
    if kw: store.set_bug(bid, **kw)
    return bid


async def main():
    app0 = web.Application(); app0.add_routes([web.post("/oauth2/token", token), web.get("/users/@me", me)])
    run = web.AppRunner(app0); await run.setup(); await web.TCPSite(run, "127.0.0.1", 8773).start()
    api.DISCORD_API = "http://127.0.0.1:8773"
    b_new = bug(summary="Chest vanishes")
    b_crit = bug(summary="Server crash", severity="critical")
    b_pass = bug("passed", summary="Wrong price")
    b_dup = bug(summary="Chest gone", dup_suggest=b_new, dup_score=81)
    b_info = bug("investigating", summary="Pet stuck")
    b_web = bug(summary="Website bug", source="web", web_token="t" * 24)
    store.web_msg_add(b_web, "player", "Mira", "More info here")
    sid = store.db.execute("INSERT INTO suggestions (author_id, text, created_at, status) VALUES (5, 'More quests please', ?, 'new')", (int(time.time()),)).lastrowid
    wid = store.db.execute("INSERT INTO suggestions (author_id, text, created_at, status, source, web_token) VALUES (0, 'Web idea text', ?, 'new', 'web', 'w')", (int(time.time()),)).lastrowid
    store.db.commit()
    store.web_msg_add(store.idea_key(wid), "player", "Ida", "Hello?")
    store.add_msg_report(9, "Lars", "rude", 77, "Troll", 5, "general", 999, "bad words", [], [])
    store.add_appeal(80, "Banned guy", "ban", None, "Please unban")
    store.add_appeal(81, "Muted guy", "timeout", None, "Please")
    store.add_gift_code("ENDSOON", "gems", 2, "Kasper")
    store.set_cfg("giftcodes_remind_hours", 6)
    hooks = {"active_spikes": lambda: [{"key": "Alliance", "area": "Alliance", "count": 6, "bug": b_new, "ts": int(time.time()), "known": False}],
             "job_health": lambda: [{"name": "gift codes", "ok": None, "err": int(time.time()), "error": "boom", "fails": 2}]}
    app = api.build_app(cl, 1, "k" * 32, [], hooks, {"Moderator role": 6, "Admin role": 7})
    K = {"Authorization": "Bearer " + "k" * 32}
    async with TestClient(TestServer(app)) as c:
        r = await c.get("/api/todo", headers=K); assert r.status == 200, r.status
        d = await r.json(); kinds = {i["kind"] for i in d["items"]}
        for k in ("bug_new", "bug_dup", "bug_info", "bug_admin", "chat", "idea_new", "report", "appeal", "spike", "code_ending", "job"):
            assert k in kinds, (k, kinds)
        assert d["items"][0]["urgent"] is True
        assert sum(d["counts"].values()) == len(d["items"])
        assert {i["id"] for i in d["items"] if i["kind"] == "bug_new"} >= {b_new, b_crit} and b_dup not in {i["id"] for i in d["items"] if i["kind"] == "bug_new"}
        assert any(i["kind"] == "chat" and i["ref"].get("idea") == wid for i in d["items"])
        crit = next(i for i in d["items"] if i["id"] == b_crit and i["kind"] == "bug_new"); assert crit["urgent"]
        # moderator
        await c.put("/api/auth/settings", headers=K, json={"secret": "S" * 32, "redirect": "http://site/api/auth/callback", "return_to": "/staff/"})
        async def login(code, nxt=None):
            c.session.cookie_jar.clear()
            r = await c.get("/api/auth/login" + (f"?next={nxt}" if nxt else ""), allow_redirects=False)
            state = r.headers["Location"].split("state=")[1].split("&")[0]
            return await c.get(f"/api/auth/callback?code={code}&state={state}", allow_redirects=False)
        r = await login("c-mod", "/staff/v2/"); assert r.headers["Location"] == "/staff/v2/", r.headers["Location"]
        m = await (await c.get("/api/todo")).json(); mk = [(i["kind"], i.get("ref", {})) for i in m["items"]]
        assert not any(k in ("idea_new", "bug_admin", "code_ending", "job", "setup", "dev_reply") for k, _ in mk), mk
        assert not any(k == "chat" and ref.get("idea") for k, ref in mk)
        appeals = [ref.get("kind") for k, ref in mk if k == "appeal"]; assert appeals == ["timeout"], appeals
        r = await login("c-admin", "https://evil.example/"); assert r.headers["Location"] == "/staff/", r.headers["Location"]
        r = await login("c-admin", "//evil.example/staff/"); assert r.headers["Location"] == "/staff/"
    print("todo api ok")
asyncio.run(main())
