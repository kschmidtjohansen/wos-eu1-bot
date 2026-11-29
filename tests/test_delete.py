import os as _os, sys as _sys
ROOT = _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__)))   # the repository folder
_sys.path.insert(0, _os.path.dirname(_os.path.abspath(__file__)))
import sys, asyncio, types
from unittest.mock import MagicMock, AsyncMock
sys.path.insert(0, (ROOT + ''))
import discord, store, api
from aiohttp.test_utils import TestClient, TestServer
guild = MagicMock(); guild.name = "Test"; guild.member_count = 5; guild.text_channels = []
client = MagicMock(); client.get_guild = lambda i: guild
KEY = "k" * 32; H = {"Authorization": "Bearer " + KEY}
calls = []
async def fake_delete(ids, discord_too, by, by_id=None, reset_numbers=False):
    calls.append((list(ids), discord_too, reset_numbers)); return len(store.delete_bugs(ids, reset_numbers))
hooks = {"delete_bugs": fake_delete}
def mk(text):
    cur = store.db.execute("INSERT INTO bug_reports (reporter_id, text, created_at) VALUES (5, ?, 1)", (text,)); store.db.commit(); return cur.lastrowid
async def main():
    a, b, c3 = mk("one"), mk("two"), mk("three")
    store.db.execute("UPDATE bug_reports SET duplicate_of=? WHERE id=?", (a, c3)); store.db.commit()
    store.save_file(a, "shot.png", b"\x89PNG\r\n\x1a\n" + b"0" * 50)
    app = api.build_app(client, 1, KEY, [], hooks, {})
    async with TestClient(TestServer(app)) as c:
        r = await c.delete(f"/api/bugs/{a}?discord=0", headers=H); j = await r.json(); assert r.status == 200 and j["deleted"] == 1, j
        assert calls[-1] == ([a], False, False)
        assert store.get_bug(a) is None and not store.bug_files(a) and not (store.ATTACH_DIR / str(a)).exists()
        assert store.get_bug(c3)["duplicate_of"] is None
        r = await c.delete(f"/api/bugs/{a}", headers=H); assert r.status == 404
        r = await c.delete(f"/api/bugs/{b}", headers={}); assert r.status == 401
        r = await c.post("/api/bugs/delete", headers=H, json={"ids": []}); assert r.status == 400
        r = await c.post("/api/bugs/delete", headers=H, json={"all": True, "confirm": "nope"}); assert r.status == 400
        j = await (await c.post("/api/bugs/delete", headers=H, json={"ids": [b, 9999]})).json(); assert j["deleted"] == 1, j
        mk("four"); mk("five")
        j = await (await c.post("/api/bugs/delete", headers=H, json={"all": True, "confirm": "delete", "reset_numbers": True})).json()
        assert j["deleted"] == 3 and store.all_bug_ids() == [], j
        assert mk("fresh") == 1, "numbering should restart at #1"
    print("delete tests passed")
asyncio.run(main())
