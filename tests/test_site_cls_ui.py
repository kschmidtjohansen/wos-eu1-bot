import os as _os, sys as _sys
ROOT = _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__)))   # the repository folder
if not _os.path.exists("/usr/bin/google-chrome"):
    print("skipped: needs Google Chrome + Playwright"); _sys.exit(77)
_sys.path.insert(0, _os.path.dirname(_os.path.abspath(__file__)))
"""The website doesn't jump while it loads: the page shows once the header and texts are in, and the phone tab bar
has its final size from the start."""
import asyncio, subprocess, tempfile, time
from playwright.async_api import async_playwright

OBS = ("window.__ls=0;new PerformanceObserver(l=>{for(const e of l.getEntries())if(!e.hadRecentInput)window.__ls+=e.value})"
       ".observe({type:'layout-shift',buffered:true});")


async def main():
    www = tempfile.mkdtemp()
    subprocess.run(["bash", ROOT + "/deploy/refresh-web.sh"], env=dict(_os.environ, SRC=ROOT, WWW=www), check=True, capture_output=True)
    srv = subprocess.Popen([_sys.executable, "-m", "http.server", "8797", "--bind", "127.0.0.1"], cwd=www, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    time.sleep(0.8)
    try:
        async with async_playwright() as p:
            b = await p.chromium.launch(executable_path="/usr/bin/google-chrome", args=["--no-sandbox", "--no-proxy-server"])
            ctx = await b.new_context(viewport={"width": 412, "height": 823}, is_mobile=True, has_touch=True)
            await ctx.add_init_script(OBS)
            pg = await ctx.new_page()
            for page in ("index.html", "known-issues.html", "codes.html", "report.html", "changelog.html", "status.html"):
                await pg.goto("http://127.0.0.1:8797/bugs/" + page); await pg.wait_for_timeout(1800)
                assert await pg.evaluate("document.body.classList.contains('ready')"), page
                cls = await pg.evaluate("window.__ls")
                assert cls < 0.1, (page, cls)                                     # Google's "good" limit
                assert await pg.evaluate("getComputedStyle(document.body).visibility") == "visible"
            # the tab bar is sized before the server answers
            n = await pg.evaluate("document.querySelector('.tabs').style.getPropertyValue('--n')")
            assert n and int(n) == await pg.evaluate("document.querySelectorAll('.tabs .tab:not([hidden])').length"), n
            # a page whose script never runs still appears (after 2.5 s)
            nojs = await b.new_context(java_script_enabled=False); q = await nojs.new_page()
            await q.goto("http://127.0.0.1:8797/bugs/index.html"); await q.wait_for_timeout(2900)
            assert await q.locator("main").is_visible()
    finally:
        srv.terminate()
    print("site layout ok")

asyncio.run(main())
