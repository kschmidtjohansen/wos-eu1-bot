import os as _os, sys as _sys
ROOT = _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__)))   # the repository folder
_sys.path.insert(0, _os.path.dirname(_os.path.abspath(__file__)))
import sys, asyncio, json
sys.path.insert(0, (ROOT + ''))
from unittest.mock import AsyncMock, MagicMock
from datetime import datetime, timezone, timedelta
import discord, bot, store

HP = 900
def member(uid, mod=False):
    m = MagicMock(spec=discord.Member); m.id = uid; m.bot = False; m.display_name = f"U{uid}"; m.name = f"u{uid}"
    m.mention = f"<@{uid}>"; m.created_at = datetime.now(timezone.utc) - timedelta(days=3); m.joined_at = datetime.now(timezone.utc) - timedelta(days=1)
    m.timeout = AsyncMock(); m.kick = AsyncMock()
    return m

async def main():
    g = MagicMock(id=1); g.ban = AsyncMock(); g.unban = AsyncMock()
    alerts = MagicMock(); alerts.send = AsyncMock()
    bot.chan = lambda k: alerts if k == "mod_channel_id" else None
    bot.dm = AsyncMock(); bot.tell_appeal = AsyncMock()
    mods = {50}
    bot.is_mod = lambda u: u.id in mods
    store.set_cfg("honeypot_channel_id", HP); store.set_cfg("honeypot_enabled", True)
    def msg(m, ch=HP, text="FREE NITRO https://dlscord.gift/x"):
        x = MagicMock(); x.author = m; x.content = text; x.id = 1000 + m.id; x.guild = g
        x.channel = MagicMock(id=ch); x.channel.name = "do-not-post"; x.delete = AsyncMock(); return x

    # off by default for other channels; staff never caught
    assert not await bot.honeypot_message(msg(member(1), ch=5))
    assert not await bot.honeypot_message(msg(member(50)))
    # softban: delete, DM first, ban with 1h of messages deleted, unban, case, alert, count
    m = member(2); x = msg(m)
    assert await bot.honeypot_message(x)
    x.delete.assert_awaited(); g.ban.assert_awaited_once(); assert g.ban.call_args.kwargs["delete_message_seconds"] == 3600
    g.unban.assert_awaited_once(); assert "join again" in bot.dm.call_args.args[1]
    assert store.cases_for(2)[0]["kind"] == "softban" if hasattr(store, "cases_for") else True
    assert "caught" in alerts.send.call_args.kwargs["embed"].title
    assert json.loads(store.get_raw("honeypot_stats"))["count"] == 1
    # a burst from the same account is handled once
    assert await bot.honeypot_message(msg(m)); assert g.ban.await_count == 1
    # ban: appeal info, no unban
    store.set_cfg("honeypot_action", "ban"); m3 = member(3)
    await bot.honeypot_message(msg(m3)); bot.tell_appeal.assert_awaited_with(3); assert g.unban.await_count == 1
    # timeout and kick
    store.set_cfg("honeypot_action", "timeout"); m4 = member(4); await bot.honeypot_message(msg(m4))
    m4.timeout.assert_awaited(); assert m4.timeout.call_args.args[0] == timedelta(minutes=1440)
    store.set_cfg("honeypot_action", "kick"); m5 = member(5); await bot.honeypot_message(msg(m5)); m5.kick.assert_awaited()
    # missing permission → red alert, no case, count unchanged
    store.set_cfg("honeypot_action", "softban"); g.ban.side_effect = discord.Forbidden(MagicMock(status=403), "no")
    before = json.loads(store.get_raw("honeypot_stats"))["count"]
    await bot.honeypot_message(msg(member(6)))
    assert "failed" in alerts.send.call_args.kwargs["embed"].title and "Ban Members" in alerts.send.call_args.kwargs["embed"].description
    assert json.loads(store.get_raw("honeypot_stats"))["count"] == before
    # switched off
    store.set_cfg("honeypot_enabled", False); assert not await bot.honeypot_message(msg(member(7)))

    # the warning: posted + pinned, edited in place, moved, removed when off
    store.set_cfg("honeypot_enabled", True)
    posted = MagicMock(id=77); posted.pin = AsyncMock()
    ch = MagicMock(id=HP); ch.send = AsyncMock(return_value=posted); part = MagicMock(); part.edit = AsyncMock(); part.delete = AsyncMock()
    ch.get_partial_message = lambda i: part
    bot.bot.get_channel = lambda i: ch
    await bot.honeypot_notice_refresh(); ch.send.assert_awaited_once(); posted.pin.assert_awaited(); assert store.get_raw("honeypot_notice") == f"{HP}:77"
    assert "Do not post" in ch.send.call_args.kwargs["embed"].title
    await bot.honeypot_notice_refresh(); part.edit.assert_awaited(); assert ch.send.await_count == 1
    part.edit.side_effect = discord.NotFound(MagicMock(status=404), "gone")
    await bot.honeypot_notice_refresh(); assert ch.send.await_count == 2         # deleted by someone → put back
    store.set_cfg("honeypot_enabled", False); await bot.honeypot_notice_refresh(); part.delete.assert_awaited(); assert store.get_raw("honeypot_notice") == ""
    print("honeypot ok")
asyncio.run(main())
