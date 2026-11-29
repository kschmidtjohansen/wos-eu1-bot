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
        # open from To do: pane on the right, list still there
        await pg.click(".item[data-key='bug_info:61'] .title"); await pg.wait_for_selector("#pane .pane-head h2")
        assert await pg.evaluate("location.hash") == "#bug-61"
        await pg.wait_for_selector("#pane .pane-head h2:has-text('#61')"); assert await pg.is_visible("#main .item")
        box = await pg.evaluate("document.querySelector('#pane').getBoundingClientRect().left"); assert box > 600, box
        assert await pg.get_attribute(".ptabs [data-t=report]", "aria-selected") == "true"          # opens on the report
        await pg.click(".ptabs [data-t=chat]")
        await pg.wait_for_selector("#chatlog .msg"); assert "dragon pet" in await pg.inner_text("#chatlog")
        await pg.fill("#chatmsg", "Thanks, we are on it"); await pg.click("[data-act-submit=chatSend] [type=submit]"); await pg.wait_for_timeout(500)
        assert "Thanks, we are on it" in await pg.inner_text("#chatlog")
        # ready-made reply fills the box with the bug number
        await pg.select_option("[data-act-change=canned][data-target=chatmsg]", "1"); assert "#61" in await pg.input_value("#chatmsg")
        # Back closes the pane and returns to To do
        await pg.go_back(); await pg.wait_for_timeout(300)
        assert await pg.query_selector("#pane.idle") and await pg.evaluate("location.hash") == "#inbox"          # PC: the pane waits for the next pick
        # J/K and Enter, Esc closes
        await pg.click(".top h1"); await pg.keyboard.press("j"); await pg.keyboard.press("j")
        sel = await pg.evaluate("document.activeElement.dataset.key"); assert sel, sel
        await pg.keyboard.press("Enter"); await pg.wait_for_selector("#pane"); await pg.keyboard.press("Escape"); await pg.wait_for_timeout(300)
        assert not await pg.query_selector("#pane .pane-head")          # closed (the empty pane stays on a PC)
        # actions in the pane: Pass to admins from the bug
        await pg.goto(URL + "?demo#bug-64"); await pg.wait_for_selector("#pane .actbar")
        await pg.click("#pane .actbar button:has-text('Pass to admins')"); await pg.wait_for_timeout(500)
        assert "Passed to the admins" in await pg.inner_text(".toasts")
        assert await pg.locator(".item[data-key='bug_new:64']").count() == 0
        # similar bugs and merge are there for a duplicate candidate
        await pg.goto(URL + "?demo#bug-62"); await pg.wait_for_selector("#pane .sim"); assert await pg.locator("#pane [data-act=merge]").count() >= 1
        # idea with a website chat
        await pg.goto(URL + "?demo#idea-23"); await pg.wait_for_selector("#chatlog .msg"); assert "All members please" in await pg.inner_text("#chatlog")
        # report and appeal panes
        await pg.goto(URL + "?demo#report-7"); await pg.wait_for_selector("#pane .actbar"); assert "Grimnir" in await pg.inner_text("#pane")
        await pg.goto(URL + "?demo#appeal-3"); await pg.wait_for_selector("#pane .actbar")
        await pg.click("#pane .actbar button:has-text('Decline')"); await pg.wait_for_selector("#pwhy"); await pg.click("[data-act-submit=paneReason] [type=submit]"); await pg.wait_for_timeout(400)
        assert "Declined" in await pg.inner_text(".toasts")
        # a bug that doesn't exist
        await pg.goto(URL + "?demo#bug-999"); await pg.wait_for_selector("#pane"); await pg.wait_for_timeout(300); assert "not found" in (await pg.inner_text("#pane")).lower()
        # phone: full screen, Back closes it
        ph = await b.new_page(viewport={"width": 390, "height": 844}, is_mobile=True, has_touch=True); ph.on("pageerror", lambda x: errs.append(str(x)))
        await ph.goto(URL + "?demo&app"); await ph.wait_for_selector(".item")
        await ph.tap(".item[data-key='bug_info:61'] .title"); await ph.wait_for_selector("#pane .pane-head")
        r = await ph.evaluate("(() => { const r = document.querySelector('#pane').getBoundingClientRect(); return [r.left, r.width, r.height] })()")
        assert r[0] == 0 and r[1] == 390 and r[2] >= 840, r
        await ph.go_back(); await ph.wait_for_timeout(300); assert not await ph.query_selector("#pane") and await ph.evaluate("location.hash") == "#inbox"
        assert errs == [], errs
        print("v2 pane ok")
asyncio.run(main())
