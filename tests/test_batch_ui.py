import os as _os, sys as _sys
ROOT = _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__)))   # the repository folder
if not _os.path.exists("/usr/bin/google-chrome"):
    print("skipped: needs Google Chrome + Playwright"); _sys.exit(77)
_sys.path.insert(0, _os.path.dirname(_os.path.abspath(__file__)))
import asyncio
from playwright.async_api import async_playwright
URL = ('file://' + ROOT + "/dashboard.html?demo")
async def main():
    async with async_playwright() as p:
        b = await p.chromium.launch(executable_path="/usr/bin/google-chrome", args=["--no-sandbox", "--no-proxy-server"]); errs = []
        d = await (await b.new_context(viewport={"width": 1440, "height": 1000})).new_page(); d.on("pageerror", lambda e: errs.append(str(e)))
        await d.goto(URL); await d.wait_for_selector(".w-pipe")
        # bug: quick ❌ opens the bug with the reason box
        await d.evaluate("wosdGo('bugs')"); await d.wait_for_selector(".w-bugrow")
        # flagged duplicate shows in bug #64
        await d.click(".w-bugrow[data-id='64']"); await d.wait_for_selector(".w-similar")
        assert "Looks like a duplicate" in await d.inner_text("#wmodal") and "Duplicate of #60" in await d.inner_text("#wmodal")
        await d.click("[data-act=rejToggle]"); await d.wait_for_selector("#m-dup"); assert await d.input_value("#m-dup") == "60"
        await d.keyboard.press("Escape")
        await d.wait_for_timeout(300); await d.click(".w-bugrow [data-act=bugQuick][data-s=rejected]"); await d.wait_for_selector("#m-reason")
        assert await d.evaluate("document.activeElement.id") == "m-reason"
        await d.click("[data-act=reasonPick] >> nth=1"); assert "intended" in await d.input_value("#m-reason")
        await d.screenshot(path="/tmp/shots/b_reason.png", animations="disabled")
        await d.click("[data-act=bugSet][data-s=rejected]"); await d.wait_for_timeout(400)
        await d.keyboard.press("Escape")
        # suggestion reject with reason
        await d.evaluate("wosdGo('suggestions')"); await d.wait_for_selector(".w-sugrow")
        await d.click("[data-act=sugReject] >> nth=0"); await d.click(".w-sugrow [data-act=reasonPick] >> nth=1")
        await d.click(".w-sugrow [data-act=sugDecide][data-s=rejected] >> nth=0"); await d.wait_for_timeout(500)
        assert "Reason sent:" in await d.inner_text("#wosd-main")
        # invites, features, bot profile
        await d.evaluate("wosdGo('invites')"); await d.wait_for_selector("text=Top inviters")
        await d.screenshot(path="/tmp/shots/b_invites.png", animations="disabled")
        await d.evaluate("wosdGo('mod')"); await d.click("[data-act=gear]"); await d.wait_for_selector("text=Scam & phishing guard")
        await d.evaluate("wosdGo('website')"); await d.wait_for_selector("[data-act=pushSend]"); await d.evaluate("wosdGo('patch')")
        await d.click("[data-act=gear]"); await d.wait_for_selector("text=Weekly post for players"); await d.screenshot(path="/tmp/shots/b_features.png", animations="disabled")
        await d.evaluate("wosdGo('bot')"); await d.wait_for_selector("#emojis"); await d.wait_for_timeout(600)
        await d.locator("#emojis").scroll_into_view_if_needed(); await d.screenshot(path="/tmp/shots/b_emojis.png", animations="disabled")
        await d.click("details[data-fold=bot-emojis] > summary"); await d.click("[data-act=emojisInstall]"); await d.wait_for_timeout(400); assert "16 of 16" in await d.inner_text("#emojis")
        m = await (await b.new_context(viewport={"width": 390, "height": 844}, is_mobile=True)).new_page()
        for t in ("invites", "panel", "bot"):
            await m.goto(URL); await m.wait_for_selector(".w-tabbar"); await m.evaluate(f"wosdGo('{t}')"); await m.wait_for_timeout(500)
            assert not await m.evaluate("document.documentElement.scrollWidth > innerWidth + 2"), t
        print("batch ui ok", errs)
        await b.close()
asyncio.run(main())
