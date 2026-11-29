import os as _os, sys as _sys
ROOT = _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__)))   # the repository folder
_sys.path.insert(0, _os.path.dirname(_os.path.abspath(__file__)))
import sys, asyncio, time, types
sys.path.insert(0, (ROOT + ''))
from unittest.mock import MagicMock, AsyncMock
import discord, bot, store
sent, deleted = [], []
class Msg:
    _n = 0
    def __init__(s, content): Msg._n += 1; s.id = 5000 + Msg._n; s.content = content
    async def delete(s): deleted.append(s.id)
class Ch:
    id = 3
    async def send(self, content=None, **k): m = Msg(content); sent.append(m); return m
    def get_partial_message(self, mid):
        m = MagicMock(); m.edit = AsyncMock(); m.clear_reactions = AsyncMock(); m.add_reaction = AsyncMock(); return m
ch = Ch(); bot.chan = lambda k: ch
async def fdm(*a, **k): pass
bot.dm = fdm
bot.is_mod = lambda u: True
async def main():
    b = store.db.execute("INSERT INTO bug_reports (reporter_id, text, created_at, summary, status, msg_id) VALUES (1,'x',1,'x','new',900)").lastrowid; store.db.commit()
    mod = MagicMock(); mod.id = 6; mod.mention = "<@6>"; mod.display_name = "Mo"
    await bot.prompt_reason(ch, "bug", b, mod, "rejected"); await bot.prompt_reason(ch, "bug", b, mod, "rejected")
    assert len(sent) == 1, "asked twice"
    # the mod answers by typing in the channel
    m = types.SimpleNamespace(content="We can't reproduce it", reference=None, guild=1, channel=ch, author=mod, add_reaction=AsyncMock())
    assert await bot.typed_reason(m)
    r = store.get_bug(b); assert r["status"] == "rejected" and r["reject_reason"] == "We can't reproduce it", dict(r)
    assert sent[0].id in deleted and not bot._prompts
    # closed already -> no question at all
    n = len(sent); await bot.prompt_reason(ch, "bug", b, mod, "rejected"); assert len(sent) == n and not bot._prompts
    # closed from the staff page -> question disappears
    b2 = store.db.execute("INSERT INTO bug_reports (reporter_id, text, created_at, summary, status, msg_id) VALUES (1,'y',1,'y','new',901)").lastrowid; store.db.commit()
    await bot.prompt_reason(ch, "bug", b2, mod, "rejected"); q = sent[-1]
    await bot.close_with_reason("bug", b2, "rejected", "intended", "", None, 6, "Mo")
    assert q.id in deleted and not bot._prompts
    # normal chat by another mod is not taken as a reason
    b3 = store.db.execute("INSERT INTO bug_reports (reporter_id, text, created_at, summary, status, msg_id) VALUES (1,'z',1,'z','new',902)").lastrowid; store.db.commit()
    await bot.prompt_reason(ch, "bug", b3, mod, "rejected")
    other = MagicMock(); other.id = 9; other.display_name = "Ot"
    assert not await bot.typed_reason(types.SimpleNamespace(content="lol nice", reference=None, guild=1, channel=ch, author=other))
    # ...but a reply to the question is
    q = bot._prompts[("bug", b3)]["msg"]
    m = types.SimpleNamespace(content="Works as intended", reference=types.SimpleNamespace(message_id=q.id), guild=1, channel=ch, author=other, add_reaction=AsyncMock())
    assert await bot.typed_reason(m) and store.get_bug(b3)["status"] == "rejected"
    print("prompts ok")
asyncio.run(main())
