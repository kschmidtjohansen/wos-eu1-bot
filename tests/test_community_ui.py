import os as _os, sys as _sys
ROOT = _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__)))   # the repository folder
if not _os.path.exists("/usr/bin/google-chrome"):
    print("skipped: needs Google Chrome + Playwright"); _sys.exit(77)
_sys.path.insert(0, _os.path.dirname(_os.path.abspath(__file__)))
import asyncio
from playwright.async_api import async_playwright
URL = ('file://' + ROOT + "/dashboard.html?demo")
async def nav(pg, t): await pg.evaluate(f"wosdGo('{t}')"); await pg.wait_for_timeout(400)
async def main():
    async with async_playwright() as p:
        b = await p.chromium.launch(executable_path="/usr/bin/google-chrome", args=["--no-sandbox", "--no-proxy-server"]); errs = []
        d = await (await b.new_context(viewport={"width": 1440, "height": 1000})).new_page(); d.on("pageerror", lambda e: errs.append(str(e)))
        await d.goto(URL); await d.wait_for_selector(".w-pipe")
        # role menus
        await nav(d, "rolemenus"); assert "Pick your alliance" in await d.inner_text("#wosd-main")
        await d.click("[data-act=rmNew]"); await d.fill("#rm-title", "Event pings"); await d.select_option("#rm-chan", "1006")
        await d.select_option(".rm-role >> nth=0", "507"); await d.fill(".rm-emoji >> nth=0", "🐻")
        await d.click("[data-act=rmAddRow]"); assert await d.input_value("#rm-title") == "Event pings", "draft kept on re-render"
        await d.select_option(".rm-role >> nth=1", "508")
        assert await d.locator(".rm-role >> nth=0 >> option[value='500']").is_disabled(), "roles above the bot can't be picked"
        await d.screenshot(path="/tmp/shots/c_rolemenu.png", animations="disabled")
        await d.click("[data-act=rmSave]"); await d.wait_for_timeout(500)
        t = await d.inner_text("#wosd-main"); assert "Event pings" in t and "Bear pings" in t and "SvS pings" in t, t[:400]
        # warnings
        await nav(d, "warnings"); assert "3 warnings → timed out for 60 min" in await d.inner_text("#wosd-main")
        await d.fill("#wn-id", "123"); await d.click("[data-act=caseWarn]"); await d.wait_for_timeout(200)
        await d.fill("#wn-id", "123456789012345678"); await d.fill("#wn-r", "Spamming invites"); await d.click("[data-act=caseWarn]"); await d.wait_for_timeout(500)
        assert "Spamming invites" in await d.inner_text("#wosd-main")
        await d.click("[data-act=casePardon] >> nth=0"); await d.wait_for_timeout(400)
        await d.screenshot(path="/tmp/shots/c_warnings.png", animations="disabled")
        # giveaways
        await nav(d, "giveaways"); await d.fill("#gw-prize", "VIP role for a week"); await d.select_option("#gw-chan", "1006"); await d.click("[data-act=gwStart]"); await d.wait_for_timeout(500)
        assert "VIP role for a week" in await d.inner_text("#wosd-main")
        await d.click("[data-act=gwEnd] >> nth=0"); await d.click("[data-act=gwEnd] >> nth=0"); await d.wait_for_timeout(500)
        await d.screenshot(path="/tmp/shots/c_giveaways.png", animations="disabled")
        # timers
        await nav(d, "timers"); await d.click("[data-act=tmNew][data-preset=bear]"); await d.select_option("#tm-chan", "1006")
        await d.click("[data-act=tmDay][data-d=sun]"); assert await d.get_attribute("[data-act=tmDay][data-d=sun]", "aria-pressed") == "false"
        await d.click("[data-act=tmKindPick][data-k=interval]"); await d.wait_for_selector("#tm-every"); await d.click("[data-act=tmKindPick][data-k=daily]"); await d.wait_for_selector("#tm-at")
        assert "Bear Hunt starts" in await d.input_value("#tm-msg")
        await d.screenshot(path="/tmp/shots/c_timer_edit.png", animations="disabled")
        await d.click("[data-act=tmSave]"); await d.wait_for_timeout(500)
        assert (await d.inner_text("#wosd-main")).count("Bear Hunt reminder") >= 2
        await d.click("[data-act=tmSend] >> nth=0"); await d.wait_for_timeout(300)
        await d.click("[data-act=tmToggle] >> nth=0"); await d.wait_for_timeout(400); assert "Paused" in await d.inner_text("#wosd-main")
        await d.screenshot(path="/tmp/shots/c_timers.png", animations="disabled")
        # features
        await nav(d, "mod"); await d.click("[data-act=gear]"); assert "Auto-mod" in await d.inner_text("#wosd-main")
        await nav(d, "warnings"); await d.click("[data-act=gear]"); assert "Ban at" in await d.inner_text("#wosd-main")
        m = await (await b.new_context(viewport={"width": 390, "height": 844}, is_mobile=True)).new_page(); m.on("pageerror", lambda e: errs.append(str(e)))
        for t in ("rolemenus", "warnings", "giveaways", "timers"):
            await m.goto(URL); await m.wait_for_selector(".w-tabbar"); await nav(m, t)
            if t == "rolemenus": await m.click("[data-act=rmNew]")
            if t == "timers": await m.click("[data-act=tmNew] >> nth=0")
            assert not await m.evaluate("document.documentElement.scrollWidth > innerWidth + 2"), t
        await m.screenshot(path="/tmp/shots/c_m_timer.png", animations="disabled")
        print("community ui ok", errs)
        await b.close()
asyncio.run(main())
