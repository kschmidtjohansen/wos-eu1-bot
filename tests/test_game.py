import os as _os, sys as _sys
ROOT = _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__)))   # the repository folder
_sys.path.insert(0, _os.path.dirname(_os.path.abspath(__file__)))
import sys, asyncio, json, time
sys.path.insert(0, (ROOT + ''))
from unittest.mock import AsyncMock, MagicMock
from aiohttp import web
import bot, store, api
from aiohttp.test_utils import TestClient, TestServer
FRONT = """<!doctype html><html><head><meta name="description" content="Join the WOS Europa testing period. Android."></head><body>
<header><img src="europa.jpg"><p>A colder world. A stronger tomorrow.</p>
<a class="btn" href="download/wos-europe.apk">Download 1.34.16</a> <a href="status.html">Server status</a></header>
<section><h2>Download</h2><p>Android · version <b>1.34.16</b> · <code>wos-europe.apk</code></p>
<p>SHA-256: <code>38aa61e40b1c44e41f7c911a0ddc09895f96fc70fc67ada8f82a4d56b0c5a712</code></p>
<p>Installs over 1.33.9 (same package, your account is kept). The old 1.33.9 app no longer connects.</p></section>
<a href="bugs.html">Report a bug / Zgłoś błąd</a></body></html>"""
STATUS = {"v": """<html><body><a href="/">WOS Europa</a><h1>Server status</h1><ul><li><span>Website</span> <b>online</b></li>
<li><span>Game server</span><b>online</b></li></ul><p>Checked when this page was published · game client Android 1.34.16</p></body></html>"""}
async def main():
    async def front(r): return web.Response(text=FRONT, content_type="text/html")
    async def status(r): return web.Response(text=STATUS["v"], content_type="text/html")
    app0 = web.Application(); app0.add_routes([web.get("/", front), web.get("/status.html", status)])
    run = web.AppRunner(app0); await run.setup(); await web.TCPSite(run, "127.0.0.1", 8781).start()
    # parsers on their own
    f = bot.parse_game_front(FRONT, "https://europa.example/")
    assert f == {"apk": "https://europa.example/download/wos-europe.apk", "status_url": "https://europa.example/status.html", "version": "1.34.16",
                 "sha256": "38aa61e40b1c44e41f7c911a0ddc09895f96fc70fc67ada8f82a4d56b0c5a712"}, f
    st = bot.parse_game_status(STATUS["v"]); assert st["items"] == [{"name": "Website", "state": "online"}, {"name": "Game server", "state": "online"}], st
    assert st["note"].startswith("Checked when"), st
    for h, want in (("<p>Game server: offline</p>", "offline"), ("<dt>Game server</dt><dd>Maintenance</dd>", "maintenance"), ("<td>Game server</td><td>DOWN</td>", "offline")):
        assert bot.parse_game_status(h)["items"] == [{"name": "Game server", "state": want}], (h, bot.parse_game_status(h))
    # the real check
    store.set_cfg("game_site_url", "http://127.0.0.1:8781/")
    ch = MagicMock(); ch.send = AsyncMock(); bot.chan = lambda k: ch
    g = await bot.check_game(True)
    assert g["site"] == "online" and g["game"] == "online" and g["version"] == "1.34.16" and g["apk"].endswith("/download/wos-europe.apk") and len(g["items"]) == 2
    assert not ch.send.await_count                                       # first check: no alert
    assert (await bot.check_game())["checked"] == g["checked"]           # not again within 10 minutes
    STATUS["v"] = STATUS["v"].replace("<b>online</b></li></ul>", "<b>offline</b></li></ul>")
    g2 = await bot.check_game(True); assert g2["game"] == "offline" and "Game server is offline" in ch.send.await_args.args[0]
    assert g2["since"]["game"] >= g["checked"]
    # optional live check of the game port
    srv = await asyncio.start_server(lambda r, w: w.close(), "127.0.0.1", 8782)
    store.set_cfg("game_check_host", "127.0.0.1:8782"); g3 = await bot.check_game(True); assert g3["live"]["state"] == "online" and g3["game"] == "online"
    srv.close(); await srv.wait_closed()
    store.set_cfg("game_check_host", "127.0.0.1:8783"); g4 = await bot.check_game(True); assert g4["live"]["state"] == "offline" and g4["game"] == "offline"
    store.set_cfg("game_check_host", "")
    # site unreachable keeps the last download link
    store.set_cfg("game_site_url", "http://127.0.0.1:8789/"); g5 = await bot.check_game(True)
    assert g5["site"] == "offline" and g5["apk"].endswith(".apk") and g5["version"] == "1.34.16" and g5.get("error")
    # public API
    cl = MagicMock(); gg = MagicMock(); gg.name = "x"; cl.get_guild = lambda i: gg
    app = api.build_app(cl, 1, "k" * 32, [], {"check_game": bot.check_game}, {"Moderator role": 6, "Admin role": 7})
    async with TestClient(TestServer(app)) as c:
        j = await (await c.get("/public/config")).json(); assert j["game"]["version"] == "1.34.16" and j["game"]["apk"].endswith(".apk")
        j = await (await c.get("/public/status")).json(); assert j["game"]["site"] == "offline" and j["bot"]["online"]
        store.set_cfg("game_enabled", False); j = await (await c.get("/public/config")).json(); assert j["game"] is None
    print("game status ok")
asyncio.run(main())
