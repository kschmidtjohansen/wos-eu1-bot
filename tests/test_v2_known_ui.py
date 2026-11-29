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
        pg = await b.new_page(); errs = []; pg.on("pageerror", lambda e: errs.append(str(e)))
        pg.on("dialog", lambda d: asyncio.ensure_future(d.accept()))
        # a new bug: no switch, a hint instead
        await pg.goto(URL + "?demo#bug-64"); await pg.wait_for_selector("#bsev")
        assert not await pg.query_selector("[data-act-change=bugKnown]") and "Pass it to the admins first" in await pg.inner_text("#pane")
        # spike for a new bug offers Open, not Post as known issue
        await pg.goto(URL + "?demo#todo"); await pg.wait_for_selector("#main .item")
        t = await pg.inner_text("#main"); assert "as known issue" not in t and "Open #62" in t, t[:600]
        # pass it, then the switch appears and works
        await pg.goto(URL + "?demo#bug-62"); await pg.wait_for_selector("#bsev")
        await pg.click("#pane button:has-text('Not a duplicate')"); await pg.wait_for_selector("#pane button:has-text('Pass to admins')")
        await pg.click("#pane button:has-text('Pass to admins')"); await pg.wait_for_selector("[data-act-change=bugKnown]")
        await pg.click("label.check:has([data-act-change=bugKnown])"); await pg.wait_for_selector(".toast:has-text('is now a known issue')")
        assert await pg.is_checked("[data-act-change=bugKnown]")
        await pg.click("label.check:has([data-act-change=bugKnown])"); await pg.wait_for_selector(".toast:has-text('removed from the known issues')")
        assert errs == [], errs
        print("v2 known ok")
asyncio.run(main())
