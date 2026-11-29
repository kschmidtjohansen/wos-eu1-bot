import os as _os, sys as _sys
ROOT = _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__)))   # the repository folder
_sys.path.insert(0, _os.path.dirname(_os.path.abspath(__file__)))
import sys, asyncio, types
sys.path.insert(0, (ROOT + ''))
from unittest.mock import MagicMock, AsyncMock
import bot, store
deleted = []
class Ch:
    def __init__(s, n): s.n = n
    def get_partial_message(s, mid):
        m = MagicMock(); m.delete = AsyncMock(side_effect=lambda: deleted.append((s.n, mid))); return m
chans = {"mod_channel_id": Ch("mod"), "admin_channel_id": Ch("admin")}
bot.chan = lambda k: chans.get(k)
thread = MagicMock(); thread.delete = AsyncMock(side_effect=lambda: deleted.append(("thread", 55)))
bot.bot = MagicMock(); bot.bot.get_channel = lambda i: thread if i == 55 else None
async def main():
    cur = store.db.execute("INSERT INTO bug_reports (reporter_id, text, created_at, msg_id, admin_msg_id, ticket_thread_id) VALUES (5,'x',1,11,22,55)"); store.db.commit()
    n = await bot.delete_bugs([cur.lastrowid], True, "Dashboard")
    assert n == 1 and sorted(deleted) == sorted([("mod", 11), ("admin", 22), ("thread", 55)]), deleted
    assert "Deleted 1 bug" in store.db.execute("SELECT text FROM logs ORDER BY id DESC LIMIT 1").fetchone()[0]
    print("bot delete ok")
asyncio.run(main())
