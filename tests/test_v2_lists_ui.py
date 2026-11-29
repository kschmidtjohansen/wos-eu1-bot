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
        pg = await b.new_page(viewport={"width": 1280, "height": 900}); errs = []; pg.on("pageerror", lambda e: errs.append(str(e)))
        await pg.goto(URL + "?demo#bugs"); await pg.wait_for_selector("#buglist .item")
        assert await pg.locator("#buglist .item").count() == 25
        await pg.click("[data-act=bugsMore]"); await pg.wait_for_timeout(300)
        assert await pg.locator("#buglist .item").count() == 35 and not await pg.query_selector("[data-act=bugsMore]")
        chips = await pg.eval_on_selector_all("[data-act=bugStatus]", "els => els.map(e => e.firstChild.textContent)")
        assert chips == ["All", "New", "Asking the player", "With admins", "Investigating", "Fixed", "Rejected"], chips
        await pg.click("[data-act=bugStatus][data-s=closed]"); await pg.wait_for_timeout(300)
        tags = await pg.eval_on_selector_all("#buglist .item .tag", "els => els.map(e => e.textContent)"); assert tags and all("Rejected" in t for t in tags if "Rejected" in t or "Fixed" in t or "New" in t), tags
        await pg.click("[data-act=bugStatus][data-s='']"); await pg.fill("#bq", "#61"); await pg.wait_for_timeout(600)
        assert await pg.locator("#buglist .item").count() == 1 and "#61" in await pg.inner_text("#buglist")
        assert await pg.evaluate("document.activeElement.id") == "bq"        # typing keeps the focus in the search box
        await pg.click("#buglist .item"); await pg.wait_for_selector("#pane .pane-head h2:has-text('#61')")
        assert await pg.evaluate("location.hash") == "#bug-61"
        await pg.keyboard.press("Escape"); await pg.wait_for_timeout(200); assert await pg.evaluate("location.hash") == "#bugs"
        # ideas
        await pg.click(".rail a[data-go=ideas]"); await pg.wait_for_selector("#main .item")
        assert await pg.locator("#main .item").count() == 2                  # "Open" is the default
        assert "website" in await pg.inner_text("#main .item[data-id='23']") and "new message" in await pg.inner_text("#main .item[data-id='23']")
        await pg.click("[data-act=ideaStatus][data-s='']"); await pg.wait_for_timeout(300); assert await pg.locator("#main .item").count() == 4
        await pg.click("#main .item[data-id='21']"); await pg.wait_for_selector("#chg")         # accepted: "what we changed"
        assert errs == [], errs
        print("v2 lists ok")
asyncio.run(main())
