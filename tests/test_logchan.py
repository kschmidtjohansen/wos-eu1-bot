import os as _os, sys as _sys
ROOT = _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__)))   # the repository folder
_sys.path.insert(0, _os.path.dirname(_os.path.abspath(__file__)))
import sys, asyncio, types
sys.path.insert(0, (ROOT + ''))
import discord, bot, store
sent = []
class Ch:
    async def send(self, embeds=None, **k): sent.append(embeds); return types.SimpleNamespace(id=1)
bot.chan = lambda k: Ch() if k == "log_channel_id" else None
async def main():
    store.log_event("bug", "Bug #1 submitted by Mira", 55, "Mira")
    assert not bot._log_queue, "no channel chosen -> nothing queued"
    store.set_cfg("log_channel_id", 9)
    store.log_event("bug", "Bug #2 submitted by Mira", 55, "Mira")
    store.log_event("bug", "Bug #3 submitted by Jonas", 56, "Jonas")
    store.log_event("mod", "Bug #2 passed to admins by Sofie", 57, "Sofie")
    store.log_event("system", "Bot started", None, "WOS EU1")
    assert await bot.flush_logs() == 4 and len(sent) == 1
    em = sent[0]; assert [e.author.name for e in em] == ["Bug · 2", "Mod", "System"], [e.author.name for e in em]
    assert "<@55>" in em[0].description and "<t:" in em[0].description and "Bug #3" in em[0].description and "WOS EU1" in em[2].description
    # only chosen kinds
    store.set_cfg("log_channel_kinds", "mod\nadmin")
    store.log_event("bug", "Bug #4", 1, "x"); store.log_event("admin", "Gift code X added", 2, "Kasper")
    assert await bot.flush_logs() == 1 and "Gift code X" in sent[-1][0].description
    # a busy burst is split over messages of max 10 embeds
    store.set_cfg("log_channel_kinds", "all")
    for i in range(30): store.log_event(["bug", "mod"][i % 2], f"entry {i}", 1, "x")
    await bot.flush_logs(); assert all(len(x) <= 10 for x in sent)
    assert sum(e.description.count("entry") for x in sent[2:] for e in x) == 30
    print("log channel ok")
asyncio.run(main())
