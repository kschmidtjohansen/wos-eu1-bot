import os as _os, sys as _sys
ROOT = _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__)))   # the repository folder
_sys.path.insert(0, _os.path.dirname(_os.path.abspath(__file__)))
"""Developers' page: an admin logged in on the staff page opens it without the secret link (same site, the login
cookie comes along), sees exactly the developers' list and can answer (logged with their name). Moderators and people
who aren't logged in can't; a wrong link still counts as a failed try; the developers' link keeps working."""
import sys, types, asyncio
sys.path.insert(0, ROOT)
from unittest.mock import MagicMock, AsyncMock
from aiohttp.test_utils import TestServer, TestClient
import store, api

ROLES = {100: [6], 200: [7]}                       # 100 moderator, 200 admin
def member(uid):
    if uid not in ROLES: return None
    m = MagicMock(); m.roles = [types.SimpleNamespace(id=x) for x in ROLES[uid]]; return m
g = MagicMock(); g.get_member = member; g.fetch_member = AsyncMock(side_effect=lambda u: member(u)); g.name = "WOS EU1"; g.owner_id = 1
cl = MagicMock(); cl.get_guild = lambda i: g
answers = []
async def dev_update(r, state, version=None, note=None):
    answers.append((r["id"], state)); store.set_bug(r["id"], dev_state=state); return store.get_bug(r["id"])


async def main():
    import time
    bid = store.db.execute("INSERT INTO bug_reports (reporter_id,text,created_at,status,summary) VALUES (1,'Furnace upgrade freezes the game',?,'passed','Furnace')",
                           (int(time.time()),)).lastrowid
    store.db.commit()
    app = api.build_app(cl, 1, "k" * 32, [], {"dev_update": dev_update}, {"Moderator role": 6, "Admin role": 7})
    async with TestClient(TestServer(app)) as c:
        # not logged in, no link: told how to open it
        r = await c.get("/public/dev/list"); j = await r.json()
        assert r.status == 401 and "staff page" in j["error"], j
        # a moderator can't
        c.session.cookie_jar.update_cookies({"wos_session": store.create_session(100, "Sofie", "")})
        assert (await c.get("/public/dev/list")).status == 403
        # an admin can – same list the developers see, with who's looking
        c.session.cookie_jar.clear(); c.session.cookie_jar.update_cookies({"wos_session": store.create_session(200, "Kasper", "")})
        j = await (await c.get("/public/dev/list")).json()
        assert j["admin"] == "Kasper" and [b["id"] for b in j["open"]] == [bid], j
        # answering needs the page's own header (no cross-site form posts) and is logged with the admin's name
        assert (await c.put(f"/public/dev/bugs/{bid}", json={"state": "working"})).status == 403
        r = await c.put(f"/public/dev/bugs/{bid}", json={"state": "working"}, headers={"X-Requested-With": "wos"})
        assert r.status == 200 and answers == [(bid, "working")], await r.text()
        assert any("Kasper answered bug #%d" % bid in x["text"] for x in store.db.execute("SELECT text FROM logs").fetchall())
        # a wrong link is still refused (and not rescued by the login)
        r = await c.get("/public/dev/list", headers={"X-Dev-Key": "wrong"}); assert r.status == 401
        # the developers' link keeps working, without any login
        tok = store.dev_link_new(); c.session.cookie_jar.clear()
        j = await (await c.get("/public/dev/list", headers={"X-Dev-Key": tok})).json()
        assert j["admin"] == "" and len(j["open"]) == 1, j
    print("devpage admin ok")


asyncio.run(main())
