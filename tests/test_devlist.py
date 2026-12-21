import os as _os, sys as _sys
ROOT = _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__)))   # the repository folder
_sys.path.insert(0, _os.path.dirname(_os.path.abspath(__file__)))
import sys, asyncio, time, io, zipfile
sys.path.insert(0, (ROOT + ''))
from unittest.mock import AsyncMock, MagicMock
from datetime import datetime
import bot, store
from openpyxl import load_workbook
from PIL import Image
def png(c):
    b = io.BytesIO(); Image.new("RGB", (1080, 2340), c).save(b, "PNG"); return b.getvalue()
def video():
    import av
    b = io.BytesIO()
    with av.open(b, "w", format="mp4") as c:
        s = c.add_stream("libx264" if "libx264" in av.codecs_available else "mpeg4", rate=10); s.width, s.height, s.pix_fmt = 320, 640, "yuv420p"
        for i in range(20):
            for p in s.encode(av.VideoFrame.from_image(Image.new("RGB", (320, 640), (200, 40, 40)))): c.mux(p)
        for p in s.encode(): c.mux(p)
    return b.getvalue()
def add(text, summary, status, reporter=1, area="City", sev=None):
    c = store.db.execute("INSERT INTO bug_reports (reporter_id,text,created_at,summary,status,area,severity,chief_name,player_uid) VALUES (?,?,?,?,?,?,?,?,?)",
                         (reporter, text, int(time.time()) - 5000, summary, status, area, sev, "Ragnar", "123456")); store.db.commit(); return c.lastrowid
async def main():
    sent = []
    ch = MagicMock(); ch.name = "dev-bugs"; ch.guild.filesize_limit = 10 * 1024 * 1024
    ch.send = AsyncMock(side_effect=lambda *a, **k: sent.append((a, k)))
    bot.chan = lambda k: ch if k == "devlist_channel_id" else None
    store.set_cfg("devlist_text", False)                   # the text version has its own test (test_devlist_text)
    a = add("The alliance bank loses my resources", "Alliance bank loses resources", "passed", sev="critical")
    store.record_action("bug", a, "passed")
    b = add("Шахта не даёт ресурсы", "Шахта", "being_investigated", area="Mines")
    store.set_bug(b, match_en="The mine gives no resources")
    d = add("bank again", "Bank again", "rejected"); store.set_bug(d, duplicate_of=a)
    store.add_vote(a, 777)
    add("open with mods", "Not passed", "new")
    store.save_file(a, "shot.png", png((10, 120, 200))); store.save_file(a, "shot2.png", png((200, 120, 10)))
    store.save_file(b, "clip.mp4", video())
    await bot.post_dev_list(True)
    (args, kw), = sent
    msg = args[0]; files = kw["files"]
    assert "**2** bugs" in msg and "🚨 1 critical" in msg and "#%d" % a in msg, msg
    names = [f.filename for f in files]; assert names[0].endswith(".xlsx") and names[1].startswith("videos-"), names
    raw = files[0].fp.read(); open("/tmp/devlist.xlsx", "wb").write(raw)
    ws = load_workbook(io.BytesIO(raw)).active
    rows = list(ws.iter_rows(values_only=True))
    assert rows[0][:10] == ("Reported", "Bug", "Area", "Game version", "Title", "What happened (player)", "English translation", "Duplicates", "Chief name", "Player UID"), rows[0]
    assert rows[0][10].startswith("Screenshots") and len(rows) == 3
    ra = [r for r in rows if r[1] == a][0]; rb = [r for r in rows if r[1] == b][0]
    assert ra[5] == "The alliance bank loses my resources" and ra[7] == "#%d" % d and ra[9] == "123456", ra
    assert rb[6] == "The mine gives no resources", rb
    assert len(ws._images) == 3, len(ws._images)          # 2 screenshots + 1 video frame
    assert len(raw) < 2_000_000, len(raw)
    z = zipfile.ZipFile(io.BytesIO(files[1].fp.read())); assert z.namelist() == [f"bug-{b}/clip.mp4"]
    # next day: nothing new -> no NEW marks, no zip
    sent.clear(); time.sleep(1.1); await bot.post_dev_list()
    (args, kw), = sent
    assert "0 new" in args[0]
    # tiny upload limit: pictures shrink, then are left out
    ch.guild.filesize_limit = 150_000; sent.clear(); await bot.post_dev_list()
    (args, kw), = sent; assert len(kw["files"]) == 1 and "too big" in args[0], args[0]
    ch.guild.filesize_limit = 10 * 1024 * 1024
    # empty list
    store.set_bug(a, status="fixed"); store.set_bug(b, status="fixed"); sent.clear()
    await bot.post_dev_list(); assert "Nothing is waiting" in sent[0][0][0]
    # schedule: once a day at the set hour
    store.set_cfg("devlist_channel_id", 1); store.set_cfg("devlist_hour", 8); bot.scan_duplicates = AsyncMock(return_value=0)
    tz = store.tz(); sent.clear()
    assert "devlist" not in await bot.run_schedules(datetime(2026, 11, 12, 7, 0, tzinfo=tz))
    assert "devlist" in await bot.run_schedules(datetime(2026, 11, 12, 8, 5, tzinfo=tz))
    assert "devlist" not in await bot.run_schedules(datetime(2026, 11, 12, 15, 0, tzinfo=tz))
    print("devlist ok")
asyncio.run(main())
