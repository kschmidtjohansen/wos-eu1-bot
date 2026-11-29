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
        heads = await pg.eval_on_selector_all(".group > h2, .group summary h2", "els => els.map(e => e.textContent.trim())")
        assert heads[0].startswith("Needs you now") and heads[1].startswith("Waiting") and heads[2].startswith("Done today"), heads
        assert not await pg.evaluate("document.querySelector('details[data-fold=done]').open")
        # filters
        total = await pg.locator(".item[data-key]").count()
        await pg.click("[data-act=filter][data-f=Moderation]")
        kinds = await pg.eval_on_selector_all(".item[data-key]", "els => els.map(e => e.dataset.key.split(':')[0])")
        assert kinds and set(kinds) <= {"report", "appeal", "raid", "setup", "job"}, kinds
        await pg.click("[data-act=filter][data-f=all]"); assert await pg.locator(".item[data-key]").count() == total
        # Pass to admins → gone, counted in Done today
        row = pg.locator(".item[data-key='bug_new:64']")
        await row.locator("button", has_text="Pass to admins").click(); await pg.wait_for_timeout(400)
        assert await pg.locator(".item[data-key='bug_new:64']").count() == 0
        assert "Passed to the admins" in await pg.inner_text(".toasts")
        assert "1" in await pg.inner_text("details[data-fold=done] summary")
        await pg.click("details[data-fold=done] summary"); assert "Passed to the admins" in await pg.inner_text("details[data-fold=done]")
        # Reject asks why first; an empty reason is refused
        row = pg.locator(".item[data-key='bug_new:63']")
        await row.locator("[data-act=rowMenu]").click(); await pg.wait_for_selector(".menu [role=menuitem]")          # Reject is in the ⋯ menu
        await pg.click(".menu [role=menuitem]:has-text('Reject')"); await pg.wait_for_selector("#why")
        await pg.click(".reason [type=submit]"); await pg.wait_for_timeout(200)
        assert await pg.locator(".item[data-key='bug_new:63']").count() == 1 and "reason" in (await pg.inner_text(".toasts")).lower()
        await pg.fill("#why", "Can't reproduce"); await pg.click(".reason [type=submit]"); await pg.wait_for_timeout(400)
        assert await pg.locator(".item[data-key='bug_new:63']").count() == 0
        # handled elsewhere: the action fails, the error is shown and the list refreshes
        f = await b.new_page(viewport={"width": 1280, "height": 900}); f.on("pageerror", lambda e: errs.append(str(e)))
        await f.goto(URL + "?demo&fail=/api/reports"); await f.wait_for_selector(".item")
        await f.locator(".item[data-key='report:7'] [data-act=rowMenu]").click(); await f.click(".menu [role=menuitem]:has-text('Nothing wrong')"); await f.wait_for_timeout(500)
        assert "already handled" in await f.inner_text(".toasts")
        # empty: a calm "All done"
        e = await b.new_page(viewport={"width": 1280, "height": 900}); e.on("pageerror", lambda x: errs.append(str(x)))
        await e.goto(URL + "?demo&empty"); await e.wait_for_selector(".empty b")
        assert "All done" in await e.inner_text("#main") and await e.query_selector("details[data-fold=done]")
        # phone: the long Arabic report wraps, nothing scrolls sideways
        ph = await b.new_page(viewport={"width": 390, "height": 844}, is_mobile=True, has_touch=True); ph.on("pageerror", lambda x: errs.append(str(x)))
        await ph.goto(URL + "?demo"); await ph.wait_for_selector(".item[data-key='bug_new:56']")
        assert await ph.evaluate("document.documentElement.scrollWidth") <= 390
        h = await ph.evaluate("document.querySelector(\".item[data-key='bug_new:56'] .title\").getBoundingClientRect().height"); assert h < 60, h
        # moderator: no ideas, no admin items, no errors
        md = await b.new_page(viewport={"width": 1280, "height": 900}); md.on("pageerror", lambda x: errs.append(str(x)))
        await md.goto(URL + "?demo=mod"); await md.wait_for_selector(".item")
        mk = await md.eval_on_selector_all(".item[data-key]", "els => els.map(e => e.dataset.key.split(':')[0])")
        assert not set(mk) & {"idea_new", "bug_admin", "code_ending", "setup", "job"}, mk
        assert "appeal" in mk and await md.locator(".item[data-key='appeal:4']").count() == 0    # ban appeals are for admins
        assert not await md.query_selector("[data-act=filter][data-f=Ideas]")
        assert errs == [], errs
        print("v2 todo ok")
asyncio.run(main())
