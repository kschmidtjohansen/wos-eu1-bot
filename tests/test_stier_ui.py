import os as _os, sys as _sys
ROOT = _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__)))   # the repository folder
if not _os.path.exists("/usr/bin/google-chrome"):
    print("skipped: needs Google Chrome + Playwright"); _sys.exit(77)
_sys.path.insert(0, _os.path.dirname(_os.path.abspath(__file__)))
import asyncio
from playwright.async_api import async_playwright
URL = ('file://' + ROOT + "/dashboard.html?demo")
async def main():
    async with async_playwright() as p:
        b = await p.chromium.launch(executable_path="/usr/bin/google-chrome", args=["--no-sandbox"])
        pg = await (await b.new_context(viewport={"width": 1280, "height": 1000})).new_page()
        errs = []; pg.on("pageerror", lambda e: errs.append(str(e)))
        await pg.goto(URL); await pg.wait_for_selector(".w-pipe")
        # players
        await pg.evaluate("wosdGo('players')"); await pg.wait_for_selector("#pl-q")
        assert len(await pg.query_selector_all("#wosd-main tbody tr")) == 14
        await pg.fill("#pl-q", "Jonas"); await pg.click("[data-act=playersSearch]"); await pg.wait_for_timeout(300)
        rows = len(await pg.query_selector_all("#wosd-main tbody tr")); assert 0 < rows < 14, rows
        await pg.click("[data-act=linkDelete]"); await pg.click("[data-act=linkDelete]"); await pg.wait_for_timeout(400)
        assert len(await pg.query_selector_all("#wosd-main tbody tr")) == rows - 1
        await pg.fill("#pl-q", ""); await pg.click("[data-act=playersSearch]"); await pg.wait_for_timeout(300)
        await pg.screenshot(path="/tmp/shots/players.png", full_page=True)
        # moderators
        await pg.evaluate("wosdGo('moderators')"); await pg.wait_for_selector("text=Who did the work")
        t = await pg.text_content("#wosd-main"); assert "3.4 h" in t and "86%" in t and "Sofie" in t and "Info ticket" in t
        await pg.click("[data-act=modDays][data-d='7']"); await pg.wait_for_timeout(300)
        assert await pg.get_attribute("[data-act=modDays][data-d='7']", "aria-pressed") == "true"
        await pg.screenshot(path="/tmp/shots/moderators.png", full_page=True)
        await pg.click("[data-act=bugOpen][data-id='60']"); await pg.wait_for_selector("#wmodal"); await pg.click("#m-close")
        # redeem
        await pg.evaluate("wosdGo('redeem')"); await pg.wait_for_selector("#rd-url")
        await pg.check("#rd-on"); await pg.click("[data-act=redeemSave]"); await pg.wait_for_timeout(300)
        assert "Type the redeem address" in await pg.text_content("body")
        await pg.fill("#rd-url", "https://game.example/api/redeem"); await pg.fill("#rd-header", "Authorization: Bearer x")
        await pg.click("[data-act=redeemSave]"); await pg.wait_for_timeout(400)
        assert "On" in await pg.text_content("#redeem .w-badge") and "(saved)" in await pg.get_attribute("#rd-header", "placeholder")
        await pg.fill("#rd-tuid", "41000000"); await pg.fill("#rd-tcode", "ICE"); await pg.click("[data-act=redeemTest]"); await pg.wait_for_timeout(300)
        assert "Worked" in await pg.text_content("#rd-tres")
        await pg.click("[data-act=redeemRetry]"); await pg.wait_for_timeout(400)
        await pg.screenshot(path="/tmp/shots/redeem.png", full_page=True)
        # board channel + bug votes
        await pg.evaluate("wosdGo('channels')"); await pg.wait_for_timeout(300)
        assert "Known issues board channel" in await pg.text_content("#wosd-main")
        await pg.evaluate("wosdGo('bugs')"); await pg.wait_for_selector(".w-bugrow")
        assert "affected" in await pg.text_content("#wosd-main")
        m = await (await b.new_context(viewport={"width": 390, "height": 800})).new_page()
        for tab in ("players", "moderators", "codes"):
            await m.goto(URL); await m.wait_for_selector(".w-pipe"); await m.evaluate(f"wosdGo('{tab}')"); await m.wait_for_timeout(500)
            ov = await m.evaluate("document.documentElement.scrollWidth > window.innerWidth + 2")
            assert not ov, tab
        await m.screenshot(path="/tmp/shots/redeem_mobile.png", full_page=True)
        print("ui ok errors", errs)
        await b.close()
asyncio.run(main())
