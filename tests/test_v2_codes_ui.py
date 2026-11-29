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
        pg = await b.new_page(viewport={"width": 1280, "height": 900}); errs = []; pg.on("pageerror", lambda e: errs.append(str(e)))
        pg.on("dialog", lambda d: asyncio.ensure_future(d.accept()))
        await pg.goto(URL + "?demo#publish/codes"); await pg.wait_for_selector("#main .item:has-text('FROST2026')")
        tabs = await pg.eval_on_selector_all("[data-act=commTab]", "els => els.map(e => e.textContent.trim())")
        assert tabs == ["Gift codes", "Posts"], tabs          # Publish; Members and Moderation are under Players
        txt = await pg.inner_text("#main")
        assert "BEARHUNT" in txt and "42 players linked" in txt and "37 redeemed" in txt and "2 failures" in txt, txt
        assert "Ended codes · 1" in txt and "Auto-redeem connection" in txt          # set-up link to classic
        await pg.click("[data-act=codeEnd][data-code=BEARHUNT]"); await pg.wait_for_timeout(400)
        assert "Ended codes · 2" in await pg.inner_text("#main")
        await pg.click("[data-act=redeemRetry]"); await pg.wait_for_timeout(400)
        assert "failure" not in await pg.inner_text("#main")
        await pg.click("[data-act=codeImport]"); await pg.fill("#im-codes", "snow1\nsnow2"); await pg.click("#sheet button[type=submit]")
        await pg.wait_for_selector(".toast:has-text('2 codes added')"); await pg.wait_for_selector("#main .item:has-text('SNOW2')")
        await pg.click("[data-act=commTab][data-t=posts]"); await pg.wait_for_timeout(300)
        assert await pg.evaluate("location.hash") == "#publish/posts"
        await pg.go_back(); await pg.wait_for_timeout(300)
        assert await pg.evaluate("location.hash") == "#publish/codes" and await pg.get_attribute("[data-act=commTab][data-t=codes]", "aria-selected") == "true"
        # moderators don't see the admin tabs
        await pg.goto(URL + "?demo=mod#community/codes"); await pg.wait_for_selector("[data-act=commTab]")
        tabs = await pg.eval_on_selector_all("[data-act=commTab]", "els => els.map(e => e.textContent.trim())")
        assert tabs == ["Members", "Moderation"], tabs
        assert errs == [], errs
        print("v2 codes ok")
asyncio.run(main())
