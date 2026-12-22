import os as _os, sys as _sys
ROOT = _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__)))   # the repository folder
if not _os.path.exists("/usr/bin/google-chrome"):
    print("skipped: needs Google Chrome + Playwright"); _sys.exit(77)
"""Staff page, Patch notes on a phone: the automatic-posting switch with its UTC time, each fixed bug's line can be
reworded in place, Copy for launcher (also for earlier patch notes); the + menu has no game version any more."""
import asyncio
from playwright.async_api import async_playwright


async def main():
    async with async_playwright() as p:
        b = await p.chromium.launch(executable_path="/usr/bin/google-chrome", args=["--no-sandbox"])
        ctx = await b.new_context(viewport={"width": 390, "height": 844}, is_mobile=True, has_touch=True, device_scale_factor=2)
        pg = await ctx.new_page(); errs = []; pg.on("pageerror", lambda e: errs.append(str(e)))
        await pg.goto("file://" + ROOT + "/dashboard-v2.html?demo#publish/posts")
        card = pg.locator(".item", has_text="Post automatically every day")
        await card.wait_for()
        assert "03:00 UTC" in await card.inner_text()
        await card.locator("[data-act-change=patchAuto]").check()
        await pg.locator(".toasts", has_text="automatically").wait_for(); await pg.wait_for_timeout(300)
        assert await pg.locator("[data-act-change=patchAuto]").is_checked()
        line = pg.locator("[data-act-change=patchLine]").first
        await line.fill("Chat no longer freezes after teleporting"); await line.press("Enter"); await line.blur()
        await pg.locator(".toasts", has_text="Line saved").wait_for()
        await pg.wait_for_timeout(400); vals = [await x.input_value() for x in await pg.locator("[data-act-change=patchLine]").all()]
        assert "Chat no longer freezes after teleporting" in vals, vals
        await pg.locator("[data-act=patchCopy]").first.tap()
        await pg.locator(".toasts", has_text="paste it into the launcher").wait_for()
        assert await pg.locator(".item [data-act=patchCopy]").count() >= 2, "earlier patch notes can be copied too"
        await pg.screenshot(path="/tmp/patch_card.png")
        box = await card.bounding_box(); assert box["x"] + box["width"] <= 390
        await pg.click("[data-act=new]"); await pg.wait_for_selector("#sheet")
        assert "Game version" not in await pg.inner_text("#sheet")
        assert not errs, errs
        await b.close()
    print("patch notes ui ok")


asyncio.run(main())
