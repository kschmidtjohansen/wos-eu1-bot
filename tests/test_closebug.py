import os as _os, sys as _sys
ROOT = _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__)))   # the repository folder
_sys.path.insert(0, _os.path.dirname(_os.path.abspath(__file__)))
import sys, asyncio, time, datetime
sys.path.insert(0, (ROOT + ''))
from unittest.mock import AsyncMock, MagicMock
import discord
import bot, store

class Att:
    def __init__(self, name, data): self.filename, self.data, self.size = name, data, len(data)
    async def read(self): return self.data
    async def to_file(self): return discord.File(__import__("io").BytesIO(self.data), filename=self.filename)
def M(author, text, atts=(), is_bot=False, minute=0):
    m = MagicMock(); m.author = MagicMock(display_name=author, bot=is_bot); m.clean_content = text; m.attachments = list(atts)
    m.created_at = datetime.datetime(2026, 11, 25, 16, minute, tzinfo=datetime.timezone.utc); return m
class Thread:
    def __init__(self, msgs): self.msgs, self.sent, self.edited, self.id = msgs, [], None, 4242
    def history(self, limit=100, oldest_first=False):
        async def gen():
            for m in self.msgs: yield m
        return gen()
    async def send(self, c=None, **k): self.sent.append(c)
    async def edit(self, **k): self.edited = k
    deleted = False
    async def delete(self): self.deleted = True
class Mod:
    def __init__(self): self.sent = []; self.guild = MagicMock(filesize_limit=25_000_000)
    async def send(self, c=None, **k): self.sent.append((c, k)); return MagicMock()
    def get_partial_message(self, i): m = MagicMock(); m.edit = AsyncMock(); return m

async def main():
    mod = Mod(); bot.chan = lambda k: mod if k == "mod_channel_id" else None
    bot.safe_refresh_board = AsyncMock()
    store.set_cfg("keep_attachments", True)
    c = store.db.execute("INSERT INTO bug_reports (reporter_id,text,created_at,status,msg_id,ticket_thread_id) VALUES (77,'Bank broken',?,'investigating',5,4242)",
                         (int(time.time()),)); store.db.commit(); b = c.lastrowid
    th = Thread([M("WOS EU1", "Hi, please tell us more", is_bot=True), M("Ragnar", "It happens after SvS", minute=1),
                 M("Ragnar", "", [Att("shot.png", b"\x89PNG..."), Att("clip.mp4", b"vid")], minute=2), M("Freya (mod)", "Thanks!", minute=3)])
    bot.bot.get_channel = lambda i: th if i == 4242 else None

    # the command finds the bug from the thread it's used in
    i = MagicMock(); i.user = MagicMock(id=6, display_name="Freya"); i.channel = MagicMock(id=4242)
    i.response.send_message = AsyncMock(); i.response.defer = AsyncMock(); i.followup.send = AsyncMock()
    bot.is_mod = lambda u: True
    await bot.closebug_cmd.callback(i, None, "Happens on every server reset")
    r = store.get_bug(b)
    assert r["status"] == "new" and r["ticket_thread_id"] is None, "back to unhandled"
    log = r["ticket_log"]
    assert "Ticket closed by Freya" in log and "Ragnar: It happens after SvS" in log and "📎 shot.png, clip.mp4" in log
    assert "Hi, please tell us more" not in log and "Note from Freya: Happens on every server reset" in log
    assert [f["filename"] for f in store.bug_files(b)] == ["shot.png", "clip.mp4"], "pictures and videos kept with the bug"
    txt, kw = mod.sent[-1]; assert "closed by Freya" in txt and len(kw["files"]) == 3     # transcript + 2 files
    assert th.edited == {"archived": True, "locked": True} and "closed this ticket" in th.sent[-1] and "will be deleted" in th.sent[-1]
    # the thread is deleted after 4 hours, the data stays with the bug
    assert await bot.delete_closed_tickets() == 0 and not th.deleted
    assert await bot.delete_closed_tickets(time.time() + 4 * 3600 + 60) == 1 and th.deleted
    assert store.get_bug(b)["ticket_log"] and store.bug_files(b) and await bot.delete_closed_tickets(time.time() + 9e5) == 0
    assert "saved 3 messages and 2 files" in i.followup.send.await_args.args[0]
    assert any(h["action"] == "ticket_saved" for h in store.db.execute("SELECT action FROM actions WHERE item_id=?", (b,)).fetchall())

    # outside a ticket without a number -> explains; non-mods refused
    i2 = MagicMock(); i2.user = MagicMock(id=6); i2.channel = MagicMock(id=1); i2.response.send_message = AsyncMock()
    await bot.closebug_cmd.callback(i2, None, None); assert "inside a bug's ticket" in i2.response.send_message.await_args.args[0]
    await bot.closebug_cmd.callback(i2, b, None); assert "no open ticket" in i2.response.send_message.await_args.args[0]
    bot.is_mod = lambda u: False
    await bot.closebug_cmd.callback(i2, b, None); assert "Moderators only" in i2.response.send_message.await_args.args[0]
    print("closebug ok")
asyncio.run(main())
