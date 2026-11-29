import os as _os, sys as _sys
ROOT = _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__)))   # the repository folder
_sys.path.insert(0, _os.path.dirname(_os.path.abspath(__file__)))
import sys, asyncio, time, datetime, io
sys.path.insert(0, (ROOT + ''))
from unittest.mock import AsyncMock, MagicMock
import discord
import bot, store

def M(i, author_id, name, text, is_bot=False, atts=()):
    m = MagicMock(); m.id = i; m.author = MagicMock(id=author_id, display_name=name, bot=is_bot); m.author.display_avatar.url = "https://cdn/av.png"
    m.clean_content = text; m.attachments = list(atts); m.created_at = datetime.datetime(2026, 11, 26, 5, i, tzinfo=datetime.timezone.utc); return m
class Thread:
    def __init__(self, msgs): self.msgs, self.sent, self.id, self.jump_url, self.archived = msgs, [], 4343, "https://discord.com/channels/1/4343", False
    def history(self, limit=100, oldest_first=False, after=None):
        async def gen():
            for m in self.msgs: yield m
        return gen()
    async def send(self, c=None, files=None, **k): self.sent.append((c, files)); return MagicMock(id=99)

async def main():
    att = MagicMock(url="https://cdn/x.png", filename="x.png", content_type="image/png", size=10)
    th = Thread([M(1, 555, "WOS EU1", "Question", True), M(2, 77, "Mira", "Here", atts=[att]), M(3, 6, "Freya", "Thanks")])
    bot.bot.get_channel = lambda i: th if i == 4343 else None
    mod = MagicMock(id=6, display_name="Freya"); g = MagicMock(); g.get_member = lambda i: mod if i == 6 else None
    bot.bot.get_guild = lambda i: g; bot.is_mod = lambda m: m is mod
    c = store.db.execute("INSERT INTO bug_reports (reporter_id,text,created_at,status,ticket_thread_id) VALUES (77,'x',?,'investigating',4343)", (int(time.time()),))
    store.db.commit(); b = c.lastrowid
    d = await bot.ticket_messages(b)
    assert [(m["author"], m["player"], m["staff"], m["bot"]) for m in d["messages"]] == [("WOS EU1", False, False, True), ("Mira", True, False, False), ("Freya", False, True, False)]
    assert d["messages"][1]["files"] == [{"url": "https://cdn/x.png", "name": "x.png", "type": "image", "size": 10}]
    r = await bot.ticket_send(b, 6, "Does it happen on the bridge?", [("pic.png", b"123")])
    assert r["ok"] and th.sent[-1][0] == "**Freya** (staff): Does it happen on the bridge?" and th.sent[-1][1][0].filename == "pic.png"
    try:
        await bot.ticket_send(b, 6, "  ", None); assert False
    except ValueError: pass
    bot.close_info_ticket = AsyncMock(return_value={"messages": 3, "files": 1})
    assert (await bot.ticket_close(b, 6, "note"))["messages"] == 3 and bot.close_info_ticket.await_args.args[1] is mod
    store.set_bug(b, ticket_thread_id=None)
    try:
        await bot.ticket_messages(b); assert False
    except ValueError as exc: assert "no open ticket" in str(exc)
    print("ticket chat ok")
asyncio.run(main())
