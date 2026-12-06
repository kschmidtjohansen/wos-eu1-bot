import os as _os, sys as _sys
ROOT = _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__)))   # the repository folder
if not _os.path.exists("/usr/bin/google-chrome"):
    print("skipped: needs Google Chrome + Playwright"); _sys.exit(77)
_sys.path.insert(0, _os.path.dirname(_os.path.abspath(__file__)))
"""The staff app's service worker: opens without a connection, never stores the bot's data, and tells the open app
when a new version is out. Plus the Notifications entry in the demo."""
import asyncio, subprocess, tempfile, time
from playwright.async_api import async_playwright


async def main():
    www = tempfile.mkdtemp()
    subprocess.run(["bash", ROOT + "/deploy/refresh-web.sh"], env=dict(_os.environ, SRC=ROOT, WWW=www), check=True, capture_output=True)
    srv = subprocess.Popen([_sys.executable, "-m", "http.server", "8796", "--bind", "127.0.0.1"], cwd=www, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    time.sleep(0.8)
    U = "http://127.0.0.1:8796/staff/"
    try:
        async with async_playwright() as p:
            b = await p.chromium.launch(executable_path="/usr/bin/google-chrome", args=["--no-sandbox", "--no-proxy-server"])
            ctx = await b.new_context(viewport={"width": 390, "height": 844}, is_mobile=True, has_touch=True)
            pg = await ctx.new_page()
            await pg.goto(U); await pg.wait_for_function("navigator.serviceWorker && navigator.serviceWorker.ready.then(() => true)")
            await pg.wait_for_timeout(800)
            await pg.reload(); await pg.wait_for_timeout(800)
            assert await pg.evaluate("!!navigator.serviceWorker.controller"), "not controlled after reload"
            names = await pg.evaluate("caches.keys()")
            assert names == ["wos-staff-v1"], names
            stored = await pg.evaluate("caches.open('wos-staff-v1').then(c => c.keys()).then(k => k.map(r => new URL(r.url).pathname))")
            assert "/staff/" in stored and "/staff/fonts/figtree.woff2" in stored and not any("/api/" in x for x in stored), stored
            # no connection: the app still opens (and the bot's data isn't faked)
            await ctx.set_offline(True)
            await pg.reload(); await pg.wait_for_timeout(800)
            assert await pg.locator(".login, .app").count() >= 1, await pg.content()
            await ctx.set_offline(False)
            # a new staff page on the server: the open app offers a reload
            await asyncio.sleep(1.2)          # the test server compares change times in whole seconds
            idx = _os.path.join(www, "staff", "index.html")
            with open(idx, "a", encoding="utf-8") as f:
                f.write("\n<!-- new version -->\n")
            await pg.reload(); await pg.wait_for_selector(".update-bar", timeout=8000)
            assert "new version" in (await pg.inner_text(".update-bar")).lower()
            # demo: the Notifications entry explains that nothing is sent
            d = await b.new_page(viewport={"width": 1280, "height": 800})
            await d.goto(U + "?demo#inbox"); await d.wait_for_selector("#main .item")
            await d.click("[data-act=profile]"); await d.click(".menu [role=menuitem]:has-text('Notifications')")
            await d.wait_for_selector("#sheet")
            assert "demo" in (await d.inner_text("#sheet")).lower()
    finally:
        srv.terminate()
    print("staff app service worker ok")

asyncio.run(main())
