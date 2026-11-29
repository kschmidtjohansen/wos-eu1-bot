import os as _os, sys as _sys
ROOT = _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__)))   # the repository folder
if not _os.path.exists("/usr/bin/google-chrome"):
    print("skipped: needs Google Chrome + Playwright"); _sys.exit(77)
_sys.path.insert(0, _os.path.dirname(_os.path.abspath(__file__)))
import sys, asyncio, time, json
sys.path.insert(0, (ROOT + ''))
from unittest.mock import MagicMock
from aiohttp import web
import store, api
from playwright.async_api import async_playwright
async def main():
    now = int(time.time())
    G = {"checked": now - 240, "source": "https://europa.176.9.65.91.nip.io/", "site": "online", "game": "online", "version": "1.34.16",
         "apk": "https://europa.176.9.65.91.nip.io/download/wos-europe.apk", "sha256": "38aa61e40b1c44e41f7c911a0ddc09895f96fc70fc67ada8f82a4d56b0c5a712",
         "status_url": "https://europa.176.9.65.91.nip.io/status.html", "items": [{"name": "Website", "state": "online"}, {"name": "Game server", "state": "online"}],
         "note": "Checked when this page was published", "since": {"game": now - 3 * 86400}}
    store.put_raw("game_status", json.dumps(G))
    cl = MagicMock(); g = MagicMock(); g.name = "WOS EU1"; cl.get_guild = lambda i: g
    app = api.build_app(cl, 1, "k" * 32, [], {}, {"Moderator role": 6, "Admin role": 7})
    app.router.add_static("/site/", (ROOT + "/site"))
    r = web.AppRunner(app); await r.setup(); await web.TCPSite(r, "127.0.0.1", 8785).start()
    B = "http://127.0.0.1:8785/site/"
    async with async_playwright() as p:
        b = await p.chromium.launch(executable_path="/usr/bin/google-chrome", args=["--no-sandbox", "--no-proxy-server"])
        pg = await b.new_page(viewport={"width": 1280, "height": 900}); errs = []; pg.on("pageerror", lambda e: errs.append(str(e)))
        await pg.goto(B + "index.html"); await pg.wait_for_selector("#gs:not([hidden])")
        assert await pg.inner_text("#gs") == "Game server online" and await pg.get_attribute("#get-game", "href") == G["apk"] and await pg.is_visible("#get-game")
        assert await pg.inner_text("#get-game") == "Get the game" and await pg.is_visible("#app") and "1.34.16" in await pg.inner_text("#app")
        assert await pg.locator("#nav-status .live-dot.online").count() == 1
        await pg.screenshot(path="/tmp/g_front.png")
        await pg.click("#nav-status"); await pg.wait_for_selector(".big")
        t = await pg.inner_text("#box"); assert "The game server is online" in t and "Website" in t and "Bug reports and this website" in t and "Download for Android" in t and G["sha256"] in t
        await pg.screenshot(path="/tmp/g_status.png", full_page=True)
        await pg.select_option("#lang-sel", "pl"); await pg.wait_for_function("document.querySelector('.big h2').textContent === 'Serwer gry jest online'")
        await pg.select_option("#lang-sel", "en")
        G["game"] = "offline"; G["items"][1]["state"] = "offline"; store.put_raw("game_status", json.dumps(G))
        await pg.reload(); await pg.wait_for_selector(".big.offline"); assert "no need to report it" in await pg.inner_text(".big")
        # phone: 7 tabs fit
        await pg.set_viewport_size({"width": 375, "height": 760}); await pg.goto(B + "index.html"); await pg.wait_for_selector("#gs:not([hidden])")
        assert await pg.evaluate("document.documentElement.scrollWidth") <= 377
        n = await pg.locator(".tabs .tab:not([hidden])").count(); print("tabs", n)
        await pg.screenshot(path="/tmp/g_front_m.png")
        # iPhone: no Android download button
        ctx = await b.new_context(user_agent="Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) AppleWebKit/605.1.15 Version/17.0 Mobile/15E148 Safari/604.1", viewport={"width": 390, "height": 800})
        p2 = await ctx.new_page(); await p2.goto(B + "status.html"); await p2.wait_for_selector(".big")
        assert "no iPhone version yet" in await p2.inner_text("#box") and await p2.locator("a.btn.pri[href$='.apk']").count() == 0 and not await p2.is_visible("#get-game")
        await ctx.close()
        print("game ui ok", errs); assert not errs
        await b.close()
asyncio.run(main())
