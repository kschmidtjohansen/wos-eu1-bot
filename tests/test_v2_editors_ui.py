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
        pg.on("dialog", lambda d: asyncio.ensure_future(d.accept()))
        go = lambda h: pg.goto(URL + "?demo#more/settings/" + h)
        # bug panel: live preview + publish
        await go("bugs/panel"); await pg.wait_for_selector("#p-title")
        await pg.fill("#p-title", "Report here"); assert "Report here" in await pg.inner_text("#pv")
        await pg.click(".classic [data-act=publish]"); await pg.wait_for_selector(".toast:has-text('Panel published')")
        # sub chips and hash
        await pg.click("[data-act=setSub][data-s='']"); await pg.wait_for_selector("#s-bugs_enabled"); assert await pg.evaluate("location.hash") == "#more/settings/bugs"
        await pg.go_back(); await pg.wait_for_selector("#p-title")
        # welcome: settings engine + preview + placeholder button + save bar
        await go("members/welcome"); await pg.wait_for_selector("#w-msg")
        await pg.fill("#w-msg", "Hi "); await pg.click(".classic [data-act=ins][data-ph='{user}']")
        assert "@Mira" in await pg.inner_text("#wpv") and await pg.is_visible("#savebar")
        await pg.click("[data-act=setSave]"); await pg.wait_for_selector(".toast:has-text('Saved')")
        # role menus: new menu
        await go("members/rolemenus"); await pg.wait_for_selector(".classic [data-act=rmNew]")
        await pg.click(".classic [data-act=rmNew]"); await pg.fill("#rm-title", "Pick your alliance")
        await pg.select_option("#rm-chan", index=1); await pg.select_option(".rm-role >> nth=0", index=1); await pg.fill(".rm-label >> nth=0", "Frost")
        await pg.click(".classic [data-act=rmSave]"); await pg.wait_for_selector(".classic :text('Pick your alliance')")
        # access: language chats set-up
        await go("members/access"); await pg.wait_for_selector(".classic [data-act=accLangs]")
        await pg.click(".classic [data-act=accLangs]"); await pg.wait_for_selector(".toast")
        # info channel: preview follows typing
        await go("posts/info"); await pg.wait_for_selector("#in-rules"); await pg.fill("#in-rules", "**No spam**"); assert "No spam" in await pg.inner_text("#in-pv")
        # auto-redeem: test with one player
        await go("codes/redeem"); await pg.wait_for_selector("#rd-url"); await pg.fill("#rd-tuid", "41000000"); await pg.fill("#rd-tcode", "FROST2026")
        await pg.click(".classic [data-act=redeemTest]"); await pg.wait_for_function("document.querySelector('#rd-tres').textContent.length > 3")
        # translations: edit, save bar, save
        await go("translations"); await pg.wait_for_selector("[data-tr]")
        await pg.fill("[data-tr] >> nth=0", "Zgłoś błąd!"); assert await pg.is_visible("#trbar")
        await pg.click(".classic [data-act=trSave]"); await pg.wait_for_selector(".toast")
        # bot profile: save
        await go("bot"); await pg.wait_for_selector("[data-b=username]"); await pg.fill("[data-b=username]", "WOS EU1 Bot")
        await pg.click(".classic [data-act=saveBot]"); await pg.wait_for_selector(".toast")
        # data: back up now
        await go("data/data"); await pg.wait_for_selector(".classic [data-act=backupNow]"); await pg.click(".classic [data-act=backupNow]"); await pg.wait_for_selector(".toast")
        await go("data/devs"); await pg.wait_for_selector(".classic")
        # saved replies
        await go("safety/mod"); await pg.wait_for_selector(".classic .w-card"); t = await pg.inner_text(".classic"); assert "repl" in t.lower(), t[:300]
        # channels: who can see bugs
        await go("channels"); await pg.wait_for_selector(".classic :text('Who can see bugs')")
        # phone
        ph = await b.new_page(viewport={"width": 390, "height": 844}); ph.on("pageerror", lambda e: errs.append(str(e)))
        for h in ["bugs/panel", "members/access", "translations", "bot", "data/data"]:
            await ph.goto(URL + "?demo#more/settings/" + h); await ph.wait_for_selector(".classic"); await ph.wait_for_timeout(300)
            w = await ph.evaluate("document.documentElement.scrollWidth"); assert w <= 392, (h, w)
        assert errs == [], errs
        print("v2 editors ok")
asyncio.run(main())
