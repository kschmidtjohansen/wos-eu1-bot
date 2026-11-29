import os as _os, sys as _sys
ROOT = _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__)))   # the repository folder
_sys.path.insert(0, _os.path.dirname(_os.path.abspath(__file__)))
import sys, asyncio, time, types
sys.path.insert(0, (ROOT + ''))
from unittest.mock import MagicMock, AsyncMock
import discord, bot, store
desc = """`1.` <@1105854126962786326> • **233** invites. (**350** regular, **102** left, **15** fake, **0** bonus)
`2.` <@853937705816424478> • **176** invites. (**207** regular, **26** left, **5** fake, **0** bonus)
`3.` <@!1535251137374978091> • **130** invites. (**196** regular, **62** left, **6** fake, **2** bonus)"""
async def main():
    # this bot already saw 2 joins for user 1 (one left), before the import
    A = 1105854126962786326
    store.record_join(11, "a", A, "x", False); store.record_join(12, "b", A, "x", False); store.record_leave(12)
    msg = types.SimpleNamespace(content="", embeds=[discord.Embed(title="Invites Leaderboard", description=desc)])
    rows = bot.parse_invite_tracker(msg); assert len(rows) == 3 and rows[0] == (A, 350, 102, 15, 0), rows
    i = MagicMock(); i.user = MagicMock(); i.user.display_name = "Eco"; i.user.id = 7; i.guild = None
    i.response.send_message = AsyncMock(); i.followup.send = AsyncMock()
    bot.is_admin = lambda u: True
    await bot.import_invites_menu.callback(i, types.SimpleNamespace(id=55, **msg.__dict__))
    assert "Carried over **3**" in i.response.send_message.call_args.args[0]
    c = store.invite_counts(A); assert c["regular"] == 233 and c["total"] == 350 and c["left"] == 102, c
    c = store.invite_counts(1535251137374978091); assert c["regular"] == 130 and c["bonus"] == 2
    # import twice is safe
    bot.import_invite_rows(rows); assert store.invite_counts(A)["regular"] == 233
    # new join after import counts on top
    store.record_join(13, "c", A, "x", False); assert store.invite_counts(A)["regular"] == 234
    top = store.invite_top(10); assert top[0]["inviter_id"] == A and top[0]["regular"] == 234
    assert store.invite_top(10, since=int(time.time()) - 60)[0]["regular"] == 2
    # next page via edit
    page2 = {"embeds": [{"description": "`11.` <@934289571594797056> • **31** invites. (**40** regular, **8** left, **1** fake, **0** bonus)"}]}
    await bot.on_leaderboard_edit(types.SimpleNamespace(message_id=55, data=page2))
    assert store.invite_counts(934289571594797056)["regular"] == 31 and i.followup.send.called
    # non-matching message
    i2 = MagicMock(); i2.user = i.user; i2.response.send_message = AsyncMock()
    await bot.import_invites_menu.callback(i2, types.SimpleNamespace(id=56, content="hello", embeds=[]))
    assert "couldn't find" in i2.response.send_message.call_args.args[0]
    assert store.invite_base_info()["players"] == 4 and store.clear_invite_base() == 4 and store.invite_counts(A)["regular"] == 2
    print("invite import ok")
asyncio.run(main())
