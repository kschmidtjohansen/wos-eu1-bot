import os as _os, sys as _sys
ROOT = _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__)))   # the repository folder
if not _os.path.exists("/usr/bin/google-chrome"):
    print("skipped: needs Google Chrome + Playwright"); _sys.exit(77)
_sys.path.insert(0, _os.path.dirname(_os.path.abspath(__file__)))
import asyncio
from playwright.async_api import async_playwright
async def main():
    async with async_playwright() as p:
        b = await p.chromium.launch(executable_path="/usr/bin/google-chrome", args=["--no-sandbox"])
        pg = await (await b.new_context(viewport={"width": 1280, "height": 900})).new_page()
        errs = []; pg.on("pageerror", lambda e: errs.append(str(e)))
        await pg.goto(('file://' + ROOT + "/dashboard.html?demo")); await pg.wait_for_selector(".w-pipe")
        await pg.evaluate("wosdGo('suggestions')"); await pg.wait_for_selector(".w-sugrow")
        n0 = len(await pg.query_selector_all(".w-sugrow"))
        await pg.click("[data-act=sugDecide][data-s=accepted]"); await pg.wait_for_timeout(500)
        await pg.screenshot(path="/tmp/shots/sugs.png")
        await pg.click(".w-sugrow [data-act=sugDelete]"); await pg.click(".w-sugrow [data-act=sugDelete]"); await pg.wait_for_timeout(500)
        assert len(await pg.query_selector_all(".w-sugrow")) == n0 - 1
        await pg.click("[data-act=sugSelect]"); await pg.click(".w-sugpick"); await pg.wait_for_timeout(200)
        assert "1 selected" in await pg.text_content(".w-selbar")
        await pg.click("[data-act=sugDelSel]"); await pg.click("[data-act=sugDelSel]"); await pg.wait_for_timeout(500)
        assert len(await pg.query_selector_all(".w-sugrow")) == n0 - 2
        await pg.fill("#sugq", "pets"); await pg.wait_for_timeout(600); print("search rows", len(await pg.query_selector_all(".w-sugrow")))
        await pg.evaluate("wosdGo('data')"); await pg.wait_for_timeout(500); await pg.click("details[data-fold=data-delete] > summary"); await pg.wait_for_selector("#da-what"); await pg.select_option("#da-what", "both"); await pg.fill("#da-confirm", "DELETE")
        await pg.click("[data-act=bugDelAll]"); await pg.wait_for_timeout(800)
        await pg.evaluate("wosdGo('suggestions')"); await pg.wait_for_timeout(500); assert "No suggestions" in await pg.text_content("#suglist")
        m = await (await b.new_context(viewport={"width": 390, "height": 800})).new_page()
        await m.goto(('file://' + ROOT + "/dashboard.html?demo")); await m.wait_for_selector(".w-pipe"); await m.evaluate("wosdGo('suggestions')"); await m.wait_for_selector(".w-sugrow")
        print("mobile overflow", await m.evaluate("document.documentElement.scrollWidth > window.innerWidth + 2"), "errors", errs)
        await b.close()
asyncio.run(main())
