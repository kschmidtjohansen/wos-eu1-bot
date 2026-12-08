import os as _os, sys as _sys
ROOT = _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__)))   # the repository folder
if not _os.path.exists("/usr/bin/google-chrome"):
    print("skipped: needs Google Chrome + Playwright"); _sys.exit(77)
"""A bot that doesn't answer (stuck, overloaded) no longer leaves the staff page white: it says it's connecting, and
after 20 seconds shows the login screen with "Can't reach the bot"."""
import asyncio
from playwright.async_api import async_playwright


async def main():
    async with async_playwright() as p:
        b = await p.chromium.launch(executable_path="/usr/bin/google-chrome", args=["--no-sandbox"])
        pg = await b.new_page(viewport={"width": 390, "height": 844})
        await pg.clock.install()
        await pg.route("**/api/**", lambda route: None)          # never answers
        html = open(ROOT + "/dashboard-v2.html", encoding="utf-8").read()
        await pg.route("http://staff.test/", lambda route: route.fulfill(body=html, content_type="text/html"))
        await pg.route("http://staff.test/sw.js", lambda route: route.fulfill(status=404))
        await pg.goto("http://staff.test/")
        assert "Connecting to the bot" in await pg.inner_text("#app")
        await pg.clock.fast_forward(21000)
        await pg.wait_for_function("document.querySelector('#app').innerText.includes('reach the bot')", timeout=5000)
        await b.close()
    print("stuck bot ok")

asyncio.run(main())
