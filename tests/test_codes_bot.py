import os as _os, sys as _sys
ROOT = _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__)))   # the repository folder
_sys.path.insert(0, _os.path.dirname(_os.path.abspath(__file__)))
import sys, asyncio, types, time
sys.path.insert(0, (ROOT + ''))
from unittest.mock import MagicMock, AsyncMock
import bot, store, discord
sent, deleted = [], []
class Ch:
    id = 9
    async def send(self, content=None, embed=None, allowed_mentions=None, view=None):
        sent.append((content, allowed_mentions.everyone)); return types.SimpleNamespace(id=500 + len(sent))
    async def fetch_message(self, mid): return types.SimpleNamespace(content=sent[mid - 501][0], embeds=[])
    def get_partial_message(self, mid):
        m = MagicMock(); m.edit = AsyncMock(); m.delete = AsyncMock(side_effect=lambda: deleted.append(mid)); return m
ch = Ch(); bot.chan = lambda k: ch if k == "giftcodes_channel_id" else None
async def main():
    store.set_cfg("giftcodes_ping", "everyone"); store.set_cfg("giftcodes_delete_expired", False)
    r, warn = await bot.add_gift_code("ABC123", "100 gems", 24, "Kasper")
    assert warn is None and sent[-1][0].startswith("@everyone\n🎁 **New gift code!**\n```\nABC123\n```") and sent[-1][1] and r["msg_id"] == 501, (sent, r)
    store.set_cfg("giftcodes_ping", "role"); store.set_cfg("giftcodes_role_id", "999")
    assert bot.gift_ping()[0] == "<@&999>"
    store.set_cfg("giftcodes_ping", "none"); assert bot.gift_ping()[0] is None
    store.set_gift_code(r["id"], expires_at=int(time.time()) - 5)
    await bot.sync_gift_messages(); assert deleted == [501], deleted                 # announcement empty -> deleted
    assert store.get_gift_code(r["id"])["expired_noted"] == 1                      # kept as history (setting off)
    await bot.sync_gift_messages(); assert deleted == [501], "removed twice"
    r2, _ = await bot.add_gift_code("PERM1", "", None, "Kasper")
    e = bot.codes_embed(); assert len(e.fields) == 1 and "PERM1" in e.fields[0].name and "never" in e.fields[0].value.lower()
    await bot.end_gift_code(r2["id"], "Kasper"); assert store.gift_code_state(store.get_gift_code(r2["id"])) == "expired"
    assert 502 in deleted
    await bot.remove_gift_code(r2["id"], True, "Kasper"); assert store.get_gift_code(r2["id"]) is None
    try: await bot.add_gift_code("bad code", "", 24, "x"); raise SystemExit("bad code accepted")
    except ValueError: pass
    print("bot gift codes ok")
asyncio.run(main())
