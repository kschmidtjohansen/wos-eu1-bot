import os as _os, sys as _sys
ROOT = _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__)))   # the repository folder
_sys.path.insert(0, _os.path.dirname(_os.path.abspath(__file__)))
import sys, asyncio, types
sys.path.insert(0, (ROOT + ''))
from pathlib import Path
import bot, store
sent = []
class Ch:
    async def send(self, embed=None, allowed_mentions=None): sent.append(embed)
bot.chan = lambda k: Ch() if k == "admin_channel_id" else None
here = Path((ROOT + ''))
async def main():
    (here / "VERSION").write_text("abc1234 (2026-11-07)\n"); (here / "CHANGES").write_text("Gift codes\nTranslations\n")
    await bot.announce_update(); assert sent and "abc1234" in sent[0].title and "• Gift codes" in sent[0].description
    await bot.announce_update(); assert len(sent) == 1, "announced twice"
    (here / "VERSION").write_text("def5678 (2026-11-07)\n"); (here / "CHANGES").write_text("ROLLBACK 9999999\n")
    await bot.announce_update(); assert "failed" in sent[1].title and "9999999" in sent[1].description
    (here / "VERSION").unlink(); (here / "CHANGES").unlink()
    print("update notice ok")
asyncio.run(main())
