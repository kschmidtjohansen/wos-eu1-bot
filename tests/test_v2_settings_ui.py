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
        dialogs = []; pg.on("dialog", lambda d: (dialogs.append(d.message), asyncio.ensure_future(d.accept())))
        await pg.goto(URL + "?demo#more/settings"); await pg.wait_for_selector("#sbody .srow")
        assert await pg.evaluate("location.hash") == "#more/settings/bugs"
        groups = await pg.eval_on_selector_all(".snav a", "els => els.map(e => e.textContent.trim())")
        assert groups[:3] == ["Bug reports", "Ideas", "Website & app"] and len(groups) == 12 and "Staff roles" in groups, groups
        assert not await pg.is_visible("#savebar")
        # show-when-on: spike rows hide when the switch goes off
        assert await pg.is_visible("#s-spike_count")
        await pg.click("label.switch:has(#s-spike_enabled)"); assert not await pg.is_visible("#s-spike_count")
        assert "1 unsaved change" in await pg.inner_text("#savebar")
        await pg.fill("#s-report_cooldown_minutes", "9"); assert "2 unsaved changes" in await pg.inner_text("#savebar")
        await pg.click("[data-act=setDiscard]"); await pg.wait_for_timeout(100)
        assert await pg.is_visible("#s-spike_count") and await pg.input_value("#s-report_cooldown_minutes") == "5" and not await pg.is_visible("#savebar")
        # save keeps value and types
        await pg.fill("#s-report_cooldown_minutes", "9"); await pg.select_option("#s-dup_mode", "flag"); await pg.click("[data-act=setSave]")
        await pg.wait_for_selector(".toast:has-text('Saved')"); assert not await pg.is_visible("#savebar")
        await pg.reload(); await pg.wait_for_selector("#s-report_cooldown_minutes")
        # an action button
        await pg.click("[data-act=setAction][data-a=sendDigest]"); await pg.wait_for_selector(".toast:has-text('Digest posted')")
        # server error keeps the change
        await pg.click(".snav a[data-g=bugs]"); await pg.fill("#s-timezone", "Mars/Base"); await pg.click("[data-act=setSave]")
        await pg.wait_for_selector(".toast:has-text('Unknown time zone')"); assert await pg.is_visible("#savebar")
        # leaving with unsaved changes asks first
        await pg.click(".rail a[data-go=bugs]"); await pg.wait_for_timeout(200)
        assert dialogs and "Leave without saving" in dialogs[-1], dialogs
        assert await pg.evaluate("location.hash") == "#bugs"
        # channels: badge, log kinds, honeypot action rule
        await pg.goto(URL + "?demo#more/settings/channels"); await pg.wait_for_selector("[data-badge=mod_channel_id]")
        assert "Manage Threads" in await pg.inner_text("[data-badge=mod_channel_id]")
        await pg.select_option("#s-mod_channel_id", "1002"); assert "Not saved yet" in await pg.inner_text("[data-badge=mod_channel_id]")
        await pg.click("[data-act=setLogKind][data-v=guard]"); assert await pg.get_attribute("[data-act=setLogKind][data-v=all]", "aria-pressed") == "false"
        await pg.click("[data-act=setDiscard]")
        await pg.click(".snav a[data-g=safety]"); await pg.wait_for_selector("#s-honeypot_action")
        assert await pg.evaluate("location.hash") == "#more/settings/safety"
        assert await pg.is_visible("#s-honeypot_delete_hours") and not await pg.is_visible("#s-honeypot_timeout_minutes")
        await pg.select_option("#s-honeypot_action", "timeout"); assert await pg.is_visible("#s-honeypot_timeout_minutes") and not await pg.is_visible("#s-honeypot_delete_hours")
        await pg.click("[data-act=setDiscard]")
        # search across groups
        await pg.fill("#sq", "raid"); await pg.wait_for_timeout(100)
        t = await pg.inner_text("#sbody"); assert "Moderation & safety · Raid mode" in t and "Joins" in t and "Warnings" not in t, t
        assert await pg.evaluate("document.activeElement.id") == "sq"
        await pg.fill("#sq", "zzzz"); assert "No setting matches" in await pg.inner_text("#sbody")
        # Ctrl K jumps to a single setting
        await pg.fill("#sq", ""); await pg.keyboard.press("Control+k"); await pg.keyboard.type("blocked words"); await pg.wait_for_timeout(300); await pg.keyboard.press("Enter")
        await pg.wait_for_function("document.activeElement && document.activeElement.id === 's-automod_badwords'")
        # push send
        await pg.click(".snav a[data-g=website]"); await pg.fill("#pn-t", "Maintenance at 14:00"); await pg.click("form[data-act-submit=pushSend] button")
        await pg.wait_for_selector(".toast:has-text('Sent to 142 devices')")
        # phone: group picker instead of the list
        ph = await b.new_page(viewport={"width": 390, "height": 844}); ph.on("pageerror", lambda e: errs.append(str(e)))
        await ph.goto(URL + "?demo#more/settings/bugs"); await ph.wait_for_selector("#sbody .srow")
        assert not await ph.is_visible(".snav ul") and await ph.is_visible(".sgsel")
        await ph.select_option(".sgsel", "codes"); await ph.wait_for_selector("#s-giftcodes_enabled")
        assert await ph.evaluate("location.hash") == "#more/settings/codes" and await ph.evaluate("document.documentElement.scrollWidth <= innerWidth")
        # moderators have no Settings
        md = await b.new_page(); await md.goto(URL + "?demo=mod#more/settings/bugs"); await md.wait_for_selector("[data-act=moreTab]")
        assert "Settings" not in await md.inner_text(".chips") and await md.evaluate("location.hash") == "#more/insights"
        assert errs == [], errs
        print("v2 settings ok")
asyncio.run(main())
