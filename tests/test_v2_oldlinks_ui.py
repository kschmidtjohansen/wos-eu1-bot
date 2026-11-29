import os as _os, sys as _sys
ROOT = _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__)))   # the repository folder
if not _os.path.exists("/usr/bin/google-chrome"):
    print("skipped: needs Google Chrome + Playwright"); _sys.exit(77)
_sys.path.insert(0, _os.path.dirname(_os.path.abspath(__file__)))
import asyncio
from playwright.async_api import async_playwright
URL = ('file://' + ROOT + "/dashboard-v2.html")
CASES = {"codes": "#publish/codes", "suggestions": "#ideas", "queue": "#inbox", "warnings": "#players/members", "community/codes": "#publish/codes",
         "community/members": "#players/members", "todo": "#inbox", "community": "#players/members", "status": "#more/status",
         "welcome": "#more/settings/members/welcome", "translations": "#more/settings/translations", "bugs": "#bugs"}
async def main():
    async with async_playwright() as p:
        b = await p.chromium.launch(executable_path="/usr/bin/google-chrome", args=["--no-sandbox", "--no-proxy-server"])
        pg = await b.new_page(); errs = []; pg.on("pageerror", lambda e: errs.append(str(e)))
        for old, new in CASES.items():
            await pg.goto(URL + "?demo#" + old); await pg.wait_for_timeout(500)
            assert await pg.evaluate("location.hash") == new, (old, await pg.evaluate("location.hash"))
        t = open((ROOT + "/dashboard-v2.html")).read()
        assert 'classic: "classic/"' in t and 'rel="manifest" href="manifest.json"' in t and '"../icons/' not in t
        assert "refresh-web.sh" in open((ROOT + "/deploy/update.sh")).read()
        u = open((ROOT + "/deploy/refresh-web.sh")).read()
        assert 'dashboard-v2.html > $WWW/staff/index.html' in u and '$WWW/staff/classic/index.html' in u and 'location.replace("../" + location.hash)' in u
        assert errs == [], errs
        print("v2 old links ok")
asyncio.run(main())
