import os as _os, sys as _sys
ROOT = _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__)))   # the repository folder
_sys.path.insert(0, _os.path.dirname(_os.path.abspath(__file__)))
import sys, json, subprocess, asyncio
sys.path.insert(0, (ROOT + ''))
import texts, store, api
from unittest.mock import MagicMock
from aiohttp.test_utils import TestClient, TestServer
d = json.loads(subprocess.check_output(["node", ROOT + "/tools/extract_site.js", ROOT + "/site"]))
n = 0
for page, o in d.items():
    for k, v in o["en"].items():
        assert texts.DEFAULTS["en"].get(f"web.{page}.{k}") == v, f"texts_web.py is out of date for {page}.{k} – run the generator"; n += 1
    for k, v in o.get("pl", {}).items():
        assert texts.DEFAULTS["pl"].get(f"web.{page}.{k}") == v, (page, k)
assert n == len([k for k in texts.KEYS if k.startswith("web.")]), "a website text was removed from a page but not from texts_web.py"
async def main():
    assert "ar" in store.languages()
    assert store.site_texts("en") == {} and store.site_texts("pl")["index.h1"] and store.site_texts("ar") == {}
    store.put_raw("translations_auto", json.dumps({"ar": {"web.index.h1": "AUTO", "web.app.nav_home": "الرئيسية", "open.ready": "x"}}))
    assert store.site_texts("ar") == {"index.h1": "AUTO", "app.nav_home": "الرئيسية"}
    store.set_translation("ar", "web.index.h1", "يدوي") if hasattr(store, "set_translation") else None
    cl = MagicMock(); g = MagicMock(); g.name = "x"; cl.get_guild = lambda i: g
    app = api.build_app(cl, 1, "k" * 32, [], {}, {"Moderator role": 6, "Admin role": 7})
    async with TestClient(TestServer(app)) as c:
        j = await (await c.get("/public/config")).json()
        codes = [l["code"] for l in j["languages"]]; assert "ar" in codes and "en" in codes and j["player_login"] is False
        assert next(l for l in j["languages"] if l["code"] == "ar")["name"] == "العربية"
        j = await (await c.get("/public/texts?lang=ar")).json(); assert j["rtl"] is True and j["texts"]["app.nav_home"] == "الرئيسية"
        j = await (await c.get("/public/texts?lang=pl")).json(); assert j["rtl"] is False and len(j["texts"]) > 150
        assert (await c.get("/public/texts?lang=xx")).status == 404
        j = await (await c.get("/api/translations?lang=ar", headers={"Authorization": "Bearer " + "k" * 32})).json()
        assert any(k["key"] == "web.my.h1" and k["group"] == "Website – my reports" for k in j["keys"])
    print("web texts ok", n)
asyncio.run(main())
