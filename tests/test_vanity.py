import os as _os, sys as _sys
ROOT = _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__)))   # the repository folder
_sys.path.insert(0, _os.path.dirname(_os.path.abspath(__file__)))
import sys, asyncio
sys.path.insert(0, (ROOT + ''))
from unittest.mock import AsyncMock, MagicMock
import bot, store

async def main():
    g = MagicMock(); g.features = ["VANITY_URL"]; g.id = 1
    g.invites = AsyncMock(return_value=[]); g.vanity_invite = AsyncMock(return_value=None)   # feature on, but no vanity link set
    assert await bot.cache_invites(g) is True and bot._vanity_uses[0] is None
    m = MagicMock(); m.guild = g; m.id = 5
    assert await bot.find_inviter(m) == (None, None)
    v = MagicMock(); v.uses = 3; g.vanity_invite = AsyncMock(return_value=v)              # a vanity link that gets used
    await bot.cache_invites(g); v.uses = 4
    assert await bot.find_inviter(m) == (None, "vanity")
    print("vanity ok")
asyncio.run(main())
