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
        await pg.goto(URL + "?demo"); await pg.wait_for_selector(".item")
        labels = await pg.eval_on_selector_all(".rail a", "els => els.map(e => e.querySelector('span').textContent)")
        assert labels == ["Inbox", "Bugs", "Ideas", "Players", "Publish"], labels
        assert await pg.evaluate("location.hash") == "#inbox"
        await pg.click(".rail a[data-go=bugs]"); await pg.wait_for_selector("#buglist .item")
        assert await pg.evaluate("location.hash") == "#bugs"
        await pg.go_back(); await pg.wait_for_timeout(300)
        assert await pg.evaluate("location.hash") == "#inbox" and (await pg.inner_text(".top h1")).startswith("Inbox")
        # + New: gift code
        await pg.click("[data-act=new]"); await pg.wait_for_selector("#sheet")
        tabs = await pg.eval_on_selector_all("#sheet .seg button", "els => els.map(e => e.textContent)"); assert tabs == ["Gift code", "Announcement", "Game version"], tabs
        await pg.fill("#nc-code", "SNOW2026"); await pg.click("#sheet [type=submit]"); await pg.wait_for_timeout(300)
        assert "SNOW2026" in await pg.inner_text(".toasts") and not await pg.query_selector("#sheet")
        await pg.click("[data-act=new]"); await pg.click("[data-act=newTab][data-t=ver]"); await pg.fill("#nv", "V5 · 1.34.0"); await pg.click("#sheet [type=submit]"); await pg.wait_for_timeout(300)
        assert "1.34.0" in await pg.inner_text(".toasts")
        await pg.click("[data-act=new]"); await pg.keyboard.press("Escape"); assert not await pg.query_selector("#sheet")
        # deep link
        await pg.goto(URL + "?demo#ideas"); await pg.wait_for_selector(".item"); assert "Ideas" in await pg.inner_text(".top h1")
        # phone, installed: bar at the bottom, nothing wider than the screen
        ph = await b.new_page(viewport={"width": 390, "height": 844}, is_mobile=True, has_touch=True); ph.on("pageerror", lambda e: errs.append(str(e)))
        await ph.goto(URL + "?demo&app"); await ph.wait_for_selector(".item")
        bottom = await ph.evaluate("document.querySelector('.rail').getBoundingClientRect().bottom"); assert abs(bottom - 844) < 2, bottom
        wide = await ph.evaluate("[...document.querySelectorAll('.app *')].filter(e => { const r = e.getBoundingClientRect(); return r.width && r.right > 392 && !e.closest('.chips') }).length")
        assert wide == 0, wide
        await ph.goto(URL + "?demo"); await ph.wait_for_selector(".item")
        assert await ph.evaluate("document.querySelector('.rail').getBoundingClientRect().top") < 5          # browser: bar on top
        # moderator: no Ideas, no + New
        md = await b.new_page(viewport={"width": 1280, "height": 900}); md.on("pageerror", lambda e: errs.append(str(e)))
        await md.goto(URL + "?demo=mod"); await md.wait_for_selector(".item")
        assert await md.eval_on_selector_all(".rail a", "els => els.map(e => e.dataset.go)") == ["todo", "bugs", "players"]          # no Ideas, no Publish
        assert not await md.query_selector("[data-act=new]")
        assert errs == [], errs
        print("v2 shell ok")
asyncio.run(main())
