import os as _os, sys as _sys
ROOT = _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__)))   # the repository folder
if not _os.path.exists("/usr/bin/google-chrome"):
    print("skipped: needs Google Chrome + Playwright"); _sys.exit(77)
_sys.path.insert(0, _os.path.dirname(_os.path.abspath(__file__)))
"""The redesigned staff dashboard: Inbox rows, ⋯ menus, "I'm on it", Mine, the profile menu, the item view's tabs and bottom bar."""
import asyncio
from playwright.async_api import async_playwright

URL = 'file://' + ROOT + "/dashboard-v2.html"
APP = ("Object.defineProperty(window.navigator,'standalone',{get:()=>true});"
       "window.matchMedia=(q=>(m=>/standalone/.test(m)?({matches:true,media:m,addEventListener(){},removeEventListener(){},addListener(){},removeListener(){}}):q(m)))(window.matchMedia.bind(window));")


async def main():
    async with async_playwright() as p:
        b = await p.chromium.launch(executable_path="/usr/bin/google-chrome", args=["--no-sandbox", "--no-proxy-server"])
        errs = []
        pg = await b.new_page(viewport={"width": 1440, "height": 900}); pg.on("pageerror", lambda e: errs.append(str(e)))
        await pg.goto(URL + "?demo#inbox"); await pg.wait_for_selector("#main .item")
        # PC: list and an empty pane side by side
        assert await pg.query_selector("#pane.idle") and "Pick something" in await pg.inner_text("#pane")
        # each row: one main button and ⋯
        row = pg.locator(".item[data-key='bug_new:64']")
        assert await row.locator(".acts [data-act=do]").count() == 1 and await row.locator("[data-act=rowMenu]").count() == 1
        assert await row.locator(".due.ok").count() == 1                      # coloured countdown, plenty of time
        # someone else's claim shows their name
        assert "Sofie is on it" in await pg.inner_text(".item[data-key='bug_admin:60']")
        # ⋯ → I'm on it → "You're on it", and Mine shows it
        await row.locator("[data-act=rowMenu]").click(); await pg.wait_for_selector(".menu")
        assert await pg.get_attribute(".item[data-key='bug_new:64'] [data-act=rowMenu]", "aria-expanded") == "true"
        items = await pg.eval_on_selector_all(".menu [role=menuitem]", "els => els.map(e => e.querySelector('span').textContent)")
        assert items == ["Ask the player", "Reject…", "I’m on it"], items
        await pg.click(".menu [role=menuitem]:has-text('I’m on it')"); await pg.wait_for_timeout(300)
        assert not await pg.query_selector(".menu") and "You’re on it" in await pg.inner_text(".item[data-key='bug_new:64']")
        await pg.click("[data-act=todoWho][data-w=mine]")
        assert await pg.eval_on_selector_all("#main .item[data-key]", "els => els.map(e => e.dataset.key)") == ["bug_new:64"]
        await pg.click("[data-act=todoWho][data-w=all]")
        # keyboard: J moves, . opens the menu, Esc closes it, Enter opens the item
        await pg.click(".top h1"); await pg.keyboard.press("j"); await pg.keyboard.press(".")
        await pg.wait_for_selector(".menu"); await pg.keyboard.press("ArrowDown"); await pg.keyboard.press("Escape")
        assert not await pg.query_selector(".menu")
        await pg.keyboard.press("?"); await pg.wait_for_selector("#sheet .keys"); await pg.keyboard.press("Escape")
        await pg.keyboard.press("2"); await pg.wait_for_selector("#buglist .item"); assert await pg.evaluate("location.hash") == "#bugs"
        await pg.keyboard.press("1"); await pg.wait_for_selector("#main .item")
        # the item view: tabs and the bar at the bottom
        await pg.click(".item[data-key='bug_new:64'] .title"); await pg.wait_for_selector("#pane .ptabs")
        tabs = await pg.eval_on_selector_all(".ptabs [role=tab]", "els => els.map(e => e.textContent.trim())")
        assert tabs[0] == "Report" and tabs[1].startswith("Files") and tabs[2].startswith("Chat") and tabs[3].startswith("History"), tabs
        foot = await pg.inner_text("#pane .pane-foot")
        assert "Pass to admins" in foot and "Reject" in foot and "not on it" in foot, foot
        fb = await pg.evaluate("document.querySelector('#pane .pane-foot').getBoundingClientRect().bottom"); assert abs(fb - 900) < 2, fb
        # profile menu: Stats … Settings, Log out; it opens Stats
        await pg.click("[data-act=profile]"); await pg.wait_for_selector(".menu")
        names = await pg.eval_on_selector_all(".menu [role=menuitem] span", "els => els.map(e => e.textContent)")
        assert names[1:] == ["Guide", "Notifications", "Stats", "Team", "Server status", "Activity log", "Settings", "Keyboard shortcuts", "Log out"], names
        await pg.click(".menu [role=menuitem]:has-text('Stats')"); await pg.wait_for_selector("[data-act=moreTab]")
        assert await pg.evaluate("location.hash") == "#more/insights" and (await pg.inner_text(".top h1")) == "Stats"
        # moderators: no Settings in the menu; developers: no Settings either
        for role, want in (("demo=mod", ["Guide", "Notifications", "Stats", "Team", "Server status", "Keyboard shortcuts", "Log out"]), ("demo=dev", ["Guide", "Notifications", "Stats", "Team", "Server status", "Activity log", "Keyboard shortcuts", "Log out"])):
            q = await b.new_page(viewport={"width": 1440, "height": 900}); q.on("pageerror", lambda e: errs.append(str(e)))
            await q.goto(URL + "?" + role + "#inbox"); await q.wait_for_selector("#main .item")
            await q.click("[data-act=profile]"); await q.wait_for_selector(".menu")
            got = await q.eval_on_selector_all(".menu [role=menuitem] span", "els => els.map(e => e.textContent)")
            assert got[1:] == want, (role, got)
        # phone app: bottom bar in thumb reach above nothing else, rows fit, the ⋯ menu stays on screen
        ph = await b.new_page(viewport={"width": 390, "height": 844}, is_mobile=True, has_touch=True); ph.on("pageerror", lambda e: errs.append(str(e)))
        await ph.add_init_script(APP)
        await ph.goto(URL + "?demo&app#inbox"); await ph.wait_for_selector("#main .item")
        await ph.locator(".item[data-key='bug_new:63'] [data-act=rowMenu]").click(); await ph.wait_for_selector(".menu")
        r = await ph.evaluate("(() => { const r = document.querySelector('.menu').getBoundingClientRect(); return [r.left, r.right, r.top, r.bottom] })()")
        assert r[0] >= 0 and r[1] <= 390 and r[2] >= 0 and r[3] <= 844, r
        await ph.keyboard.press("Escape")
        await ph.click(".item[data-key='bug_new:63'] .title"); await ph.wait_for_selector("#pane .pane-foot")
        fb = await ph.evaluate("document.querySelector('#pane .pane-foot').getBoundingClientRect().bottom"); assert abs(fb - 844) < 2, fb
        wide = await ph.evaluate("[...document.querySelectorAll('#pane *')].filter(e => { const r = e.getBoundingClientRect(); return r.width && r.right > 392 && !e.closest('.ptabs') }).length")
        assert wide == 0, wide
        assert errs == [], errs
    print("inbox ui ok")

asyncio.run(main())
