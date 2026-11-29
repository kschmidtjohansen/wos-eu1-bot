import os as _os, sys as _sys
ROOT = _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__)))   # the repository folder
_sys.path.insert(0, _os.path.dirname(_os.path.abspath(__file__)))
import sys, asyncio, time, types, json
sys.path.insert(0, (ROOT + ''))
from unittest.mock import AsyncMock, MagicMock
import discord
import bot, store

class Msg:
    def __init__(self, ch, i, content): self.ch, self.id, self.content, self.deleted = ch, i, content, False
    async def edit(self, content=None, **k): self.content = content; self.ch.edits += 1
    async def delete(self): self.deleted = True
class Ch:
    n = 0
    def __init__(self, i, name): self.id, self.name, self.msgs, self.edits = i, name, {}, 0
    def permissions_for(self, me): return types.SimpleNamespace(view_channel=True, send_messages=True, embed_links=True, mention_everyone=False)
    async def send(self, content=None, **k):
        Ch.n += 1; m = Msg(self, Ch.n, content); self.msgs[m.id] = m; return m
    def get_partial_message(self, i):
        if i not in self.msgs: raise discord.NotFound(MagicMock(status=404), "x")
        return self.msgs[i]
    def live(self): return [m for m in self.msgs.values() if not m.deleted]

async def main():
    PG = 900000000000000003
    a, b = Ch(31, "codes"), Ch(32, "gifts")
    g = MagicMock(); g.id = PG; g.name = "Nordic"; g.me = object(); g.channels = [a, b]; g.get_channel = lambda i: {31: a, 32: b}.get(i)
    bot.bot.get_guild = lambda i: g if i == PG else None
    bot.chan = lambda k: None
    store.set_cfg("giftcodes_enabled", True)
    for c in ("WOSEU1", "FROSTY"): store.add_gift_code(c, "Gems", None, "K")
    store.save_partner(PG, name="Nordic", gift_channel=31)
    # an old one-post-per-code message from before the list
    old = await a.send("old codes"); store.partner_post_add(PG, 31, old.id, "gift", [r["id"] for r in store.active_gift_codes()])

    await bot.partner_backfill_codes(PG)
    lst = [m for m in a.live() if "Active gift codes" in (m.content or "")]
    assert len(lst) == 1 and "WOSEU1" in lst[0].content and "FROSTY" in lst[0].content
    assert old.deleted and store.partner_gift_posts() == [], "the list replaces the old per-code post"

    # nothing changed -> no edit; a code removed -> the same message is edited
    assert await bot.partner_lists() == 0 and a.edits == 0
    r = store.db.execute("SELECT id FROM gift_codes WHERE code='FROSTY'").fetchone()
    store.set_gift_code(r[0], expires_at=int(time.time()) - 5)
    assert await bot.partner_lists() == 1 and a.edits == 1 and "FROSTY" not in lst[0].content and len(a.live()) == 1

    # promoter moves gift codes to another channel -> the list moves too
    store.save_partner(PG, gift_channel=32)
    await bot.partner_lists()
    assert lst[0].deleted and any("WOSEU1" in (m.content or "") for m in b.live())
    print("partner list ok")
asyncio.run(main())
