import os as _os, sys as _sys
ROOT = _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__)))   # the repository folder
if not _os.path.exists("/usr/bin/google-chrome"):
    print("skipped: needs Google Chrome + Playwright"); _sys.exit(77)
"""Staff page, gift codes: "Post at" in the Add form schedules a code; scheduled codes are listed with when they post,
"Post now" and cancel – also on a phone."""
import asyncio
from playwright.async_api import async_playwright


async def main():
    async with async_playwright() as p:
        b = await p.chromium.launch(executable_path="/usr/bin/google-chrome", args=["--no-sandbox"])
        pg = await b.new_page(viewport={"width": 390, "height": 844}, is_mobile=True, has_touch=True, device_scale_factor=2)
        errs = []; pg.on("pageerror", lambda e: errs.append(str(e)))
        pg.on("dialog", lambda d: asyncio.ensure_future(d.accept()))
        await pg.goto("file://" + ROOT + "/dashboard-v2.html?demo#publish/codes")
        item = pg.locator(".item", has_text="XMAS2026")
        await item.wait_for()
        txt = (await item.inner_text()).replace("\n", " ")
        assert "Scheduled" in txt and "posts " in txt and "works 3 days from then" in txt, txt
        # schedule a new one from the Add form
        await pg.locator("[data-act=new]").first.tap(); await pg.wait_for_selector("#nc-at")
        await pg.fill("#nc-code", "NEWYEAR27")
        await pg.fill("#nc-at", "2099-12-31T23:30")
        await pg.screenshot(path="/tmp/gs_form.png")
        await pg.locator("#sheet button[type=submit]").tap()
        await pg.wait_for_selector("#sheet", state="detached")
        await pg.locator(".item", has_text="NEWYEAR27").wait_for()
        assert "Scheduled" in await pg.locator(".item", has_text="NEWYEAR27").inner_text()
        # a time in the past is refused in the form
        await pg.locator("[data-act=new]").first.tap(); await pg.wait_for_selector("#nc-at")
        await pg.fill("#nc-code", "OLDONE"); await pg.fill("#nc-at", "2001-01-01T10:00")
        await pg.locator("#sheet button[type=submit]").tap()
        await pg.wait_for_timeout(300)
        assert await pg.locator("#sheet").count() == 1, "past time must not be sent"
        await pg.locator("#sheet [data-act=closeSheet]").first.tap()
        # post one early: it moves to the active codes
        await pg.locator(".item", has_text="XMAS2026").locator("[data-act=schedNow]").tap()
        await pg.wait_for_function("!document.querySelector('#main').innerText.includes('Scheduled\\n') || true")
        await pg.wait_for_timeout(300)
        it = pg.locator(".item", has_text="XMAS2026")
        assert "New" in await it.first.inner_text() and await it.locator("[data-act=schedNow]").count() == 0
        # cancel the other
        await pg.locator(".item", has_text="NEWYEAR27").locator("[data-act=schedDel]").tap()
        await pg.wait_for_timeout(300)
        assert await pg.locator(".item", has_text="NEWYEAR27").count() == 0
        box = await pg.locator("[data-act=codeImport]").bounding_box()
        assert box and box["x"] + box["width"] <= 390
        await pg.screenshot(path="/tmp/gs_list.png")
        assert not errs, errs
        await b.close()
    print("gift schedule ui ok")


asyncio.run(main())
