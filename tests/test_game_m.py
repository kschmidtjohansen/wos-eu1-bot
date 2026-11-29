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
    store.put_raw("game_status", json.dumps({"checked": now, "site": "online", "game": "online", "version": "1.34.16", "apk": "http://x/a.apk", "items": [], "since": {}}))
    for k in ("known_issues_enabled", "changelog_enabled", "giftcodes_enabled"): store.set_cfg(k, True)
    store.put_raw("oauth_secret", "S" * 32); store.put_raw("oauth_redirect", "http://x/api/auth/callback")
    cl = MagicMock(); g = MagicMock(); g.name = "WOS EU1"; cl.get_guild = lambda i: g
    app = api.build_app(cl, 1, "k" * 32, [], {}, {"Moderator role": 6, "Admin role": 7})
    app.router.add_static("/site/", (ROOT + "/site"))
    r = web.AppRunner(app); await r.setup(); await web.TCPSite(r, "127.0.0.1", 8786).start()
    async with async_playwright() as p:
        b = await p.chromium.launch(executable_path="/usr/bin/google-chrome", args=["--no-sandbox", "--no-proxy-server"])
        for w in (1280, 1200, 1100, 375, 320):
            pg = await b.new_page(viewport={"width": w, "height": 760})
            await pg.goto("http://127.0.0.1:8786/site/index.html"); await pg.wait_for_timeout(1200)
            lw = await pg.evaluate("Math.max(...[...document.querySelectorAll('.nav .lnk, .tab, .pill, .brand')].filter(e => e.offsetParent).map(e => e.getBoundingClientRect().height))"); wide = await pg.evaluate("[...document.querySelectorAll('body *')].filter(e => e.getBoundingClientRect().right > innerWidth + 1).slice(0,4).map(e => e.tagName + '.' + e.className + ' ' + Math.round(e.getBoundingClientRect().right))"); print(wide); print(w, "tallest", round(lw), "tabs", await pg.locator(".tabs .tab:not([hidden])").count(), "nav", await pg.locator(".nav .lnk:not([hidden])").count(), "scroll", await pg.evaluate("document.documentElement.scrollWidth"))
            await pg.screenshot(path=f"/tmp/g_all_{w}.png")
        await b.close()
asyncio.run(main())
