import os as _os, sys as _sys
ROOT = _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__)))   # the repository folder
if not _os.path.exists("/usr/bin/google-chrome"):
    print("skipped: needs Google Chrome + Playwright"); _sys.exit(77)
_sys.path.insert(0, _os.path.dirname(_os.path.abspath(__file__)))
import sys, asyncio, types, time, json
sys.path.insert(0, (ROOT + ''))
from unittest.mock import MagicMock, AsyncMock
from aiohttp import web, ClientSession, CookieJar
import store, api
from playwright.async_api import async_playwright
from PIL import Image
import io
async def token(r):
    d = await r.post(); return web.json_response({"access_token": "AT-" + d["code"]})
async def me(r): return web.json_response({"id": "300", "username": "bob", "global_name": "Bob B"})
g = MagicMock(); g.get_member = lambda u: None; g.name = "WOS EU1"
cl = MagicMock(); cl.get_guild = lambda i: g; cl.application_id = 555
calls = []
async def dev_update(r, state, version, note):
    calls.append((r["id"], state, version, note)); store.set_bug(r["id"], dev_state=state, dev_note=note or None, dev_version=version or None, dev_ts=int(time.time()))
    if state == "fixed": store.set_bug(r["id"], status="fixed")
    if state == "working": store.set_bug(r["id"], status="being_investigated")
    return store.get_bug(r["id"])
CASE = {"kind": "timeout", "case": None, "reason": "Reported message in #general", "until": int(time.time()) + 3000}
async def appeal_case(uid): return CASE
async def submit_appeal(uid, name, text):
    if len(text) < 20: raise ValueError("Write between 20 and 1500 characters.")
    store.add_appeal(uid, name, "timeout", None, text)
HOOKS = {"dev_update": dev_update, "appeal_case": appeal_case, "submit_appeal": submit_appeal}
def png():
    b = io.BytesIO(); Image.new("RGB", (300, 600), (30, 120, 200)).save(b, "PNG"); return b.getvalue()
async def main():
    app0 = web.Application(); app0.add_routes([web.post("/oauth2/token", token), web.get("/users/@me", me)])
    run = web.AppRunner(app0); await run.setup(); await web.TCPSite(run, "127.0.0.1", 8774).start()
    api.DISCORD_API = "http://127.0.0.1:8774"
    now = int(time.time())
    for i, (t, s, a) in enumerate([("The alliance bank loses my resources when I deposit", "Alliance bank loses resources", "Alliance"),
                                   ("Шахта не даёт ресурсы после обновления", "Шахта не работает", "City"), ("Hero skill button does nothing", "Hero skill button", "Heroes")]):
        store.db.execute("INSERT INTO bug_reports (reporter_id,text,created_at,status,summary,area,chief_name,player_uid,game_version) VALUES (1,?,?,'passed',?,?,'Ragnar','12345','1.4.1')", (t, now - i * 3600, s, a))
    store.db.commit(); store.set_bug(2, match_en="The mine gives no resources after the update"); store.save_file(1, "shot.png", png())
    store.set_cfg("game_version", "1.4.2")
    app = api.build_app(cl, 1, "k" * 32, [], HOOKS, {"Moderator role": 6, "Admin role": 7})
    app.router.add_static("/bugs/", (ROOT + "/site"))
    r2 = web.AppRunner(app); await r2.setup(); await web.TCPSite(r2, "127.0.0.1", 8775).start()
    B = "http://127.0.0.1:8775"; K = {"Authorization": "Bearer " + "k" * 32}
    async with ClientSession(cookie_jar=CookieJar(unsafe=True)) as s:
        await s.put(B + "/api/auth/settings", headers=K, json={"secret": "S" * 32, "redirect": B + "/api/auth/callback", "return_to": "/staff/"})
        tok = (await (await s.post(B + "/api/devpage/link", headers=K)).json())["token"]
        r = await s.get(B + "/api/auth/appeal", allow_redirects=False); state = r.headers["Location"].split("state=")[1].split("&")[0]
        r = await s.get(B + f"/api/auth/callback?code=x&state={state}", allow_redirects=False)
        cookie = r.cookies["wos_appeal"].value
    async with async_playwright() as p:
        b = await p.chromium.launch(executable_path="/usr/bin/google-chrome", args=["--no-sandbox", "--no-proxy-server"])
        pg = await b.new_page(viewport={"width": 1100, "height": 900}); errs = []; pg.on("pageerror", lambda e: errs.append(str(e)))
        # ---- developers' page
        await pg.goto(B + "/bugs/dev.html"); await pg.wait_for_selector(".empty"); assert "link from the server team" in await pg.inner_text("#list")
        await pg.goto(B + "/bugs/dev.html#k=wrong"); await pg.reload(); await pg.wait_for_selector(".empty"); assert "doesn't work any more" in await pg.inner_text("#list")
        await pg.goto(B + "/bugs/dev.html#k=" + tok); await pg.reload(); await pg.wait_for_selector(".bug")
        assert await pg.locator(".bug").count() == 3 and await pg.inner_text("#count") == "3open"
        assert "The mine gives no resources" in await pg.inner_text(".en")
        await pg.wait_for_selector(".shots img"); await pg.screenshot(path="/tmp/dev_page.png", full_page=True)
        await pg.click(".shots button"); await pg.wait_for_selector(".lb img"); await pg.keyboard.press("Escape"); assert await pg.locator(".lb").count() == 0
        first = pg.locator(".bug").first
        await first.get_by_role("button", name="Working on it").click(); await pg.wait_for_timeout(300)
        assert calls[-1][:2] == (1, "working") and store.get_bug(1)["status"] == "being_investigated"
        assert await pg.locator(".bug").count() == 2                                   # filter "No answer yet"
        await pg.get_by_role("button", name="Working on it 1").click(); assert await pg.locator(".bug").count() == 1
        await pg.locator(".bug").first.get_by_role("button", name="Need more info").click()
        await pg.fill(".ask textarea", "Which alliance level?"); await pg.click(".ask button"); await pg.wait_for_timeout(300)
        assert calls[-1] == (1, "need_info", "", "Which alliance level?")
        await pg.get_by_role("button", name="Need more info 1").click(); assert "You asked: Which alliance level?" in await pg.inner_text(".bug")
        await pg.get_by_role("button", name="All open 3").click()
        await pg.locator(".bug").nth(2).get_by_role("button", name="Fixed", exact=True).click()
        assert await pg.locator(".ask.ver input").count() == 0
        await pg.click(".ask.ver button"); await pg.wait_for_timeout(300)
        assert calls[-1] == (3, "fixed", "", "") and "Fixed in the last 14 days" in await pg.inner_text("#list") and await pg.inner_text("#count") == "2open"
        await pg.fill("#q", "шахта"); assert await pg.locator(".bug").count() == 1
        print("dev page ok", errs); assert not errs
        # ---- appeal page
        await pg.goto(B + "/bugs/appeal.html"); await pg.wait_for_selector("a.btn.pri")
        assert (await pg.get_attribute("a.btn.pri", "href")) == "/api/auth/appeal"
        await pg.context.add_cookies([{"name": "wos_appeal", "value": cookie, "url": B}])
        await pg.reload(); await pg.wait_for_selector("form.card")
        assert "You are timed out on the server" in await pg.inner_text("#box") and "Reported message in #general" in await pg.inner_text("#box")
        await pg.screenshot(path="/tmp/appeal_page.png", full_page=True)
        await pg.fill("#txt", "too short"); await pg.click("form button[type=submit]"); assert "at least 20" in await pg.inner_text(".msg.err")
        await pg.fill("#txt", "It was a joke between friends and I will keep it out of general."); await pg.click("form button[type=submit]")
        await pg.wait_for_selector(".state.open"); assert "Waiting for the team" in await pg.inner_text("#box") and await pg.locator("form.card").count() == 0
        store.decide_appeal(1, "declined", "Second time this week.", 7, "Admin")
        await pg.reload(); await pg.wait_for_selector(".state.declined"); assert "Second time this week." in await pg.inner_text("#box")
        await pg.select_option("#lang-sel", "pl"); await pg.wait_for_function("document.querySelector('#box').innerText.includes('Odrzucone')"); await pg.select_option("#lang-sel", "en"); await pg.wait_for_timeout(300)
        await pg.click(".foot button"); await pg.wait_for_selector("a.btn.pri")
        # ---- my reports
        now2 = int(time.time())
        for (t, sm, st) in (("Bank eats resources", "Bank eats resources", "being_investigated"), ("Old thing", "Old thing", "fixed"), ("Dup thing", "Dup thing", "rejected"), ("Nope", "Not a bug", "rejected")):
            store.db.execute("INSERT INTO bug_reports (reporter_id,text,created_at,status,summary,area) VALUES (300,?,?,?,?,'City')", (t, now2 - 86400, st, sm))
        store.db.execute("INSERT INTO suggestions (author_id,text,created_at,status) VALUES (300,'Sort heroes by power',?,'accepted')", (now2,)); store.db.commit()
        ids = [r["id"] for r in store.player_bugs(300)][::-1]
        store.record_action("bug", ids[0], "passed", 1, "M"); store.record_action("bug", ids[0], "being_investigated", 1, "A"); store.set_bug(ids[0], dev_state="working")
        store.record_action("bug", ids[1], "passed", 1, "M"); store.record_action("bug", ids[1], "fixed", 1, "A"); store.set_bug(ids[1], fixed_version="1.4.2")
        store.set_bug(ids[2], duplicate_of=ids[1]); store.set_bug(ids[3], reject_reason="This is how the event is meant to work.")
        await pg.goto(B + "/bugs/my.html"); await pg.wait_for_selector("a.btn.pri"); assert (await pg.get_attribute("a.btn.pri", "href")) == "/api/auth/player"
        async with ClientSession(cookie_jar=CookieJar(unsafe=True)) as s2:
            r = await s2.get(B + "/api/auth/player", allow_redirects=False); st8 = r.headers["Location"].split("state=")[1].split("&")[0]; assert st8.startswith("m.")
            r = await s2.get(B + f"/api/auth/callback?code=x&state={st8}", allow_redirects=False); assert r.headers["Location"] == "/my.html"
            ck = r.cookies["wos_appeal"].value
        await pg.context.add_cookies([{"name": "wos_appeal", "value": ck, "url": B}])
        await pg.reload(); await pg.wait_for_selector(".rep")
        assert await pg.locator(".rep").count() == 1 and "Being fixed" in await pg.inner_text(".rep") and "developers are working" in await pg.inner_text(".rep")
        assert "Fix started" in await pg.inner_text(".steps")
        await pg.get_by_role("button", name="Bug reports 4").click(); assert await pg.locator(".rep").count() == 4
        txt = await pg.inner_text("#box"); assert "Fixed in version 1.4.2" in txt and "Same as bug #%d, which is fixed" % ids[1] in txt and "This is how the event is meant to work." in txt
        await pg.screenshot(path="/tmp/my_page.png", full_page=True)
        await pg.get_by_role("button", name="Ideas 1").click(); assert "Sort heroes by power" in await pg.inner_text("#box") and "Accepted" in await pg.inner_text("#box")
        # ---- languages: menu from the server, texts from the Translations page, right-to-left
        store.put_raw("translations_auto", json.dumps({"ar": {"web.my.h1": "بلاغاتي", "web.app.nav_home": "الرئيسية", "web.my.ideas": "أفكار"}}))
        opts = await pg.locator("#lang-sel option").all_inner_texts(); assert "العربية" in opts and "Polski" in opts and len(opts) >= 18, opts
        await pg.select_option("#lang-sel", "ar"); await pg.wait_for_function("document.querySelector('h1').textContent === 'بلاغاتي'")
        assert await pg.evaluate("document.documentElement.dir") == "rtl" and await pg.inner_text("#nav-home") == "الرئيسية"
        assert "أفكار" in await pg.inner_text("#chips") and "Accepted" in await pg.inner_text("#box")       # untranslated texts stay English
        assert await pg.evaluate("document.documentElement.scrollWidth <= window.innerWidth + 2"), "page scrolls sideways in Arabic"
        await pg.screenshot(path="/tmp/my_page_ar.png")
        await pg.reload(); await pg.wait_for_selector(".rep"); assert await pg.inner_text("h1") == "بلاغاتي" and await pg.input_value("#lang-sel") == "ar"
        await pg.select_option("#lang-sel", "pl"); await pg.wait_for_function("document.querySelector('h1').textContent === 'Moje zgłoszenia'")
        assert await pg.evaluate("document.documentElement.dir") == "ltr"
        await pg.select_option("#lang-sel", "en")
        ctx2 = await b.new_context(locale="de-DE"); p2 = await ctx2.new_page(); await p2.goto(B + "/bugs/index.html"); await p2.wait_for_timeout(800)
        assert await p2.input_value("#lang-sel") == "de" and await p2.evaluate("document.documentElement.lang") == "de"; await ctx2.close()
        await pg.set_viewport_size({"width": 390, "height": 800}); await pg.goto(B + "/bugs/my.html"); await pg.wait_for_selector(".rep")
        assert await pg.evaluate("document.documentElement.scrollWidth") <= 392; await pg.screenshot(path="/tmp/my_page_m.png")
        print("my page + languages ok", errs); assert not errs
        await pg.goto(B + "/bugs/dev.html#k=" + tok); await pg.reload(); await pg.wait_for_selector(".bug")
        w = await pg.evaluate("document.documentElement.scrollWidth"); assert w <= 392, w
        await pg.screenshot(path="/tmp/dev_page_m.png")
        print("appeal page ok", errs); assert not errs
        await b.close()
asyncio.run(main())
