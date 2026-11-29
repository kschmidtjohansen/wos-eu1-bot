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
        await pg.evaluate("wosdGo('bot')"); await pg.wait_for_selector("[data-act=serverArt]")
        await pg.click("[data-act=serverArt]"); await pg.wait_for_timeout(600)
        await pg.set_input_files("#bnfile", (ROOT + "/assets/banner.png")); await pg.wait_for_timeout(600)
        await pg.screenshot(path="/tmp/shots/botprofile.png"); print("errors", errs); await b.close()
asyncio.run(main())
