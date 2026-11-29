import os as _os, sys as _sys
ROOT = _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__)))   # the repository folder
_sys.path.insert(0, _os.path.dirname(_os.path.abspath(__file__)))
import sys, asyncio, time, types
sys.path.insert(0, (ROOT + ''))
from unittest.mock import AsyncMock, MagicMock
import discord
import bot, store

class Ch:
    def __init__(self, i, n, ok=True): self.id, self.name, self.ok, self.type, self.category, self.position = i, n, ok, discord.ChannelType.text, None, i
    def permissions_for(self, me): return types.SimpleNamespace(view_channel=True, send_messages=self.ok, embed_links=self.ok)

class Admin:
    def __init__(self): self.sent = []
    async def send(self, c=None, **k): self.sent.append(c)

async def main():
    adm = Admin(); bot.chan = lambda k: adm if k == "admin_channel_id" else None
    bot.send_partner_setup = AsyncMock()
    ann, gift = Ch(11, "news"), Ch(12, "codes")
    g = MagicMock(); g.id = 900; g.name = "Nordic"; g.icon = None; g.member_count = 1500; g.me = object()
    g.channels = [ann, gift]; g.get_channel = lambda i: {11: ann, 12: gift}.get(i)
    bot.bot.get_guild = lambda i: g if i == 900 else None
    store.save_partner(900, name="Nordic", promoter="Nordic Alliance", ann_channel=11, gift_channel=12)
    store.partner_post_add(900, 11, 1, "ann", None)
    info = bot.partner_info(store.get_partner(900))
    assert info["status"] == "ok" and info["issues"] == [] and info["posts_30d"] == 1

    gift.ok = False                                           # promoter changed the channel permissions
    info = bot.partner_info(store.get_partner(900))
    assert info["status"] == "problem" and info["issues"][0].startswith("no permission to post in #codes – missing Send Messages, Embed Links")
    assert "add the" in info["issues"][0] and "only I need it" in info["issues"][0]
    await bot.partner_check()
    p = store.get_partner(900)
    assert p["problem"] and p["fails"] == 1 and "Promoter server Nordic" in adm.sent[-1] and bot.send_partner_setup.await_count == 1
    await bot.partner_check(); assert len(adm.sent) == 1     # no repeat while it is still broken

    gift.ok = True
    await bot.partner_check(); assert store.get_partner(900)["problem"] is None
    print("partner health ok")
asyncio.run(main())
