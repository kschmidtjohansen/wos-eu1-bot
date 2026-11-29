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
        await pg.goto(URL + "?demo#more"); await pg.wait_for_selector(".figs")
        assert await pg.evaluate("location.hash") == "#more/insights"
        tabs = await pg.eval_on_selector_all("[data-act=moreTab]", "els => els.map(e => e.textContent.trim())")
        assert tabs == ["Insights", "Team", "Status", "Activity log", "Settings"], tabs
        t = await pg.inner_text("#main"); assert "2.6 days" in t and "Fixed 31" in t and "364 now" in t and "Mira" in t, t
        assert await pg.locator(".chart").count() == 2
        await pg.click("[data-act=areaGo][data-v=Pets]"); await pg.wait_for_selector("#buglist .item")
        assert await pg.evaluate("location.hash") == "#bugs" and await pg.locator("#buglist .item").count() == 1 and "Area: Pets" in await pg.inner_text("#main")
        await pg.click("[data-act=bugArea]"); await pg.wait_for_timeout(300); assert await pg.locator("#buglist .item").count() == 25
        # team
        await pg.goto(URL + "?demo#more/team"); await pg.wait_for_selector(".figs")
        assert "86%" in await pg.inner_text(".figs")
        await pg.click("[data-act=teamDays][data-d='7']"); await pg.wait_for_selector(".figs :text('72%')")
        await pg.click("#main .item[data-id='60']"); await pg.wait_for_selector("#pane .pane-head h2:has-text('#60')")
        await pg.keyboard.press("Escape")
        # status
        await pg.click("[data-act=moreTab][data-t=status]"); await pg.wait_for_selector(".meter")
        t = await pg.inner_text("#main"); assert "1 thing needs attention" in t and "promoter servers check" in t and "Online" in t, t
        await pg.click("[data-act=gameCheck]"); await pg.wait_for_selector(".toast:has-text('Game server: online')")
        # log: filter, search, more
        await pg.click("[data-act=moreTab][data-t=log]"); await pg.wait_for_selector(".logrow")
        assert await pg.locator(".logrow").count() == 50
        await pg.click("[data-act=logMore]"); await pg.wait_for_timeout(300); assert await pg.locator(".logrow").count() == 73 and not await pg.query_selector("[data-act=logMore]")
        await pg.click("[data-act=logKind][data-k=guard]"); await pg.wait_for_timeout(300)
        kinds = set(await pg.eval_on_selector_all(".logrow .tag", "els => els.map(e => e.textContent)")); assert kinds == {"Scam guard"}, kinds
        await pg.click("[data-act=logKind][data-k='']"); await pg.fill("#lq", "freya"); await pg.press("#lq", "Enter"); await pg.wait_for_timeout(300)
        assert all("Freya" in x for x in await pg.eval_on_selector_all(".logrow", "els => els.map(e => e.textContent)"))
        assert await pg.evaluate("document.activeElement.id") == "lq"
        # search palette and back button
        await pg.keyboard.press("Escape"); await pg.goto(URL + "?demo#todo"); await pg.wait_for_selector("#main .item")
        await pg.keyboard.press("Control+k"); await pg.keyboard.type("server status"); await pg.wait_for_timeout(300); await pg.keyboard.press("Enter"); await pg.wait_for_selector(".meter")
        assert await pg.evaluate("location.hash") == "#more/status"
        # moderators: no log, no settings
        md = await b.new_page(viewport={"width": 390, "height": 844}); md.on("pageerror", lambda e: errs.append(str(e)))
        await md.goto(URL + "?demo=mod#more/log"); await md.wait_for_selector(".figs")
        tabs = await md.eval_on_selector_all("[data-act=moreTab]", "els => els.map(e => e.textContent.trim())"); assert tabs == ["Insights", "Team", "Status"], tabs
        assert await md.evaluate("location.hash") == "#more/insights" and "364 now" not in await md.inner_text("#main")
        assert await md.evaluate("document.documentElement.scrollWidth <= innerWidth")
        assert errs == [], errs
        print("v2 stats ok")
asyncio.run(main())
