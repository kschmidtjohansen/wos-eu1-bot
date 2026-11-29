import os as _os, sys as _sys
ROOT = _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__)))   # the repository folder
_sys.path.insert(0, _os.path.dirname(_os.path.abspath(__file__)))
import sys, asyncio, time
sys.path.insert(0, (ROOT + ''))
from unittest.mock import AsyncMock, MagicMock
from aiohttp import web
import bot, store

class Chan:
    def __init__(self): self.sent = []
    async def send(self, content=None, **k): self.sent.append(content); return MagicMock(id=1)

async def main():
    ch = Chan(); bot.chan = lambda k: ch if k == "giftcodes_channel_id" else None
    bot.sync_announcement = AsyncMock(); bot.safe_refresh_gift_list = AsyncMock(); bot.dm_t = AsyncMock()
    async def h(request):
        d = await request.json()
        return web.json_response({"msg": "TIME ERROR." if d["code"] == "OLD" else "SUCCESS", "err_code": 40007 if d["code"] == "OLD" else 0})
    app = web.Application(); app.router.add_post("/redeem", h)
    run = web.AppRunner(app); await run.setup(); await web.TCPSite(run, "127.0.0.1", 8791).start()
    store.set_cfg("redeem_enabled", True); store.set_cfg("redeem_url", "http://127.0.0.1:8791/redeem"); store.set_cfg("redeem_delay", 0)
    old = store.add_gift_code("OLD", "", 48, "K"); new = store.add_gift_code("NEW", "", 48, "K")
    for i in range(3): store.db.execute("INSERT INTO links (discord_id, player_uid, ts) VALUES (?,?,?)", (100 + i, f"1234567{i}", 1))
    store.db.commit()
    assert (await bot.redeem_one("OLD", "1"))[0] == "expired"
    c = await bot.run_redeem()
    assert c["expired"] == 1 and c["ok"] == 3, c            # the dead code is tried once, then ended
    assert [r["code"] for r in store.active_gift_codes()] == ["NEW"]
    store.set_cfg("redeem_expired_text", "")
    assert (await bot.redeem_one("OLD", "1"))[0] != "expired"

    # last-chance reminder
    now = int(time.time())
    long_ = store.add_gift_code("LONG", "", 48, "K"); store.set_gift_code(long_["id"] if hasattr(long_, "keys") else long_, created_at=now - 40 * 3600, expires_at=now + 2 * 3600)
    short = store.add_gift_code("SHORT", "", 2, "K")
    assert await bot.remind_ending_codes() == 0                   # off by default
    store.set_cfg("giftcodes_remind_hours", 3)
    assert await bot.remind_ending_codes() == 1 and "LONG" in ch.sent[-1]
    assert await bot.remind_ending_codes() == 0                   # only once
    print("codeend ok")
asyncio.run(main())
