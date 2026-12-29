import os as _os, sys as _sys
ROOT = _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__)))   # the repository folder
_sys.path.insert(0, _os.path.dirname(_os.path.abspath(__file__)))
import sys, asyncio, time, types
sys.path.insert(0, (ROOT + ''))
from unittest.mock import MagicMock, AsyncMock
import discord, bot, store, api
from aiohttp.test_utils import TestClient, TestServer
exec(open((ROOT + '/tests/test_api.py')).read().split("async def main")[0].split("import discord, store, api")[1])
def add(text, summary, area="City", status="new", reporter=1, ago=0):
    c = store.db.execute("INSERT INTO bug_reports (reporter_id,text,created_at,summary,status,area) VALUES (?,?,?,?,?,?)",
                         (reporter, text, int(time.time()) - ago, summary, status, area)); store.db.commit(); return c.lastrowid
guild.get_member = lambda i: None
async def main():
    a = add("The guild bank deposit loses my items when I put iron in it", "Guild bank deposit loses items", ago=86400)
    b = add("Map marker shows the wrong village after teleport", "Map marker wrong village", ago=7200)
    f = add("Shop price for iron ingots is wrong in the shop", "Shop shows wrong iron ingot price", status="fixed", ago=99999)
    c = add("When I deposit items in the guild bank they disappear", "Guild bank deposit loses items again", reporter=5)
    store.set_cfg("dup_mode", "flag")   # flag-only mode: the scan marks #c, never closes it
    bot.chan = lambda k: None
    n = await bot.scan_duplicates(); r = store.get_bug(c)
    assert n >= 1 and r["dup_suggest"] == a and r["status"] == "new", dict(r)
    assert store.get_bug(b)["dup_suggest"] is None
    sim = store.similar_reports(r); assert sim[0][0]["id"] == a and sim[0][1] >= 45, [(x["id"], s) for x, s in sim]
    rows, total, counts = store.query_bugs(dups=True); assert total == 1 and counts["_dups"] == 1
    app = api.build_app(client, 1, KEY, ["https://site.example"], {**hooks, "set_bug_status": bot.apply_bug_status, "dup_dismissed": AsyncMock()},
                        {"Moderator role": 6, "Admin role": 7})
    async with TestClient(TestServer(app)) as cl:
        j = await (await cl.get(f"/api/bugs/{c}/similar", headers=H)).json(); assert j["items"][0]["id"] == a and j["items"][0]["score"] >= 45
        j = await (await cl.get("/api/bugs?dups=1", headers=H)).json(); assert j["total"] == 1 and j["items"][0]["dup_title"].startswith("Guild bank")
        o = await (await cl.get("/api/overview", headers=H)).json(); assert o["stats"]["bugs"]["dups"] == 1
        # "Not a duplicate": suggestion gone and never suggested again
        r2 = await cl.put(f"/api/bugs/{c}", json={"dup_dismiss": True}, headers=H); assert r2.status == 200
        assert store.get_bug(c)["dup_suggest"] is None
        await bot.scan_duplicates(); assert store.get_bug(c)["dup_suggest"] is None
    # same screenshot, different words -> still flagged
    from PIL import Image, ImageDraw
    import io, random
    def png(seed, size=(1080, 2340)):
        r = random.Random(seed); im = Image.new("RGB", size, (20, 30, 50)); d = ImageDraw.Draw(im)
        for _ in range(30):
            x, y = r.randint(0, 1000), r.randint(0, 2200); d.rectangle([x, y, x + 300, y + 200], fill=(r.randint(0, 255), 90, r.randint(0, 255)))
        b = io.BytesIO(); im.save(b, "PNG"); return b.getvalue()
    x1 = add("Something weird on my screen in the furnace window", "Weird furnace window", area="City", ago=3000)
    x2 = add("look at this, the numbers are not right", "Numbers not right", area="City", reporter=9)
    store.save_file(x1, "shot.png", png(42)); store.save_file(x2, "IMG_2231.png", png(42))
    sc = store.duplicate_score(store.get_bug(x2), store.get_bug(x1)); assert sc >= 85, sc
    x3 = add("look at this, the numbers are not right either", "Numbers not right 2", area="City", reporter=10)
    store.save_file(x3, "other.png", png(7))
    assert store.duplicate_score(store.get_bug(x3), store.get_bug(x1)) < 45
    # 📌 known issue from Discord
    bot.is_mod = lambda u: True; bot.refresh_board = AsyncMock()
    store.set_bug(x1, msg_id=777)
    i = MagicMock(); i.message.id = 777; i.user.display_name = "Mo"; i.user.id = 5; i.response.send_message = AsyncMock()
    store.set_bug(x1, status="passed")   # only accepted bugs can be known issues
    await bot.handle_known_button(i); assert store.get_bug(x1)["public"] == 1 and "known issue" in i.response.send_message.call_args.args[0]
    await bot.handle_known_button(i); assert store.get_bug(x1)["public"] == 0
    assert [c.custom_id for c in bot.DupView().children] == ["bug:known", "bug:note", "tr:item"]
    print("duplicates v2 ok")
asyncio.run(main())
