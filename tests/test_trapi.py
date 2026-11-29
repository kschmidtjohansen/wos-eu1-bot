import os as _os, sys as _sys
ROOT = _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__)))   # the repository folder
_sys.path.insert(0, _os.path.dirname(_os.path.abspath(__file__)))
import sys, asyncio, types, time
sys.path.insert(0, (ROOT + ''))
exec(open((ROOT + '/tests/test_api.py')).read().split("async def main")[0])
import translate, store
async def ft(t, target): return ("[" + target + "] " + t, "da")
translate.text = ft; translate.key = lambda: "k"
async def main():
    app = api.build_app(client, 1, KEY, ["https://site.example"], hooks, {"Moderator role": 6, "Admin role": 7})
    b = store.db.execute("INSERT INTO bug_reports (reporter_id, text, created_at, summary, status) VALUES (1,'Der er en fejl',1,'x','new')").lastrowid
    s = store.db.execute("INSERT INTO suggestions (author_id, text, status, created_at) VALUES (2,'Flere bjørne','new',1)").lastrowid; store.db.commit()
    async with TestClient(TestServer(app)) as c:
        r = await c.post(f"/api/bugs/{b}/translate", json={"target": "en"}, headers=H); j = await r.json()
        assert r.status == 200 and j["text"] == "[en] Der er en fejl" and j["source"] == "da" and not j["same"], j
        r = await c.post(f"/api/suggestions/{s}/translate", json={"target": "de"}, headers=H); j = await r.json(); assert j["text"].startswith("[de]"), j
        r = await c.post(f"/api/bugs/{b}/translate", json={"target": "da"}, headers=H); assert (await r.json())["same"]
        r = await c.post(f"/api/bugs/{b}/translate", json={"target": "x<y"}, headers=H); assert r.status == 400
        r = await c.post("/api/bugs/9999/translate", json={"target": "en"}, headers=H); assert r.status == 404
    print("api ok")
asyncio.run(main())
