import os as _os, sys as _sys
ROOT = _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__)))   # the repository folder
_sys.path.insert(0, _os.path.dirname(_os.path.abspath(__file__)))
import sys, asyncio, time
sys.path.insert(0, (ROOT + ''))
from unittest.mock import MagicMock, AsyncMock
import discord, bot
def http(code):
    r = MagicMock(); r.status = 404; r.reason = "Not Found"
    return discord.NotFound(r, {"code": code, "message": "Unknown interaction"})
async def main():
    i = MagicMock(); i.response.is_done = lambda: False; i.response.send_message = AsyncMock(); i.followup.send = AsyncMock()
    await bot._ui_error("button: PanelView", i, http(10062))
    names = [j["name"] for j in bot.job_health()]
    assert "button: PanelView" not in names and "slow taps" not in names, names
    assert not i.response.send_message.await_count                   # nothing to answer – the tap is gone
    # a real error is shown, then leaves the Status page after a day
    await bot._ui_error("button: PanelView", i, RuntimeError("boom"))
    j = [x for x in bot.job_health() if x["name"] == "button: PanelView"][0]; assert j["fails"] == 1
    bot._jobs["button: PanelView"]["err"] = int(time.time()) - 2 * 86400
    j = [x for x in bot.job_health() if x["name"] == "button: PanelView"][0]; assert j["fails"] == 0
    # background jobs keep showing until they work again
    bot.job_failed("gift codes", RuntimeError("x")); bot._jobs["gift codes"]["err"] = int(time.time()) - 5 * 86400
    assert [x for x in bot.job_health() if x["name"] == "gift codes"][0]["fails"] == 1
    # the developers' list builds in a helper thread from prefetched data
    items = []
    pre = bot.dev_prefetch(items); name, data = await asyncio.to_thread(bot.dev_list_file, items, __import__("datetime").datetime.now(), 900, pre)
    assert name and data
    print("slow taps ok")
asyncio.run(main())
