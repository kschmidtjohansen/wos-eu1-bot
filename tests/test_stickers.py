import os as _os, sys as _sys
ROOT = _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__)))   # the repository folder
_sys.path.insert(0, _os.path.dirname(_os.path.abspath(__file__)))
import sys, asyncio, types
sys.path.insert(0, (ROOT + ''))
from unittest.mock import MagicMock, AsyncMock
import discord, bot, store
made = []
g = MagicMock(); g.stickers = [types.SimpleNamespace(name="Gg")]; g.sticker_limit = 60
g.me.guild_permissions.manage_expressions = True
async def cs(**k): made.append(k); return MagicMock()
g.create_sticker = cs
bot.bot.get_guild = lambda i: g
async def main():
    st = bot.sticker_status(); assert len(st["items"]) == 20 and st["items"][0]["title"] == "Gg" and st["items"][0]["installed"]
    r = await bot.install_stickers(None, 1, "Kasper")
    assert len(r["added"]) == 19 and r["skipped"] == ["Gg"] and not r["failed"]
    k = made[0]; assert k["file"].filename.endswith(".png") and k["emoji"] and len(k["name"]) <= 30
    assert {m["name"] for m in made} >= {"New Code", "Bear Time", "Thanks Chief", "Level Up"}
    g.me.guild_permissions.manage_expressions = False
    try: await bot.install_stickers(); raise SystemExit("no permission check")
    except ValueError as e: assert "Manage Expressions" in str(e)
    print("stickers ok")
asyncio.run(main())
