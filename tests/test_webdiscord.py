import os as _os, sys as _sys
ROOT = _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__)))   # the repository folder
_sys.path.insert(0, _os.path.dirname(_os.path.abspath(__file__)))
import sys, asyncio
sys.path.insert(0, (ROOT + ''))
from unittest.mock import AsyncMock, MagicMock
import bot, store
async def main():
    ch = MagicMock(); msg = MagicMock(id=5); msg.add_reaction = AsyncMock(); ch.send = AsyncMock(return_value=msg)
    bot.chan = lambda k: ch if k == "mod_channel_id" else None
    bot.safe_check_duplicate = AsyncMock(); store.set_cfg("web_form_enabled", True); store.set_cfg("investigate_enabled", True)
    f = {"description": "Pets don't hatch", "title": "Pets", "area": "Other", "version": "1.0", "chief_name": "Ombrya", "uid": None, "contact": None, "ip_hash": "x"}
    a = await bot.submit_web_report(dict(f), [])
    b = await bot.submit_web_report(dict(f, discord_id=77, discord_name="Ombrya"), [])
    assert store.get_bug(a)["reporter_id"] == 0 and store.get_bug(b)["reporter_id"] == 77 and store.get_bug(b)["source"] == "web"
    emb = ch.send.await_args.kwargs["embed"]; rep = next(x for x in emb.fields if x.name == "Reporter"); assert "<@77>" in rep.value
    print("web discord ok")
asyncio.run(main())
