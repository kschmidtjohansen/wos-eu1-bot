import os as _os, sys as _sys
ROOT = _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__)))   # the repository folder
if not _os.path.exists("/usr/bin/google-chrome"):
    print("skipped: needs Google Chrome + Playwright"); _sys.exit(77)
"""Promoter servers: the channels can be picked on the staff page (also on a phone) – announcements, gift codes, bug
button and tags; channels the bot can't write in are greyed out; the card shows where posts go."""
import asyncio
from playwright.async_api import async_playwright


async def main():
    async with async_playwright() as p:
        b = await p.chromium.launch(executable_path="/usr/bin/google-chrome", args=["--no-sandbox"])
        pg = await b.new_page(viewport={"width": 390, "height": 844}, is_mobile=True, has_touch=True, device_scale_factor=2)
        errs = []; pg.on("pageerror", lambda e: errs.append(str(e)))
        await pg.goto("file://" + ROOT + "/dashboard-v2.html?demo#publish/posts")
        card = pg.locator(".item", has_text="Nordic Alliance")
        await card.wait_for()
        assert "News → off" in (await card.inner_text()).replace("\n", " ")
        btn = card.locator("[data-act=ptChannels]")
        assert "go" in (await btn.get_attribute("class")), "needs setting up: the button stands out"
        await btn.tap()
        await pg.wait_for_selector("#sheet")
        assert await pg.locator("#ptc-ann option[value='81']").is_disabled(), "#news: the bot can't write there"
        await pg.select_option("#ptc-ann", "82"); await pg.select_option("#ptc-gift", "82"); await pg.select_option("#ptc-ping", "everyone")
        await pg.screenshot(path="/tmp/pt_sheet.png")
        box = await pg.locator("#sheet button[type=submit]").bounding_box()
        assert box and box["y"] + box["height"] <= 844 + 2000 and box["width"] >= 44
        await pg.locator("#sheet button[type=submit]").tap()
        await pg.wait_for_selector("#sheet", state="detached")
        await pg.wait_for_function("document.querySelector('#main').innerText.includes('Codes → #general')")
        card = pg.locator(".item", has_text="Nordic Alliance")
        assert "Working" in await card.inner_text()
        # reopening shows what's saved
        await card.locator("[data-act=ptChannels]").tap(); await pg.wait_for_selector("#sheet")
        assert await pg.eval_on_selector("#ptc-gift", "e => e.value") == "82" and await pg.eval_on_selector("#ptc-ping", "e => e.value") == "everyone"
        await pg.screenshot(path="/tmp/pt_card.png")
        assert not errs, errs
        await b.close()
    print("promoter channels ok")

asyncio.run(main())
