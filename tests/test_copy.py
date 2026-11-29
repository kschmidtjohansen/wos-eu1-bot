import os as _os, sys as _sys
ROOT = _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__)))   # the repository folder
_sys.path.insert(0, _os.path.dirname(_os.path.abspath(__file__)))
import sys, asyncio, time, io
sys.path.insert(0, (ROOT + ''))
from unittest.mock import MagicMock, AsyncMock
import discord, bot, store
sent = []
user = MagicMock()
async def send(text, **kw): sent.append((text, kw))
user.send = send
bot.bot.fetch_user = AsyncMock(return_value=user)
def _pm(i):
    m = MagicMock(); m.edit = AsyncMock(); m.clear_reactions = AsyncMock(); m.add_reaction = AsyncMock(); m.delete = AsyncMock(); return m
bot.chan = lambda k: MagicMock(get_partial_message=_pm, send=AsyncMock(return_value=MagicMock(id=1)))
bot.post_patch_note = AsyncMock() if hasattr(bot, "post_patch_note") else None
async def main():
    store.set_cfg("dm_notifications", True) if hasattr(store, "set_cfg") else None
    bid = store.db.execute("INSERT INTO bug_reports (reporter_id,text,created_at,summary,status,area,game_version) VALUES (?,?,?,?,?,?,?)",
        (42, "What is the bug?\nIron ingots cost 500 gems in the shop\n\nDo you know why it is happening?\nno", int(time.time()) - 86400,
         "Shop shows wrong iron price", "being_investigated", "Shop & payments", "V5 1.33.9")).lastrowid; store.db.commit()
    from PIL import Image
    b = io.BytesIO(); Image.new("RGB", (40, 80), (200, 30, 30)).save(b, "PNG"); store.save_file(bid, "IMG_1.png", b.getvalue())
    store.set_bug(bid, fixed_version="V5 1.34.0")
    r = store.get_bug(bid)
    await bot.apply_bug_status(r, "fixed", "Admin", 7)
    text, kw = sent[-1]
    e = kw["embed"]
    assert "#%d" % bid in text and "fixed" in text.lower(), text
    assert e.title.endswith(f"#{bid}") and "Shop shows wrong iron price" in e.description and "Iron ingots cost 500 gems" in e.description
    assert "What is the bug" not in e.description and "Do you know why" not in e.description, e.description
    assert any(f.name == "Fixed in" and f.value == "V5 1.34.0" for f in e.fields) and e.image.url == "attachment://report.png" and kw["file"].filename == "report.png"
    # suggestion copy
    sid = store.db.execute("INSERT INTO suggestions (author_id,text,status,created_at) VALUES (43,'More bear hunts on weekends','new',?)", (int(time.time()),)).lastrowid; store.db.commit()
    await bot.dm_t(43, "dm.sug_accepted", id=sid, suggestion=store.get_suggestion(sid))
    assert "More bear hunts" in sent[-1][1]["embed"].description
    print("report copy ok")
asyncio.run(main())
