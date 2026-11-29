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
        for role in ("demo", "demo=mod"):
            pg = await b.new_page(); errs = []; pg.on("pageerror", lambda e: errs.append(str(e)))
            pg.on("dialog", lambda d: asyncio.ensure_future(d.accept()))
            await pg.goto(URL + "?" + role + "#bug-64"); await pg.wait_for_selector("#bsev")
            # severity
            await pg.select_option("#bsev", "major"); await pg.wait_for_selector(".toast:has-text('Severity: major')")
            assert "major" in await pg.inner_text("#pane .meta") and await pg.input_value("#bsev") == "major"
            await pg.select_option("#bsev", ""); await pg.wait_for_selector(".toast:has-text('Severity cleared')")
            # duplicate of any bug number
            await pg.click("form[data-act-submit=bugDup] button"); await pg.wait_for_selector(".toast:has-text('Type the number')")
            await pg.fill("#bdup", "64"); await pg.click("form[data-act-submit=bugDup] button"); await pg.wait_for_selector(".toast:has-text('itself')")
            await pg.fill("#bdup", "999"); await pg.click("form[data-act-submit=bugDup] button"); await pg.wait_for_selector(".toast:has-text('not found')")
            await pg.fill("#bdup", "#52"); await pg.click("form[data-act-submit=bugDup] button")
            await pg.wait_for_selector("#pane :text('Closed as a duplicate of')"); assert "#52" in await pg.inner_text("#pane .note")
            # undo
            await pg.click("[data-act=bugReopen]"); await pg.wait_for_selector("#bdup")
            assert errs == [], errs
            await pg.close()
        print("v2 bug edit ok")
asyncio.run(main())
