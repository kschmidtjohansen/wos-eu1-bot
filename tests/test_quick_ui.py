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
        pg = await (await b.new_context(viewport={"width": 1280, "height": 1000})).new_page(); errs=[]; pg.on("pageerror", lambda e: errs.append(str(e)))
        await pg.goto(('file://' + ROOT + "/dashboard.html?demo")); await pg.wait_for_selector(".w-pipe")
        await pg.evaluate("wosdGo('bugs')"); await pg.wait_for_selector(".w-qbtn")
        await pg.screenshot(path="/tmp/shots/quick.png")
        row = pg.locator(".w-bugrow").filter(has=pg.locator(".w-qbtn")).first; rid = await row.get_attribute("data-id")
        await row.locator("[data-s=fixed], [data-s=passed]").first.click(); await pg.wait_for_timeout(600)
        assert not await pg.query_selector("#wmodal"), "quick button must not open the bug"
        print("toast:", await pg.locator(".w-toast").last.text_content())
        await pg.locator(".w-bugrow").first.click(); await pg.wait_for_selector("#wmodal"); await pg.keyboard.press("Escape")
        await pg.click(".w-more > summary"); await pg.click("[data-act=bugSelect]"); rows = pg.locator(".w-bugrow"); await rows.nth(0).click(); await rows.nth(1).click()
        await pg.select_option("#sel-mark", "fixed"); await pg.click("[data-act=bugMarkSel]"); await pg.wait_for_timeout(800)
        print("toast2:", await pg.locator(".w-toast").last.text_content())
        m = await (await b.new_context(viewport={"width": 390, "height": 800})).new_page()
        await m.goto(('file://' + ROOT + "/dashboard.html?demo")); await m.wait_for_selector(".w-pipe"); await m.evaluate("wosdGo('bugs')"); await m.wait_for_selector(".w-qbtn")
        print("mobile overflow", await m.evaluate("document.documentElement.scrollWidth > window.innerWidth + 2")); await m.screenshot(path="/tmp/shots/quick-m.png")
        print("errors", errs); await b.close()
asyncio.run(main())
