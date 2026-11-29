import os as _os, sys as _sys
ROOT = _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__)))   # the repository folder
_sys.path.insert(0, _os.path.dirname(_os.path.abspath(__file__)))
import sys, asyncio, types, datetime
from unittest.mock import MagicMock, AsyncMock
sys.path.insert(0, (ROOT + ''))
import discord, store, bot as B

def partial():
    p = MagicMock()
    for n in ("edit", "clear_reactions", "add_reaction", "clear_reaction"): setattr(p, n, AsyncMock())
    return p
async def main():
    ps = {}
    def chan(cid):
        c = MagicMock(); c.id = cid; c.get_partial_message = lambda mid: ps.setdefault((cid, mid), partial())
        c.send = AsyncMock(return_value=MagicMock(id=900 + cid)); c.fetch_message = AsyncMock(return_value=MagicMock(attachments=[])); return c
    chans = {3: chan(3), 4: chan(4)}; B.bot.get_channel = lambda i: chans.get(i)
    store.set_cfg("mod_channel_id", 3); store.set_cfg("admin_channel_id", 4)
    B.dm = AsyncMock()
    def mk(uid, status="new", msg=0):
        return store.db.execute("INSERT INTO bug_reports (reporter_id,text,status,msg_id,created_at) VALUES (?,?,?,?,?)", (uid, "t", status, msg or None, 1)).lastrowid
    orig, d1, d2, d3 = mk(10, "passed", 101), mk(11, "new", 102), mk(12, "new", 103), mk(10, "new", 104)
    store.db.commit()
    for d in (d1, d2, d3): await B.apply_bug_status(store.get_bug(d), "rejected", "Sofie", 1, duplicate_of=orig, log_kind="mod")
    assert [x["id"] for x in store.duplicates_of(orig)] == [d1, d2, d3]
    em = B.bug_embed(store.get_bug(orig)); f = [x for x in em.fields if "Also reported" in x.name]; assert f and "3 more" in f[0].name
    assert ps[(3, 101)].edit.await_count >= 1                      # original's message refreshed
    B.dm.reset_mock()
    await B.apply_bug_status(store.get_bug(orig), "fixed", "Kasper", 2)
    sent = {c.args[0]: c.args[1] for c in B.dm.await_args_list}
    assert 10 in sent and "has been fixed" in sent[10] and 11 in sent and 12 in sent and f"#{d1}" in sent[11], sent
    assert B.dm.await_count == 3                                    # reporter 10 told once even though they also filed d3
    # /members
    now = datetime.datetime.now(datetime.timezone.utc)
    def mem(bot, days): m = MagicMock(); m.bot = bot; m.joined_at = now - datetime.timedelta(days=days); return m
    g = MagicMock(); g.name = "WOS"; g.member_count = 5; g.chunked = True; g.members = [mem(False, 1), mem(False, 10), mem(False, 100), mem(False, 3), mem(True, 1)]
    i = MagicMock(); i.guild = g; i.response.send_message = AsyncMock()
    await B.members_cmd.callback(i); e = i.response.send_message.call_args.kwargs["embed"]
    v = {x.name: x.value for x in e.fields}; assert v["Members"] == "**5**" and v["Players"] == "4" and v["Bots"] == "1" and v["Joined, last 7 days"] == "2" and v["Joined, last 30 days"] == "3", v
    g.chunked = False; await B.members_cmd.callback(i); e = i.response.send_message.call_args.kwargs["embed"]; assert [x.name for x in e.fields] == ["Members"]
    print("H ok")
asyncio.run(main())
