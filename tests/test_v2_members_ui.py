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
        await pg.goto(URL + "?demo#community/members"); await pg.wait_for_selector("#main .item:has-text('Insulting players')")
        txt = await pg.inner_text("#main"); assert "2 warnings → timeout" in txt and "58 joined" in txt and "Astrid" in txt and "2 suspicious" in txt, txt
        await pg.fill("#cq", "spam"); await pg.press("#cq", "Enter"); await pg.wait_for_timeout(300)
        assert await pg.locator("#main .item:has-text('Spam')").count() == 1 and not await pg.query_selector("#main .item:has-text('Insulting')")
        await pg.fill("#cq", ""); await pg.press("#cq", "Enter"); await pg.wait_for_timeout(300)
        await pg.click("#main .item:has-text('Insulting players') [data-act=pardon]"); await pg.wait_for_selector("#main .item:has-text('Insulting players') :text('pardoned')")
        # find a player -> one hit opens the pane
        await pg.fill("#pf", "grim"); await pg.press("#pf", "Enter"); await pg.wait_for_selector("#pane .pane-head h2:has-text('Grimnir')")
        assert await pg.evaluate("location.hash") == "#player-901"
        pane = await pg.inner_text("#pane"); assert "Chief Grim" in pane and "Invited by Astrid" in pane and "Second warning" in pane and "67% confirmed" in pane, pane
        # warn needs a reason
        await pg.click("#pane [data-act=pAction][data-a=warn]"); await pg.wait_for_selector("#pa-why")
        await pg.click("#pane form[data-act-submit=pAction] button[type=submit]"); await pg.wait_for_selector(".toast:has-text('reason')")
        await pg.fill("#pa-why", "Spamming caps"); await pg.click("#pane form[data-act-submit=pAction] button[type=submit]")
        await pg.wait_for_selector("#pane :text('Spamming caps')"); assert "2 active warnings" in await pg.inner_text("#pane")
        # notes
        await pg.fill("#note", "Talked to him in DM"); await pg.click("form[data-act-submit=noteAdd] button"); await pg.wait_for_selector("#pane :text('Talked to him in DM')")
        # deep link straight to a player, then Back closes the pane
        await pg.goto(URL + "?demo#player-902"); await pg.wait_for_selector("#pane .pane-head h2:has-text('Kai')")
        assert await pg.get_attribute(".rail a[data-go=community]", "aria-current") == "page", "deep link to a player opens Community"
        await pg.click("#pane [data-act=pAction][data-a=timeout]"); await pg.select_option("#pa-min", "1440"); await pg.fill("#pa-why", "Spam again"); await pg.click("#pane form[data-act-submit=pAction] button[type=submit]")
        await pg.wait_for_selector("#pane :text('Lift timeout')")
        await pg.click("#pane [data-act=pAction][data-a=kick]"); await pg.fill("#pa-why", "Scam links"); await pg.click("#pane form[data-act-submit=pAction] button[type=submit]")
        await pg.wait_for_selector("#pane .tag:has-text('Not on the server')"); assert "kick" in await pg.inner_text("#pane")
        assert not await pg.query_selector("#pane [data-a=kick]"), "no kick for someone who left"
        # moderator gets members without invites
        await pg.goto(URL + "?demo=mod#community/members"); await pg.wait_for_selector("#pf")
        t = await pg.inner_text("#main"); assert "58 joined" not in t and "Set up once" not in t and "Warnings & cases" not in t, t
        await pg.fill("#pf", "grim"); await pg.press("#pf", "Enter"); await pg.wait_for_selector("#pane [data-a=warn]")
        assert not await pg.query_selector("#pane [data-act=noteDel]")
        assert not await pg.query_selector("#pane [data-a=ban]"), "moderators can't ban"
        await pg.goto(URL + "?demo#player-903"); await pg.wait_for_selector("#pane [data-a=unban]")
        await pg.click("#pane [data-a=unban]"); await pg.wait_for_selector("#pane [data-a=ban]")
        await pg.click("#pane [data-a=ban]"); await pg.select_option("#pa-days", "7"); await pg.fill("#pa-why", "Scam links")
        await pg.click("#pane form[data-act-submit=pAction] button[type=submit]"); await pg.wait_for_selector("#pane .tag:has-text('Banned until')")
        assert errs == [], errs
        print("v2 members ok")
asyncio.run(main())
