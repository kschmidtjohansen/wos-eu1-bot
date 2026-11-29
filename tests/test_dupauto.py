import os as _os, sys as _sys
ROOT = _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__)))   # the repository folder
_sys.path.insert(0, _os.path.dirname(_os.path.abspath(__file__)))
import sys, asyncio, time, io, random
sys.path.insert(0, (ROOT + ''))
from unittest.mock import AsyncMock
import bot, store
from PIL import Image, ImageDraw
def shot(seed):
    r = random.Random(seed); im = Image.new("RGB", (320, 640), (20, 30, 50)); d = ImageDraw.Draw(im)
    for _ in range(25):
        x, y = r.randint(0, 300), r.randint(0, 620); d.rectangle([x, y, x + 90, y + 60], fill=(r.randint(0, 255), 90, r.randint(0, 255)))
    return im
def video(seed):
    import av
    b = io.BytesIO()
    with av.open(b, "w", format="mp4") as c:
        s = c.add_stream("libx264" if "libx264" in av.codecs_available else "mpeg4", rate=10); s.width, s.height, s.pix_fmt = 320, 640, "yuv420p"
        for i in range(30):
            for p in s.encode(av.VideoFrame.from_image(shot(seed))): c.mux(p)
        for p in s.encode(): c.mux(p)
    return b.getvalue()
def png(seed):
    b = io.BytesIO(); shot(seed).save(b, "PNG"); return b.getvalue()
def add(text, summary, status="new", ago=0, reporter=1, area="City"):
    c = store.db.execute("INSERT INTO bug_reports (reporter_id,text,created_at,summary,status,area) VALUES (?,?,?,?,?,?)",
                         (reporter, text, int(time.time()) - ago, summary, status, area)); store.db.commit(); return c.lastrowid
async def main():
    assert store.cfg("dup_mode") == "auto" and store.cfg("dup_auto_percent") == 50 and store.get_raw("dup_auto_50") == "1"
    bot.chan = lambda k: None
    bot.apply_bug_status = AsyncMock(side_effect=lambda r, new, *a, **k: store.set_bug(r["id"], status=new, duplicate_of=k.get("duplicate_of")))
    orig = add("The alliance bank loses my resources when I deposit them", "Alliance bank loses resources", ago=9000)
    store.save_file(orig, "clip.mp4", video(5))
    assert store.image_hashes(orig), "video fingerprint"
    # same bug with the same picture -> closed on arrival
    a = add("Alliance bank lost my resources after depositing", "Alliance bank loses resources", reporter=2)
    store.save_file(a, "s.png", png(5))
    pct = store.duplicate_score(store.get_bug(a), store.get_bug(orig)); assert pct >= 60, pct
    assert await bot.safe_check_duplicate(a) == "auto"
    r = store.get_bug(a); assert r["duplicate_of"] == orig and r["auto_closed"] == 1 and r["status"] == "rejected"
    # something else -> untouched
    b = add("Hero skill upgrade button does nothing on the hero screen", "Hero skill button", reporter=3, area="Heroes")
    assert await bot.safe_check_duplicate(b) is None and store.get_bug(b)["duplicate_of"] is None
    # an older flagged bug over the limit is closed by the scan; one a mod said 'not a duplicate' about is not
    c = add("x", "x", reporter=4); store.set_bug(c, dup_suggest=orig, dup_score=66)
    d = add("y", "y", reporter=5); store.set_bug(d, dup_suggest=orig, dup_score=70, dup_dismissed=1)
    e = add("z", "z", reporter=6); store.set_bug(e, dup_suggest=orig, dup_score=44)
    await bot.scan_duplicates()
    assert store.get_bug(c)["duplicate_of"] == orig and store.get_bug(c)["auto_closed"] == 1
    assert store.get_bug(d)["duplicate_of"] is None and store.get_bug(e)["duplicate_of"] is None and store.get_bug(e)["dup_suggest"] == orig
    # already with admins -> only flagged, never closed
    f = add("Alliance bank loses resources when depositing", "Alliance bank loses resources", status="passed", reporter=7)
    store.save_file(f, "s.png", png(5))
    assert await bot.safe_check_duplicate(f) == "flag" and store.get_bug(f)["duplicate_of"] is None
    # flag mode -> nothing closed
    store.set_cfg("dup_mode", "flag")
    g = add("Alliance bank loses resources when I deposit", "Alliance bank loses resources", reporter=8); store.save_file(g, "s.png", png(5))
    assert await bot.safe_check_duplicate(g) == "flag"
    store.set_cfg("dup_mode", "auto")
    # before sending: "is it one of these?"
    m = store.match_draft("Alliance bank loses resources", "My resources vanished after I deposited them in the alliance bank", "City", 99,
                          [store.image_hash_bytes(png(5))])
    assert m and m[0][0]["id"] == orig and m[0][1] >= 60, [(r["id"], p) for r, p in m]
    assert not store.match_draft("Hero skill upgrade", "The hero skill upgrade button does nothing", "Heroes", 99) or \
        store.match_draft("Hero skill upgrade", "The hero skill upgrade button does nothing", "Heroes", 99)[0][0]["id"] == b
    assert store.match_draft("Chat emoji missing", "The chat emoji picker is empty", "Chat", 99) == []
    assert all(k > 0 for k in store._FEAT), "draft features must not stay cached"
    from unittest.mock import MagicMock
    bot.sync_bug_messages = AsyncMock(); bot.safe_refresh_board = AsyncMock()
    report = {"title": "x", "text": "y", "files": []}
    v = bot.MatchView(None, report, m)
    btn = [c for c in v.children if isinstance(c, bot.MatchButton)][0]
    it = MagicMock(); it.user.id, it.user.display_name = 4242, "Tester"; it.response.edit_message = AsyncMock()
    await btn.callback(it)
    assert store.vote_count(orig) == 1 and "#%d" % orig in it.response.edit_message.call_args.kwargs["content"]
    txt = bot.match_text(m, None); assert "Is it one of these" in txt and "#%d" % orig in txt
    print("dup auto ok")
asyncio.run(main())
