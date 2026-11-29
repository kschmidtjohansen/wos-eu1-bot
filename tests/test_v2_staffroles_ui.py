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
        await pg.goto(URL + "?demo#more/settings/staff"); await pg.wait_for_selector(".rolechip")
        mod = lambda i: f"[data-act=staffRole][data-k=mod][data-id='{i}']"
        adm = lambda i: f"[data-act=staffRole][data-k=admin][data-id='{i}']"
        assert await pg.get_attribute(mod("804"), "aria-pressed") == "true" and await pg.get_attribute(mod("805"), "aria-pressed") == "false"
        assert await pg.is_disabled(mod("804")) and await pg.is_disabled("[data-act=staffSave]")
        await pg.click(mod("805")); assert await pg.get_attribute(mod("805"), "aria-pressed") == "true" and not await pg.is_disabled("[data-act=staffSave]")
        # picking a role for full access takes it out of moderators
        await pg.click(adm("806")); await pg.click(mod("806")); assert await pg.get_attribute(adm("806"), "aria-pressed") == "false"
        await pg.click(mod("806"))
        await pg.click("[data-act=staffSave]"); await pg.wait_for_selector(".toast:has-text('Staff roles saved')")
        assert await pg.get_attribute(mod("805"), "aria-pressed") == "true" and await pg.is_disabled("[data-act=staffSave]")
        # bot profile points here
        await pg.goto(URL + "?demo#more/settings/bot"); await pg.wait_for_selector(".classic a[data-g=staff]", state="attached")
        if await pg.is_hidden(".classic a[data-g=staff]"): await pg.click(".classic summary:has-text('Staff login')")
        await pg.click(".classic a[data-g=staff]"); await pg.wait_for_selector(".rolechip")
        assert await pg.evaluate("location.hash") == "#more/settings/staff"
        assert errs == [], errs
        print("v2 staff roles ok")
asyncio.run(main())
