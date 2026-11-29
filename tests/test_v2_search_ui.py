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
        await pg.keyboard.press("Control+k"); await pg.wait_for_selector("#palq")
        await pg.fill("#palq", "#64"); await pg.wait_for_timeout(200)
        assert (await pg.inner_text("#pall li[data-i='0']")).startswith("Bug #64")
        await pg.keyboard.press("Enter"); await pg.wait_for_selector("#pane .pane-head h2:has-text('#64')"); assert not await pg.query_selector("#pal")
        await pg.keyboard.press("Escape"); await pg.wait_for_timeout(200)
        await pg.click("[data-act=search]"); await pg.fill("#palq", "gift"); await pg.wait_for_timeout(300)
        first = await pg.inner_text("#pall li[data-i='0']"); assert first.startswith("Gift codes"), first
        await pg.fill("#palq", "grim"); await pg.wait_for_timeout(500)
        assert "Grimnir" in await pg.inner_text("#pall")
        await pg.fill("#palq", "horse"); await pg.wait_for_timeout(500)
        assert "#64 Horse sinks" in await pg.inner_text("#pall")
        await pg.keyboard.press("Escape"); assert not await pg.query_selector("#pal")
        # Community is native now (tabs); its set-up pages still link to the current dashboard
        await pg.click(".rail a[data-go=players]"); await pg.wait_for_selector("[data-act=commTab]")
        assert await pg.evaluate("location.hash") == "#players/members"
        await pg.click("[data-act=commTab][data-t=members]"); await pg.wait_for_selector("#pf")
        links = await pg.eval_on_selector_all("#main .hint a", "els => els.map(e => e.getAttribute('href'))")
        assert links == ["#more/settings/members/welcome", "#more/settings/members/access", "#more/settings/members/rolemenus"], links
        await pg.click("#main .hint a[data-s=access]"); await pg.wait_for_selector(".classic [data-act=accLangs]")
        await pg.click("[data-act=profile]"); await pg.click(".menu [role=menuitem]:has-text('Settings')"); await pg.wait_for_selector("[data-act=moreTab]")          # Stats and Settings: the profile menu
        assert await pg.evaluate("location.hash") == "#more/settings/members/access"   # More remembers the last tab
        md = await b.new_page(viewport={"width": 1280, "height": 900}); md.on("pageerror", lambda e: errs.append(str(e)))
        await md.goto(URL + "?demo=mod#more"); await md.wait_for_selector("[data-act=moreTab]")
        await md.keyboard.press("Control+k"); await md.fill("#palq", "#23"); await md.wait_for_timeout(200)
        assert "Idea" not in await md.inner_text("#pall")
        assert errs == [], errs
        print("v2 search ok")
asyncio.run(main())
