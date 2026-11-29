import os as _os, sys as _sys
ROOT = _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__)))   # the repository folder
_sys.path.insert(0, _os.path.dirname(_os.path.abspath(__file__)))
import sys, asyncio, types, time
sys.path.insert(0, (ROOT + ''))
from unittest.mock import MagicMock, AsyncMock
import discord, bot, store
msgs = {}; nid = [1000]
class Msg:
    def __init__(s, mid): s.id = mid
    @property
    def content(s): return msgs[s.id]["content"]
    @property
    def embeds(s): return []
class Ch:
    id = 80
    async def send(self, content=None, embed=None, view=None, **k):
        nid[0] += 1; msgs[nid[0]] = {"content": content, "view": view}; return types.SimpleNamespace(id=nid[0])
    async def fetch_message(self, mid):
        if mid not in msgs: raise discord.NotFound(MagicMock(status=404), "gone")
        return Msg(mid)
    def get_partial_message(self, mid):
        m = MagicMock()
        async def ed(content=None, view=None, **k):
            if mid not in msgs: raise discord.NotFound(MagicMock(status=404), "gone")
            msgs[mid].update(content=content, view=view)
        async def de(): msgs.pop(mid, None)
        m.edit = ed; m.delete = de; return m
ch = Ch()
bot.chan = lambda k: ch if k == "giftcodes_channel_id" else None
bot.brand = lambda: "WOS EU1"
store.set_cfg("giftcodes_enabled", True); store.set_cfg("giftcodes_ping", "everyone")
def listtext(): return "\n".join(msgs[i]["content"] for i in __import__("json").loads(store.get_raw("gift_list_msgs")))
def ann(): return [m for k, m in msgs.items() if "new gift code" in (m["content"] or "").lower()]
async def main():
    # existing permanent codes (like the 39) -> in the list, in code format
    store.import_gift_codes(["OLDONE1", "OLDTWO2"], "Import")
    await bot.refresh_gift_list()
    t = listtext(); assert "```\nOLDONE1\n```" in t and "Active gift codes** (2)" in t, t
    # add 2 codes at once -> one announcement with both, ping, not in the list
    rows, bad, warn = await bot.add_gift_codes([("NEWA1", "500 gems", 24), ("NEWB2", "", 72)], "Kasper")
    assert not bad and warn is None
    a = ann(); assert len(a) == 1 and a[0]["content"].startswith("@everyone\n🎁 **2 new gift codes!**")
    assert "```\nNEWA1\n```-# 🎁 500 gems · ⏳ until" in a[0]["content"] and "```\nNEWB2\n```" in a[0]["content"]
    assert "NEWA1" not in listtext() and isinstance(a[0]["view"], bot.GiftCopyView)
    # copy button on the announcement -> each code on its own
    it = MagicMock(); it.message = Msg(rows[0]["msg_id"]); it.response.send_message = AsyncMock(); it.followup.send = AsyncMock()
    await bot.GiftCopyView().copy.callback(it)
    it.response.send_message.assert_awaited_with("NEWA1", ephemeral=True); it.followup.send.assert_awaited_with("NEWB2", ephemeral=True)
    # NEWA1 expires within 24 h -> removed from the announcement only
    store.set_gift_code(rows[0]["id"], expires_at=int(time.time()) - 1)
    await bot.sync_gift_messages()
    a = ann(); assert len(a) == 1 and "NEWA1" not in a[0]["content"] and "🎁 **New gift code!**" in a[0]["content"]
    assert a[0]["content"].startswith("@everyone"), a[0]["content"]
    assert store.get_gift_code(rows[0]["id"]) is None and "NEWA1" not in listtext()
    # 24 h later -> NEWB2 leaves the announcement (deleted, empty) and joins the list
    later = int(time.time()) + 25 * 3600
    await bot.sync_gift_messages(later)
    assert not ann() and store.get_gift_code(rows[1]["id"])["msg_id"] is None
    bot.time_now = None
    store.set_gift_code(rows[1]["id"], created_at=int(time.time()) - 25 * 3600)
    await bot.refresh_gift_list()
    assert "```\nNEWB2\n```" in listtext() and "(3)" in listtext()
    # NEWB2 expires -> removed from the list
    store.set_gift_code(rows[1]["id"], expires_at=int(time.time()) - 1)
    await bot.sync_gift_messages()
    assert "NEWB2" not in listtext() and "(2)" in listtext()
    # list copy button -> private menu, picking gives the plain code
    it = MagicMock(); it.response.send_message = AsyncMock(); it.locale = discord.Locale.british_english; it.user = types.SimpleNamespace(id=1)
    await [c for c in bot.GiftListView().children if getattr(c, "custom_id", "") == "gift:copylist"][0].callback(it)
    view = it.response.send_message.call_args.kwargs["view"]; sel = view.children[0]
    assert [o.value for o in sel.options] == ["OLDONE1", "OLDTWO2"] or sorted(o.value for o in sel.options) == ["OLDONE1", "OLDTWO2"]
    sel._values = ["OLDTWO2"]; type(sel).values = property(lambda s: s._values)
    it2 = MagicMock(); it2.response.send_message = AsyncMock(); await sel.callback(it2)
    it2.response.send_message.assert_awaited_with("OLDTWO2", ephemeral=True)
    # many codes -> list spreads over several messages, and shrinks back
    store.import_gift_codes([f"BULK{i:03d}CODE" for i in range(90)], "x")
    await bot.refresh_gift_list()
    ids = __import__("json").loads(store.get_raw("gift_list_msgs"))
    assert len(ids) >= 2 and all(len(msgs[i]["content"]) <= 2000 for i in ids) and "BULK089CODE" in listtext()
    assert msgs[ids[-1]]["view"] is not None and msgs[ids[0]]["view"] is None
    for r in store.active_gift_codes():
        if r["code"].startswith("BULK"): store.delete_gift_code(r["id"])
    await bot.refresh_gift_list()
    assert len(__import__("json").loads(store.get_raw("gift_list_msgs"))) == 1
    assert not any(i in msgs for i in ids[1:])
    # website button when the address is set
    store.set_cfg("giftcodes_site_url", "http://example.com/bugs/codes.html")
    assert any(getattr(c, "url", None) == "http://example.com/bugs/codes.html" for c in bot.GiftListView().children)
    # bulk-announcing 40 codes -> several announcement messages, ping only on the first
    rows, bad, warn = await bot.add_gift_codes([(f"MANY{i:02d}XX", "", 48) for i in range(40)], "K")
    a = [m for m in msgs.values() if "MANY" in (m["content"] or "") and "Active gift" not in m["content"]]; assert len(rows) == 40 and len(a) >= 2 and sum(m["content"].count("```") // 2 for m in a) == 40
    assert sum(m["content"].startswith("@everyone") for m in a) == 1
    print("gift flow ok")
asyncio.run(main())
