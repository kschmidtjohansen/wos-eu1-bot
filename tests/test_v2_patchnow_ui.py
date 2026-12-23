import os as _os, sys as _sys
ROOT = _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__)))   # the repository folder
if not _os.path.exists("/usr/bin/google-chrome"):
    print("skipped: needs Google Chrome + Playwright"); _sys.exit(77)
"""Settings → Posts: under the patch-notes settings, the fixes from the last 24 hours that aren't posted yet (with
when each was fixed), how the Discord post will look (🛠️ Bug Fixes & Patch Notes, bold topics), the launcher text,
and a button to post them now – on a computer and on a phone."""
import asyncio
from playwright.async_api import async_playwright


async def main():
    async with async_playwright() as p:
        b = await p.chromium.launch(executable_path="/usr/bin/google-chrome", args=["--no-sandbox"])
        for vp in ({"width": 1280, "height": 900}, {"width": 390, "height": 844}):
            ctx = await b.new_context(viewport=vp, device_scale_factor=1)
            pg = await ctx.new_page(); errs = []; pg.on("pageerror", lambda e: errs.append(str(e)))
            pg.on("dialog", lambda d: asyncio.ensure_future(d.accept()))
            await pg.goto("file://" + ROOT + "/dashboard-v2.html?demo#more/settings/posts")
            sec = pg.locator("#patch-now"); await sec.wait_for()
            t = await sec.inner_text()
            assert "Fixed in the last 24 hours and not posted yet" in t, t
            assert "How the post will look in Discord" in t and "Bug Fixes & Patch Notes" in t and "Text for the game launcher" in t
            assert "fixed 2 hours ago" in t or "fixed 2 h" in t, t
            n = await sec.locator("[data-act-change=patchLine]").count(); assert n >= 1
            line = sec.locator("[data-act-change=patchLine]").first
            await line.fill("Arena: Player cards now refresh after switching alliances."); await line.press("Enter"); await line.blur()
            await pg.locator(".toasts", has_text="Line saved").wait_for(); await pg.wait_for_timeout(400)
            prev = await pg.locator("#patch-now .pn-preview").inner_html()
            assert "<b>Arena:</b> Player cards now refresh" in prev, prev
            assert "   * Arena: Player cards now refresh" in await pg.locator("#patch-now .pn-text").inner_text()
            box = await sec.bounding_box(); assert box["x"] + box["width"] <= vp["width"] + 1
            await pg.screenshot(path=f"/tmp/patchnow_{vp['width']}.png", full_page=True)
            await sec.locator("button[type=submit]").click()
            await pg.locator(".toasts", has_text="Patch notes published").wait_for(); await pg.wait_for_timeout(500)
            assert "Nothing to post" in await pg.locator("#patch-now").inner_text()
            # deleted by mistake → post the same one again
            await pg.locator("#patch-now [data-act=patchRepost]").click()
            await pg.locator(".toasts", has_text="Posted again").wait_for()
            assert not errs, errs
            await ctx.close()
        await b.close()
    print("patch now ui ok")


asyncio.run(main())
