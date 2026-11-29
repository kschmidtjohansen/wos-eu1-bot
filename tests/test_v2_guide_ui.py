import os as _os, sys as _sys
ROOT = _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__)))   # the repository folder
if not _os.path.exists("/usr/bin/google-chrome"):
    print("skipped: needs Google Chrome + Playwright"); _sys.exit(77)
_sys.path.insert(0, _os.path.dirname(_os.path.abspath(__file__)))
"""The Guide, the admins' queue oldest first, and a login page without the classic dashboard."""
import asyncio
from playwright.async_api import async_playwright

URL = 'file://' + ROOT + "/dashboard-v2.html"


async def main():
    async with async_playwright() as p:
        b = await p.chromium.launch(executable_path="/usr/bin/google-chrome", args=["--no-sandbox", "--no-proxy-server"])
        errs = []
        # the developer login: a one-time card points to the guide
        pg = await b.new_page(viewport={"width": 1440, "height": 900}); pg.on("pageerror", lambda e: errs.append(str(e)))
        await pg.goto(URL + "?demo=dev#inbox"); await pg.wait_for_selector("#main .item")
        assert await pg.query_selector(".guide-card")
        await pg.click(".guide-card [data-act=goGuide]"); await pg.wait_for_selector(".guide")
        assert await pg.evaluate("location.hash") == "#guide" and (await pg.inner_text(".top h1")) == "Guide"
        heads = await pg.eval_on_selector_all(".guide-sec h2", "els => els.map(e => e.textContent)")
        assert heads == ["The basics", "New bugs", "Bugs with the admins", "Patch notes", "Gift codes", "Announcements & game version",
                         "Timed messages & giveaways", "Reports & appeals", "What this login can’t do"], heads
        txt = await pg.inner_text(".guide")
        for w in ("Investigating", "Fixed", "Reject…", "Close as duplicate", "Publish patch notes", "Announce it in Discord", "End now", "@everyone"):
            assert w in txt, w
        await pg.click(".guide nav [data-at=codes]"); await pg.wait_for_timeout(200)
        assert await pg.evaluate("location.hash") == "#guide/codes"
        await pg.click("#g-codes a[data-t=codes]"); await pg.wait_for_selector("#main .item:has-text('FROST2026')")
        assert await pg.evaluate("location.hash") == "#publish/codes"
        await pg.goto(URL + "?demo=dev#inbox"); await pg.wait_for_selector("#main .item")
        assert not await pg.query_selector(".guide-card")            # seen once: gone
        # deep link to a part of the guide; moderators get their parts only
        md = await b.new_page(viewport={"width": 1440, "height": 900}); md.on("pageerror", lambda e: errs.append(str(e)))
        await md.goto(URL + "?demo=mod#guide/new-bugs"); await md.wait_for_selector(".guide")
        assert await md.eval_on_selector_all(".guide-sec h2", "els => els.map(e => e.textContent)") == ["The basics", "New bugs", "Reports & appeals"]
        assert not await md.query_selector(".guide-card")
        # With admins / Investigating: oldest first
        await pg.goto(URL + "?demo#bugs"); await pg.wait_for_selector("#buglist .item")
        await pg.click("[data-act=bugStatus][data-s=passed]"); await pg.wait_for_timeout(400)
        assert "Oldest first" in await pg.inner_text("#main")          # the order itself: test_admin_queue_order.py
        await pg.click("[data-act=bugStatus][data-s='']"); await pg.wait_for_timeout(400)
        ids = await pg.eval_on_selector_all("#buglist .item[data-id]", "els => els.map(e => +e.dataset.id)")
        assert ids == sorted(ids, reverse=True), ids                  # everything else: newest first
        # the login page has no link to the classic dashboard any more
        lg = await b.new_page(); lg.on("pageerror", lambda e: errs.append(str(e)))
        await lg.route("**/api/**", lambda r: r.fulfill(status=401, body='{"error":"Please log in."}', content_type="application/json"))
        await lg.goto(URL); await lg.wait_for_selector(".login")
        assert "classic" not in (await lg.inner_text(".login")).lower() and await lg.query_selector(".login a.btn.main")
        assert errs == [], errs
    print("guide ok")

asyncio.run(main())
