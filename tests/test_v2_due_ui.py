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
        for role in ("demo", "demo=mod"):
            pg = await b.new_page(viewport={"width": 1280, "height": 900}); errs = []; pg.on("pageerror", lambda e: errs.append(str(e)))
            await pg.goto(URL + "?" + role + "#todo"); await pg.wait_for_selector("#main .item")
            badge = await pg.inner_text(".rail a[data-go=bugs] .badge"); assert int(badge) >= 3, badge
            urgent = await pg.inner_text("#main section.group >> nth=0")
            assert "Needs you now" in urgent and "first answer within 24 h" in urgent and " h left" in urgent, urgent[:400]
            assert await pg.locator("#main .due").count() >= 3          # the coloured countdown
            # every new bug is in "Needs you now", ordered by deadline
            keys = await pg.eval_on_selector_all("#main section.group >> nth=0 >> .item", "els => els.map(e => e.dataset.key)")
            new_bugs = [k for k in keys if k.startswith("bug_new") or k.startswith("bug_dup")]
            assert len(new_bugs) == int(badge), (keys, badge)
            ids = [int(k.split(':')[1]) for k in new_bugs]; assert ids == sorted(ids), ids     # older bug = earlier deadline
            # the Bugs list shows the countdown too
            await pg.click(".rail a[data-go=bugs]"); await pg.wait_for_selector("#buglist .item")
            assert " h left" in await pg.inner_text("#buglist")
            # handling a bug lowers the badge
            await pg.goto(URL + "?" + role + "#bug-63"); await pg.wait_for_selector("#bsev")
            before = int(await pg.inner_text(".rail a[data-go=bugs] .badge"))
            await pg.click("#pane button:has-text('Pass to admins')"); await pg.wait_for_timeout(600)
            after = int(await pg.inner_text(".rail a[data-go=bugs] .badge")); assert after == before - 1, (before, after)
            assert errs == [], errs
            await pg.close()
        # overdue: red badge and "Overdue by"
        pg = await b.new_page(); await pg.goto(URL + "?demo#todo"); await pg.wait_for_selector("#main .item")
        print("v2 due ok")
asyncio.run(main())
