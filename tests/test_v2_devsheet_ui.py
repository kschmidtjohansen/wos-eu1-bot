import os as _os, sys as _sys
ROOT = _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__)))   # the repository folder
if not _os.path.exists("/usr/bin/google-chrome"):
    print("skipped: needs Google Chrome + Playwright"); _sys.exit(77)
"""Staff page, Data & backups → Google Drive on a phone: connected → the bug sheet can be made, opened and updated;
Disconnect → the setup steps and the Client ID / secret form; Connect shows the code and the google.com/device link,
and the page notices by itself when Google is connected."""
import asyncio
from playwright.async_api import async_playwright


async def main():
    async with async_playwright() as p:
        b = await p.chromium.launch(executable_path="/usr/bin/google-chrome", args=["--no-sandbox"])
        pg = await b.new_page(viewport={"width": 390, "height": 844}, is_mobile=True, has_touch=True, device_scale_factor=2)
        errs = []; pg.on("pageerror", lambda e: errs.append(str(e)))
        pg.on("dialog", lambda d: asyncio.ensure_future(d.accept()))
        await pg.goto("file://" + ROOT + "/dashboard-v2.html?demo#more/settings/data/data")
        card = pg.locator("section.w-card", has_text="Google Drive")
        await card.wait_for()
        assert "Bug sheet for the developers" in await card.inner_text()
        await card.locator("[data-act=sheetNow]").tap()
        await card.locator("a", has_text="Open sheet").wait_for()
        assert "Update now" in await card.inner_text()
        await pg.screenshot(path="/tmp/sheet_connected.png", full_page=False)
        await card.locator("[data-act=driveOff]").tap()
        await card.locator("#drive-id").wait_for()
        await card.locator("summary").tap()
        assert "Google Sheets API" in await card.inner_text() and "TVs and Limited Input devices" in await card.inner_text()
        await pg.fill("#drive-id", "1-a.apps.googleusercontent.com"); await pg.fill("#drive-secret", "s")
        await card.locator("[data-act=driveConnect]").tap()
        await pg.locator("#drive-code").wait_for()
        assert await pg.inner_text("#drive-code") == "ABCD-EFGH"
        await pg.screenshot(path="/tmp/sheet_code.png")
        await card.locator("text=Connected to kasper@example.com").wait_for(timeout=9000)
        box = await card.bounding_box(); assert box["x"] >= 0 and box["x"] + box["width"] <= 390, box
        assert not errs, errs
        await b.close()
    print("devsheet ui ok")


asyncio.run(main())
