import os as _os, sys as _sys
ROOT = _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__)))   # the repository folder
_sys.path.insert(0, _os.path.dirname(_os.path.abspath(__file__)))
import sys, asyncio, types, time
sys.path.insert(0, (ROOT + ''))
from unittest.mock import MagicMock, AsyncMock
import discord, bot, store, api
from aiohttp.test_utils import TestClient, TestServer
deleted, sent, edited = [], [], []
class Ch:
    id = 50; name = "info"; mention = "<#50>"
    def permissions_for(self, me): return types.SimpleNamespace(view_channel=True, send_messages=True, embed_links=True)
    guild = types.SimpleNamespace(me=object())
    async def send(self, embed=None, **k): sent.append(embed.title); return types.SimpleNamespace(id=900 + len(sent))
    def get_partial_message(self, mid):
        m = MagicMock(); m.delete = AsyncMock(side_effect=lambda: deleted.append(mid)); m.edit = AsyncMock(side_effect=lambda **k: edited.append(mid)); return m
ch = Ch()
class TC(Ch): pass
bot.discord.TextChannel = Ch
bot.chan = lambda k: ch if k in ("giftcodes_channel_id", "report_channel_id") else None
bot.bot = MagicMock(); bot.bot.get_channel = lambda i: ch; bot.brand = lambda: "WOS EU1"
async def main():
    # timed code -> removed (and its announcement deleted) when time is up; permanent stays
    r = store.add_gift_code("THREEDAYS", "", 72, "x"); store.set_gift_code(r["id"], msg_id=777, expires_at=int(time.time()) - 1)
    p = store.add_gift_code("FOREVER1", "", None, "x")
    await bot.sync_gift_messages()
    assert store.get_gift_code(r["id"]) is None and 777 in deleted and store.get_gift_code(p["id"]) is not None
    # switched off -> only marked expired
    store.set_cfg("giftcodes_delete_expired", False)
    r2 = store.add_gift_code("TWODAYS", "", 48, "x"); store.set_gift_code(r2["id"], expires_at=int(time.time()) - 1)
    await bot.sync_gift_messages(); assert store.get_gift_code(r2["id"])["expired_noted"] == 1
    store.set_cfg("giftcodes_delete_expired", True)
    # the 39 codes from the seed file, once
    bot.import_seed_codes(); codes = [x["code"] for x in store.active_gift_codes()]
    assert "BigChiefKeys" in codes and "EJGFULXG" in codes and "11120172" in codes and len([c for c in codes if c not in ("FOREVER1",)]) == 39, len(codes)
    assert all(store.gift_code_state(x) == "active" for x in store.active_gift_codes() if x["code"] != "FOREVER1")      # not all "New"
    n = len(store.gift_codes()); bot.import_seed_codes(); assert len(store.gift_codes()) == n                     # only once
    # info channel: posted once, then edited in place
    ids = await bot.publish_info(50); assert len(ids) == 3 and sent == ["📜 Server rules", "⌨️ Commands you can use", "🐛 How to report a bug or suggest an idea"]
    await bot.publish_info(50); assert len(sent) == 3 and len(edited) == 3
    assert "<#50>" in bot.info_embeds()[2].description
    # API bulk import
    g = MagicMock(); cl = MagicMock(); cl.get_guild = lambda i: g; H = {"Authorization": "Bearer " + "k" * 32}
    async with TestClient(TestServer(api.build_app(cl, 1, "k" * 32, [], {"publish_info": bot.publish_info}, {}))) as c:
        j = await (await c.post("/api/giftcodes/import", headers=H, json={"codes": "NEWONE1\nbad code\nFROST500K\n\nNEWTWO2"})).json()
        assert j["added"] == ["NEWONE1", "NEWTWO2"] and j["skipped"] == ["bad code", "FROST500K"], j
        r = await c.post("/api/info", headers=H, json={"channel_id": "50", "rules": "**Be nice**"}); assert r.status == 200 and store.cfg("info_rules") == "**Be nice**"
    print("info + codes tests passed")
asyncio.run(main())
