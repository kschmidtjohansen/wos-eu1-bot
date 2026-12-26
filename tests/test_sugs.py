import os as _os, sys as _sys
ROOT = _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__)))   # the repository folder
_sys.path.insert(0, _os.path.dirname(_os.path.abspath(__file__)))
import sys, asyncio, types
from unittest.mock import MagicMock, AsyncMock
sys.path.insert(0, (ROOT + ''))
import bot, store, api
from aiohttp.test_utils import TestClient, TestServer
edits, deleted, dms = [], [], []
class Ch:
    def __init__(s, n): s.n = n
    def get_partial_message(s, mid):
        m = MagicMock(); m.edit = AsyncMock(side_effect=lambda **k: edits.append((s.n, mid))); m.clear_reaction = AsyncMock()
        m.delete = AsyncMock(side_effect=lambda: deleted.append((s.n, mid))); return m
    async def send(s, **k): return types.SimpleNamespace(id=999)
chans = {"mod_channel_id": Ch("mod"), "suggestions_channel_id": Ch("pub")}
bot.chan = lambda k: chans.get(k)
async def fake_dm(uid, text, *a, **k): dms.append(text); return True
bot.dm = fake_dm
guild = MagicMock(); guild.get_member = lambda i: None
client = MagicMock(); client.get_guild = lambda i: guild
KEY = "k" * 32; H = {"Authorization": "Bearer " + KEY}
hooks = {"decide_suggestion": bot.decide_suggestion, "delete_suggestions": bot.delete_suggestions}
def mk(t):
    c = store.db.execute("INSERT INTO suggestions (author_id, text, created_at, author_name, msg_id) VALUES (5,?,1,'Mira',77)", (t,)); store.db.commit(); return c.lastrowid
async def main():
    a, b, c3 = mk("pets"), mk("dark mode"), mk("trade")
    app = api.build_app(client, 1, KEY, [], hooks, {})
    async with TestClient(TestServer(app)) as c:
        j = await (await c.get("/api/suggestions?q=dark", headers=H)).json(); assert j["total"] == 1 and j["items"][0]["author"] == "Mira", j
        j = await (await c.put(f"/api/suggestions/{a}", headers=H, json={"status": "accepted"})).json(); assert j["status"] == "accepted", j
        assert ("mod", 77) in edits and "shortlisted" in dms[-1] and "doesn't mean it's coming yet" in dms[-1] and store.get_suggestion(a)["public_msg_id"] == 999
        r = await c.put(f"/api/suggestions/{a}", headers=H, json={"status": "rejected"}); assert r.status == 409
        r = await c.put(f"/api/suggestions/{b}", headers=H, json={"status": "maybe"}); assert r.status == 400
        j = await (await c.get("/api/suggestions?status=new", headers=H)).json(); assert j["total"] == 2 and j["counts"]["accepted"] == 1
        j = await (await c.delete(f"/api/suggestions/{a}", headers=H)).json(); assert j["deleted"] == 1
        assert ("mod", 77) in deleted and ("pub", 999) in deleted and store.get_suggestion(a) is None
        r = await c.post("/api/suggestions/delete", headers=H, json={"all": True, "confirm": "x"}); assert r.status == 400
        j = await (await c.post("/api/suggestions/delete", headers=H, json={"all": True, "confirm": "DELETE", "reset_numbers": True, "discord": False})).json()
        assert j["deleted"] == 2 and mk("new") == 1
    print("suggestion tests passed")
asyncio.run(main())
