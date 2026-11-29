import os as _os, sys as _sys
ROOT = _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__)))   # the repository folder
if not _os.path.exists("/usr/bin/google-chrome"):
    print("skipped: needs Google Chrome + Playwright"); _sys.exit(77)
_sys.path.insert(0, _os.path.dirname(_os.path.abspath(__file__)))
import sys, asyncio, shutil, time, json
sys.path.insert(0, (ROOT + ''))
from unittest.mock import MagicMock
import store, api
from aiohttp import web
from playwright.async_api import async_playwright
SITE = '/tmp/site4'
def seed():
    now = int(time.time())
    for k, v in (("giftcodes_enabled", True), ("known_issues_enabled", True), ("changelog_enabled", True), ("web_form_enabled", True),
                 ("mod_channel_id", 5), ("game_version", "V5 · 1.34.0")):
        store.set_cfg(k, v)
    store.add_gift_code("FROSTFIRE26", "500 gems + 2 speed-ups", 48, "Kasper")
    for c in ("WOSEU1WINTER", "BEARHUNT", "CHIEFSDAY"):
        r = store.add_gift_code(c, "Pet food", None, "Kasper"); store.set_gift_code(r["id"], created_at=now - 5 * 86400)
    ids = []
    for t, st, area in (("Bear Trap rally shows the wrong timer", "being_investigated", "Events"), ("Hero gear tooltip is cut off", "passed", "Heroes"),
                        ("Alliance chest gives no reward", "passed", "Alliance"), ("Furnace upgrade stuck at 99%", "fixed", "City")):
        c = store.db.execute("INSERT INTO bug_reports (reporter_id, text, created_at, summary, status, public, area, game_version, fixed_version) VALUES (1,'x',?,?,?,1,?, 'V5 · 1.33.9', ?)",
                             (now, t, st, area, "V5 · 1.34.0" if st == "fixed" else None)); ids.append(c.lastrowid)
    store.db.commit()
    for u in range(7): store.add_vote(ids[0], 100 + u)
    store.add_vote(ids[1], 200)
    store.db.execute("INSERT INTO patchnotes (ts, title, bug_ids, by_name) VALUES (?,?,?,?)", (now - 86400, "Update 1.34.0", str(ids[3]), "K")); store.db.commit()
    s = store.db.execute("INSERT INTO suggestions (author_id, text, created_at, status, changes, changed_at) VALUES (1, 'Add a warning before Bear Trap starts', 1, 'accepted', 'Alliance chat now gets a 10-minute Bear Trap warning.', ?)", (now - 3600,)).lastrowid
    store.db.commit()
async def main():
    seed()
    g = MagicMock(); cl = MagicMock(); cl.get_guild = lambda i: g
    shutil.rmtree(SITE, ignore_errors=True); shutil.copytree((ROOT + '/site'), SITE)
    open(SITE + '/config.js', 'w').write("window.WOS_CONFIG={API_BASE:'',SERVER_NAME:'WOS EU1',DISCORD_URL:'https://discord.gg/x',STATUS_URL:''};")
    app = api.build_app(cl, 1, "k" * 32, [], {}, {})
    app.router.add_static('/bugs/', SITE)
    r = web.AppRunner(app); await r.setup(); await web.TCPSite(r, "127.0.0.1", 8771).start()
    B = "http://127.0.0.1:8771/bugs/"
    async with async_playwright() as p:
        b = await p.chromium.launch(executable_path="/usr/bin/google-chrome", args=["--no-sandbox", "--no-proxy-server"]); errs = []
        ctx = await b.new_context(viewport={"width": 1440, "height": 1000}); await ctx.grant_permissions(["clipboard-read", "clipboard-write"])
        pg = await ctx.new_page(); pg.on("pageerror", lambda e: errs.append(str(e)))
        await pg.goto(B + "index.html"); await pg.wait_for_selector(".ticket"); await pg.wait_for_timeout(1200)
        t = await pg.inner_text("main")
        assert "FROSTFIRE26" in t and "Stay warm out there." in t and "V5 · 1.34.0" in t, t[:300]
        assert await pg.locator("#hc .ticket").count() == 3 and await pg.locator("#hc .ticket.new").count() == 1
        assert await pg.inner_text("#n-open") == "3" and "Furnace upgrade" in await pg.inner_text("#latest-l") and "10-minute" in await pg.inner_text("#ideas-l")
        await pg.click("#hc .ticket.new .copy"); await pg.wait_for_timeout(200)
        print("step 44", flush=True)
        assert "Copied" in await pg.inner_text("#hc .ticket.new .copy") and await pg.evaluate("navigator.clipboard.readText()") == "FROSTFIRE26"
        await pg.mouse.move(400, 500); await pg.screenshot(path="/tmp/shots/s_home.png", animations="disabled")
        print("step 46", flush=True)
        print("H", await pg.evaluate("[document.documentElement.scrollHeight, document.body.scrollHeight, innerHeight]"), flush=True)
        print("step 47", flush=True)
        # service worker took over
        sw = await pg.evaluate("Promise.race([navigator.serviceWorker.ready.then(r => !!r.active), new Promise(r => setTimeout(() => r(false), 8000))])"); assert sw, "no service worker"
        # known issues: affected counts, open first
        await pg.goto(B + "known-issues.html"); await pg.wait_for_selector(".item")
        print("step 51", flush=True)
        t = await pg.inner_text("#list"); assert t.index("Bear Trap") < t.index("Hero gear") and "8 affected" in t and "Furnace" not in t, t
        await pg.screenshot(path="/tmp/shots/s_known.png", animations="disabled")
        print("step 53", flush=True)
        await pg.goto(B + "codes.html"); await pg.wait_for_selector(".ticket"); await pg.screenshot(path="/tmp/shots/s_codes.png", full_page=True, animations="disabled")
        print("step 54", flush=True)
        assert await pg.get_attribute("#nav-codes", "data-new") is None, "new-code dot should clear after visiting"
        await pg.goto(B + "index.html"); await pg.wait_for_timeout(900)
        assert await pg.get_attribute("#nav-codes", "data-new") is None and await pg.get_attribute("#tab-codes", "data-new") is None
        await pg.goto(B + "changelog.html"); await pg.wait_for_selector(".rel"); await pg.screenshot(path="/tmp/shots/s_fixed.png", animations="disabled")
        print("step 55", flush=True)
        await pg.click("#chips button:nth-child(2)"); assert "10-minute" in await pg.inner_text("#list")
        print("step 56", flush=True)
        await pg.goto(B + "report.html"); await pg.wait_for_selector("#area option:nth-child(2)", state="attached"); await pg.screenshot(path="/tmp/shots/s_report.png", animations="disabled")
        print("step 57", flush=True)
        await pg.select_option("#lang-sel", "pl"); await pg.wait_for_function("document.querySelector('h1').innerText.includes('Zgłoś błąd')")
        print("step 58", flush=True)
        # manifest is valid and reachable
        mf = await pg.evaluate("fetch('manifest.json').then(r => r.json())"); assert mf["display"] == "standalone" and len(mf["icons"]) == 3
        # phone
        mctx = await b.new_context(viewport={"width": 390, "height": 844}, is_mobile=True, has_touch=True, device_scale_factor=2)
        m = await mctx.new_page(); m.on("pageerror", lambda e: errs.append(str(e)))
        for name in ("index", "codes", "known-issues", "report", "changelog"):
            await m.goto(B + name + ".html"); await m.wait_for_timeout(900)
            print("step 65", flush=True)
            assert not await m.evaluate("document.documentElement.scrollWidth > innerWidth + 2"), name
            assert await m.is_visible(".tabs") and not await m.is_visible(".nav")
            await m.screenshot(path=f"/tmp/shots/s_m_{name}.png", animations="disabled")
            print("step 68", flush=True)
        # offline: the app still opens with the last data
        await mctx.set_offline(True); await m.goto(B + "codes.html"); await m.wait_for_timeout(800)
        print("step 70", flush=True)
        assert "FROSTFIRE26" in await m.inner_text("main"), "offline codes"
        print("site ok errors", errs)
        await b.close()
        print("step 73", flush=True)
    await r.cleanup()
asyncio.run(main())
