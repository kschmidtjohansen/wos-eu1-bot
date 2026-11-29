import os as _os, sys as _sys
ROOT = _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__)))   # the repository folder
_sys.path.insert(0, _os.path.dirname(_os.path.abspath(__file__)))
import sys, asyncio, json
sys.path.insert(0, (ROOT + ''))
from unittest.mock import AsyncMock, MagicMock
from datetime import datetime, timezone, timedelta
import discord, bot, store

class Perm:
    def __init__(s, send): s.view_channel = True; s.send_messages = send
class Chan:
    def __init__(s, cid, name, send=True, ow=None):
        s.id, s.name, s._send = cid, name, send; s.ow = ow or discord.PermissionOverwrite(); s.sent = []
    def permissions_for(s, role): return Perm(s._send)
    def overwrites_for(s, role): return discord.PermissionOverwrite(**{k: v for k, v in s.ow})
    async def set_permissions(s, role, overwrite=None, reason=None): s.ow = overwrite or discord.PermissionOverwrite()
    async def send(s, text): s.sent.append(text)

async def main():
    gen = Chan(1, "general"); trade = Chan(2, "trade", ow=discord.PermissionOverwrite(attach_files=True, send_messages=True))
    staff = Chan(3, "staff", send=False); hp = Chan(4, "do-not-post")
    store.set_cfg("honeypot_channel_id", 4)
    g = MagicMock(); g.text_channels = [gen, trade, staff, hp]; g.default_role = MagicMock()
    g.get_channel = lambda i: {1: gen, 2: trade, 3: staff, 4: hp}.get(i)
    bot.bot.get_guild = lambda i: g
    res = await bot.lockdown(True, None, 9, "Freya", "Raid")
    assert res["changed"] == 2 and gen.ow.send_messages is False and trade.ow.send_messages is False and trade.ow.attach_files is True
    assert hp.ow.send_messages is None and staff.ow.send_messages is None               # honeypot stays open, staff untouched
    assert "locked" in gen.sent[-1] and "Raid" in gen.sent[-1]
    assert bot.lockdown_dict()["active"] and set(bot.lockdown_dict()["channels"]) == {"general", "trade"}
    assert (await bot.lockdown(True, None, 9, "Freya"))["changed"] == 0                # already locked
    res = await bot.lockdown(False, None, 9, "Freya")
    assert res["changed"] == 2 and gen.ow.is_empty() and trade.ow.send_messages is True and trade.ow.attach_files is True
    assert not bot.lockdown_dict()["active"]
    # one channel only
    await bot.lockdown(True, [gen], 9, "F"); assert gen.ow.send_messages is False and trade.ow.send_messages is True
    await bot.lockdown(False, [gen], 9, "F"); assert gen.ow.is_empty()
    # raid mode locks and unlocks when the setting is on
    store.set_cfg("raid_lockdown", True)
    bot.alert_chan = lambda k: None
    await bot.start_raid("Freya", 9); assert gen.ow.send_messages is False
    await bot.lift_raid("Freya", 9); assert gen.ow.is_empty()
    # a manual lockdown isn't lifted by raid mode ending
    store.set_cfg("raid_lockdown", False)
    await bot.lockdown(True, None, 9, "F", "Drama"); await bot.start_raid("F", 9); await bot.lift_raid("F", 9)
    assert gen.ow.send_messages is False
    await bot.lockdown(False, None, 9, "F")

    # purge: only that member, only N, bulk for new and single for old messages
    now = datetime.now(timezone.utc)
    def m(i, uid, text, days=0):
        x = MagicMock(); x.id = i; x.author = MagicMock(id=uid); x.content = text; x.created_at = now - timedelta(days=days); x.delete = AsyncMock(); return x
    msgs = [m(1, 5, "spam link"), m(2, 6, "hello"), m(3, 5, "spam again"), m(4, 5, "old spam", days=20), m(5, 5, "more spam")]
    ch = MagicMock(); ch.name = "general"; ch.delete_messages = AsyncMock()
    async def hist(limit):
        for x in msgs[:limit]: yield x
    ch.history = hist
    n = await bot.purge_messages(ch, 3, MagicMock(id=5, display_name="Spammer"), None, 9, "Freya")
    assert n == 3 and [x.id for x in ch.delete_messages.call_args.args[0]] == [1, 3] and msgs[3].delete.await_count == 1
    ch.delete_messages.reset_mock()
    n = await bot.purge_messages(ch, 10, None, "again", 9, "Freya"); assert n == 1 and msgs[2].delete.await_count == 1
    print("lockdown & purge ok")
asyncio.run(main())
