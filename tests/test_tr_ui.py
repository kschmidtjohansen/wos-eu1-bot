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
        await pg.evaluate("wosdGo('translations')"); await pg.wait_for_selector(".w-tr")
        await pg.screenshot(path="/tmp/shots/tr.png")
        first = pg.locator(".w-tr-in").first; await first.fill("Zgłoszenie (test)")
        assert not await pg.is_hidden("#trbar")
        await pg.click("[data-act=trSave]"); await pg.wait_for_timeout(500)
        assert await pg.locator(".w-tr.custom").count() >= 1
        await pg.click("details[data-fold=langs] > summary"); await pg.select_option("#tr-add", "it"); await pg.click("[data-act=langAdd]"); await pg.wait_for_timeout(600)
        assert "Italiano" in await pg.text_content(".w-langs")
        print("lang selected:", await pg.input_value("#tr-lang"), "missing:", await pg.locator(".w-tr.missing").count())
        await pg.fill("#tr-q", "gift"); await pg.wait_for_timeout(600); print("search rows", await pg.locator(".w-tr").count())
        m = await (await b.new_context(viewport={"width": 390, "height": 800})).new_page()
        await m.goto(('file://' + ROOT + "/dashboard.html?demo")); await m.wait_for_selector(".w-pipe"); await m.evaluate("wosdGo('translations')"); await m.wait_for_selector(".w-tr")
        print("mobile overflow", await m.evaluate("document.documentElement.scrollWidth > window.innerWidth + 2"), "errors", errs)
        await b.close()
asyncio.run(main())
