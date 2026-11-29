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
        pg = await (await b.new_context(viewport={"width": 1280, "height": 1000})).new_page()
        errs = []; pg.on("pageerror", lambda e: errs.append(str(e)))
        await pg.goto(('file://' + ROOT + "/dashboard.html?demo")); await pg.wait_for_selector(".w-pipe")
        await pg.evaluate("wosdGo('codes')"); await pg.wait_for_selector("#gc-code")
        n = len(await pg.query_selector_all(".w-crow"))
        await pg.fill("#gc-code", "bad code"); await pg.click("[data-act=codeAdd]"); await pg.wait_for_timeout(300)
        await pg.fill("#gc-code", "NEWCODE2026"); await pg.fill("#gc-reward", "200 gems"); await pg.select_option("#gc-dur", "72")
        await pg.click("[data-act=codeAdd]"); await pg.wait_for_timeout(500)
        assert len(await pg.query_selector_all(".w-crow")) == n + 1 and "NEWCODE2026" in await pg.text_content("#wosd-main")
        await pg.screenshot(path="/tmp/shots/codes.png", full_page=True)
        await pg.click(".w-crow [data-act=codeEnd]"); await pg.click(".w-crow [data-act=codeEnd]"); await pg.wait_for_timeout(400)
        assert "Expired (" in await pg.text_content("#wosd-main")
        await pg.click("[data-act=gear]"); await pg.wait_for_timeout(400)
        assert "Gift codes" in await pg.text_content("#wosd-main") and await pg.query_selector("[data-k=giftcodes_enabled]")
        m = await (await b.new_context(viewport={"width": 390, "height": 800})).new_page()
        await m.goto(('file://' + ROOT + "/dashboard.html?demo")); await m.wait_for_selector(".w-pipe"); await m.evaluate("wosdGo('codes')"); await m.wait_for_selector(".w-crow")
        print("mobile overflow", await m.evaluate("document.documentElement.scrollWidth > window.innerWidth + 2"), "errors", errs)
        await b.close()
asyncio.run(main())
