import os as _os, sys as _sys
ROOT = _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__)))   # the repository folder
_sys.path.insert(0, _os.path.dirname(_os.path.abspath(__file__)))
import sys, asyncio, time, types
sys.path.insert(0, (ROOT + ''))
from unittest.mock import AsyncMock, MagicMock
import discord
import bot, store

class Thread:
    def __init__(self, home): self.home, self.members, self.sent, self.id, self.mention, self.jump_url = home, [], [], 555, "#ticket", "url"
    async def add_user(self, u):
        if not self.home.can(u): raise discord.Forbidden(MagicMock(status=403), "Missing Access")
        self.members.append(u.id)
    async def send(self, c=None, **k): self.sent.append(c)

class Chan:
    def __init__(self, name, viewers): self.name, self.viewers, self.sent, self.threads = name, viewers, [], []
    def can(self, u): return u.id in self.viewers
    talk = False
    def permissions_for(self, u): return types.SimpleNamespace(view_channel=self.can(u), send_messages_in_threads=self.talk or u.id == 6)
    def overwrites_for(self, role): return types.SimpleNamespace(send_messages_in_threads=None)
    async def set_permissions(self, role, overwrite=None, reason=None):
        self.talk = bool(overwrite.send_messages_in_threads); self.who = role
    async def create_thread(self, **k): t = Thread(self); self.threads.append(t); return t
    async def send(self, c=None, **k): self.sent.append(c)

async def run(report_ch, via=None, member_here=True, dashboard=False):
    mod = MagicMock(id=6, display_name="Mod", mention="@Mod"); player = MagicMock(id=77, display_name="Ragnar", mention="@Ragnar")
    modch = Chan("mod", {6})
    guild = MagicMock(); guild.default_role = 'everyone'; guild.get_member = lambda i: player if i == 77 and member_here else None; guild.fetch_member = AsyncMock(side_effect=discord.NotFound(MagicMock(status=404), 'x')); modch.guild = guild
    msg = MagicMock(); msg.edit = AsyncMock(); msg.jump_url = "u"
    partial = MagicMock(); partial.remove_reaction = AsyncMock(); partial.fetch = AsyncMock(return_value=msg); partial.edit = AsyncMock(); partial.jump_url = "u"
    modch.get_partial_message = lambda i: partial
    bot.bot.get_channel = lambda i: modch
    bot.chan = lambda k: report_ch if k == "report_channel_id" else modch if k == "mod_channel_id" else None
    guild.get_member = (lambda f: (lambda i: mod if i == 6 else f(i)))(guild.get_member)
    bot.bot.get_guild = lambda i: guild
    bot.is_mod = lambda m: True; bot.dm_t = AsyncMock()
    store.set_cfg("investigate_enabled", True)
    c = store.db.execute("INSERT INTO bug_reports (reporter_id,text,created_at,status,msg_id,via_guild) VALUES (77,'x',?, 'new', ?, ?)", (int(time.time()), int(time.time() * 1000) + (via or 0) % 7, via))
    store.db.commit(); b = c.lastrowid
    payload = MagicMock(channel_id=1, message_id=store.get_bug(b)["msg_id"], user_id=6, member=mod)
    if dashboard:
        try:
            res = await bot.ticket_from_dashboard(b, 6)
        except ValueError as exc:
            res = str(exc)
        return modch, b, res
    await bot.handle_mod(payload, bot.INVESTIGATE_EMOJI)
    return modch, b

async def main():
    rep = Chan("report", {6, 77}); rep.guild = MagicMock(default_role='everyone')
    modch, b = await run(rep)
    assert not modch.threads and len(rep.threads) == 1, "thread goes in the report channel"
    assert rep.threads[0].members == [6, 77] and store.get_bug(b)["ticket_thread_id"] == 555
    assert rep.talk, "players may write in their ticket"
    # no report channel set: refuse clearly instead of a ticket without the player
    modch, b = await run(None)
    assert not modch.threads and "can't open a ticket" in modch.sent[-1] and not store.get_bug(b)["ticket_thread_id"]
    # report from a promoter server, player not on our server: explain instead of an empty ticket
    store.save_partner(900, name="Nordic")
    modch, b = await run(Chan("report", {6}), via=900, member_here=False)
    assert not modch.threads and "promoter server **Nordic**" in modch.sent[-1] and not store.get_bug(b)["ticket_thread_id"]
    # the dashboard button does the same, as the logged-in moderator
    rep2 = Chan("report", {6, 77}); rep2.guild = MagicMock(default_role='everyone')
    modch, b, res = await run(rep2, dashboard=True)
    assert isinstance(res, dict) and res["ok"] and rep2.threads[0].members == [6, 77] and store.get_bug(b)["status"] == "investigating", res
    try:
        await bot.ticket_from_dashboard(b, 6); assert False, "second ticket"
    except ValueError as exc:
        assert "already has an open ticket" in str(exc)
    try:
        await bot.ticket_from_dashboard(b, None); assert False
    except ValueError as exc:
        assert "Log in to the dashboard with Discord" in str(exc) or "waiting for a moderator" in str(exc)
    print("investigate ok")
asyncio.run(main())
