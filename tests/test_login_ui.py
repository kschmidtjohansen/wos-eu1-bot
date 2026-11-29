import os as _os, sys as _sys
ROOT = _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__)))   # the repository folder
if not _os.path.exists("/usr/bin/google-chrome"):
    print("skipped: needs Google Chrome + Playwright"); _sys.exit(77)
_sys.path.insert(0, _os.path.dirname(_os.path.abspath(__file__)))
import asyncio, json
from aiohttp import web
from playwright.async_api import async_playwright
STATE = {"me": None}
async def main():
    html = open((ROOT + '/dashboard.html')).read().replace('apiBase: "",', 'apiBase: "same-origin",', 1)
    async def page(r): return web.Response(text=html, content_type="text/html")
    async def info(r): return web.json_response({"discord": True})
    async def me(r): return web.json_response(STATE["me"]) if STATE["me"] else web.json_response({"error": "x"}, status=401)
    async def anyapi(r):
        p = r.path
        if r.headers.get("X-Requested-With") != "wos": return web.json_response({"error": "csrf"}, status=403)
        data = {"/api/overview": {"bot": {"id": "1", "name": "WOS EU1", "avatar_url": "", "latency_ms": 30}, "guild": {"name": "EUROPE EU1 Beta", "members": 2918},
                 "stats": {"bugs": {"total": 3, "awaiting": 1, "with_admins": 1, "investigating": 0, "fixed": 1, "rejected": 0}, "suggestions": {"total": 0, "pending": 0, "accepted": 0, "rejected": 0}, "last7": 3, "open_tickets": 0}, "recent": []},
                "/api/settings": {"settings": {"panel_title": "x", "panel_text": "y", "report_channel_id": None, "bug_areas": "City", "drive_every_days": 7, "drive_keep": 8}, "panel": {}},
                "/api/channels": {"channels": []}, "/api/health": {"channels": [], "roles": [], "panel": {"published": True}},
                "/api/bot": {"profile": {"username": "WOS EU1", "avatar_url": "", "status": "online", "activity_type": "watching", "activity_text": ""}}}
        return web.json_response(data.get(p, {}))
    app = web.Application(); app.add_routes([web.get("/staff/", page), web.get("/api/auth/info", info), web.get("/api/auth/me", me), web.route("*", "/api/{x:.*}", anyapi)])
    run = web.AppRunner(app); await run.setup(); await web.TCPSite(run, "127.0.0.1", 8773).start()
    async with async_playwright() as p:
        b = await p.chromium.launch(executable_path="/usr/bin/google-chrome", args=["--no-sandbox"]); errs = []
        pg = await (await b.new_context(viewport={"width": 1100, "height": 800})).new_page(); pg.on("pageerror", lambda e: errs.append(str(e)))
        await pg.goto("http://127.0.0.1:8773/staff/"); await pg.wait_for_selector(".w-discord")
        assert (await pg.get_attribute(".w-discord", "href")).endswith("/api/auth/login")
        await pg.screenshot(path="/tmp/shots/login.png")
        STATE["me"] = {"name": "Sofie", "id": "100", "avatar": "", "role": "mod"}
        pg2 = await (await b.new_context(viewport={"width": 1100, "height": 800})).new_page(); pg2.on("pageerror", lambda e: errs.append(str(e))); pg2.on("console", lambda m: errs.append("console: " + m.text))
        await pg2.goto("http://127.0.0.1:8773/staff/"); await pg2.wait_for_timeout(3000); print("TEXT:", repr((await pg2.inner_text("body"))[:300]), "ERRS:", errs, "HTML:", (await pg2.inner_html("#wosd"))[:400])
        await pg2.wait_for_selector(".w-me", timeout=3000)
        tabs = await pg2.eval_on_selector_all(".w-nav [data-act=hub]", "els => els.map(e => e.dataset.hub)")
        assert tabs == ["overview", "bugs", "moderation", "stats"], tabs
        await pg2.screenshot(path="/tmp/shots/login-mod.png")
        print("mod tabs:", tabs, "errors:", errs); await b.close()
asyncio.run(main())
