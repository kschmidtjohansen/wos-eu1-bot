import os as _os, sys as _sys
ROOT = _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__)))   # the repository folder
_sys.path.insert(0, _os.path.dirname(_os.path.abspath(__file__)))
import sys, asyncio, time, types
sys.path.insert(0, (ROOT + ''))
from unittest.mock import AsyncMock, MagicMock
import discord
import bot, store

class Msg:
    def __init__(self, i): self.id = i; self.deleted = False
    async def delete(self): self.deleted = True
    async def add_reaction(self, e): pass
    jump_url = "u"
class Ch:
    n = 1000
    def __init__(self, i, name): self.id, self.name, self.sent, self.type, self.category, self.position = i, name, [], discord.ChannelType.text, None, i; self.msgs = {}
    def permissions_for(self, me): return types.SimpleNamespace(view_channel=True, send_messages=True, embed_links=True)
    async def send(self, content=None, **k):
        Ch.n += 1; m = Msg(Ch.n); self.msgs[m.id] = m; self.sent.append((content, k)); return m
    def get_partial_message(self, i): return self.msgs.get(i) or Msg(i)
    async def fetch_message(self, i):
        m = self.msgs.get(i)
        if m is None or m.deleted: raise discord.NotFound(MagicMock(status=404), "gone")
        return m

def inter(cid, values=None, guild_id=None, uid=42):
    i = MagicMock(); i.data = {"custom_id": cid, **({"values": values} if values else {})}
    i.user = MagicMock(id=uid, display_name="Ragnar"); i.guild_id = guild_id; i.locale = "en-US"
    i.response.edit_message = AsyncMock(); i.response.send_message = AsyncMock(); i.response.send_modal = AsyncMock(); i.response.defer = AsyncMock()
    i.followup.send = AsyncMock(); return i

async def main():
    PG = 900000000000000002
    a, b = Ch(21, "bugs"), Ch(22, "help")
    g = MagicMock(); g.id = PG; g.name = "Nordic"; g.me = object(); g.channels = [a, b]; g.get_channel = lambda i: {21: a, 22: b}.get(i)
    g.icon = None; g.member_count = 10
    bot.bot.get_guild = lambda i: g if i == PG else None
    bot._can_manage = lambda u, gg: True
    store.save_partner(PG, name="Nordic", promoter="Nordic Alliance")

    # promoter picks the bug report channel -> a "Report a bug" button is posted there
    await bot.handle_partner_setup(inter(f"pt:bug:{PG}:0", ["21"]))
    p = store.get_partner(PG); assert p["bug_channel"] == 21 and p["bug_msg"] and p["bug_msg_ch"] == 21
    sent = a.sent[-1][1]; view = sent["view"]
    assert [c.custom_id for c in view.children] == [f"ptbug:{PG}", f"ptidea:{PG}"], "same two buttons as our panel"
    assert sent["embed"].title == store.cfg("panel_title"), "same Bugs & suggestions message as ours"
    first = a.msgs[p["bug_msg"]]
    # moving it removes the old button
    await bot.handle_partner_setup(inter(f"pt:bug:{PG}:0", ["22"]))
    assert first.deleted and store.get_partner(PG)["bug_msg_ch"] == 22 and b.sent

    # pressing the button opens the normal bug form; elsewhere it's refused
    mod = Ch(5, "mod-bugs"); mod.guild = MagicMock(filesize_limit=25_000_000)
    bot.chan = lambda k: mod if k == "mod_channel_id" else None
    store.set_cfg("bugs_enabled", True)
    i = inter(f"ptbug:{PG}", guild_id=PG); await bot.handle_partner_bug(i)
    assert isinstance(i.response.send_modal.await_args.args[0], bot.BugFormModal)
    i = inter(f"ptidea:{PG}", guild_id=PG); await bot.handle_partner_bug(i)
    assert isinstance(i.response.send_modal.await_args.args[0], bot.IdeaFormModal)
    i = inter(f"ptbug:{PG}", guild_id=12345); await bot.handle_partner_bug(i)
    assert "aren't open" in i.response.send_message.await_args.args[0]

    # the report lands in OUR mod channel, marked with the promoter server
    member = MagicMock(id=42, display_name="Ragnar")
    r, _ = await bot.submit_bug(member, "Bank loses resources", [], {"title": "Bank broken", "area": None, "game_version": None,
                                                                    "chief_name": None, "player_uid": None, "via_guild": PG})
    assert r["via_guild"] == PG
    emb = mod.sent[-1][1]["embed"]
    rep = next(f for f in emb.fields if f.name == "Reporter"); assert "via promoter server **Nordic**" in rep.value

    # an idea from the promoter server lands in our mod channel, marked with the server
    store.set_cfg("suggestions_enabled", True)
    sug = await bot.submit_suggestion(member, "Add a guild bank", via=PG)
    assert sug["via_guild"] == PG and "via promoter server **Nordic**" in next(f for f in mod.sent[-1][1]["embed"].fields if f.name == "From").value
    # our panel text changes -> the promoter's message follows (edited, not reposted)
    cur = b.msgs[store.get_partner(PG)["bug_msg"]]; cur.edits = []
    async def _edit(**k): cur.edits.append(k)
    cur.edit = _edit
    store.set_cfg("panel_title", "Report problems here"); n0 = len(b.sent)
    await bot.partner_check(); assert len(b.sent) == n0 and cur.edits and cur.edits[-1]["embed"].title == "Report problems here"
    await bot.partner_check(); assert len(cur.edits) == 1
    # someone deletes the button -> the 30-minute check puts it back (and leaves it alone while it's there)
    bot.partner_problem = AsyncMock()
    cur = b.msgs[store.get_partner(PG)["bug_msg"]]; n0 = len(b.sent)
    await bot.partner_check(); assert len(b.sent) == n0, "still there: no second button"
    cur.deleted = True
    await bot.partner_check(); assert len(b.sent) == n0 + 1 and store.get_partner(PG)["bug_msg"] != cur.id
    # "Send a test post" in an old setup DM: the DM is refreshed with all lists and the button is checked
    cur = b.msgs[store.get_partner(PG)["bug_msg"]]; cur.deleted = True
    it = inter(f"pt:test:{PG}:0"); await bot.handle_partner_setup(it)
    v = it.response.edit_message.await_args.kwargs["view"]; assert any(getattr(c, "custom_id", "").startswith("pt:bug") for c in v.children)
    assert store.get_partner(PG)["bug_msg"] != cur.id
    # turning it off removes the button
    await bot.handle_partner_setup(inter(f"pt:bug:{PG}:0", ["0"]))
    p = store.get_partner(PG); assert p["bug_channel"] is None and p["bug_msg"] is None
    i = inter(f"ptbug:{PG}", guild_id=PG); await bot.handle_partner_bug(i)
    assert "aren't open" in i.response.send_message.await_args.args[0]
    print("partner bugs ok")
asyncio.run(main())
