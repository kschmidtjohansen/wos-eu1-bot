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
        pg = await (await b.new_context(viewport={"width": 1280, "height": 1100})).new_page(); errs=[]; pg.on("pageerror", lambda e: errs.append(str(e)))
        await pg.goto(('file://' + ROOT + "/dashboard.html?demo")); await pg.wait_for_selector(".w-pipe")
        await pg.evaluate("wosdGo('info')"); await pg.wait_for_selector("#in-rules")
        await pg.fill("#in-rules", "**1. Be nice**\nNo spam."); await pg.select_option("#in-chan", "1007")
        await pg.click("[data-act=infoPublish]"); await pg.wait_for_timeout(500)
        await pg.screenshot(path="/tmp/shots/info.png")
        await pg.evaluate("wosdGo('codes')"); await pg.wait_for_selector("[data-act=codeBulkToggle]")
        await pg.click("[data-act=codeBulkToggle]"); await pg.fill("#gc-bulk", "AAA111\nBBB222\nbad one"); await pg.click("[data-act=codeBulk]"); await pg.wait_for_timeout(500)
        print("toast:", await pg.locator(".w-toast").last.text_content())
        m = await (await b.new_context(viewport={"width": 390, "height": 800})).new_page(); await m.goto(('file://' + ROOT + "/dashboard.html?demo")); await m.wait_for_selector(".w-pipe")
        await m.evaluate("wosdGo('info')"); await m.wait_for_selector("#in-rules")
        print("mobile overflow", await m.evaluate("document.documentElement.scrollWidth > window.innerWidth + 2"), "errors", errs); await b.close()
asyncio.run(main())
