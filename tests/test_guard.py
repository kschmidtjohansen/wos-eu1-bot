import os as _os, sys as _sys
ROOT = _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__)))   # the repository folder
_sys.path.insert(0, _os.path.dirname(_os.path.abspath(__file__)))
import sys, asyncio, types
sys.path.insert(0, (ROOT + ''))
from unittest.mock import MagicMock, AsyncMock
import discord, bot, store
R = bot.scam_reason
bad = ["Free Nitro for everyone! https://dlscord-gift.com/claim", "@everyone giveaway, claim your gift https://steamcommunlty.com/gift/123",
       "free gems here: https://wos-free-gems.xyz", "check this https://xn--dscord-6va.com", "https://discordnitro.gift-claim.ru",
       "someone gifted you nitro https://discord-gifts.org/abc", "free nitro claim https://185.12.44.9/login", "crypto airdrop claim now https://bit.ly/abc"]
good = ["look https://media.discordapp.net/attachments/1/2/x.png", "https://www.youtube.com/watch?v=abc", "code is FROST26, no link",
        "https://tenor.com/view/cat-123", "wiki https://en.wikipedia.org/wiki/Snow", "join us https://discord.gg/wos-eu1",
        "redeem at https://wos-giftcode.centurygame.com", "free gems in the event today!", "our site http://8.229.180.109/bugs/"]
for t in bad: assert R(t), t
for t in good: assert R(t) is None, (t, R(t))
store.set_cfg("guard_block_invites", True); assert R("join my server https://discord.gg/abcdef") and R("https://discord.gg/wos-eu1") is None; store.set_cfg("guard_block_invites", False)
dms = []
async def fdm(uid, key, reason=None, **kw): dms.append((uid, key, kw))
bot.dm_t = fdm
bot.is_mod = lambda u: getattr(u, "staff", False)
async def main():
    def msg(text, cid=1, mid=1, staff=False):
        m = MagicMock(); m.content = text; m.guild.id = bot.GUILD_ID; m.channel.id = cid; m.channel.name = f"c{cid}"; m.id = mid
        m.author = MagicMock(spec=discord.Member); m.author.id = 77; m.author.display_name = "Hacked"; m.author.bot = False; m.author.staff = staff
        m.author.timeout = AsyncMock(); m.delete = AsyncMock(); return m
    m = msg("Free Nitro! https://dlscord-gift.com/claim")
    assert await bot.guard_message(m) and m.delete.await_count == 1 and m.author.timeout.await_count == 1 and dms[-1][1] == "dm.guard"
    assert "Removed a message from Hacked" in store.query_logs(1)[0]["text"] if isinstance(store.query_logs(1), list) else True
    assert not await bot.guard_message(msg("Free Nitro! https://dlscord-gift.com/claim", staff=True)), "staff are never touched"
    assert not await bot.guard_message(msg("hello https://imgur.com/a/b"))
    # hacked account: same link in 3 channels
    bot.bot.get_channel = lambda cid: MagicMock(get_partial_message=lambda mid: MagicMock(delete=AsyncMock()))
    r = [await bot.guard_message(msg("check this out https://some-site.net/x", cid=c, mid=10 + c)) for c in (1, 2, 3)]
    assert r == [False, False, True], r
    store.set_cfg("guard_enabled", False); assert not await bot.guard_message(msg("Free Nitro https://dlscord-gift.com/claim"))
    print("guard ok")
asyncio.run(main())
