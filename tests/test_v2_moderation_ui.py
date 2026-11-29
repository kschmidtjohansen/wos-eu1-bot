import os as _os, sys as _sys
ROOT = _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__)))   # the repository folder
if not _os.path.exists("/usr/bin/google-chrome"):
    print("skipped: needs Google Chrome + Playwright"); _sys.exit(77)
_sys.path.insert(0, _os.path.dirname(_os.path.abspath(__file__)))
import asyncio
from playwright.async_api import async_playwright
URL = ('file://' + ROOT + "/dashboard-v2.html")
async def main():
    async with async_playwright() as p:
        b = await p.chromium.launch(executable_path="/usr/bin/google-chrome", args=["--no-sandbox", "--no-proxy-server"])
        pg = await b.new_page(viewport={"width": 390, "height": 844}); errs = []; pg.on("pageerror", lambda e: errs.append(str(e)))
        pg.on("dialog", lambda d: asyncio.ensure_future(d.accept()))
        await pg.goto(URL + "?demo=mod#community/moderation"); await pg.wait_for_selector("#main .item:has-text('sketchy-link')")
        txt = await pg.inner_text("#main"); assert "Raid mode is off" in txt and "removed by the bot" in txt and "Stop crying noob" in txt and "It wasn’t me" in txt, txt
        assert await pg.evaluate("document.documentElement.scrollWidth <= innerWidth"), "horizontal scroll on phone"
        await pg.click("[data-act=mlKind][data-k=edited]"); await pg.wait_for_selector("#main :text('Before: see you at 19:00')")
        await pg.fill("#mq", "zzz"); await pg.press("#mq", "Enter"); await pg.wait_for_selector("#main .empty:has-text('matches')")
        await pg.click("[data-act=raidSet]"); await pg.wait_for_selector("#main :text('Raid mode is on')")
        await pg.click("[data-act=lockSet]"); await pg.wait_for_selector("#main :text('Unlock the chat')")
        await pg.click("[data-act=raidSet]"); await pg.wait_for_selector("#main :text('Raid mode is off')")
        # the report history opens the player
        await pg.click("[data-act=mlKind][data-k=deleted]"); await pg.fill("#mq", ""); await pg.press("#mq", "Enter")
        await pg.click("#main .item:has-text('Stop crying noob')"); await pg.wait_for_selector("#pane .pane-head h2:has-text('Grimnir')")
        # search palette finds Community pages and players
        await pg.goto(URL + "?demo#todo"); await pg.wait_for_selector("#main .item")
        await pg.keyboard.press("Control+k"); await pg.keyboard.type("timed"); await pg.wait_for_timeout(400)
        await pg.keyboard.press("Enter"); await pg.wait_for_timeout(400)
        assert await pg.evaluate("location.hash") == "#community/posts", await pg.evaluate("location.hash")
        # To do: "Open gift codes" goes to the v2 tab
        await pg.goto(URL + "?demo#todo"); await pg.wait_for_selector("#main .item")
        btn = pg.locator("#main button:has-text('Open gift codes')")
        if await btn.count(): await btn.first.click(); await pg.wait_for_timeout(300); assert await pg.evaluate("location.hash") == "#community/codes"
        assert errs == [], errs
        print("v2 moderation ok")
asyncio.run(main())
