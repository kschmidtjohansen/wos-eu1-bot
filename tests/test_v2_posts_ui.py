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
        await pg.goto(URL + "?demo#community/posts"); await pg.wait_for_selector("#main .item:has-text('Bear Hunt reminder')")
        txt = await pg.inner_text("#main")
        for w in ["2 fixed bugs not announced", "Mon, Wed, Fri", "1,000 gems", "Won by Mira", "Frost Legion", "can’t write in #news", "Open invite for"]:
            assert w in txt, (w, txt)
        # publish patch notes
        await pg.click("form[data-act-submit=patchPublish] button"); await pg.wait_for_selector(".toast:has-text('2 bugs')")
        await pg.wait_for_selector("#main :text('Nothing to announce')")
        # new timed message: daily needs a day
        await pg.click("[data-act=timerEdit]:not([data-id])"); await pg.wait_for_selector("#tm-name")
        await pg.fill("#tm-name", "Daily reset"); await pg.fill("#tm-msg", "Reset in 1 hour")
        for el in await pg.query_selector_all(".tm-day"): await el.uncheck()
        await pg.click("#sheet button[type=submit]"); await pg.wait_for_selector("#tm-err:has-text('at least one day')")
        await pg.check(".tm-day[value=sat]")
        await pg.select_option("#tm-kind", "interval"); await pg.wait_for_selector("#tm-every")
        assert await pg.input_value("#tm-name") == "Daily reset"             # switching kind keeps what was typed
        await pg.fill("#tm-every", "4"); await pg.click("#sheet button[type=submit]")
        await pg.wait_for_selector("#main .item:has-text('Daily reset')"); assert "every 4 h" in await pg.inner_text("#main .item:has-text('Daily reset')")
        # edit keeps id
        await pg.click("#main .item:has-text('Bear Hunt reminder') [data-act=timerEdit]"); await pg.wait_for_selector("#tm-name")
        assert await pg.input_value("#tm-name") == "Bear Hunt reminder" and await pg.is_checked(".tm-day[value=wed]") and not await pg.is_checked(".tm-day[value=tue]")
        await pg.keyboard.press("Escape"); await pg.wait_for_timeout(150); assert not await pg.query_selector("#sheet")
        # giveaway
        await pg.click("[data-act=gwNew]"); await pg.fill("#gw-prize", "Gold chest"); await pg.click("#sheet button[type=submit]")
        await pg.wait_for_selector("#main .item:has-text('Gold chest')")
        await pg.click("#main .item:has-text('1,000 gems') [data-act=gwDo]"); await pg.wait_for_selector(".toast:has-text('Winner: Astrid')")
        # promoters
        await pg.click("[data-act=ptPause][data-id='7001']"); await pg.wait_for_selector("#main .item:has-text('Frost Legion') :text('Resume')")
        await pg.click("[data-act=ptInvite]"); await pg.fill("#pt-name", "Rune"); await pg.click("#sheet button[type=submit]")
        await pg.wait_for_selector("#pt-link"); assert "Rune" in await pg.input_value("#pt-link")
        assert errs == [], errs
        print("v2 posts ok")
asyncio.run(main())
