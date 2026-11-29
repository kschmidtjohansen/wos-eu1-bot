import os as _os, sys as _sys
ROOT = _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__)))   # the repository folder
_sys.path.insert(0, _os.path.dirname(_os.path.abspath(__file__)))
import sys, asyncio, time
sys.path.insert(0, (ROOT + ''))
from unittest.mock import AsyncMock, MagicMock
from aiohttp.test_utils import TestServer, TestClient
import store, api, bot
K = {"Authorization": "Bearer " + "k" * 32}
def mk(status):
    store.db.execute("INSERT INTO bug_reports (reporter_id,text,created_at,status,summary) VALUES (1,'x',?,?,'s')", (int(time.time()), status)); store.db.commit()
    return store.db.execute("SELECT max(id) FROM bug_reports").fetchone()[0]
async def main():
    new, acc, inv, fixed = mk("new"), mk("passed"), mk("being_investigated"), mk("fixed")
    assert not store.can_be_known(store.get_bug(new)) and store.can_be_known(store.get_bug(acc)) and store.can_be_known(store.get_bug(inv)) and not store.can_be_known(store.get_bug(fixed))
    g = MagicMock(); g.get_member = lambda u: None; g.get_channel = lambda i: None; cl = MagicMock(); cl.get_guild = lambda i: g
    hooks = {"make_known": AsyncMock(return_value=True), "spike_dismiss": lambda k: None, "active_spikes": lambda: [], "refresh_board": AsyncMock()}
    app = api.build_app(cl, 1, "k" * 32, [], hooks, {})
    async with TestClient(TestServer(app)) as c:
        r = await c.put(f"/api/bugs/{new}", headers=K, json={"public": True}); assert r.status == 400 and "accepted" in (await r.json())["error"], await r.text()
        assert not store.get_bug(new)["public"]
        r = await c.put(f"/api/bugs/{acc}", headers=K, json={"public": True}); assert r.status == 200 and store.get_bug(acc)["public"]
        r = await c.post("/api/spikes", headers=K, json={"known": new}); assert r.status == 400 and not hooks["make_known"].await_count
        r = await c.post("/api/spikes", headers=K, json={"known": inv}); assert r.status == 200 and hooks["make_known"].await_count == 1
        # a known issue that got fixed can still be taken off the list
        store.set_bug(acc, status="fixed"); r = await c.put(f"/api/bugs/{acc}", headers=K, json={"public": False}); assert r.status == 200 and not store.get_bug(acc)["public"]
    # Discord 📌 button
    inter = MagicMock(); inter.user = MagicMock(); inter.user.display_name = "Mod"; inter.message = MagicMock(); inter.response.send_message = AsyncMock()
    bot.is_mod = lambda u: True; bot.item_for_message = lambda mid: ("bug", store.get_bug(new))
    await bot.handle_known_button(inter); assert "accepted" in inter.response.send_message.call_args.args[0] and not store.get_bug(new)["public"]
    print("known rule ok")
asyncio.run(main())
