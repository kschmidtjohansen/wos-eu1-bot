import os as _os, sys as _sys
ROOT = _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__)))   # the repository folder
_sys.path.insert(0, _os.path.dirname(_os.path.abspath(__file__)))
import sys, asyncio, types, time, datetime as dt
sys.path.insert(0, (ROOT + ''))
from unittest.mock import MagicMock, AsyncMock
import bot, store
NOW = time.time()
class Msg:
    def __init__(s, mid, author, hours_ago): s.id = mid; s.author = types.SimpleNamespace(id=author); s.created_at = dt.datetime.fromtimestamp(NOW - hours_ago * 3600, dt.timezone.utc)
class Thread:
    def __init__(s): s.msgs = []; s.sent = []; s.edit = AsyncMock(); s.jump_url = "http://t"
    def history(s, limit=25):
        async def gen():
            for m in sorted(s.msgs, key=lambda m: -m.created_at.timestamp()): yield m
        return gen()
    async def send(s, text, **k):
        m = Msg(1000 + len(s.sent), 999, 0); m.created_at = dt.datetime.fromtimestamp(time.time(), dt.timezone.utc); s.sent.append(text); s.msgs.append(m); return m
th = Thread()
bot.bot = MagicMock(); bot.bot.get_channel = lambda i: th if i == 77 else None
bot.sync_bug_messages = AsyncMock(); dms = []; bot.brand = lambda: "WOS EU1"
async def fake_dm(uid, key, points_bug=None, **kw): dms.append(key)
bot.dm_t = fake_dm
async def main():
    store.db.execute("INSERT INTO bug_reports (reporter_id,text,status,ticket_thread_id,created_at) VALUES (5,'x','investigating',77,1)"); store.db.commit()
    th.msgs = [Msg(1, 999, 50), Msg(2, 42, 49)]                 # moderator asked 49 h ago, no answer
    await bot.check_info_tickets(NOW); assert len(th.sent) == 1 and "#1" in th.sent[0] and dms == ["dm.info_reminder"], th.sent
    await bot.check_info_tickets(NOW); assert len(th.sent) == 1, "reminded twice"
    await bot.check_info_tickets(NOW + 24 * 3600)              # 73 h after the question -> closed
    assert len(th.sent) == 2 and "closed" in th.sent[1] and store.get_bug(1)["status"] == "new" and store.get_bug(1)["ticket_thread_id"] is None
    th.edit.assert_awaited()
    # a ticket where the player answered last is left alone
    store.db.execute("INSERT INTO bug_reports (reporter_id,text,status,ticket_thread_id,created_at) VALUES (6,'y','investigating',77,1)"); store.db.commit()
    th.msgs = [Msg(5, 42, 80), Msg(6, 6, 70)]; th.sent.clear()
    await bot.check_info_tickets(NOW); assert th.sent == []
    print("info ticket tests passed")
asyncio.run(main())
