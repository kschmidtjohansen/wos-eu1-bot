import os as _os, sys as _sys
ROOT = _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__)))   # the repository folder
if not _os.path.exists("/usr/bin/google-chrome"):
    print("skipped: needs Google Chrome + Playwright"); _sys.exit(77)
_sys.path.insert(0, _os.path.dirname(_os.path.abspath(__file__)))
import asyncio
from playwright.async_api import async_playwright
async def main():
    async with async_playwright() as p:
        b = await p.chromium.launch(executable_path="/usr/bin/google-chrome", args=["--no-sandbox"])
        pg = await (await b.new_context(viewport={"width": 1280, "height": 900})).new_page()
        errs = []; pg.on("pageerror", lambda e: errs.append(str(e)))
        await pg.goto(('file://' + ROOT + "/dashboard.html?demo")); await pg.wait_for_selector(".w-pipe")
        await pg.evaluate("wosdGo('bugs')"); await pg.wait_for_selector(".w-bugrow")
        first = await pg.get_attribute(".w-bugrow", "data-id")
        # single delete from modal
        await pg.click(".w-bugrow"); await pg.wait_for_selector("#wmodal"); await pg.click("details:has([data-act=bugDelete]) > summary")
        await pg.click("[data-act=bugDelete]"); assert "Click again" in await pg.text_content("[data-act=bugDelete]")
        await pg.click("[data-act=bugDelete]"); await pg.wait_for_selector("#wmodal", state="detached"); await pg.wait_for_timeout(500)
        ids = await pg.eval_on_selector_all(".w-bugrow", "els => els.map(e => e.dataset.id)")
        assert first not in ids, "deleted bug still listed"
        # bulk select
        await pg.click(".w-more > summary"); await pg.click("[data-act=bugSelect]"); await pg.wait_for_selector(".w-selbar")
        rows = await pg.query_selector_all(".w-bugrow")
        await rows[0].click(); await (await pg.query_selector_all(".w-bugrow"))[1].click()
        assert "2 selected" in await pg.text_content(".w-selbar")
        await pg.screenshot(path="/tmp/shots/delete-select.png")
        await pg.click("[data-act=bugDelSel]"); await pg.click("[data-act=bugDelSel]"); await pg.wait_for_timeout(700)
        n_after = len(await pg.query_selector_all(".w-bugrow")); 
        txt = await pg.text_content("#bugchips"); print("chips after bulk:", txt.split()[0:2])
        assert not await pg.query_selector(".w-selbar"), "selection bar should close"
        # delete all on data page
        await pg.evaluate("wosdGo('data')"); await pg.wait_for_timeout(500); await pg.click("details[data-fold=data-delete] > summary"); await pg.wait_for_selector("[data-act=bugDelAll]")
        await pg.click("[data-act=bugDelAll]"); await pg.wait_for_timeout(300)   # without DELETE typed -> error toast
        await pg.fill("#da-confirm", "delete"); await pg.click("[data-act=bugDelAll]"); await pg.wait_for_timeout(800)
        await pg.screenshot(path="/tmp/shots/delete-all.png", full_page=True)
        await pg.evaluate("wosdGo('bugs')"); await pg.wait_for_timeout(700)
        assert await pg.query_selector(".w-bugrow") is None and "No bugs" in await pg.text_content("#buglist")
        m = await (await b.new_context(viewport={"width": 390, "height": 800})).new_page()
        await m.goto(('file://' + ROOT + "/dashboard.html?demo")); await m.wait_for_selector(".w-pipe")
        await m.evaluate("wosdGo('bugs')"); await m.wait_for_selector(".w-bugrow"); await m.click(".w-more > summary"); await m.click("[data-act=bugSelect]")
        print("mobile overflow:", await m.evaluate("document.documentElement.scrollWidth > window.innerWidth + 2"))
        print("errors:", errs); await b.close()
asyncio.run(main())
