import os as _os, sys as _sys
ROOT = _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__)))   # the repository folder
if not _os.path.exists("/usr/bin/google-chrome"):
    print("skipped: needs Google Chrome + Playwright"); _sys.exit(77)
"""Developers' page shows up – also with "Reduce motion" on (it used to stay blank there: the site's stylesheet hides
pages until they're ready, and the fallback is an animation) – and an admin sees the "looking as admin" note.
Every website page that uses the site's stylesheet without app.js must mark itself ready."""
import asyncio, json, glob, threading, functools
from http.server import ThreadingHTTPServer, SimpleHTTPRequestHandler
from playwright.async_api import async_playwright

srv = ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(SimpleHTTPRequestHandler, directory=ROOT + "/site"))
srv.RequestHandlerClass.log_message = lambda *a: None
threading.Thread(target=srv.serve_forever, daemon=True).start()
BUG = {"id": 12, "reported": 1766100000, "passed": 1766150000, "status": "passed", "area": "Furnace", "version": "1.2", "title": "Furnace freezes",
       "text": "It freezes when upgrading", "english": "", "duplicates": 1, "affected": 2, "ticket": "", "chief": "Kim", "uid": "123", "severity": "",
       "files": [], "dev": {"state": "", "note": "", "version": "", "ts": None, "asked": False, "reply": "", "reply_ts": None}}


async def main():
    for f in glob.glob(ROOT + "/site/*.html"):
        s = open(f).read()
        if "style.css" in s and "app.js" not in s:
            assert "classList.add('ready')" in s, f"{f} would stay blank: it never marks itself ready"
    async with async_playwright() as p:
        b = await p.chromium.launch(executable_path="/usr/bin/google-chrome", args=["--no-sandbox"])
        for motion, admin in (("reduce", "Kasper"), ("no-preference", "")):
            ctx = await b.new_context(viewport={"width": 390, "height": 844}, is_mobile=True, reduced_motion=motion)
            pg = await ctx.new_page(); errs = []; pg.on("pageerror", lambda e: errs.append(str(e)))
            def make(who):
                async def route(r):
                    if "/public/dev/list" in r.request.url:
                        await r.fulfill(status=200, content_type="application/json",
                                        body=json.dumps({"server": "WOS EU1", "version": "1.2", "now": 1766214000, "admin": who, "open": [BUG], "done": []}))
                    else:
                        await r.continue_()
                return route
            await pg.route("**/*", make(admin))
            await pg.goto(f"http://127.0.0.1:{srv.server_port}/dev.html" + ("" if admin else "#k=abc"))
            await pg.wait_for_function("document.body.innerText.includes('Furnace freezes')", timeout=1500)   # well before the 2.5 s fallback
            txt = await pg.inner_text("body")
            assert ("looking as Kasper (admin)" in txt) == bool(admin), txt[:300]
            if admin:
                await pg.screenshot(path="/tmp/devpage_admin.png")
            assert not errs, errs
            await ctx.close()
        await b.close()
    print("devpage ui ok")


asyncio.run(main())
