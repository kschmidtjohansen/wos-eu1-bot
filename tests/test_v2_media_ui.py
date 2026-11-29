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
        await pg.goto(URL + "?demo#bug-64"); await pg.wait_for_selector(".ptabs")
        assert "Files 3" in await pg.inner_text(".ptabs")
        await pg.click(".ptabs [data-t=files]"); await pg.wait_for_selector(".thumb")
        assert await pg.locator(".thumb").count() == 3
        await pg.wait_for_function("[...document.querySelectorAll('.thumb img')].length === 2 && [...document.querySelectorAll('.thumb img')].every(i => i.naturalWidth > 0)")
        assert await pg.locator(".thumb.video").count() == 1
        await pg.click(".thumb >> nth=0"); await pg.wait_for_selector("#viewer .vstage img")
        assert "1 of 3" in await pg.inner_text("#viewer") and "horse.png" in await pg.inner_text("#viewer")
        await pg.keyboard.press("ArrowRight"); await pg.wait_for_selector("#viewer :text('2 of 3')"); assert "water-edge.jpg" in await pg.inner_text("#viewer")
        await pg.click("#viewer [data-v=next]"); await pg.wait_for_selector("#viewer :text('3 of 3')")
        await pg.keyboard.press("ArrowRight"); await pg.wait_for_selector("#viewer :text('1 of 3')")
        await pg.keyboard.press("Escape"); await pg.wait_for_timeout(150)
        assert not await pg.query_selector("#viewer") and await pg.query_selector("#pane .pane-head"), "Escape closes only the viewer"
        await pg.click(".thumb >> nth=1"); await pg.wait_for_selector("#viewer img"); await pg.click("#viewer .vstage", position={"x": 20, "y": 20}); await pg.wait_for_timeout(100)
        assert not await pg.query_selector("#viewer"), "click outside the picture closes it"
        ph = await b.new_page(viewport={"width": 390, "height": 844}); ph.on("pageerror", lambda e: errs.append(str(e)))
        await ph.goto(URL + "?demo#bug-64"); await ph.click(".ptabs [data-t=files]"); await ph.wait_for_selector(".thumb img[src]")
        await ph.click(".thumb >> nth=0"); await ph.wait_for_selector("#viewer img")
        bb = await ph.eval_on_selector("#viewer img", "i => { const r = i.getBoundingClientRect(); return [r.width, r.right] }"); assert bb[0] > 300 and bb[1] <= 390, bb
        assert errs == [], errs
        print("v2 media ok")
asyncio.run(main())
