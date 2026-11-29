import os as _os, sys as _sys
ROOT = _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__)))   # the repository folder
_sys.path.insert(0, _os.path.dirname(_os.path.abspath(__file__)))
import sys, asyncio, time, types
sys.path.insert(0, (ROOT + ''))
from datetime import datetime, timedelta
from unittest.mock import MagicMock, AsyncMock
import discord, bot, store, api
from aiohttp.test_utils import TestClient, TestServer
exec(open((ROOT + '/tests/test_api.py')).read().split("async def main")[0].split("import discord")[1].split("\n",1)[1])
async def main():
    app = api.build_app(client, 1, KEY, ["https://site.example"], {**hooks, "send_timer": bot.send_timer}, {"Moderator role": 6, "Admin role": 7})
    z = store.tz()
    soon = (datetime.now(z) + timedelta(minutes=10)).strftime("%Y-%m-%dT%H:%M")
    past = (datetime.now(z) - timedelta(minutes=10)).strftime("%Y-%m-%dT%H:%M")
    async with TestClient(TestServer(app)) as c:
        r = await c.post("/api/timers", json={"name": "SvS", "content": "SvS soon", "channel_id": "2", "kind": "once", "at": past}, headers=H)
        assert r.status == 400 and "passed" in (await r.json())["error"]
        r = await c.post("/api/timers", json={"name": "SvS", "content": "SvS soon", "channel_id": "2", "kind": "once", "at": soon}, headers=H)
        t = await r.json(); assert r.status == 200 and t["kind"] == "once" and t["next_run"] and abs(t["next_run"] - (time.time() + 600)) < 70, t
    sent = []
    ch = MagicMock(); ch.send = AsyncMock(side_effect=lambda *a, **k: (sent.append(a), types.SimpleNamespace(id=5))[1])
    bot.bot.get_channel = lambda i: ch
    assert await bot.run_timers(int(time.time())) == 0          # not yet
    assert await bot.run_timers(t["next_run"] + 1) == 1 and sent
    row = store.get_timer(t["id"]); assert row["next_run"] is None and row["last_run"]
    assert await bot.run_timers(t["next_run"] + 999999) == 0     # posted once only
    print("once timer ok")
asyncio.run(main())
