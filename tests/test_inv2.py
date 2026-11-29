import os as _os, sys as _sys
ROOT = _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__)))   # the repository folder
_sys.path.insert(0, _os.path.dirname(_os.path.abspath(__file__)))
import sys, asyncio, time, types, json, datetime as dt
sys.path.insert(0, (ROOT + ''))
from unittest.mock import MagicMock, AsyncMock
import discord, bot, store
def inv(code, uses, inviter, mx=0): return types.SimpleNamespace(code=code, uses=uses, inviter=types.SimpleNamespace(id=inviter), max_uses=mx)
class G:
    features = []; id = 1
    def __init__(s): s.list = []; s.members = []
    async def invites(s): return list(s.list)
    def get_member(s, i): return None
g = G()
now = discord.utils.utcnow()
def mem(i, age=400, joined=None): return types.SimpleNamespace(id=i, bot=False, display_name=f"m{i}", guild=g, created_at=now - dt.timedelta(days=age),
                                                    joined_at=joined or now, mention=f"<@{i}>")
async def main():
    bot.chan = lambda k: None
    g.list = [inv("aaa", 5, 100), inv("bbb", 2, 200), inv("one", 0, 300, 1)]
    assert await bot.cache_invites(g)
    # two joins at the same moment: both counted, one each
    g.list = [inv("aaa", 6, 100), inv("bbb", 3, 200), inv("one", 0, 300, 1)]
    a = await bot.find_inviter(mem(1)); b = await bot.find_inviter(mem(2))
    assert {a[0], b[0]} == {100, 200}, (a, b)
    # one-time link: Discord deletes it before the join arrives
    await bot.WosBot.on_invite_delete(bot.bot, types.SimpleNamespace(guild=types.SimpleNamespace(id=bot.GUILD_ID), code="one"))
    g.list = [inv("aaa", 6, 100), inv("bbb", 3, 200)]
    assert await bot.find_inviter(mem(3)) == (300, "one")
    # self-invite counts as fake
    g.list = [inv("aaa", 7, 100), inv("bbb", 3, 200)]
    await bot.track_join(mem(100)); assert store.invite_counts(100)["fake"] == 1
    # joins while the bot was offline are counted after a restart
    snap = json.loads(bot.get_raw("invite_snapshot")); snap["ts"] = int(time.time()) - 600; bot.put_raw("invite_snapshot", json.dumps(snap))
    g.list = [inv("aaa", 9, 100), inv("bbb", 3, 200)]
    g.members = [mem(50, joined=now - dt.timedelta(minutes=5)), mem(51, joined=now - dt.timedelta(minutes=4)), mem(1, joined=now - dt.timedelta(days=3))]
    before = store.invite_counts(100)["total"]
    assert await bot.cache_invites(g)
    assert store.invite_counts(100)["total"] == before + 2, store.invite_counts(100)
    # bonus survives a re-import from Invite Tracker
    store.add_invite_bonus(777, 5, "x"); store.set_invite_base(777, 10, 2, 1, 1)
    c = store.invite_counts(777); assert c["bonus"] == 6 and c["regular"] == 10 - 2 - 1 + 6, c
    store.set_invite_base(777, 12, 2, 1, 1); assert store.invite_counts(777)["regular"] == 15
    store.clear_invite_base(); c = store.invite_counts(777); assert c["regular"] == 5 and c["bonus"] == 5, c
    assert store.invite_base_info()["players"] == 0
    print("invites v2 ok")
asyncio.run(main())
