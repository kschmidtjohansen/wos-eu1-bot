import os as _os, sys as _sys
ROOT = _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__)))   # the repository folder
_sys.path.insert(0, _os.path.dirname(_os.path.abspath(__file__)))
import sys, asyncio, time
sys.path.insert(0, (ROOT + ''))
from unittest.mock import AsyncMock, MagicMock
import bot, store

def add(status="passed", reporter=1):
    c = store.db.execute("INSERT INTO bug_reports (reporter_id,text,created_at,summary,status,area) VALUES (?,?,?,?,?,?)",
                         (reporter, "Bank broken", int(time.time()), "Bank broken", status, "Alliance")); store.db.commit(); return c.lastrowid

async def main():
    bot.safe_refresh_board = AsyncMock(); bot.sync_bug_messages = AsyncMock(); bot.dm_t = AsyncMock(); bot.notify_followers = AsyncMock()
    bot.chan = lambda k: None
    a, b, c = add(), add(), add("new")
    assert store.cfg("known_auto_players") == 3 and store.affected_players(a) == 1
    store.add_vote(a, 11); assert await bot.auto_known() == []          # 2 players: not yet
    store.add_vote(a, 12); assert await bot.auto_known() == [a] and store.get_bug(a)["public"] == 1
    # new reports (not passed to admins yet) never go public by themselves
    store.add_vote(c, 11); store.add_vote(c, 12); assert await bot.auto_known() == []
    # duplicates count too: closing two reports as duplicates of b publishes it
    for _ in range(2):
        d = add("new", reporter=50 + _)
        await bot.apply_bug_status(store.get_bug(d), "rejected", "Mod", 6, duplicate_of=b, log_kind="mod")
    assert store.get_bug(b)["public"] == 1, store.affected_players(b)
    # staff take it off -> it stays off
    store.set_bug(b, public=0, known_off=1); store.add_vote(b, 99)
    assert await bot.auto_known() == [] and store.get_bug(b)["public"] == 0
    # switched off
    e = add(); store.add_vote(e, 1); store.add_vote(e, 2); store.add_vote(e, 3)
    store.set_cfg("known_auto_players", 0); assert await bot.auto_known() == []
    store.set_cfg("known_auto_players", 3); assert await bot.auto_known() == [e]
    print("autoknown ok")
asyncio.run(main())
