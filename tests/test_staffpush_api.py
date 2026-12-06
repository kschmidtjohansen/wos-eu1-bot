import os as _os, sys as _sys
ROOT = _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__)))   # the repository folder
_sys.path.insert(0, _os.path.dirname(_os.path.abspath(__file__)))
"""Staff notifications: who can turn them on, which topics each role gets, off and test – per device."""
import sys, types, asyncio
sys.path.insert(0, ROOT)
from unittest.mock import MagicMock, AsyncMock
from aiohttp.test_utils import TestServer, TestClient
import store, api

ROLES = {100: [6], 200: [7]}
def member(uid):
    if uid not in ROLES: return None
    m = MagicMock(); m.roles = [types.SimpleNamespace(id=x) for x in ROLES[uid]]; m.guild_permissions.administrator = False
    m.display_name = {100: "Sofie", 200: "Kasper"}[uid]; return m
g = MagicMock(); g.get_member = member; g.fetch_member = AsyncMock(side_effect=lambda u: member(u)); g.name = "WOS EU1"; g.owner_id = 1
cl = MagicMock(); cl.get_guild = lambda i: g
sent = []
async def test_hook(ep):
    sent.append(ep); return {"sent": 1, "gone": 0, "failed": 0}
HOOKS = {"staff_push_info": lambda: {"ready": True, "key": "BPUBLICKEY"}, "staff_push_test": test_hook}
H = {"X-Requested-With": "wos"}
SUB = lambda n: {"endpoint": f"https://fcm.googleapis.com/fcm/send/device-{n}", "keys": {"p256dh": "p" * 40, "auth": "a" * 16}}


async def main():
    app = api.build_app(cl, 1, "k" * 32, [], HOOKS, {"Moderator role": 6, "Admin role": 7})
    async with TestClient(TestServer(app)) as c:
        # the API key (the server console) can't get notifications – no person behind it
        r = await c.post("/api/staffpush", headers={"Authorization": "Bearer " + "k" * 32, **H}, json={"subscription": SUB(0), "topics": ["new_bug"]})
        assert r.status == 400 and "Log in" in (await r.json())["error"]
        # a moderator: no admins' queue
        c.session.cookie_jar.update_cookies({"wos_session": store.create_session(100, "Sofie", "")})
        st = await (await c.get("/api/staffpush", headers=H)).json()
        assert st["ready"] and st["key"] == "BPUBLICKEY" and [t["id"] for t in st["topics"]] == ["new_bug", "due_soon", "reports"] and st["device"] is None, st
        r = await c.post("/api/staffpush", headers=H, json={"subscription": SUB(1), "topics": ["new_bug", "admin_queue", "due_soon"]})
        assert r.status == 200 and (await r.json())["topics"] == ["new_bug", "due_soon"]          # admin_queue dropped for a moderator
        st = await (await c.get("/api/staffpush?endpoint=" + SUB(1)["endpoint"], headers=H)).json()
        assert st["device"] == {"topics": ["new_bug", "due_soon"]}
        assert (await c.post("/api/staffpush/test", headers=H, json={"endpoint": SUB(1)["endpoint"]})).status == 200 and sent == [SUB(1)["endpoint"]]
        bad = dict(SUB(2)); bad["endpoint"] = "https://evil.example.com/x"
        assert (await c.post("/api/staffpush", headers=H, json={"subscription": bad, "topics": ["new_bug"]})).status == 400
        # an admin gets everything, and can't switch off or test someone else's device
        c.session.cookie_jar.clear(); c.session.cookie_jar.update_cookies({"wos_session": store.create_session(200, "Kasper", "")})
        st = await (await c.get("/api/staffpush?endpoint=" + SUB(1)["endpoint"], headers=H)).json()
        assert [t["id"] for t in st["topics"]] == ["new_bug", "due_soon", "admin_queue", "reports", "bot_down"] and st["device"] is None   # not his device
        await c.post("/api/staffpush/off", headers=H, json={"endpoint": SUB(1)["endpoint"]})
        assert store.staff_push_get(SUB(1)["endpoint"]) is not None
        assert (await c.post("/api/staffpush/test", headers=H, json={"endpoint": SUB(1)["endpoint"]})).status == 400
        await c.post("/api/staffpush", headers=H, json={"subscription": SUB(3), "topics": ["admin_queue"]})
        assert [r["uid"] for r in store.staff_push_targets("admin_queue")] == ["200"]
        # the developer login: admin topics; turning the login off removes its devices
        acc, pw = store.add_dev_account("developers", "Developer login", "Kasper")
        c.session.cookie_jar.clear()
        assert (await c.post("/api/auth/dev-login", headers=H, json={"username": "developers", "password": pw})).status == 200
        r = await c.post("/api/staffpush", headers=H, json={"subscription": SUB(4), "topics": ["admin_queue", "new_bug"]})
        assert (await r.json())["topics"] == ["new_bug", "admin_queue"] and store.staff_push_get(SUB(4)["endpoint"])["uid"] == "dev:%d" % acc
        store.remove_dev_account(acc)
        assert store.staff_push_get(SUB(4)["endpoint"]) is None
        # the moderator turns it off
        c.session.cookie_jar.clear(); c.session.cookie_jar.update_cookies({"wos_session": store.create_session(100, "Sofie", "")})
        await c.post("/api/staffpush/off", headers=H, json={"endpoint": SUB(1)["endpoint"]})
        assert store.staff_push_get(SUB(1)["endpoint"]) is None
    # deadlines: a new bug with under 3 h left is warned about once
    import time
    now = int(time.time())
    for age_h, st in ((22, "new"), (10, "new"), (23, "passed"), (25, "new")):
        store.db.execute("INSERT INTO bug_reports (reporter_id, text, created_at, status, summary) VALUES (1,'x',?,?,?)", (now - age_h * 3600, st, "age %d" % age_h))
    store.db.commit()
    due = store.due_soon_bugs(24)
    assert [r["summary"] for r in due] == ["age 22"], [r["summary"] for r in due]
    store.mark_due_warned([r["id"] for r in due])
    assert store.due_soon_bugs(24) == []
    print("staff push api ok")

asyncio.run(main())
